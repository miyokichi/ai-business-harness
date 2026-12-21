"""Optional Little Agent adapter. The web process doesn't import a model SDK."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
WORKER = Path(__file__).with_name("agent_worker.py")
OFFLINE = {"enabled": False, "reason": "Little Agent が未設定です。ガイドはオフラインで使えます。"}


def locate(explicit=None):
    """Only auto-select an installed profile for THIS skill checkout."""
    if explicit:
        path = Path(explicit).expanduser().resolve(strict=True)
        if not (path / "little_agent/business_harness.py").is_file():
            raise ValueError("Little Agent のリポジトリを指定してください。")
        return path
    for base in (ROOT.parent, ROOT.parent.parent):
        home = base / "little_agent"
        profile = home / "agents/business-harness/agent.json"
        if not profile.is_file() or not (home / "little_agent/business_harness.py").is_file():
            continue
        try:
            settings = json.loads(profile.read_text(encoding="utf-8"))
            if settings["name"] == "business-harness" and [Path(p).resolve() for p in settings["skill_dirs"]] == [
                    ROOT / "integrations/little_agent/skills"]:
                return home
        except (OSError, TypeError, ValueError, KeyError):
            continue
    return None


class LittleAgent:
    def __init__(self, home, workspace=None):
        self.home = home
        self.workspace = workspace
        self.info = dict(OFFLINE)
        self.command = []
        if not home:
            return
        interpreter = home / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
        self.command = [str(interpreter if interpreter.is_file() else sys.executable),
                        "-I", "-X", "utf8", "-B", str(WORKER)]
        self.options = dict(cwd=home, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            probe = subprocess.run(self.command, input=b'{"probe":true}', stdout=subprocess.PIPE,
                                   timeout=15, **self.options)
            config = json.loads(probe.stdout)
            default = Path(config["workspace"]).resolve()
            self.workspace = workspace or default
            self.info = {key: config.get(key) for key in ("enabled", "model", "host", "reason")}
            self.profile = self.workspace == default and config["installed"]
        except (OSError, KeyError, ValueError, subprocess.SubprocessError):
            self.info["reason"] = "Little Agent の環境を確認してください。仮想環境と専用プロファイルが必要です。"
            profile = home / "agents/business-harness/agent.json"
            if not workspace and profile.is_file():
                try:
                    configured = json.loads(profile.read_text(encoding="utf-8"))["workspace"]
                    if isinstance(configured, str) and Path(configured).is_absolute():
                        self.workspace = Path(configured).resolve()
                except (KeyError, OSError, TypeError, ValueError):
                    pass

    def run(self, case_id, prompt, through, progress, cancel):
        if not self.info["enabled"]:
            raise ValueError(self.info["reason"])
        with TemporaryDirectory(prefix="desk-run-") as scratch:
            stop = Path(scratch) / "cancel"
            request = dict(id=case_id, prompt=prompt, through=None if through == "all" else through,
                           workspace=str(self.workspace), installed=self.profile,
                           stop=str(stop), host=self.info["host"], model=self.info["model"])
            with subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, **self.options) as p:
                p.stdin.write(json.dumps(request).encode())
                p.stdin.close()

                def watch():
                    while p.poll() is None:
                        if cancel.wait(0.2):
                            stop.touch()
                            break

                watcher = Thread(target=watch, daemon=True)
                watcher.start()
                result = None
                try:
                    for line in p.stdout:
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        if event.get("type") == "progress":
                            progress(event["action"], event["ok"])
                        elif event.get("type") == "end":
                            result = event
                finally:
                    p.wait()
                    watcher.join()
                if not result:
                    raise ValueError("Little Agent が停止しました。保存済みの状態から再開できます。")
                if result.get("error"):
                    raise ValueError(result["error"])
                return result.get("message") or "作業を保存しました。"
