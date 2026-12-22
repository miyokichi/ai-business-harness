"""The only case persistence adapter. Decisions and calculations stay in workloop."""
from contextlib import closing, contextmanager
import csv
import io
import json
from pathlib import Path
import sqlite3

from harness import Invalid, open_db, require, string
from workloop import core, dependencies, report, runner, sources
from workloop.little import _inside

from .files import stage, unpack


def heading(work):
    lines = work["goal"].strip().splitlines()
    title = lines[0].lstrip("# ").strip() or work["id"]
    if len(title) > 42:
        title = title[:41] + "…"
    return title


def row(work):
    return dict(id=work["id"], title=heading(work), state=work["state"], rev=work["rev"],
                status="changed" if work.get("stale") else "permission" if work.get("trial_offer")
                else work["state"])


def current_report(db, work):
    if not work.get("result") or not work.get("verification", {}).get("passed"):
        return None
    dependencies.require_current(db, work)
    return report.export(work)


def requests_for(ctx):
    """Offer the same choices to every client. All drafts remain editable."""
    available = set(ctx["available"])
    start = "依頼に即した因果仮説、予測、反証条件と調査計画を保存してください。" if "plan" in available else ""
    drafts = {}
    if start:
        drafts["plan"] = start + "今回は仮説の保存で止めてください。"
    search = ""
    if available.intersection(("search", "fit", "revise", "plan")):
        if ctx["state"] == "WAIT" and "revise" in available and "search" not in available:
            search = ("保留の理由を確認し、規定本文の数値の直前にある量の名称を見直してください。"
                      "「の」「は」などの助詞で区切り、量を表す名詞だけを使います。"
                      "条件と測定行も原文で確認し、根拠がある場合のみ仮説を修正して再照合してください。")
        elif not ctx.get("parents") and not ctx.get("plan", {}).get("model", {}).get("inputs"):
            search = "追加・訂正された資料を自分で検索し、全資料を調査してください。"
            search += ("採用する測定行を自分で選び、全体を求める方法と、独立した測定で確かめられる"
                       "新しい予測を根拠とともに保存してから照合してください。")
        else:
            search = "追加・訂正された資料を調査し、必要なら根拠に基づいて仮説を修正してから照合してください。"
        drafts["fit"] = start + search + "今回は照合で止めてください。"
    if "diagnose" in available:
        drafts["all"] = "独立観測と予測のずれを考察し、反証された条件の出典、未検証の修正案と原因を区別する次の観測を記録してください。"
    elif "reassess" in available:
        drafts["all"] = "親案件の訂正に基づいて再評価してください。"
    elif "relate" in available:
        drafts["all"] = "関連する案件があるか調べ、接続と併用の根拠を示して共通の機能への影響と検証方法を提案してください。"
    elif ctx["state"] in ("REVIEW", "DONE") and "search" not in available:
        drafts["all"] = "検証済みの成果表を確認してください。新しい情報がなければ変更せず、受領や差し戻しは人に任せてください。"
    else:
        drafts["all"] = (start + search + "必要な検査を計画し、計算と独立検証を行い、成果表を確認してください。"
                         "資料が不足していれば保留し、許可と受領は人に任せてください。")
    return drafts


