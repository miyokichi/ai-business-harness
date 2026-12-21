"""Replay archived decisions in an isolated synthetic project. No model is called."""
from collections import Counter
from contextlib import closing
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from harness import load, open_db, require
from workloop.core import context, new_case, propose
from workloop.report import export

ARCHIVE = ROOT / "reports" / "ai"


def archive(dataset="p7"):
    require(dataset in ("p7", "drop"), "記録の種別を選択してください")
    folder = ARCHIVE if dataset == "p7" else ARCHIVE / "drop"
    operations = json.loads((folder / "operations.json").read_text(encoding="utf8"))
    with gzip.open(folder / "inputs.jsonl.gz", "rt", encoding="utf8") as f:
        prompts = [json.loads(line) for line in f]
    return operations, prompts


def mock_human(db, wid, fields):
    rev, action, text, *opts = fields
    require(action in ("hypothesis", "accept", "allow", "answer", "reject", "return"), "模擬操作が不正")
    args = dict(note=text)
    for opt, value in zip(opts[::2], opts[1::2]):
        require(opt in ("--target", "--artifact", "--to"), "模擬操作の引数が不正")
        args[opt[2:]] = value
    return propose(db, dict(work_id=wid, expected_rev=rev, action=action, args=args, question="担当者の判断",
                            reason=text, evidence_refs=[]), human=True)


def canonical_checks(packet):
    # During the first real run only, file sets were iterated in platform hash order.
    for check in packet.get("verification", {}).get("checks", []):
        if check["method"] == "source" and isinstance(check["measured"], list):
            check["measured"].sort(key=lambda row: row["ref"] if isinstance(row, dict) else row)
    return packet


def replay(*, out=None, strict=False, dataset="p7"):
    entries, packets = archive(dataset)
    count = stage = 0
    identical = 0
    initial_wave = None
    with TemporaryDirectory(prefix="loop-replay-") as tmp, closing(open_db(Path(tmp) / "case.db")) as db:
        inbox = Path(tmp) / "inbox"
        inbox.mkdir()
        for item in entries:
            kind, wid = item["kind"], item.get("id")
            if kind == "stage":
                stage += 1
                name = f"{stage:02d}"
                require(item["stage"] == name and stage <= 8, "段階の順序が異なります")
                shutil.copytree(ROOT / "cases" / dataset / name, inbox / name)
                continue
            if kind == "start":
                state = new_case(db, wid, None, inbox, request_file=item["file"])
            elif kind == "human":
                state = mock_human(db, wid, item["args"])
            else:
                require(kind == "ai", "記録の種別が不明です")
                old = packets[count]
                count += 1
                fresh = context(db, wid)
                require("inbox" not in old and all(int(path.split("/")[0]) <= stage for path in old["inventory"]),
                        "AI入力に未投入資料が混在しています")
                for key in ("id", "goal", "rev", "state", "scope", "inventory", "documents", "observations"):
                    require(fresh[key] == old[key], f"提案{count}の入力が異なります {key}")
                if canonical_checks(fresh) == canonical_checks(old):
                    identical += 1
                elif strict:
                    raise ValueError(f"提案{count}の補足情報や操作説明も含む完全一致に失敗")
                if item["proposal"]["action"] == "reassess":
                    require(initial_wave and fresh["stale_predictions"] == ["V", "VC"] and
                            fresh["observed"] == initial_wave["observed"] and not fresh.get("accepted"),
                            "再評価前の訂正範囲・観測・旧受領が不一致")
                state = propose(db, item["proposal"], provider="archive")
            require((state["state"], state["rev"]) == (item["state"], item["rev"]),
                    f"再生時の遷移が違います {wid} {item['rev']}")
            if state["state"] == "REVIEW" and not state["parents"] and out:
                (out / f"{wid}-{state['edition']}.md").write_text(export(state), encoding="utf8")
            if state["state"] == "DONE" and state["parents"]:
                if state["edition"] == 1:
                    initial_wave = state
                if out:
                    name = "wave.md" if state["edition"] == 1 else "wave-reassessed.md"
                    (out / name).write_text(export(state), encoding="utf8")
        require(count == len(packets), "入力数と提案数が異なります")
        summary = dict(replay=True, dataset=dataset, stages=stage, proposals=count, matching_inputs=count,
                       normalized_matches=identical,
                       operations=Counter(s["proposal"]["action"] for s in entries if s["kind"] == "ai"),
                       simulated_human=sum(s["kind"] == "human" for s in entries))
        if dataset == "drop":
            w = load(db, "feed")
            require((w["state"], w["result"]["total"], w["result"]["margin"], w["result"]["unit"])
                    == ("DONE", "67", "-2", "mV"), "電圧降下の結果不一致")
            return dict(summary, total_mV=w["result"]["total"], margin_mV=w["result"]["margin"],
                        verdict=w["result"]["formal_verdict"])
        r, c = load(db, "line-a"), load(db, "node-b")
        child, = c["feedback"]
        d = load(db, child)
        require((r["state"], r["result"]["margin"], r["result"]["formal_verdict"]) == ("DONE", "-6", "超過"),
                "抵抗判定の不一致")
        require(initial_wave and initial_wave["upper"]["frozen_before_observation"]
                and c["result"]["total"] == "400" and d["upper"]["status"] == "refuted"
                and d["reassessments"][-1]["affected"] == ["V", "VC"] and d["state"] == "DONE"
                and not d["reusable"]["approximation"] and not d["upper"]["frozen_before_observation"]
                and initial_wave["observed"] == d["observed"] and d["observed"]["VC"]["observed_ps"] == "96"
                and all(d["upper"]["diagnoses"][-1]["revision"] == p["feedback"][child]["revision"]
                        for p in (r, c)),
                "上位仮説・観測の不一致")
        return dict(summary,
                    original_error_ps=initial_wave["result"]["timing"][-1]["error_ps"],
                    reassessed_error_ps=d["result"]["timing"][-1]["error_ps"],
                    resistance_ohm=r["result"]["total"], margin_ohm=r["result"]["margin"],
                    capacitance_fF=c["result"]["total"], timing_ps=d["observed"]["VC"]["observed_ps"],
                    model=d["upper"]["status"], revision=d["upper"]["diagnoses"][-1]["revision"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="合成試験でのAI入出力を表示または再生する。モデル呼び出しなし。")
    parser.add_argument("--case", choices=("p7", "drop"), default="p7")
    parser.add_argument("--step", type=int, help="AIの入力と提案を1始まりの番号で表示")
    parser.add_argument("--strict", action="store_true", help="出典照合の順だけを正規化し、補足や操作説明も比較")
    parser.add_argument("--out", type=Path, help="再生した表を入れる新規フォルダ")
    a = parser.parse_args()
    if a.step is not None:
        ops, prompts = archive(a.case)
        if not 1 <= a.step <= len(prompts):
            parser.error("存在する提案番号を指定してください")
        value = dict(input=prompts[a.step-1], response=[o for o in ops if o["kind"] == "ai"][a.step-1])
    else:
        if a.out:
            a.out.mkdir(parents=True, exist_ok=False)
        value = replay(out=a.out, strict=a.strict, dataset=a.case)
    print(json.dumps(value, ensure_ascii=False, indent=2))
