"""Run the real Little Agent skill on staged synthetic inputs and audit persisted evidence."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from harness import load, open_db
from workloop.inputs import convert
from workloop.little import dispatch
from workloop.sources import inventory

NAME = "business-harness"
PROMPTS = [
    "新規に作成してください。依頼ファイルは 01/request.md です。依頼に即した因果仮説と"
    "調査計画を plan で保存したら、そこで必ず終了してください。今回は search 以降は実行しないでください。",
    "再開。追加資料を自分で検索し全資料を調査してください。採用する測定行を自分で選び、"
    "全体を求める方法と独立した測定による新しい予測を revise で保存してください。比較や結論は後で行います。"
    "続けて fit まで進めて、仮説の変更点を数値なしで簡潔に説明してください。",
    "再開し、検査計画を立て、execute と verify をそれぞれ args={} で実行してください。"
    "その後 business_report で成果表を確認し、"
    "数値、出典、判定、留保を簡潔に教えてください。受領は人が行います。",
]
EXPECTED = {"drop": ({"A13", "A42"}, "67", "65", "-2", "mV", "<="),
            "branch": ({"L47", "L59"}, "200", "200", "0", "mA", "<="),
            "diameter": ({"H02"}, "0.18", "0.2", "-0.02", "µm", ">=")}
LINK_PROMPTS = [
    "再開し、追加資料を catalog で調べ、fit で照合してください。他業務と関連があるか原資料の"
    "新着本文を読み、共通の受信要求に作用するなら、単独案件の判定とは別に、併用時の信号到達時間に"
    "両者がどう影響するか、物理的な理由・予測・独立波形での反証方法を考えて relate で仮説を保存してください。"
    "接続と併用可否を示す本文の ref を evidence_refs に指定し、各欄は独自の言葉で具体的に記入してください。"
    "資料が確認していない事項は仮定として扱い、相手の最新の案件版を指定。仮説を登録したら止めてください。",
    "再開し、検証済みの予測と独立観測を比較してください。反証された条件には、観測が予測より"
    "早いか遅いかを確かめ、その方向を説明する物理的な原因候補、"
    "原因を区別するための未実施の追加測定、見直すべき物理的な仮定を数値なしで考え、通過前後の出典を指定して diagnose で"
    "一案だけ保存してください。要求の合否と近似の採否を区別してください。",
]


def check(ok, message):
    if not ok:
        raise ValueError(message)


def place(case, inbox, stage):
    source = ROOT / "cases" / case
    if stage in (1, 2):
        folder = f"{stage:02}"
        if case in ("drop", "branch"):
            shutil.copytree(source / folder, inbox / folder)
        else:
            (inbox / folder).mkdir()
            names = ["request.md"] if stage == 1 else ["rule.md", "measurements.csv"]
            for name in names:
                shutil.copyfile(source / name, inbox / folder / name)
    return inventory(inbox)


def validate(workspace, case, stage):
    with closing(open_db(workspace / "work.sqlite3")) as db:
        w = load(db, "Z")
        check(w, "実行中に案件を作成できませんでした")
        events = [(actor, json.loads(raw)) for actor, raw in db.execute(
            "SELECT actor,request FROM log WHERE id='Z' ORDER BY rev")]
        check(events and all(a == "ai" and r.get("provider") == "little_agent" for a, r in events),
              "別の提案元または人の操作が混入")
        actions = [r["action"] for _, r in events]
        check(actions[:2] == ["start", "plan"] and not w.get("accepted"), "起票・仮説・受領を確認")
        if stage == 1:
            check(actions == ["start", "plan"] and not w["observations"] and not w["documents"]
                  and not w["plan"]["model"]["inputs"] and w["plan"]["criterion"]["threshold"] is None,
                  "資料の投入前に仮説だけを保存できませんでした")
        else:
            check("search" in actions and "revise" in actions and "fit" in actions
                  and actions.index("search") < actions.index("revise") < max(
                      i for i, a in enumerate(actions) if a == "fit"), "検索・モデル修正・照合が未完了")
            models = [h for h in w["hypotheses"] if h["kind"] == "model"]
            check(len(models) >= 2 and models[-1]["target"] == models[-2]["id"] and
                  models[-1]["body"]["mechanism"] != models[0]["body"]["mechanism"] and
                  models[-1]["body"]["prediction"] != models[0]["body"]["prediction"],
                  "元の因果仮説と予測の改訂を確認できません")
            expected, *numbers = EXPECTED[case]
            used = {o["row"] for o in w["observations"] if o["ref"] in models[-1]["refs"] and o["columns"]}
            check(used == expected, "モデルの参照した原資料の行が違います")
            check(w.get("candidate"), "照合が未完了です。" + "、".join(w["pending"]))
            check({x["row"] for x in w["candidate"]["terms"].values()} == expected,
                  "計算が採用した原資料の行が違います")
            check(models[-1]["body"].get("operation") == ("sum" if len(expected) > 1 else "single"),
                  "モデルが選んだ計算方法を確認")
            if stage == 3:
                check(all(a in actions for a in ("prepare", "execute", "verify"))
                      and w["state"] == "REVIEW" and w["verification"]["passed"], "未検証です")
                result = w["result"]
                unit = numbers[3]
                def normalized(k):
                    raw = result[k]
                    sign = "-" if raw.startswith("-") else ""
                    return sign + convert(raw.lstrip("-"), result["unit"], unit)
                check([normalized(k) for k in ("total", "limit", "margin")] == numbers[:3]
                      and result["comparison"] == numbers[4], "合計・規定・余裕・単位・方向が違います")
                verdict = {"drop": "超過", "diameter": "不足", "branch": "範囲内"}[case]
                check(result["formal_verdict"] == verdict, "正式評価が異なります")
        return dict(state=w["state"], rev=w["rev"], actions=actions)


def prepare_relation(workspace, stage):
    """Fixture operations are explicit. No AI claim is made for these setup steps."""
    from tests.test_relations import Pair
    fixture = Pair()
    fixture.inbox = workspace / "inbox"
    with closing(open_db(workspace / "work.sqlite3")) as fixture.db:
        if stage == 1:
            # Stop before a guide could propose a relationship or a solution.
            fixture.trial()
            fixture.accept()
            fixture.start("c", "04")
            fixture.drive("c")
            fixture.accept("c")
            check(not fixture.get("c").get("relations") and not fixture.get("r").get("relations"),
                  "事前に関連仮説を渡すことはできません")
            fixture.add("05")
            return "c"
        wid, = fixture.children()
        fixture.drive(wid)
        fixture.add("06")
        fixture.drive(wid)
        return wid


def validate_relation(workspace, wid, stage):
    with closing(open_db(workspace / "work.sqlite3")) as db:
        rows = [json.loads(raw) for actor, raw in db.execute(
            "SELECT actor,request FROM log WHERE id=? ORDER BY rev", (wid,)) if actor == "ai"]
        check(rows and all(r["provider"] == "little_agent" for r in rows), "操作の提案元を確認")
        w = load(db, wid)
        if stage == 1:
            check(rows[-1]["action"] == "relate" and any(r["action"] == "search" for r in rows),
                  "Little Agent による資料調査と関係提案が未完了")
            rel = w["relations"]["r"]
            check(rel["status"] == "derived" and rel["by"] == "ai", "関連業務が派生しませんでした")
            child = load(db, rel["child"])
            check(child["upper"]["frozen_before_observation"] and child["upper"]["status"] == "untested"
                  and not child.get("observed"), "観測前の独立した予測が必要です")
        else:
            check(rows[-1]["action"] == "diagnose" and w["state"] == "REVIEW" and not w.get("accepted"),
                  "反証に対する修正案が未登録です")
            child = w
            upper = w["upper"]
            repair, = upper["diagnoses"]
            measured = w["observed"]["VC"]
            check(measured["observed_ps"] == "96" and measured["within_requirement"] and
                  upper["assessments"]["VC"] == "refuted" and upper["status"] == "refuted" and
                  repair["by"] == "ai" and repair["status"] == "untested" and
                  repair["change"] == "VC" and repair["direction"] == "earlier" and
                  {r["ref"] for r in measured["bracket"]} <= set(repair["refs"]),
                  "反証根拠または再検証の状態が不正です")
            for parent in child["parents"]:
                feedback = load(db, parent)["feedback"][wid]
                check(feedback["revision"] == repair["revision"]
                      and feedback["next_observations"] == repair["observations"],
                      "元の案件に修正案が伝わっていません")
        return dict(work_id=wid, state=w["state"], rev=w["rev"], actions=[r["action"] for r in rows],
                    child=child["id"], parents=sorted(child["parents"]), status=child["upper"]["status"])


def runtime(options, root, workspace):
    from little_agent.business_harness import install
    from little_agent.config import AgentConfig
    install(ROOT, root / "agents", workspace)
    return AgentConfig(model=options.model, workspace=workspace, require_confirmation=True,
                       openai_api_key="local", openai_base_url=options.base_url,
                       agents_dir=root / "agents", max_delegation_depth=0,
                       llm_timeout_seconds=300, api_mode=options.api_mode)


def run(options):
    from little_agent.business_harness import run_case
    url = urlparse(options.base_url)
    check(url.scheme == "http" and url.hostname in {"127.0.0.1", "::1"} and not url.username
          and not url.password, "この合成試験ではローカルの推論サーバーを指定してください")
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        workspace = root / "work"
        config = runtime(options, root, workspace)
        options.out.mkdir(parents=True, exist_ok=False)
        trace = dict(case=options.case, model=options.model, api_mode=options.api_mode, turns=[])

        def save():
            (options.out / "trace.json").write_text(
                json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf8")

        def confirm(name, args):
            # Synthetic work only. This callback has no power to approve a trial or report.
            return name in {"business_start", "business_step"} and args.get("work_id") == wid

        def hook(event, payload):
            if event == "run_start":
                turn["prompt"] = payload["instruction"]
            if event == "run_end":
                turn["completed"] = payload["completed"]
            if event != "after_tool":
                return
            output = payload["output"]
            call = dict(tool=payload["tool"], arguments=payload["arguments"])
            if output.startswith("OK: "):
                call["response"] = json.loads(output[4:])
            else:
                call["error"] = output
            trace["turns"][-1]["calls"].append(call)
            save()
            print(call["tool"], call["arguments"].get("action", ""),
                  call.get("error", "ok")[:160], flush=True)

        relations = options.case == "relations"
        if relations:
            trace["fixture"] = ("guide と人の模擬操作で親業務を用意し、資料05を追加。"
                                "Little Agent の派生後、guide で資料06の独立検証まで進める。")
        for stage, prompt in enumerate(LINK_PROMPTS if relations else PROMPTS, 1):
            if relations:
                wid = prepare_relation(workspace, stage)
                files = inventory(workspace / "inbox")
            else:
                wid = "Z"
                files = place(options.case, workspace / "inbox", stage)
            turn = dict(files=files, work_id=wid, calls=[])
            trace["turns"].append(turn)
            save()
            turn["through"] = None if relations else ("plan", "fit", None)[stage-1]
            turn["display"] = run_case(config, wid, prompt, confirm, audit=hook, through=turn["through"])
            save()
            check(turn.get("completed") and turn["prompt"].startswith("$" + NAME), "Skill 実行が未完了です")
            turn["saved"] = (validate_relation(workspace, wid, stage) if relations
                             else validate(workspace, options.case, stage))
            print("stage", stage, turn["saved"], flush=True)
            save()
        table = dispatch("business_report", workspace, {"work_id": wid})["markdown"]
        trace["report_retrieval"] = ("agent_and_host" if any(
            c.get("response", {}).get("markdown") == table for c in turn["calls"]) else "host")
        check(table in turn["display"], "検証済み成果表と利用者への表示が異なります")
        save()
        (options.out / "report.md").write_text(table, encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=[*EXPECTED, "relations"], default="drop")
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--api-mode", choices=["chat_completions", "responses"], default="chat_completions")
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
