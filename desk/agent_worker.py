"""Private stdin/stdout adapter. Launch only from the configured Little Agent root."""
from contextlib import redirect_stdout
from dataclasses import replace
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit


class Cancelled(Exception):
    pass


def send(**event):
    sys.__stdout__.write(json.dumps(event) + "\n")
    sys.__stdout__.flush()


def instruction(prompt, through):
    """Translate the selected scope into the native tool vocabulary, without case data."""
    plan = ("仮説と調査計画の保存は business_step の action=plan です。"
            "function, failure, mechanism, prediction, falsify, query はすべて今回の対象を明記し、"
            "書式の文言を一つも残さず自分の言葉で具体化します。"
            "criterion.quantity は量の名称だけを記入。対象の記号や測定位置は除きます。")
    survey = ("資料調査は search、採用する測定行と新しい予測の保存は revise です。"
              "規定の本文中の「○○は数値以上／以下」の○○が評価量の名称です。見出しやCSV項目名と区別し、"
              "当初と異なれば revise で args.criterion.quantity に原文の名称を指定してください。"
              "測定行は ref で示し、保存後に fit で照合してください。")
    steps = {
        "plan": plan + "保存したら終了してください。",
        "fit": survey + "fit が成功したら、保留でもそこで終了。報告書は不要です。",
        None: "必要な工程だけ実行。検査計画は prepare、実行は execute、検証は verify、検証済みの表は business_report です。",
    }
    return ("再開。起票済みです。business_state で現在の案件を確認してから、次の依頼を実行してください。"
            "記録の依頼には文章だけで答えず、最新の rev を指定して business_step を実行してください。"
            + steps[through] + "各欄は簡潔に一文、資料の転載は不要です。\n依頼\n" + prompt)


def run(command):
    # Launching in the trusted checkout ensures the same SDK, .env and hooks as its CLI.
    sys.path.insert(0, str(Path.cwd()))
    from little_agent.agents import load_profile
    from little_agent.business_harness import NAME, TOOLS, install, run_case
    from little_agent.config import AgentConfig

    root = Path(__file__).resolve().parents[1]
    cfg = AgentConfig.from_env()
    profile_file = cfg.agents_dir / NAME / "agent.json"
    profile = load_profile(cfg.agents_dir, NAME) if profile_file.is_file() else None
    folder = profile.workspace if profile else cfg.workspace / "data" / NAME
    endpoint = urlsplit(cfg.openai_base_url)
    host = endpoint.hostname
    if host and ":" in host:
        host = "[" + host + "]"
    if host and endpoint.port:
        host += ":" + str(endpoint.port)
    if host:
        host = endpoint.scheme + "://" + host
    model = (profile.model if profile else None) or cfg.model
    enabled = bool(cfg.openai_api_key and host and endpoint.scheme in ("http", "https") and model)
    reason = None if enabled else "Little Agent の接続先・モデル・APIキーを確認してください。"
    if profile and (not folder or profile.skill_dirs != (root / "integrations/little_agent/skills",)):
        raise ValueError("profile")
    if command.get("probe"):
        send(enabled=enabled, reason=reason, model=model, host=host, workspace=str(folder),
             installed=bool(profile))
        return
    target = Path(command["workspace"]).resolve()
    if (not enabled or host != command["host"] or command["model"] != model or
            (command["installed"] and (not profile or folder != target))):
        send(type="end", error="実行環境が変わりました。画面を起動し直して接続先を確認してください。")
        return
    stop = Path(command["stop"])
    wid = command["id"]

    def guard():
        if stop.exists():
            raise Cancelled

    def confirm(tool, arguments):
        guard()
        return tool == "business_step" and arguments.get("work_id") == wid

    def audit(event, data):
        if event in {"before_tool", "after_tool", "run_start"}:
            guard()
        if event == "after_tool" and data["tool"] in TOOLS:
            action = (data["arguments"].get("action") if data["tool"] == "business_step"
                      else data["tool"])
            send(type="progress", action=action, ok=data["output"].startswith("OK: "))

    with TemporaryDirectory(prefix="desk-profile-") as tmp:
        if not command["installed"]:
            cfg = replace(cfg, agents_dir=Path(tmp))
            install(root, cfg.agents_dir, target)
        guard()
        message = instruction(command["prompt"], command["through"])
        text = run_case(cfg, wid, message, confirm, audit, through=command["through"])
        guard()
    # The host will fetch the checked report separately. A notice, if present,
    # comes from run_case, never from a free-form assistant message.
    first = text.splitlines()[0]
    if first.startswith("モデルへの"):
        send(type="end", error=first)
    elif first.startswith(wid + "  rev "):
        send(type="end")
    else:
        send(type="end", error="AIの処理を中断しました。保存済みの工程を確認して再開できます。")


if __name__ == "__main__":
    try:
        with redirect_stdout(sys.stderr):
            run(json.load(sys.stdin))
    except Cancelled:
        send(type="end", message="停止しました。保存した作業は残ります。")
    except Exception:
        send(type="end", error="Little Agent を実行できません。接続先とプロファイルを確認してください。")