def present(db, ctx):
    """A changed source is never allowed to show a prior verdict as current."""
    data = {key: ctx[key] for key in (
        "goal", "edition", "plan", "scope", "questions", "pending", "hypotheses", "notes",
        "available", "arguments", "hold", "sensitivity", "parents", "feedback", "relations",
        "consider", "related_cases", "stale", "parent_updates", "new_span", "last_error"
    ) if key in ctx}
    data.update(row(ctx))
    data["requests"] = requests_for(ctx)
    investigate = ctx["state"] in ("PLAN", "COLLECT", "FIT") or (
        ctx["state"] == "WAIT" and not ctx.get("trial_offer") and "revise" in ctx["available"])
    data["suggested"] = next(iter(data["requests"])) if investigate else "all"
    data["nextFiles"] = [name for name, sha in ctx["inventory"].items()
                         if ctx["documents"].get(name) != sha]
    data["missingFiles"] = sorted(ctx["documents"].keys() - ctx["inventory"].keys())
    data["surveyed"] = ctx["documents"]
    # Only current observations can link to a file or be offered as new evidence.
    # Some bindings (e.g. independent waveform checks) carry just a reference.
    evidence = {o["ref"]: {k: o[k] for k in ("ref", "doc", "row", "line", "path", "version", "heading")}
                for o in ctx["observations"] if ctx["inventory"].get(o["path"]) == o["sha256"]}
    data["evidence"] = list(evidence.values())
    data["bindings"] = [{**b, **evidence.get(b["ref"], {}), "current": b["ref"] in evidence}
                        for b in ctx.get("bindings", [])]
    data["searches"] = [dict(via=s["via"], query=s["query"], found=len(s["found"]), rev=s["rev"])
                        for s in ctx["searches"]]
    changed = ctx.get("stale") or (ctx["documents"] != ctx["inventory"] and
                                   ctx["state"] in {"REVIEW", "DONE", "PREPARE", "EXECUTE", "VERIFY", "WAIT"})
    table = None
    if not changed:
        try:
            table = current_report(db, core.get(db, ctx["id"]))
        except Invalid as exc:
            changed = True
            data["blocked"] = str(exc)
    if changed:
        data["status"] = "changed"
    data["report"] = table
    data["human"] = [a for a in ctx["human_only"] if
                     a in ("answer", "hypothesis") or (not changed and
                     (a in ("allow", "reject") or table))]
    if table:
        data["result"] = {k: v for k, v in ctx["result"].items() if k in (
            "mode", "unit", "limit", "comparison", "notice", "total", "margin",
            "formal_verdict", "verdict", "model_status", "requirement", "holds")}
        data["accepted"] = ctx.get("accepted")
    if "allow" in data["human"]:
        data["offer"] = ctx["trial_offer"]
    if ctx.get("upper"):
        data["upper"] = {k: v for k, v in ctx["upper"].items() if k in (
            "mechanism", "assumptions", "alternative", "prediction", "falsify", "test",
            "status", "diagnoses", "predictions", "assessments")}
    return data


