"""Synthetic, staged CLI acceptance test. All human operations are simulations."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
R, C = "line", "load"


def expect(ok, message):
    if not ok:
        raise AssertionError(message)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


class Trial:
    def __init__(self, sandbox, out):
        self.sandbox = sandbox
        self.inbox = sandbox / "inbox"
        self.inbox.mkdir()
        self.out = out
        self.database = "example.sqlite3"
        self.notes = []
        self.stage = None
        self.child = None

    def cli(self, *args, stdin=None, rejected=False, text=False):
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT / "harness.py"),
                               "--db", self.database, *map(str, args)], cwd=self.sandbox, timeout=90,
                              capture_output=True, input=json.dumps(stdin) if stdin else None, encoding="utf8")
        if rejected:
            expect(proc.returncode == 1, f"拒否が必要 {args}")
            error = json.loads(proc.stderr)["error"]
            self.notes.append(dict(rejected=list(args), error=error))
            return error
        if proc.returncode:
            raise RuntimeError(f"{self.stage} {args}\n{proc.stderr}")
        return proc.stdout if text else json.loads(proc.stdout)

    def show(self, wid):
        return self.cli("show", wid)

    def add(self, stage):
        self.stage = stage
        self.notes = []
        shutil.copytree(ROOT / "cases" / "p7" / stage, self.inbox / stage)

    def start(self, wid):
        w = self.cli("start", wid, "--request-file", f"{self.stage}/request.md", "--inbox", "inbox")
        expect(w["state"] == "PLAN" and not w["documents"], "開始前に資料を検索している")
        self.notes.append(dict(start=wid, request=w["request_source"]))

    def run(self, wid, **opts):
        flags = [arg for k, v in opts.items() for arg in ["--" + k.replace("_", "-"), str(v)]]
        summary = self.cli("run", wid, "--guide", *flags)
        expect(summary["stop"] != "retry_limit" and not any("error" in e for e in summary["events"]),
               f"規則による提案が通らない {summary}")
        self.notes.append(summary)
        return self.show(wid)

    def human(self, w, action, note, *flags):
        extra = ["--artifact", w["edition"]] if action in ("accept", "return") else []
        answer = self.cli("human", w["id"], w["rev"], action, note, *extra, *flags)
        self.notes.append(dict(simulated_human=action, target=w["id"], note=note,
                               before=w["rev"], after=answer["rev"], state=answer["state"]))
        return answer

    def review(self, w):
        expect(w["state"] == "REVIEW" and w["verification"]["passed"], "成果の検査が未完了")
        md = self.cli("export", w["id"], text=True)
        if self.out:
            (self.out / f"{self.stage}-{w['id']}.md").write_text(md, encoding="utf8")
        return self.human(w, "accept", "合成案件で当該版の評価表を模擬受領")

    def reject_execution(self, w):
        p = dict(work_id=w["id"], expected_rev=w["rev"], action="execute", question="許可が必要か",
                 reason="無許可の実行を拒否することの確認", args={})
        error = self.cli("propose", "-", stdin=p, rejected=True)
        expect("実行できません" in error, error)

    def record(self, message, *works):
        keys = ("id", "rev", "state", "basis", "edition", "purpose", "scope", "plan", "questions",
                "pending", "hypotheses", "conflicts", "bindings", "sensitivity", "trial_offer", "hold",
                "accepted", "result", "verification", "relations", "upper", "observed", "feedback",
                "stale_predictions", "invalidations")
        data = dict(stage=self.stage, message=message, provider="guide", human="simulated",
                    inbox=sorted(p.relative_to(self.inbox).as_posix() for p in self.inbox.rglob("*") if p.is_file()),
                    actions=self.notes, works=[{k: w[k] for k in keys if k in w} for w in works])
        for path in data["inbox"]:
            expect(path.split("/")[0] <= self.stage, "未投入資料が混在")
        if self.out:
            write_json(self.out / f"{self.stage}.json", data)
        print(self.stage, message, flush=True)

    def perform(self):
        self.add("01")
        self.start(R)
        self.run(R, max_steps=1)
        w = self.run(R)
        expect(w["state"] == "WAIT" and len(w["hypotheses"]) == 2 and
               w["plan"]["criterion"]["threshold"] is None and not w.get("result"), "仮説の初回保存")
        self.record("目的・モデル・判断条件と調査先を保存。数値は未確定", w)

        self.add("02")
        self.human(w, "hypothesis", "40 Ωは1段分かもしれない", "--target", "H1")
        w = self.run(R)
        expect(w["sensitivity"]["totals"] == {"all": "130", "one": "170"} and
               not w.get("trial_offer") and not w.get("result"), "感度だけを出す")
        self.record("130 / 170 Ω は感度のみ。測定端子を再調査", w)

        self.add("03")
        w = self.run(R)
        expect(w.get("trial_offer") and w["candidate"]["method"]["measured"] == 2, "計測法の適用")
        self.reject_execution(w)
        original = self.database
        self.database = "declined.sqlite3"
        shutil.copy2(self.sandbox / original, self.sandbox / self.database)
        declined = self.human(w, "reject", "別分岐で模擬拒否。現行配分を待つ")
        expect(not declined.get("permission") and not declined.get("trial_offer"), "拒否の反映")
        self.database = original
        permission = self.human(w, "allow", "今回の版と参考上限での比較だけ模擬許可")
        self.cli("human", R, w["rev"], "allow", "模擬の再送", rejected=True)
        w = self.run(R)
        expect(w["result"]["margin"] == "5" and w["result"]["formal_verdict"] is None, "試算の分離")
        w = self.review(w)
        expect(w["state"] == "WAIT", "試算受領後も正式版待ち")
        self.record("無許可実行・再送を拒否。試算130 Ω、参考135 Ω、差+5 Ω。模擬受領後も WAIT", w)

        self.add("04")
        self.start(C)
        c = self.review(self.run(C))
        c = self.run(C)
        expect(c["accepted"]["mode"] == "formal" and c["result"]["total"] == "400"
               and c["result"]["margin"] == "20" and c["relations"][R]["status"] == "waiting"
               and len(self.cli("list")) == 2, "接続根拠のない案件を結合してはならない")
        self.record("単独400 fF、差+20 fF。接続未確定で保留", c)

        self.add("05")
        c = self.run(C)
        self.child = c["relations"][R]["child"]
        d = self.run(self.child)
        expect(len(self.cli("list")) == 3 and d["state"] == "WAIT" and
               d["upper"]["status"] == "untested" and
               [round(p["ps"], 1) for p in d["upper"]["predictions"]] == [69.1, 89.8, 92.1, 119.7]
               and d["upper"]["frozen_before_observation"], "波形が届く前の予測")
        self.record("検証1件を派生。69.1 / 89.8 / 92.1 / 119.7 ps を固定。未検証", c, d)

        self.add("06")
        d = self.review(self.run(self.child))
        result = d["result"]
        expect([r["observed_ps"] for r in result["timing"]] == ["70", "91", "93", "96"]
               and result["requirement"] == "範囲内" and result["model_status"] == "refuted"
               and round(result["timing"][-1]["error_ps"], 1) == 23.7, "独立波形の検証")
        c = self.show(C)
        self.record("70 / 91 / 93 / 96 ps。全て要求内、併用誤差23.7 psで近似を反証", d)

        self.add("07")
        w = self.run(R)
        expect(not w.get("permission") and not w.get("accepted") and
               w["trial_offer"]["signature"] != permission["permission"]["signature"], "旧許可の失効")
        self.reject_execution(w)
        self.human(w, "allow", "訂正後の版での参考比較だけ再度模擬許可")
        w = self.review(self.run(R))
        changed = self.show(self.child)
        expect(w["result"]["total"] == "138" and w["result"]["margin"] == "-3"
               and self.show(C) == c and changed["stale_predictions"] == ["V", "VC"]
               and changed["observed"] == d["observed"] and changed["upper"]["status"] == "refuted",
               "訂正の影響範囲")
        self.record("再許可後138 Ω、差−3 Ω。V・VCの予測だけ要更新。波形と容量は保持", w, changed)

        self.add("08")
        w = self.review(self.run(R))
        expect(w["state"] == "DONE" and w["result"]["limit"] == "132" and w["result"]["margin"] == "-6"
               and w["result"]["formal_verdict"] == "超過" and w["edition"] == 3, "正式評価の受領")
        self.record("現行上限132 Ω、差−6 Ωで超過。評価表の模擬受領で DONE。製品合格を意味しない", w)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="架空資料の段階投入とCLI受入試験。人の操作は全て模擬。")
    parser.add_argument("--out", type=Path, help="新規の出力先。既存のフォルダは使わない")
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="loop-accept-") as tmp:
        Trial(Path(tmp), args.out).perform()
