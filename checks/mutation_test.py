"""Run isolated source mutations against real tests. Never modify the original tree."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
MUTANTS = (
    ("上限一致を誤って超過にする", "if margin >= 0 else", "if margin > 0 else",
     "tests.test_variants.Variants.test_upper_boundary", "'範囲内' != '超過'"),
    ("参考上限の正式化を許してしまう", 'require(rule["kind"] == "limit",', 'require(True,',
     "tests.test_workloop.Deliverables.test_guards_against_trial_promotion", "Invalid not raised"),
    ("旧い成果物版を受領してしまう", 'args["artifact"] == w["edition"]', 'args["artifact"] <= w["edition"]',
     "tests.test_workloop.Deliverables.test_old_artifact_cannot_be_received", "Invalid not raised"),
)


def test(cwd, name, expected=None):
    completed = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "unittest", "-v", name],
                               cwd=cwd, capture_output=True, encoding="utf8", timeout=90)
    log = completed.stdout + completed.stderr
    assertions = [s for s in log.splitlines() if s.startswith("AssertionError:")]
    if expected:
        passed = (completed.returncode == 1 and "FAILED (failures=1)" in log and
                  "Ran 1 test" in log and len(assertions) == 1 and expected in assertions[0])
    else:
        passed = completed.returncode == 0 and "Ran 1 test" in log and log.rstrip().endswith("OK")
    if not passed:
        raise RuntimeError(f"試験が想定どおりに動きません {name}\n{log}")
    return {"exit": completed.returncode, "outcome": assertions[0] if expected else "OK"}


def mutations():
    with TemporaryDirectory(prefix="loop-mut-") as d:
        folder = Path(d)
        shutil.copy2(ROOT / "harness.py", folder)
        (folder / "tests").mkdir()
        for file in ("__init__.py", "test_workloop.py", "test_relations.py", "test_variants.py"):
            shutil.copy2(ROOT / "tests" / file, folder / "tests")
        shutil.copytree(ROOT / "workloop", folder / "workloop", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "cases" / "p7", folder / "cases" / "p7")
        path = folder / "workloop" / "delivery.py"
        saved = path.read_bytes()
        source = saved.decode("utf8")
        report = []
        for title, original, replacement, name, expected in MUTANTS:
            if source.count(original) != 1:
                raise RuntimeError("対象の行を一意に特定できません " + original)
            before = test(folder, name)
            try:
                path.write_bytes(source.replace(original, replacement).encode("utf8"))
                after = test(folder, name, expected)
            finally:
                path.write_bytes(saved)
            restored = test(folder, name)
            if path.read_bytes() != (ROOT / "workloop" / "delivery.py").read_bytes():
                raise RuntimeError("作業コピーを復元できません")
            report.append(dict(fault=title, test=name, original=original, changed=replacement, before=before,
                               mutant=after, restored=restored))
        return dict(file="workloop/delivery.py", sha256=hashlib.sha256(saved).hexdigest(),
                    detected=len(report), results=report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="新規のJSONファイル")
    args = parser.parse_args()
    report = json.dumps(mutations(), ensure_ascii=False, indent=2)
    if args.out:
        with args.out.open("x", encoding="utf8") as out:
            out.write(report + "\n")
    print(report)