class Workspace:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.inbox = _inside(self.root, "inbox", True)
        self.inbox.mkdir(exist_ok=True)

    @contextmanager
    def connection(self):
        _inside(self.root, "inbox", True)
        path = _inside(self.root, "work.sqlite3")
        for ext in ("-wal", "-shm", "-journal"):
            _inside(self.root, path.name + ext)
        try:
            with closing(open_db(path)) as db:
                yield db
        except sqlite3.Error as exc:
            raise OSError("案件の保存先を確認してください。") from exc
        except csv.Error as exc:
            raise ValueError("CSVの書式を確認してください。") from exc

    def _case(self, db, case_id, rev=None):
        w = core.get(db, case_id)
        for case in [w, *(core.get(db, parent) for parent in w.get("parents", {}))]:
            require(case["inbox"] == str(self.inbox), "別の作業先の案件です。")
        if rev is not None:
            require(type(rev) is int and rev == w["rev"], "案件が更新されました。最新の状態を確認してください。")
        return w

    def _checked(self, db, body):
        require(type(body.get("rev")) is int, "案件の版を確認してください。")
        return self._case(db, string(body, "id"), body["rev"])

    def read(self, selected=None):
        with self.connection() as db:
            db.execute("BEGIN")
            titles = {}
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_titles'").fetchone():
                titles = dict(db.execute("SELECT id,title FROM desk_titles"))
            catalog = sources.inventory(self.inbox)
            files = [dict(name=name, sha=sha, size=(self.inbox / name).stat().st_size)
                     for name, sha in catalog.items()]
            cases = []
            for raw, at in db.execute(
                "SELECT i.body,l.at_utc FROM items i JOIN log l ON i.id=l.id AND i.rev=l.rev ORDER BY l.seq DESC"):
                work = json.loads(raw)
                if work.get("workflow") != core.WORKFLOW or work.get("inbox") != str(self.inbox):
                    continue
                card = dict(row(work), updated=at)
                if card["id"] in titles:
                    card["title"] = titles[card["id"]]
                if any(catalog.get(name) != sha for name, sha in work["documents"].items()):
                    card["status"] = "changed"
                cases.append(card)
            if selected is None and cases:
                selected = cases[0]["id"]
            item = None
            if selected:
                self._case(db, selected)
                item = present(db, core.context(db, selected))
                for card in cases:
                    if card["id"] == selected:
                        card["status"] = item["status"]
                        item["title"] = card["title"]
                        item["updated"] = card["updated"]
            return dict(cases=cases, files=files, selected=item)

    def create(self, body):
        with self.connection() as db:
            title = body.get("title", "")
            require(isinstance(title, str) and len(title) <= 100 and len(title.splitlines()) <= 1,
                    "案件名は100文字以内の1行にしてください。")
            request = body.get("request", "")
            source = body.get("source")
            require(isinstance(request, str) and (bool(request.strip()) != bool(source)),
                    "依頼内容を入力するか、依頼ファイルを選んでください。")
            require(source is None or isinstance(source, str), "依頼ファイルを選んでください。")
            wid = body.get("id")
            if not wid:
                ids = {r[0] for r in db.execute("SELECT id FROM items")}
                wid = next(f"K-{n:03d}" for n in range(1, len(ids)+2) if f"K-{n:03d}" not in ids)
            # A display name must never become a source, a premise for the
            # guide, or part of the prompt sent to an investigator.
            if title.strip():
                db.execute("CREATE TABLE IF NOT EXISTS desk_titles(id TEXT PRIMARY KEY,title TEXT NOT NULL)")
            with stage(self.inbox, body.get("files", [])):
                if source:
                    require(source in sources.inventory(self.inbox), "共有資料の依頼ファイルを選んでください。")
                core.new_case(db, wid, request if not source else None, self.inbox, request_file=source or None)
            if title.strip():
                with db:
                    db.execute("INSERT OR REPLACE INTO desk_titles VALUES (?,?)", (wid, title.strip()))
            return wid

    def add(self, body):
        with self.connection() as db:
            self._checked(db, body)
            require(body.get("files"), "追加する資料を選んでください。")
            with stage(self.inbox, body["files"], replace=True):
                pass

    def import_request(self, body):
        raw = unpack(body)
        text, _ = sources.parse(body["name"], raw)
        require(text.strip() and len(text) <= 20000, "依頼は1〜20,000文字です。長い資料は参考資料に追加してください。")
        return text.strip()

    def preview(self, body):
        with self.connection() as db:
            name = string(body, "name")
            text, digest = sources.read(self.inbox, name)
            require(digest == body.get("sha"), "資料が更新されています。一覧を読み直してください。")
            line = body.get("line")
            require(line is None or type(line) is int and 1 <= line <= len(text) + 1, "行番号を確認してください。")
            if Path(name).suffix.lower() in sources.EXCEL:
                from openpyxl.utils import get_column_letter
                lines = text.splitlines()
                require(line is None or line <= len(lines), "該当する行が見つかりません。")
                start = max(0, (line or 1) - 31)
                rows = [value.split("\t") for value in lines[start:start+500]]
                width = max(map(len, rows))
                header = ["シート / 行"] + [get_column_letter(i) for i in range(1, width)]
                return dict(rows=[header, *rows], truncated=start+500 < len(lines), skipped=start > 0,
                            line=line, highlight=line-start if line else None)
            if name.lower().endswith(".csv"):
                reader = csv.reader(io.StringIO(text, newline=""), strict=True)
                # Line numbers refer to the physical CSV, including embedded
                # newlines in quoted cells. Keep the heading even for later hits.
                rows, highlight, skipped, truncated = [], None, False, False
                start = 1
                for cells in reader:
                    require(len(cells) <= 256, "列が多いためプレビューできません。")
                    if line and rows and start < line - 30:
                        skipped = True
                        start = reader.line_num + 1
                        continue
                    if len(rows) == 501:
                        truncated = True
                        break
                    if start == line:
                        highlight = len(rows)
                    rows.append(cells)
                    start = reader.line_num + 1
                require(line is None or highlight is not None, "該当する行が見つかりません。")
                return dict(rows=rows, truncated=truncated, skipped=skipped, line=line, highlight=highlight)
            if line:
                lines = text.splitlines()
                require(line <= len(lines), "該当する行が見つかりません。")
                return dict(line=line, before="\n".join(lines[:line-1]), highlight=lines[line-1],
                            after="\n".join(lines[line:]))
            return dict(text=text)

    def history(self, body):
        with self.connection() as db:
            w = self._case(db, string(body, "id"))
            items = []
            for rev, at, by, raw in db.execute(
                    "SELECT rev,at_utc,actor,request FROM log WHERE id=? ORDER BY rev DESC", (w["id"],)):
                request = json.loads(raw)
                items.append(dict(rev=rev, at=at, by=by, action=request.get("action") or request.get("op"),
                                  provider=request.get("provider"), reason=request.get("reason"),
                                  question=request.get("question"), args=request.get("args"),
                                  refs=request.get("evidence_refs", [])))
            return items

    def report(self, body):
        with self.connection() as db:
            w = self._checked(db, body)
            require(core.context(db, w["id"])["inventory"] == w["documents"], "資料を再確認してください。")
            result = current_report(db, w)
            require(result, "最新の成果表はまだありません。")
            return result

    def _apply(self, body, *, human):
        with self.connection() as db:
            w = self._checked(db, body)
            action = string(body, "action")
            ctx = core.context(db, w["id"])
            if human:
                require(action in present(db, ctx)["human"], "この状態では選べない操作です。")
            else:
                require(action in ctx["available"], "この状態では選べない提案です。")
            args = body.get("args")
            require(isinstance(args, dict), "操作の内容を確認してください。")
            event = dict(work_id=w["id"], expected_rev=w["rev"], action=action, args=args,
                         evidence_refs=body.get("refs", []),
                         question="担当者の判断" if human else body.get("question", "次の調査"),
                         reason=string(args, "note") if human else body.get("reason", "手動で入力した提案"))
            # Both paths are explicit operator submissions. The advanced form
            # is restricted to the proposals listed above, never approvals.
            core.propose(db, event, human=True)

    def human(self, body):
        self._apply(body, human=True)

    def proposal(self, body):
        self._apply(body, human=False)

    def check_run(self, body):
        with self.connection() as db:
            w = self._checked(db, body)
            through = body.get("through")
            require(isinstance(through, str) and through in requests_for(core.context(db, w["id"])),
                    "現在の工程で進められる範囲を選んでください。")

    def guide(self, body):
        self.check_run(body)
        through = body["through"]
        with self.connection() as db:
            w = self._checked(db, body)
            if through == "all":
                result = runner.run(db, w["id"], guide=True)
                if result["applied"] == 0 and result["stop"] in ("review", "done"):
                    return "unchanged"
                return result["stop"]
            for _ in range(20):
                current = core.context(db, w["id"])
                if through == "fit" and ("relate" in current["available"] or
                        current["state"] != "PLAN" and not {"search", "fit"}.intersection(current["available"])):
                    return "stage" if current["rev"] != w["rev"] else "waiting"
                result = runner.run(db, w["id"], guide=True, max_steps=1)
                if not result["applied"] or through == "plan":
                    return result["stop"]
            return "stage"
