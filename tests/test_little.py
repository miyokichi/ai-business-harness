"""Native Little Agent script contract, without requiring the optional runtime."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from harness import Invalid, load, open_db
from workloop.little import _scope_hint, dispatch, packet, to_event
from workloop import core
from tests.test_workloop import Sandbox

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "integrations/little_agent/skills/business-harness"


class Skill(Sandbox):
    def setUp(self):
        super().setUp()
        self.area = self.root / "agent"
        self.area.mkdir()
        self.sources = self.area / "inbox"
        self.sources.mkdir()
        shutil.copytree(ROOT / "cases/drop/01", self.sources / "01")

    def call(self, tool, **args):
        return dispatch(tool, self.area, args)

    def start_drop(self):
        return self.call("business_start", work_id="Z", request_file="01/request.md")

    def step_z(self, rev, action, args, refs=None):
        return self.call("business_step", work_id="Z", expected_rev=rev, action=action,
                         reason="原資料で確認する", question="対象は同じか", args=args, evidence_refs=refs or [])

    @staticmethod
    def plan():
        return dict(scope=dict(product="J", mode="連続", condition="T", change="S", axis="区間", target="U9"),
                    function="電源供給", failure="給電不足", mechanism="両端の電位差を測定する",
                    assumptions=["定常電流"], prediction="抵抗が増えれば降下が増加", falsify="異なる電流条件",
                    criterion=dict(quantity="給電電圧降下", kind="実測", unit="mV", position="区間全体",
                                   comparison="<=", origin="現行の単独規定"), query="中継点 給電")

    def collect(self):
        self.start_drop()
        self.step_z(1, "plan", self.plan())
        shutil.copytree(ROOT / "cases/drop/02", self.sources / "02")
        ctx = self.step_z(2, "search", dict(via="catalog", query="点検"))
        return {o["row"]: o["ref"] for o in ctx["observations"]}

    def test_native_json_protocol(self):
        manifest = json.loads((SKILL / "tools.json").read_text(encoding="utf8"))
        self.assertEqual({"business_start", "business_step", "business_state", "business_report"},
                         {t["name"] for t in manifest["tools"]})
        for tool in ("business_start", "business_step", "business_state"):
            params = dict(work_id="Z")
            if tool == "business_start":
                params["request_file"] = "01/request.md"
            if tool == "business_step":
                params.update(action="allow", expected_rev=1, args={}, question="許可？", reason="拒否")
            payload = dict(tool=tool, workspace=str(self.area), readable_paths=[], writable_paths=[], arguments=params)
            script = next(t["script"] for t in manifest["tools"] if t["name"] == tool)
            proc = subprocess.run([sys.executable, "-B", str(SKILL / script), tool], cwd=self.root,
                                  input=json.dumps(payload).encode(), capture_output=True)
            self.assertEqual(0, proc.returncode, proc.stderr)
            result = json.loads(proc.stdout)
            self.assertEqual(tool != "business_step", result["ok"])
            if result["ok"]:
                self.assertEqual(1, json.loads(result["content"])["rev"])

    def test_initial_request_only_and_no_approval_path(self):
        shutil.copytree(ROOT / "cases/drop/02", self.sources / "02")
        ctx = self.start_drop()
        self.assertNotIn("A42", json.dumps(ctx))
        for a in (*core.HUMAN_ONLY, "apply", "run", "shell"):
            with self.subTest(a=a), self.assertRaises(Invalid):
                self.step_z(1, a, {})
        with self.assertRaises(Invalid):
            self.call("business_state", work_id="Z", db="../../stolen")
        with self.assertRaises(Invalid):
            self.call("business_report", work_id="Z")
        self.assertEqual(1, self.call("business_state", work_id="Z")["rev"])

    def test_revise_selects_evidence_not_values(self):
        refs = self.collect()
        selection = dict(measurements=[refs["A42"], refs["A13"]], operation="sum",
                         mechanism="同一電流で中継点の両側の電位差を加算",
                         prediction="和が端間の実測に一致")
        for bad in ("fake", refs["A84"], refs["A30"], refs["A13"]):
            with self.subTest(bad=bad), self.assertRaises(Invalid):
                self.step_z(3, "revise", dict(selection, measurements=[bad, refs["A13"]]))
        self.step_z(3, "revise", selection)
        with self.assertRaises(Invalid):
            self.step_z(3, "revise", selection)
        ctx = self.step_z(4, "fit", {})
        self.assertEqual("PREPARE", ctx["state"])
        with closing(open_db(self.area / "work.sqlite3")) as db:
            w = load(db, "Z")
            self.assertEqual("H1", w["hypotheses"][2]["target"])
            self.assertEqual(2, len(w["hypotheses"][2]["refs"]))
            self.assertEqual("little_agent", json.loads(db.execute(
                "SELECT request FROM log WHERE id='Z' AND rev=4").fetchone()[0])["provider"])
            self.assertEqual("ai", db.execute("SELECT actor FROM log WHERE id='Z' AND rev=1").fetchone()[0])

    def test_scope_hints_are_lexical_and_leave_ambiguity_open(self):
        hint = _scope_hint("# 依頼 R-9\n製品Bの試験モード、条件N、変更案Dで対象 H6 の実測")
        self.assertEqual(dict(product="B", mode="試験", condition="N", change="D",
                              axis="対象", target="H6"), hint)
        hint = _scope_hint("製品Bと製品C、対象 X と区間 C7 を比較")
        self.assertIsNone(hint["product"])
        self.assertIsNone(hint["target"])
        self.start_drop()
        plan = self.plan()
        with self.assertRaises(Invalid):
            self.step_z(1, "plan", dict(plan, function="守る機能"))
        scope = dict(plan["scope"], product="製品J", mode="連続モード", condition="条件T", change="変更案S")
        state = self.step_z(1, "plan", dict(plan, scope=scope, criterion=dict(plan["criterion"], kind="実測値")))
        self.assertEqual(plan["scope"], state["scope"])
        self.assertEqual("実測", state["plan"]["criterion"]["kind"])

    def test_partial_and_unverified_text_never_becomes_a_result(self):
        refs = self.collect()
        selection = dict(mechanism="中継点の前後を加算", prediction="両端の電位差に一致する", operation="sum",
                         measurements=[refs["A13"], refs["A42"]])
        with self.assertRaisesRegex(Invalid, "中継前"):
            self.step_z(3, "revise", dict(selection, measurements=[refs["A13"]]))
        for statement in ("A13は38mV", "上限（0.058 V）以下", "実測値は67 mV"):
            with self.subTest(statement=statement), self.assertRaises(Invalid):
                self.step_z(3, "revise", dict(selection, mechanism=statement))
        self.step_z(3, "revise", dict(selection, prediction="現行の上限（0.065 V）を超える可能性"))
        with closing(open_db(self.area / "work.sqlite3")) as db:
            w = load(db, "Z")
            self.assertEqual(3, len(w["hypotheses"][2]["refs"]))
        ctx = self.step_z(4, "fit", {})
        checks = ctx["args_for_action"]["prepare"]["checks"]
        for check in checks:
            check.update(target="検算する両端", against="原資料の測定位置", risk="取り違え")
        self.step_z(5, "prepare", dict(checks=checks))
        with self.assertRaises(Invalid):
            self.step_z(6, "execute", {"total": "29"})
        before = self.step_z(6, "execute", {})
        self.assertEqual("VERIFY", before["state"])
        self.assertNotIn("result", before)
        with self.assertRaises(Invalid):
            self.call("business_report", work_id="Z")
        checked = self.step_z(7, "verify", {})
        self.assertTrue(checked["verified"])
        self.assertEqual("超過", checked["result"]["formal_verdict"])
        self.assertIn("67 mV", self.call("business_report", work_id="Z")["markdown"])
        (self.sources / "02/standard.md").write_text("改訂", encoding="utf8")
        stale = self.call("business_state", work_id="Z")
        self.assertNotIn("result", stale)
        with self.assertRaises(Invalid):
            self.call("business_report", work_id="Z")

    def test_untrusted_workspace_links_and_paging(self):
        self.collect()
        for bad in (0, 2, True, "1"):
            with self.assertRaises(Invalid):
                self.call("business_state", work_id="Z", page=bad)
        try:
            os.link(self.area / "work.sqlite3", self.area / "copy.sqlite3")
        except PermissionError:
            self.skipTest("一時フォルダでのハードリンク作成が制限されています")
        with self.assertRaises(Invalid):
            self.call("business_state", work_id="Z")

    def test_single_measurement_is_not_an_additive_model(self):
        refs = self.collect()
        selection = dict(measurements=[refs["A42"], refs["A13"]], mechanism="両端を合計",
                         prediction="定常時は全体の値と一致する")
        for op in (None, "subtract", "single"):
            with self.subTest(op=op), self.assertRaises(Invalid):
                self.step_z(3, "revise", dict(selection, operation=op))
        current = self.step_z(3, "revise", dict(selection, operation="sum"))
        self.assertEqual("sum", current["plan"]["model"]["operation"])

    def test_spaces_around_quantity_do_not_change_the_required_scope_or_direction(self):
        from workloop.inputs import limit
        from workloop.sources import extract, inventory
        folder = ROOT / "cases/diameter"
        row = list(extract(folder, "rule.md", inventory(folder)["rule.md"]))[-1]
        scope = _scope_hint((folder / "request.md").read_text(encoding="utf8"))
        criterion = dict(kind="実測", unit="mm", position="完成後", quantity="Via の実測径", comparison=">=")
        w = dict(scope=scope, plan=dict(criterion=criterion))
        self.assertEqual("0.0002", limit(row, w)["value"])
        for bad in (dict(quantity="Via の設計径"), dict(comparison="<="), dict(unit="mV")):
            self.assertIsNone(limit(row, dict(w, plan=dict(criterion=dict(criterion, **bad)))))
        self.assertIsNone(limit(row, dict(w, scope=dict(scope, target="H60"))))

    def test_counterevidence_requires_correct_change_and_error_direction(self):
        from tests.test_relations import Pair
        pair = Pair()
        # Use a separate fixture inbox. The guide supplies setup only.
        pair.inbox = self.root / "wave"
        pair.inbox.mkdir()
        pair.db = self.db
        w = pair.wave()
        ctx = core.context(self.db, w["id"])
        view = packet(ctx)
        key = next(k for k, v in w["upper"]["assessments"].items() if v == "refuted")
        refs = [x["ref"] for x in view["brackets"][key]]
        def send(change, direction, cited):
            args = dict(change=change, direction=direction, revision="個別値の維持条件を見直す",
                        causes=["組み合わせ時の実効値変化"], observations=["併用時に独立に実効値を抽出"])
            event = dict(work_id=w["id"], expected_rev=w["rev"], action="diagnose", args=args,
                         evidence_refs=cited, reason="併用時だけ合わない", question="変化したのは何か")
            core.propose(self.db, to_event(ctx, event), provider="little_agent")
        for change, direction, cited in ((key, "later", refs), ("C", "earlier", refs),
                                          (key, "earlier", refs[:1])):
            with self.assertRaises(Invalid):
                send(change, direction, cited)
        send(key, "earlier", refs)
        self.assertEqual("untested", load(self.db, w["id"])["upper"]["diagnoses"][0]["status"])
        for parent in w["parents"]:
            self.assertIn("維持条件", load(self.db, parent)["feedback"][w["id"]]["revision"])

    def test_reject_foreign_inbox_path_and_stale_source(self):
        with self.assertRaises(Invalid):
            self.call("business_start", work_id="outside", request_file="../outside.md")
        refs = self.collect()
        (self.sources / "02/voltages.csv").write_text("新規",encoding="utf8")
        with self.assertRaises(Invalid):
            self.step_z(3, "revise", dict(mechanism="変化", prediction="変化",
                                         measurements=[refs["A13"]]))
        db = open_db(self.area / "work.sqlite3")
        core.new_case(db, "foreign", "共有していない", self.inbox)
        db.close()
        with self.assertRaises(Invalid):
            self.call("business_state", work_id="foreign")
        self.assertNotIn("foreign", json.dumps(self.call("business_state")))

    def test_provider_codec_enforces_id_and_revision(self):
        self.start()
        raw = core.context(self.db,"r")
        self.assertEqual(1, packet(raw)["rev"])
        valid = dict(work_id="r", expected_rev=1, action="plan", args=self.plan(),
                     question="確認", reason="根拠")
        for bad in (dict(work_id="other"),dict(expected_rev=2),dict(human=True),
                    dict(action="accept"),dict(evidence_refs=["S9"])):
            with self.assertRaises(Invalid):
                to_event(raw,dict(valid, **bad))
