"""Offline check of recorded Little Agent tool inputs and outputs. Runs no LLM or skill code."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness import Invalid, load, open_db
from workloop import core
from checks.verify_little_agent import (ROOT, EXPECTED, LINK_PROMPTS, PROMPTS, check, place,
                                 prepare_relation, validate, validate_relation)
from workloop.little import dispatch
from workloop.sources import inventory

ARCHIVE = ROOT / "reports/little-agent"
CASES = (*EXPECTED, "relations")


def _check_call(workspace, turn, call):
    tool = call["tool"]
    args = call["arguments"]
    through = turn.get("through")
    allowed = {"plan": {"plan"}, "fit": {"plan", "search", "revise", "hypothesis", "fit"}}
    # Reproduce only the profile's guard, never execute foreign tools or names.
    if (tool not in {"business_start", "business_state", "business_step", "business_report"}
            or args.get("work_id") != turn["work_id"]
            or (tool == "business_step" and through and args.get("action") not in allowed[through])):
        check(call.get("error", "").startswith("Blocked by hook:") and "response" not in call,
              "専用プロファイルで拒否された操作と記録が一致しません")
        return
    try:
        response = dispatch(tool, workspace, args)
    except Invalid as exc:
        check(call.get("error") == "ERROR: " + str(exc)[:500] and "response" not in call,
              f"{tool} の拒否理由を再現できません　{exc}")
    else:
        check("error" not in call and response == call.get("response"),
              f"{tool} {args.get('action', '')} の応答が一致しません")


def replay(case, archive=ARCHIVE):
    check(case in CASES, "再生対象を確認してください")
    folder = Path(archive) / case
    source = json.loads((folder / "trace.json").read_text(encoding="utf8"))
    check(source.get("model") and source.get("api_mode") in {"responses", "chat_completions"},
          "モデルまたは接続方式を確認してください")
    relations = case == "relations"
    prompts = LINK_PROMPTS if relations else PROMPTS
    check(source["case"] == case and len(source["turns"]) == len(prompts), "実行段階が不足しています")
    total = blocked = 0
    with TemporaryDirectory() as temp:
        workspace = Path(temp).resolve()
        inbox = workspace / "inbox"
        inbox.mkdir()
        for stage, turn in enumerate(source["turns"], 1):
            wid = prepare_relation(workspace, stage) if relations else "Z"
            files = inventory(inbox) if relations else place(case, inbox, stage)
            check(turn["files"] == files and turn["work_id"] == wid, "資料の版か対象が一致しません")
            expected_scope = None if relations else ("plan", "fit", None)[stage-1]
            check(turn["through"] == expected_scope, "許可した工程が異なります")
            check(turn["prompt"] == f"$business-harness 案件 {wid}。{prompts[stage-1]}"
                  and turn["completed"], "依頼文または終了状態が異なります")
            for call in turn["calls"]:
                _check_call(workspace, turn, call)
                total += 1
                blocked += int("error" in call)
            saved = validate_relation(workspace, wid, stage) if relations else validate(workspace, case, stage)
            check(saved == turn["saved"], "保存記録を再現できません")
            check(turn["display"].startswith(f"{wid}  rev {saved['rev']}  {saved['state']}"),
                  "画面上の版・案件状態が異なります")
        report = dispatch("business_report", workspace, dict(work_id=wid))["markdown"]
        requested = any(c["tool"] == "business_report" and c.get("response", {}).get("markdown") == report
                        for c in turn["calls"])
        check(source.get("report_retrieval") == ("agent_and_host" if requested else "host"),
              "成果表の取得経路が異なります")
        check((folder / "report.md").read_text(encoding="utf8") == report and report in turn["display"],
              "検証済み成果表を再現できません")
    return dict(case=case, calls=total, rejected=blocked, rev=saved["rev"], state=saved["state"])


def replay_correction(archive=ARCHIVE):
    """Replay committed events from a separate CLI trial, with one simulated receipt."""
    folder = Path(archive) / "correction"
    events = json.loads((folder / "events.json").read_text(encoding="utf8"))
    actions = ("start plan search revise fit prepare execute verify accept "
               "search fit prepare execute verify").split()
    check([e["event"]["action"] for e in events] == actions, "改訂前後の履歴が異なります")
    with TemporaryDirectory() as temp:
        ws = Path(temp).resolve()
        inbox = ws / "inbox"
        inbox.mkdir()
        place("drop", inbox, 1)
        for rev, entry in enumerate(events, 1):
            human = rev == 9
            event = entry["event"].copy()
            check(entry["rev"] == rev and entry["actor"] == ("human" if human else "ai") and
                  event.pop("provider") == ("terminal" if human else "little_agent"),
                  "改訂の版または操作主体が異なります")
            if rev == 3:
                place("drop", inbox, 2)
            if rev == 10:
                shutil.copyfile(folder / "voltages.csv", inbox / "02/voltages.csv")
                previous = dispatch("business_state", ws, {"work_id": "K1"})
                check(previous["state"] == "DONE" and not previous.get("verified") and
                      previous["files_to_search"] == ["02/voltages.csv"], "旧判定が残っています")
            with closing(open_db(ws / "work.sqlite3")) as db:
                if rev == 1:
                    w = core.new_case(db, "K1", None, inbox, request_file="01/request.md", provider="replay")
                    check(event["source"] == w["request_source"] and event["request"] == w["goal"],
                          "改訂対象の依頼が異なります")
                    continue
                editions = event.pop("editions")
                check(event["work_id"] == "K1", "改訂対象が異なります")
                core.propose(db, event, human=human, provider="replay")
                w = load(db, "K1")
                check(editions == w["documents"] == ({} if rev == 2 else inventory(inbox)),
                      "調査した資料の版が異なります")
                check(w["rev"] == rev, "案件版が異なります")
                if human:
                    check(w["state"] == "DONE" and w["accepted"]["artifact"] == 1 and
                          w["result"]["formal_verdict"] == "超過", "第1版の模擬受領に失敗しました")
        check(w["state"] == "REVIEW" and w["edition"] == 2 and not w.get("accepted") and
              w["result"]["formal_verdict"] == "範囲内" and w["result"]["total"] == "0.057" and
              w["result"]["margin"] == "0.008" and w["result"]["unit"] == "V", "改訂結果が異なります")
        report = dispatch("business_report", ws, {"work_id": "K1"})["markdown"]
        check(report == (folder / "report.md").read_text(encoding="utf8"), "第2版の表が異なります")
        return dict(case="correction", ai_writes=len(events)-1, simulated_receipts=1,
                    rev=w["rev"], state=w["state"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=(*CASES, "correction"))
    args = parser.parse_args()
    for case in ([args.case] if args.case else (*CASES, "correction")):
        result = replay_correction() if case == "correction" else replay(case)
        print(json.dumps(result, ensure_ascii=False))
