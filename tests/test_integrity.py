"""Negative tests for changed files, stale decisions, scope and non-progress."""
import json
from pathlib import Path
import subprocess
import sys

from harness import Invalid, load, apply
from tests.test_workloop import Sandbox
from tests.test_relations import Pair, rewrite
from workloop.core import context, propose, new_case
from workloop.guide import suggest
from workloop.runner import run


class LocalIntegrity(Sandbox):
    def test_other_change_mentioned_in_exclusion_is_not_authority(self):
        self.offer()
        self.add("08")
        rewrite(self.inbox / "08/current.md", [("変更案Vの単独", "変更案Zの単独"),
                                                ("変更案Cとの併用", "変更案Vとの併用")])
        w = self.drive()
        self.assertEqual("WAIT", w["state"])
        self.assertNotIn("result", w)

    def test_request_identifier_not_a_substring(self):
        self.start()
        p = suggest(context(self.db, "r"))
        p["args"]["scope"]["target"] = "P"
        with self.assertRaises(Invalid):
            propose(self.db, p)

    def test_stale_export_requires_refresh(self):
        self.trial()
        self.add("07")
        proc = subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).resolve().parents[1] / "harness.py"),
                               "--db", str(self.filename), "export", "r"], capture_output=True, encoding="utf8")
        self.assertEqual(1, proc.returncode)
        self.assertIn("資料", json.loads(proc.stderr)["error"])
        self.assertEqual("", proc.stdout)

    def test_legacy_derive_cannot_use_modern_parent(self):
        w = self.trial()
        self.accept()
        self.start("c", "04")
        self.drive("c")
        self.accept("c")
        with self.assertRaisesRegex(Invalid, "確認済み"):
            apply(self.db, dict(id="derived", rev=0, op="derive",
                                parents={"r": self.get()["rev"], "c": self.get("c")["rev"]},
                                scope="任意", goal="迂回", deliverable="表"))
        self.assertIsNone(load(self.db, "derived"))

    def test_same_request_rev_is_rejected_from_other_process(self):
        self.start()
        req = suggest(context(self.db, "r"))
        p = subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).resolve().parents[1] / "harness.py"),
                            "--db", str(self.filename), "propose", "-"], input=json.dumps(req),
                           capture_output=True, encoding="utf8")
        self.assertEqual(0, p.returncode)
        with self.assertRaises(Invalid):
            propose(self.db, req)
        self.assertEqual(2, self.get()["rev"])

    def test_reappearing_version_can_be_examined_again(self):
        self.offer()
        p = self.inbox / "03/method.md"
        old = p.read_bytes()
        p.write_text("# 訂正版は調査中", encoding="utf8")
        self.assertFalse(self.drive().get("trial_offer"))
        p.write_bytes(old)
        self.assertEqual("135", self.drive()["trial_offer"]["value"])

    def test_never_treat_limited_current_as_unrestricted(self):
        self.start(stage="04")
        self.drive()
        self.accept()
        (self.inbox / "extra.md").write_text(
            "# 容量配分票 第5版 L17 行\n製品A、読出し、条件K、変更案Cの現行規定。"
            "この票は無効。負荷容量は380 fF以下。", encoding="utf8")
        self.assertEqual("DONE", self.drive()["state"])

    def test_human_answer_to_unknown_scope_then_replan(self):
        new_case(self.db, "r", "抵抗配分を確認して", self.inbox)
        self.assertEqual("WAIT", self.drive()["state"])
        self.act("answer", human=True, note="製品A、読出しモード、条件K、変更案V、経路P7を単独で確認")
        w = self.drive()
        self.assertEqual("P7", w["scope"]["target"])
        self.assertEqual("WAIT", w["state"])

    def test_json_duplicate_keys_and_external_command_timeout(self):
        from workloop.cli import parse
        with self.assertRaises(Invalid):
            parse('{"action":"plan","action":"allow"}')
        self.start()
        out = run(self.db, "r", program=[sys.executable, "-c", "import time; time.sleep(3)"],
                  timeout=.1, retries=0)
        self.assertEqual("retry_limit", out["stop"])
        self.assertIn("タイムアウト", out["events"][0]["error"])


