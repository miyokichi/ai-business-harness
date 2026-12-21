"""Command adapters. JSON and local programs have no human-action flag."""
import json
from pathlib import Path
import sys

from harness import Invalid, load, require
from . import core, runner


def add_commands(sub, human):
    start = sub.add_parser("start", help="新しい仮説案件を開始")
    start.add_argument("id")
    start.add_argument("--inbox", required=True)
    request = start.add_mutually_exclusive_group(required=True)
    request.add_argument("--request")
    request.add_argument("--request-file", help="資料フォルダからの相対パス")
    sub.add_parser("next").add_argument("id")
    sub.add_parser("export", help="確認用の表をMarkdownで出力").add_argument("id")
    sub.add_parser("propose").add_argument("file", help="AIの一手。- で標準入力")
    run = sub.add_parser("run")
    run.add_argument("id", help="案件ID。* で同じDB内の新規方式の全件")
    origin = run.add_mutually_exclusive_group()
    origin.add_argument("--guide", action="store_true", help="オフラインの規則による提案")
    origin.add_argument("--replay", help="記録済み応答のJSON配列ファイル")
    origin.add_argument("--program", help="信頼する提案プログラムの引数配列を保存したJSONファイル")
    run.add_argument("--max-steps", type=int, default=20)
    run.add_argument("--retries", type=int, default=2)
    run.add_argument("--timeout", type=float, default=60)
    runs = sub.add_parser("runs")
    runs.add_argument("id")
    runs.add_argument("--full", action="store_true")
    human.add_argument("--target")
    human.add_argument("--artifact", type=int)
    human.add_argument("--ref", action="append", default=[])
    human.add_argument("--kind", choices=["alternative", "counterexample", "condition", "causal"])
    human.add_argument("--interpretation", choices=["one", "all"])
    human.add_argument("--falsify")
    human.add_argument("--data", help="人が提案する plan / revise / relate / diagnose / reassess の args ファイル")


def parse(raw):
    def unique(pairs):
        out = dict(pairs)
        require(len(out) == len(pairs), "JSONのキーが重複しています")
        return out

    def invalid(value):
        raise Invalid("非有限の数は使えません")

    return json.loads(raw.lstrip("\ufeff"), object_pairs_hook=unique, parse_constant=invalid)


def read_json(filename):
    return parse(sys.stdin.read() if filename == "-" else Path(filename).read_text(encoding="utf-8-sig"))


def dispatch(db, a):
    if a.command == "start":
        obj = core.new_case(db, a.id, a.request, a.inbox, request_file=a.request_file)
    elif a.command == "next":
        obj = core.context(db, a.id)
    elif a.command == "export":
        from .report import export
        from .dependencies import require_current
        w = core.get(db, a.id)
        require_current(db, w)
        print(export(w), end="")
        return True
    elif a.command == "propose":
        obj = core.propose(db, read_json(a.file))
    elif a.command == "run":
        opts = dict(guide=a.guide, replay=read_json(a.replay) if a.replay else None,
                    program=read_json(a.program) if a.program else None,
                    max_steps=a.max_steps, retries=a.retries, timeout=a.timeout)
        if a.id == "*":
            require(not a.replay, "記録再生は案件ごとに実行してください")
            ids = [wid for wid, body in db.execute("SELECT id, body FROM items ORDER BY id")
                   if json.loads(body).get("workflow")]
            obj = [runner.run(db, wid, **opts) for wid in ids]
        else:
            obj = runner.run(db, a.id, **opts)
    elif a.command == "runs":
        obj = runner.runs(db, a.id, full=a.full)
    elif a.command == "human" and (load(db, a.id) or {}).get("workflow"):
        args = {"note": a.note}
        if a.data:
            require(a.op in ("plan", "revise", "relate", "diagnose", "reassess"),
                    "人の仮説・関連づけ・原因提案・再評価の引数だけ指定できます")
            args = read_json(a.data)
            require(isinstance(args, dict), "args をJSONオブジェクトにしてください")
        for key in ("target", "artifact", "to", "kind", "interpretation", "falsify"):
            if getattr(a, key) is not None:
                args[key] = getattr(a, key)
        action = "hypothesis" if a.op == "note" else a.op
        obj = core.propose(db, dict(work_id=a.id, expected_rev=a.rev, action=action,
                                    question="担当者の判断", reason=a.note, args=args,
                                    evidence_refs=a.ref), human=True)
    else:
        if a.command == "human":
            require(not (a.data or a.kind or a.falsify or a.interpretation or a.ref or a.artifact is not None
                         or a.target), "旧案件には新しい操作の引数を使えません")
            require(a.op in ("allow", "reject", "accept", "return", "note"), "旧案件の操作名を確認してください")
        return False
    print(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False))
    return True
