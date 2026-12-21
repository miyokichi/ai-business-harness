"""Bounded proposal providers and resumable, local run records."""
import json
import math
from pathlib import Path
import subprocess

from harness import Invalid, dumps, require
from . import core, guide as offline, protocol


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS work_runs(
        seq INTEGER PRIMARY KEY, id TEXT NOT NULL, at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        summary TEXT NOT NULL, packet TEXT)""")


def runs(db, wid, *, full=False):
    schema(db)
    return [dict(seq=seq, at=at, **json.loads(summary),
                 **({"packet": json.loads(packet)} if full and packet else {}))
            for seq, at, summary, packet in db.execute(
                "SELECT seq, at_utc, summary, packet FROM work_runs WHERE id=? ORDER BY seq", (wid,))]


def local(program, ctx, timeout):
    from .cli import parse
    # Only the operator's argv is executable. Neither documents nor responses are
    # interpolated into shell strings, filenames, or command-line arguments.
    try:
        process = subprocess.run(program, input=dumps(ctx).encode(), shell=False,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise Invalid("提案プログラムがタイムアウトしました") from exc
    except OSError as exc:
        raise Invalid("設定されたプログラムを起動できません") from exc
    require(process.returncode == 0, f"提案プログラムが異常終了しました ({process.returncode})")
    require(len(process.stdout) <= 512000, "提案が大きすぎます")
    return parse(process.stdout.decode("utf-8"))


def run(db, wid, *, guide=False, replay=None, program=None, max_steps=20, retries=2, timeout=60):
    require(type(max_steps) is int and 1 <= max_steps <= 1000 and type(retries) is int and
            0 <= retries <= 20 and math.isfinite(timeout) and 0 < timeout <= 3600, "試行上限が不正です")
    require(sum((bool(guide), replay is not None, program is not None)) <= 1, "提案元は1つです")
    if program is not None:
        require(isinstance(program, list) and program and all(isinstance(x, str) and x for x in program)
                and Path(program[0]).suffix.lower() not in (".cmd", ".bat"), "実行ファイルの引数配列を指定してください")
    if replay is not None:
        require(isinstance(replay, list), "再生用の提案はJSON配列です")
    provider = "guide" if guide else "replay" if replay is not None else "local" if program else "manual"
    events = []
    errors = applied = 0
    packet = None
    stop = "budget"
    for _ in range(max_steps):
        ctx = core.context(db, wid)
        # A recorded, explicit alternative can unblock a case even while the
        # controller is waiting. Do not poll a live provider for such notes.
        queued = replay is not None and len(events) < len(replay) and isinstance(replay[len(events)], dict)
        explicit = queued and replay[len(events)].get("action") in ctx["available"]
        if not set(ctx["available"]) - protocol.PASSIVE and not ctx.get("new_span") and not explicit:
            stop = {"DONE": "done", "REVIEW": "review"}.get(ctx["state"], "waiting")
            break
        if errors:
            ctx["last_error"] = events[-1]["error"]
        if provider == "manual":
            packet, stop = ctx, "input"
            break
        event = {"rev": ctx["rev"], "manifest": ctx["manifest"]}
        try:
            if replay is not None:
                if len(events) >= len(replay):
                    stop = "exhausted"
                    break
                p = replay[len(events)]
            elif guide:
                p = offline.suggest(ctx)
                if p is None:
                    stop = "waiting"
                    break
            else:
                p = local(program, ctx, timeout)
            require(isinstance(p, dict) and p.get("work_id") == wid, "提案はこの案件の一手に限ります")
            updated = core.propose(db, p, provider=provider)
            event.update(action=p["action"], reason=p["reason"], state=updated["state"],
                         new_rev=updated["rev"])
            applied += 1
            errors = 0
        except (ValueError, OverflowError, RecursionError) as exc:
            event["error"] = str(exc)[:500]
            errors += 1
        events.append(event)
        if errors > retries:
            stop = "retry_limit"
            break
    w = core.get(db, wid)
    summary = dict(work_id=wid, rev=w["rev"], provider=provider, stop=stop, state=w["state"],
                   steps=len(events), applied=applied, events=events, max_steps=max_steps, retries=retries,
                   pending=w["pending"], documents=w["documents"])
    if w.get("hold"):
        summary["hold"] = w["hold"]
    if w.get("trial_offer"):
        summary["trial_offer"] = w["trial_offer"]
    if w.get("result") and w["state"] in ("WAIT", "REVIEW", "DONE"):
        summary["result"] = {k: v for k, v in w["result"].items() if k in (
            "mode", "artifact", "total", "unit", "limit", "margin", "verdict",
            "formal_verdict", "notice", "requirement", "model_status")}
    if w.get("relations"):
        summary["relations"] = {peer: {k: rel[k] for k in ("status", "missing", "child") if k in rel}
                                for peer, rel in w["relations"].items()}
    with db:
        schema(db)
        db.execute("INSERT INTO work_runs(id,summary,packet) VALUES(?,?,?)",
                   (wid, dumps(summary), dumps(packet) if packet else None))
    return dict(summary, **({"packet": packet} if packet else {}))
