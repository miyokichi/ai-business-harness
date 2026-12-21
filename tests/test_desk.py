"""The browser contract must not bypass the single-operator work loop."""
from base64 import b64encode
import ast
from contextlib import closing
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Event, Thread
import unittest
from unittest.mock import patch

from harness import load, open_db
from workloop import core, guide
from desk.agent import LittleAgent
from desk.app import Busy, Desk
from desk.sample import Sample
from desk.server import LocalServer
from desk.workspace import Workspace

CASES = Path(__file__).resolve().parents[1] / "cases"


def upload(path, name=None, **extra):
    return dict(name=name or path.name, data=b64encode(path.read_bytes()).decode(), **extra)


class WindowsLauncher(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]
    names = ("start.cmd", "業務ハーネスを開く.cmd")

    def test_batch_files_keep_ascii_and_crlf(self):
        # Check actual bytes, including on systems where Git normally writes LF.
        for name in self.names:
            with self.subTest(name=name):
                raw = (self.root / name).read_bytes()
                self.assertTrue(raw.isascii())
                self.assertTrue(raw.endswith(b"\r\n"))
                self.assertEqual(raw, b"".join(line + b"\r\n" for line in raw.splitlines()))

    @unittest.skipUnless(os.name == "nt", "requires Windows cmd.exe")
    def test_launch_from_japanese_path(self):
        cmd = Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"
        hidden = subprocess.STARTUPINFO()
        hidden.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        hidden.wShowWindow = subprocess.SW_HIDE
        env = os.environ.copy()
        for key in ("PYTHONPATH", "PYTHONUTF8", "PYTHONIOENCODING"):
            env.pop(key, None)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "業務 ハーネス (試験)"
            folder.mkdir()
            for name in (*self.names, "harness.py"):
                shutil.copyfile(self.root / name, folder / name)
            for name in ("desk", "workloop"):
                shutil.copytree(self.root / name, folder / name, ignore=shutil.ignore_patterns("__pycache__"))
            for name in self.names:
                for page in (932, 65001):
                    with self.subTest(name=name, page=page):
                        # Change only the child console's code page. --help exercises
                        # argument forwarding and imports without opening a browser.
                        result = subprocess.run(
                            f'"{cmd}" /d /s /c "chcp {page} >nul && "{folder / name}" --help"',
                            executable=str(cmd), cwd=tmp, env=env, startupinfo=hidden,
                            creationflags=subprocess.CREATE_NEW_CONSOLE, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=20)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertIn("業務ハーネスをこのPCで開く", result.stdout.decode("utf-8"))


