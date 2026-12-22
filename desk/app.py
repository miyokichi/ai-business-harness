"""UI use cases. No dependency on the HTTP server, SQLite, workloop or a model SDK."""
from dataclasses import dataclass, field
import secrets
from threading import Event, RLock, Thread
from typing import Callable, Protocol


class Cases(Protocol):
    def read(self, selected=None) -> dict: ...
    def create(self, body: dict) -> str: ...
    def add(self, body: dict): ...
    def import_request(self, body: dict) -> str: ...
    def preview(self, body: dict) -> dict: ...
    def history(self, body: dict) -> list: ...
    def report(self, body: dict) -> str: ...
    def human(self, body: dict): ...
    def proposal(self, body: dict): ...
    def check_run(self, body: dict): ...
    def guide(self, body: dict) -> str: ...


class Investigator(Protocol):
    info: dict

    def run(self, case_id: str, prompt: str, through: str, progress: Callable, cancel: Event) -> str: ...


class Busy(ValueError):
    pass


@dataclass
class Job:
    case: str
    rev: int
    key: str = field(default_factory=lambda: secrets.token_hex(12))
    cancel: Event = field(default_factory=Event)
    events: list = field(default_factory=list)
    state: str = "running"
    message: str = ""

    def view(self):
        return dict(case=self.case, key=self.key, state=self.state, message=self.message,
                    events=self.events.copy(), cancelling=self.cancel.is_set())


class Desk:
    def __init__(self, cases: Cases, agent: Investigator, sample_factory):
        self.cases = cases
        self.agent = agent
        self.sample_factory = sample_factory
        self.sample = None
        self.job = None
        self.worker = None
        self.lock = RLock()
        self.closed = False

    def _busy(self):
        if self.job and self.job.state == "running":
            raise Busy("実行中です。完了または停止してからもう一度操作してください。")

    def close(self):
        with self.lock:
            self._busy()
            self.closed = True
            if self.sample:
                self.sample.close()
                self.sample = None

    def shutdown(self):
        """Also handle Ctrl+C while the transport is awaiting an agent."""
        with self.lock:
            self.closed = True
            if self.job and self.job.state == "running":
                self.job.cancel.set()
            worker = self.worker
        if worker:
            worker.join()
        self.close()

    def _start(self, body):
        if not self.agent.info["enabled"]:
            raise ValueError(self.agent.info["reason"])
        prompt = body.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8000:
            raise ValueError("依頼は1〜8,000文字で入力してください。")
        if body.get("confirmed") is not True:
            raise ValueError("資料の送信先と作業範囲を確認してください。")
        self.cases.check_run(body)
        self.job = job = Job(body["id"], body["rev"])

        def progress(action, ok):
            with self.lock:
                job.events.append({"action": action if isinstance(action, str) else "step", "ok": bool(ok)})

        def investigate():
            try:
                message = self.agent.run(job.case, prompt.strip(), body["through"], progress, job.cancel)
                saved = self.cases.read(job.case)["selected"]
                state = "finished"
                if saved["rev"] == job.rev:
                    state = "unchanged"
                    message = ("提案が検査を通らなかったため、変更は保存されませんでした。"
                               if any(not event["ok"] for event in job.events)
                               else "今回の依頼では案件の変更はありません。")
            except ValueError as error:
                state, message = "error", str(error)
            except Exception:
                state, message = "error", "実行できませんでした。接続先と保存状態を確認してください。"
            with self.lock:
                if job.cancel.is_set():
                    state, message = "stopped", "処理を停止しました。記録済みの作業から再開できます。"
                job.state, job.message = state, message

        self.worker = Thread(target=investigate, name="desk-investigation", daemon=True)
        self.worker.start()
        return job.view()

    def call(self, name: str, body: dict):
        if not isinstance(body, dict):
            raise ValueError("操作の形式を確認してください。")
        section = body.get("space", "home")
        if section not in ("home", "sample"):
            raise ValueError("作業先を確認してください。")
        with self.lock:
            if self.closed:
                raise ValueError("アプリは終了しました。")
            practice = section == "sample"
            if practice and not self.sample:
                self.sample = self.sample_factory()
            cases = self.sample.workspace if practice else self.cases
            if name == "read":
                selected = body.get("id")
                if selected is not None and not isinstance(selected, str):
                    raise ValueError("案件IDを確認してください。")
                result = cases.read(selected)
                result.update(space=section,
                              agent={"enabled": False, "reason": "サンプルはガイドで進めます。"} if practice
                              else {k: self.agent.info.get(k) for k in ("enabled", "reason", "host", "model")},
                              job=self.job.view() if self.job else None)
                return result
            if name == "history":
                return cases.history(body)
            if name == "import-request":
                return {"text": cases.import_request(body)}
            if name == "preview":
                return cases.preview(body)
            if name == "report":
                return {"markdown": cases.report(body)}
            if name in ("job", "cancel"):
                if not self.job or self.job.key != body.get("key") or practice:
                    raise ValueError("該当の処理はありません。画面を更新してください。")
                if name == "cancel" and self.job.state == "running":
                    self.job.cancel.set()
                return self.job.view()

            self._busy()
            if name == "create":
                return {"id": cases.create(body)}
            if name == "add":
                cases.add(body)
            elif name == "human":
                cases.human(body)
            elif name == "proposal":
                cases.proposal(body)
            elif name == "guide":
                return {"stop": cases.guide(body)}
            elif name == "run" and not practice:
                return self._start(body)
            else:
                raise ValueError("未対応の操作です。")
            return {"id": body["id"]}