class DependencyIntegrity(Pair):
    def test_parent_correction_blocks_delivery_before_new_search(self):
        w = self.wave()
        self.add("07")
        with self.assertRaises(Invalid):
            self.accept(w["id"])

    def test_stale_routing_blocks_old_delivery(self):
        w = self.wave()
        rewrite(self.inbox / "05/routing.md", [("併用できる", "併用できない")])
        with self.assertRaises(Invalid):
            self.accept(w["id"])
        after = self.drive(w["id"])
        self.assertEqual("WAIT", after["state"])
        self.assertNotIn("result", after)

    def test_terminal_waveform_plateau_and_first_crossing(self):
        child = self.derive()
        self.drive(child)
        self.add("06")
        file = self.inbox / "06/wave.csv"
        with file.open("a", encoding="utf8") as f:
            f.write("\n合成参照波形,1,TX,A,L17,読出し,K,VC,80,900\n")
        w = self.drive(child)
        self.assertEqual("80", w["observed"]["VC"]["observed_ps"])

    def test_wave_verifier_rejects_missing_fields_and_changed_restrictions(self):
        from copy import deepcopy
        from workloop.waves import inspect_timing
        w = self.wave()
        for key in ("holds", "review", "predicted_ps", "within_tolerance", "error_ps", "observed_ps"):
            with self.subTest(key=key):
                table = deepcopy(w["result"])
                if key in table:
                    table[key] = ["事後照合で採用済み"]
                else:
                    table["timing"][-1].pop(key)
                checks = inspect_timing(w, table)
                self.assertTrue(any(not t["passed"] for t in checks))

    def test_wrong_product_change_ticket(self):
        self.parents()
        self.add("05")
        rewrite(self.inbox / "05/routing.md", [("製品Aの評価版", "製品Bの評価版")])
        self.drive("c")
        self.assertFalse(self.children())

    def test_new_incompatible_source_stops_old_validation(self):
        child = self.derive()
        self.drive(child)
        self.add("06")
        (self.inbox / "change.md").write_text(
            "# 変更管理票 VC 第3版\n製品Aの評価版VCでは変更案Vと変更案Cを併用できない。",
            encoding="utf8")
        w = self.drive(child)
        self.assertEqual("WAIT", w["state"])
        self.assertNotIn("result", w)
        self.assertIn("併用", "".join(w["pending"]))

    def test_late_incompatibility_in_different_document_blocks_receipt(self):
        w = self.wave()
        (self.inbox / "late.md").write_text(
            "# 変更通知 第4版\n製品Aの評価版VCでは変更案Vと変更案Cを併用できない。",
            encoding="utf8")
        with self.assertRaises(Invalid):
            self.accept(w["id"])
        after = self.drive(w["id"])
        self.assertEqual("WAIT", after["state"])
        self.assertNotIn("result", after)
        self.assertIn("併用", "".join(after["pending"]))

    def test_accepted_validation_cannot_take_changed_diagnosis(self):
        w = self.wave()
        self.accept(w["id"])
        refs = [o["ref"] for o in w["result"]["timing"][-1]["bracket"]]
        with self.assertRaises(Invalid):
            self.act("diagnose", w["id"], refs=refs, causes=["仮定が違う"], observations=["新波形"],
                     revision="検討内容を改める")

    def test_inconsistent_current_route_cannot_mask_reference(self):
        self.parents()
        self.add("05")
        newer = self.inbox / "new_route.md"
        newer.write_text("# 接続台帳 第4版\n製品A、読出し、条件K。ドライバD4から経路P7を経由した先が"
                         "受信側端子L18である。変更案VとCのどちらもこの接続を変更しない。", encoding="utf8")
        self.drive("c")
        self.assertFalse(self.children())


class CheckIntegrity(Sandbox):
    def test_bogus_review_text_cannot_promote_trial(self):
        from workloop.delivery import inspect_table
        w = self.trial()
        for key, value in (("review", "正式に適合することを確認済み"), ("holds", ["正式合格"]),
                           ("assumptions", ["許可で上限を確定済み"]), ("rejected", [])):
            t = dict(w["result"], **{key: value})
            checked = inspect_table(w, t)
            self.assertTrue(any(not c["passed"] for c in checked), key)

    def test_old_permission_becomes_invalid_on_in_place_change(self):
        self.offer()
        self.permit()
        rewrite(self.inbox / "02/allocation.md", [("135 Ω", "137 Ω")])
        with self.assertRaises(Invalid):
            self.act("prepare", checks=[])
        w = self.drive()
        self.assertEqual("137", w["trial_offer"]["value"])
        self.assertFalse(w.get("permission"))

    def test_evidence_refs_must_be_current_not_just_cached(self):
        self.offer()
        proof = next(o for o in self.get()["observations"] if o["row"] == "D12")
        rewrite(self.inbox / "02/measurement.csv", [(",40,Ω", ",28,Ω")])
        with self.assertRaises(Invalid):
            self.act("hypothesis", note="旧版を採用する候補", refs=[proof["ref"]])