class DeskCase(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.ws = Workspace(self.root)

    def create(self):
        source = CASES / "diameter"
        self.id = self.ws.create({
            "title": "完成径の評価", "request": (source / "request.md").read_text(encoding="utf8"),
            "files": [upload(source / "measurements.csv"), upload(source / "rule.md")],
        })
        return self.item()

    def item(self):
        return self.ws.read(self.id)["selected"]

    def request(self, **changes):
        item = self.item()
        return dict(id=self.id, rev=item["rev"], **changes)

    def test_existing_data_round_trip_and_stale_approval(self):
        item = self.create()
        self.assertEqual("PLAN", item["state"])
        self.assertIsNone(item["report"])
        self.ws.guide(self.request(through="plan"))
        self.assertEqual("COLLECT", self.item()["state"])
        self.ws.guide(self.request(through="fit"))
        self.assertEqual("PREPARE", self.item()["state"])
        self.ws.guide(self.request(through="all"))
        review = self.item()
        self.assertIn("不足", review["report"])
        self.assertEqual("REVIEW", review["state"])
        decision = self.request(action="accept", args={"artifact": 1, "note": "確認した"})
        self.ws.human(decision)
        with self.assertRaises(ValueError):
            self.ws.human(decision)
        self.assertEqual("DONE", Workspace(self.root).read(self.id)["selected"]["state"])
        with closing(open_db(self.root / "work.sqlite3")) as db:
            self.assertEqual(1, load(db, self.id)["accepted"]["artifact"])
        (self.root / "inbox/rule.md").write_text("改訂中", encoding="utf8")
        updated = self.item()
        self.assertIsNone(updated["report"])
        self.assertNotIn("accept", updated["human"])
        self.assertEqual("changed", updated["status"])
        with self.assertRaises(ValueError):
            self.ws.report(self.request())

    def test_no_silent_overwrite_or_traversal(self):
        self.create()
        path = self.root / "inbox/rule.md"
        original = path.read_bytes()
        change = CASES / "drop/02/standard.md"
        for name in ("../escape.md", "C:/outside.csv", ".env", "report.md:ads", "NUL.md",
                     "/rule.md", "foo\\bar.md", "rule.md"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.ws.add(self.request(files=[upload(change, name)]))
        self.assertEqual(original, path.read_bytes())
        file = next(x for x in self.ws.read(self.id)["files"] if x["name"] == "rule.md")
        self.ws.add(self.request(files=[upload(change, "rule.md", replaces=file["sha"])]))
        self.assertEqual(change.read_bytes(), path.read_bytes())
        with self.assertRaises(ValueError):
            self.ws.add(self.request(files=[upload(CASES / "diameter/rule.md", "rule.md",
                                                  replaces=file["sha"])]))

    def test_old_form_and_bad_new_case_do_not_leave_new_materials(self):
        self.create()
        first = self.request(files=[upload(CASES / "drop/02/standard.md")])
        with self.assertRaises(ValueError):
            self.ws.create(dict(request="内容", **first))
        self.ws.guide(self.request(through="plan"))
        with self.assertRaises(ValueError):
            self.ws.add(first)
        self.assertFalse((self.root / "inbox/standard.md").exists())

    def test_guide_is_not_an_agent_or_a_human_review(self):
        self.create()
        self.ws.guide(self.request(through="all"))
        self.assertEqual("REVIEW", self.item()["state"])
        with self.assertRaises(ValueError):
            self.ws.proposal(self.request(action="accept", args={"artifact": 1, "note": "自動受領"}))
        self.ws.human(self.request(action="return", args={"artifact": 1, "note": "照合し直す", "to": "COLLECT"}))
        self.assertIsNone(self.item()["report"])
        self.assertEqual("COLLECT", self.item()["state"])

    def test_source_import_and_two_way_cli_compatibility(self):
        # A case created by UI can be advanced by the CLI, and vice versa.
        self.create()
        self.ws.add(self.request(files=[upload(CASES / "diameter/request.md", "受信/依頼.md")]))
        another = self.ws.create(dict(source="受信/依頼.md"))
        with closing(open_db(self.root / "work.sqlite3")) as db:
            info = core.context(db, another)
            self.assertEqual("受信/依頼.md", info["request_source"]["path"])
            core.propose(db, guide.suggest(info), provider="guide")
            core.new_case(db, "CLI", info["goal"], self.ws.inbox)
            other = self.root / "private"
            other.mkdir()
            core.new_case(db, "OTHER", "unrelated", other)
        self.assertEqual("COLLECT", self.ws.read(another)["selected"]["state"])
        visible = self.ws.read("CLI")
        self.assertEqual({"CLI", another, self.id}, {c["id"] for c in visible["cases"]})
        self.assertNotIn(str(self.root), json.dumps(visible, ensure_ascii=False))
        self.ws.guide(dict(id="CLI", through="all", rev=1))
        self.assertEqual("REVIEW", self.ws.read("CLI")["selected"]["state"])
        for call in (self.ws.history, self.ws.report, self.ws.human, self.ws.guide):
            with self.assertRaises(ValueError):
                call(dict(id="OTHER", rev=1, through="plan"))
        with self.assertRaises(ValueError):
            self.ws.read("OTHER")

    def test_operator_proposals_and_preconditions(self):
        item = self.create()
        self.assertEqual({"plan", "fit", "all"}, set(item["requests"]))
        with closing(open_db(self.root / "work.sqlite3")) as db:
            plan = guide.suggest(core.context(db, self.id))
        self.ws.proposal(self.request(action="plan", args=plan["args"]))
        self.assertEqual("human", self.ws.history(dict(id=self.id))[0]["by"])
        self.assertEqual("fit", self.item()["suggested"])
        with self.assertRaises(ValueError):
            self.ws.check_run(self.request(through="plan"))
        with self.assertRaises(ValueError):
            self.ws.guide(self.request(through="other"))
        for verb in ("answer", "allow", "reject", "accept", "return"):
            with self.assertRaises(ValueError):
                self.ws.proposal(self.request(action=verb, args={"note": "経路違い"}))
        self.ws.human(self.request(action="hypothesis", args={"note": "測定位置が異なる", "kind": "counterexample"}))
        self.assertEqual("counterexample", self.item()["hypotheses"][-1]["kind"])
        self.ws.human(self.request(action="answer", args={"note": "測定端を確認する"}))
        self.assertEqual("測定端を確認する", self.item()["notes"][-1]["note"])

    def test_display_name_is_not_a_premise_or_material(self):
        source = CASES / "diameter"
        request = (source / "request.md").read_text(encoding="utf8")
        title = "抵抗や容量とは別の試験"
        self.id = self.ws.create({"title": title, "request": request,
                                  "files": [upload(source / "measurements.csv"), upload(source / "rule.md")]})
        self.ws.guide(self.request(through="all"))
        self.assertEqual(title, Workspace(self.root).read()["selected"]["title"])
        self.assertEqual("不足", self.item()["result"]["verdict"])
        with closing(open_db(self.root / "work.sqlite3")) as db:
            context = core.context(db, self.id)
            self.assertEqual(request.strip(), context["goal"])
            self.assertNotIn(title, json.dumps(context, ensure_ascii=False))

    def test_embedded_rule_uses_the_saved_request_file(self):
        folder = CASES / "p7/04"
        materials = [upload(p, "原本/" + p.name) for p in folder.iterdir() if p.is_file()]
        with self.assertRaises(ValueError):
            self.ws.create(dict(source="missing.md", files=materials))
        self.assertEqual([], self.ws.read()["files"])
        self.id = self.ws.create(dict(title="依頼書に配分票を含む", source="原本/request.md", files=materials))
        self.ws.guide(self.request(through="all"))
        self.assertEqual("REVIEW", self.item()["state"])
        self.assertIn("原本/request.md", self.item()["report"])
        self.assertEqual("420", self.item()["result"]["limit"])

    def test_preview_uses_physical_line_numbers_and_current_source_hash(self):
        self.create()
        text = '行,説明\n0,"複数\n行"\n' + "".join(f"{i},例\n" for i in range(1, 701))
        self.ws.add(self.request(files=[dict(name="多数.csv", data=b64encode(text.encode()).decode())]))
        files = {f["name"]: f for f in self.ws.read(self.id)["files"]}
        csv = files["多数.csv"]
        first = self.ws.preview(csv)
        self.assertTrue(first["truncated"])
        self.assertEqual(501, len(first["rows"]))
        selected = self.ws.preview(dict(csv, line=703))
        self.assertTrue(selected["skipped"])
        self.assertEqual("700", selected["rows"][selected["highlight"]][0])
        self.assertEqual(["行", "説明"], selected["rows"][0])
        md = files["rule.md"]
        self.assertIn("H6", self.ws.preview(dict(md, line=3))["highlight"])
        for args in (dict(md, line=-1), dict(md, sha="old"), dict(md, name="../rule.md"),
                     dict(csv, line=3), dict(csv, line=True)):
            with self.assertRaises(ValueError):
                self.ws.preview(args)

    def test_mixed_batch_validation_no_partial_changes_and_old_references(self):
        self.create()
        self.ws.guide(self.request(through="all"))
        original = self.root / "inbox/measurements.csv"
        before = original.read_bytes()
        item = self.item()
        self.assertTrue(any(b["current"] for b in item["bindings"]))
        sha = item["surveyed"]["measurements.csv"]
        update = dict(name="measurements.csv", replaces=sha,
                      data=b64encode(before.replace(b"0.18", b"0.21")).decode())
        for bad in (b"", b"\xff", b"\x00", b"dup,dup\n1,1", b"a,b\n1,2,3", b'col\n"open'):
            with self.assertRaises(ValueError):
                self.ws.add(self.request(files=[update, dict(name="bad.csv", data=b64encode(bad).decode())]))
            self.assertEqual(before, original.read_bytes())
        self.ws.add(self.request(files=[update]))
        now = self.item()
        self.assertIsNone(now["report"])
        self.assertNotIn("measurements.csv", {item["path"] for item in now["evidence"]})
        self.assertTrue(any(not b["current"] for b in now["bindings"]))
        self.ws.guide(self.request(through="all"))
        self.assertEqual("範囲内", self.item()["result"]["verdict"])
        self.assertEqual("0.21", self.item()["result"]["total"])

    def test_source_links_are_not_upload_targets(self):
        self.create()
        outside = self.root / "original.md"
        outside.write_text("共有対象外", encoding="utf8")
        linked = self.root / "inbox/link.md"
        linked.hardlink_to(outside)
        with self.assertRaises(ValueError):
            self.ws.read(self.id)
        with self.assertRaises(ValueError):
            self.ws.add(dict(id=self.id, rev=1, files=[upload(CASES / "diameter/rule.md", "link.md")]))
        self.assertEqual("共有対象外", outside.read_text(encoding="utf8"))

    def test_replay_saved_ui_proposals_on_fresh_inputs(self):
        # Re-check the accepted operations from the real model run without
        # calling an agent. No recorded comparison result enters the loop.
        fixture = CASES.parent / "reports/desk/transit"
        self.id = self.ws.create(dict(request=(fixture / "01/request.md").read_text(encoding="utf8")))
        steps = json.loads((fixture / "proposals.json").read_text(encoding="utf8"))
        self.assertEqual(["plan", "search", "revise", "fit", "prepare", "execute", "verify"],
                         [x["action"] for x in steps])
        for event in steps:
            self.assertEqual(self.id, event["work_id"])
            if event["action"] == "search":
                self.assertFalse(self.item()["plan"]["model"]["inputs"])
                self.ws.add(self.request(files=[upload(p) for p in (fixture / "02").iterdir() if p.is_file()]))
            with closing(open_db(self.root / "work.sqlite3")) as db:
                core.propose(db, event, provider="replay")
            if event["action"] != "verify":
                self.assertIsNone(self.item()["report"])
        result = self.item()
        self.assertEqual("REVIEW", result["state"])
        self.assertEqual(3, len(result["plan"]["model"]["inputs"]))
        self.assertEqual("310", result["result"]["total"])
        self.assertEqual("30", result["result"]["margin"])
        self.assertEqual((fixture / "result.md").read_text(encoding="utf8"), self.ws.report(self.request()))
        self.assertTrue(all(x["by"] == "replay" for x in self.ws.history(self.request())[:-1]))

    def test_trial_requires_human_then_waits_and_related_waveform_is_reviewable(self):
        def add_stage(n):
            folder = CASES / "p7" / n
            self.ws.add(self.request(files=[upload(p, n + "/" + p.name) for p in folder.iterdir() if p.is_file()]))

        self.id = self.ws.create(dict(id="r", request=(CASES / "p7/01/request.md").read_text(encoding="utf8")))
        for stage in ("01", "02", "03", "04"):
            add_stage(stage)
        self.ws.guide(self.request(through="all"))
        self.assertEqual("permission", self.item()["status"])
        self.assertIsNone(self.item()["report"])
        self.ws.human(self.request(action="allow", args={"note": "この版での参考比較のみ"}))
        self.ws.guide(self.request(through="all"))
        self.assertEqual("trial", self.item()["result"]["mode"])
        self.ws.human(self.request(action="accept", args={"artifact": 1, "note": "参考値として受領"}))
        self.assertEqual("WAIT", self.item()["state"])
        self.id = self.ws.create(dict(id="c", source="04/request.md"))
        self.ws.guide(self.request(through="all"))
        self.ws.human(self.request(action="accept", args={"artifact": 1, "note": "容量を受領"}))
        self.ws.guide(self.request(through="all"))
        add_stage("05")
        self.ws.guide(self.request(through="all"))
        self.id = self.item()["relations"]["r"]["child"]
        self.assertEqual({"r", "c"}, set(self.item()["parents"]))
        self.ws.guide(self.request(through="all"))
        add_stage("06")
        self.ws.guide(self.request(through="all"))
        item = self.item()
        self.assertEqual("REVIEW", item["state"])
        self.assertEqual("validation", item["result"]["mode"])
        self.assertTrue(item["report"])
        self.assertTrue(all(b.get("line") and b.get("path") for b in item["bindings"] if b["current"]))
        self.assertIn("diagnose", item["available"])
        # A correction to a parent must invalidate the child's report as well.
        add_stage("07")
        self.assertIsNone(self.item()["report"])
        self.assertNotIn("accept", self.item()["human"])


class PauseAgent:
    info = {"enabled": True, "host": "test", "model": "stub", "unused": "never expose"}

    def __init__(self):
        self.started = Event()

    def run(self, case_id, prompt, through, progress, cancel):
        self.sent = case_id, prompt, through
        progress("business_state", True)
        self.started.set()
        cancel.wait(3)
        return "finished"


class Application(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.agent = PauseAgent()
        self.desk = Desk(Workspace(self.temp.name), self.agent, Sample)
        self.addCleanup(self.desk.shutdown)
        self.id = self.desk.call("create", {"request": "依頼文"})["id"]
        self.body = dict(id=self.id, rev=1, prompt="仮説を作る", through="plan", confirmed=True)

    def test_sample_is_disposable_and_never_runs_agent(self):
        home = self.desk.call("read", {})
        self.assertNotIn("never expose", json.dumps(home))
        example = self.desk.call("read", {"space": "sample"})
        self.assertFalse(example["agent"]["enabled"])
        self.assertEqual(3, len(example["cases"]))
        self.desk.call("guide", dict(space="sample", id="K-001", rev=1, through="all"))
        capacity = self.desk.call("read", dict(space="sample", id="K-001"))["selected"]
        self.assertEqual("REVIEW", capacity["state"])
        self.assertEqual("420", capacity["result"]["limit"])
        example_root = self.desk.sample.workspace.root
        self.assertNotEqual(example_root, self.desk.cases.root)
        with self.assertRaises(ValueError):
            self.desk.call("run", dict(self.body, space="sample"))
        self.assertFalse(self.agent.started.is_set())
        self.assertEqual(home, self.desk.call("read", {}))
        self.desk.close()
        self.assertFalse(example_root.exists())
        self.assertTrue(self.desk.cases.root.exists())

    def test_consent_busy_reload_stop_and_new_session(self):
        for change in (dict(confirmed=False), dict(confirmed=1), dict(rev=2), dict(through="accept"),
                       dict(prompt=" "), dict(prompt="x"*8001), dict(id="unknown")):
            with self.assertRaises(ValueError):
                self.desk.call("run", dict(self.body, **change))
        self.assertFalse(self.agent.started.is_set())
        first = self.desk.call("run", self.body)
        self.assertTrue(self.agent.started.wait(2))
        self.assertEqual((self.id, self.body["prompt"], "plan"), self.agent.sent)
        saved = self.desk.call("read", {})
        self.assertEqual(first["key"], saved["job"]["key"])
        self.assertEqual([dict(action="business_state", ok=True)], saved["job"]["events"])
        with self.assertRaises(ValueError):
            self.desk.call("cancel", {"key": "another job"})
        for action in ("run", "create", "add", "human", "proposal", "guide"):
            with self.assertRaises(Busy):
                self.desk.call(action, self.body)
        with self.assertRaises(Busy):
            self.desk.close()
        self.desk.call("cancel", first)
        self.desk.worker.join(2)
        self.assertEqual("stopped", self.desk.call("job", first)["state"])
        self.assertEqual(1, self.desk.call("read", {})["selected"]["rev"])
        self.desk.call("run", self.body)
        with self.assertRaises(ValueError):
            self.desk.call("cancel", first)
        self.desk.shutdown()
        self.assertFalse(self.desk.worker.is_alive())

    def test_no_synthetic_results_or_fallback_on_failure(self):
        for outcome, expected in ((RuntimeError("sensitive text"), "error"), (None, "unchanged")):
            with patch.object(self.agent, "run", side_effect=outcome):
                job = self.desk.call("run", self.body)
                self.desk.worker.join(2)
                result = self.desk.call("job", job)
                self.assertEqual(expected, result["state"])
                self.assertNotIn("sensitive text", result["message"])
                self.assertEqual(1, len(self.desk.call("history", {"id": self.id})))
        self.desk.agent = LittleAgent(None)
        with self.assertRaises(ValueError):
            self.desk.call("run", self.body)

    def test_loopback_rejects_untrusted_hosts_tokens_and_content_types(self):
        server = LocalServer(self.desk)
        self.addCleanup(server.server_close)
        self.assertEqual("127.0.0.1", server.server_address[0])
        thread = Thread(target=server.serve_forever, args=(0.03,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

        def request(path="/api/read", method="POST", body=b"{}", **headers):
            defaults = {"X-Desk-Token": server.token, "Content-Type": "application/json"}
            with closing(HTTPConnection(server.host, timeout=2)) as client:
                client.request(method, path, body=body, headers={**defaults, **headers})
                response = client.getresponse()
                data = response.read()
                self.assertNotIn(server.token.encode(), data)
                self.assertEqual("no-store", response.getheader("Cache-Control"))
                self.assertIn("frame-ancestors 'none'", response.getheader("Content-Security-Policy"))
                self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
                return response.status, data

        for alternate in ({"Host": "other.invalid"}, {"Origin": "null"}, {"Origin": "https://other.invalid"},
                          {"Sec-Fetch-Site": "cross-site"}, {"X-Desk-Token": ""}, {"X-Desk-Token": "wrong"}):
            self.assertEqual(403, request("/api/create", **alternate)[0])
        for path in ("/.env", "/../work.sqlite3", "/agent_worker.py", "/api/read"):
            self.assertEqual(404, request(path, "GET")[0])
        self.assertEqual(200, request("/", "GET")[0])
        self.assertEqual(415, request(**{"Content-Type": "text/plain"})[0])
        self.assertEqual(413, request(**{"Content-Length": "100000000"})[0])
        self.assertEqual(400, request(body=b"[]")[0])
        self.assertEqual(400, request(body=b"{")[0])
        self.assertEqual(400, request("/api/exit")[0])
        status, data = request(Origin=server.origin)
        self.assertEqual(200, status)
        self.assertEqual(self.id, json.loads(data)["selected"]["id"])
        self.assertEqual(200, request("/api/exit", body=b'{"confirm":true}')[0])
        thread.join(2)
        self.assertFalse(thread.is_alive())


class Boundary(unittest.TestCase):
    def test_backend_and_client_dependency_direction(self):
        root = Path(__file__).resolve().parents[1]

        def packages(path):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom):
                    yield (node.module or "").split(".")[0]
                if isinstance(node, ast.Import):
                    yield from (name.name.split(".")[0] for name in node.names)

        blocked = {"sqlite3", "workloop", "harness", "little_agent", "workspace", "agent", "sample"}
        for module in ("app", "server"):
            self.assertFalse(blocked.intersection(packages(root / "desk" / (module + ".py"))))
        for path in [root / "harness.py", *root.joinpath("workloop").rglob("*.py")]:
            self.assertNotIn("desk", set(packages(path)))
        for path in root.joinpath("desk/web").glob("*.js"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("OPENAI_API_KEY", text)
            self.assertNotIn("work.sqlite3", text)
            if path.name != "api.js":
                self.assertNotIn("fetch(", text)
                self.assertNotIn("/api/", text)


if __name__ == "__main__":
    unittest.main()
