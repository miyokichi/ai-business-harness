"""Corrections, value-level dependency tracking and a real pre-change v3 dump."""
import json
from pathlib import Path
import sqlite3
import unittest
from tempfile import TemporaryDirectory

from harness import Invalid, apply, load, open_db
from workloop.core import context, new_case, propose
from workloop.guide import suggest
from tests.test_relations import Pair, rewrite


class OldDatabase(unittest.TestCase):
    def test_v3_copy_read_apply_and_new_work(self):
        fixture = Path(__file__).resolve().parents[1] / "cases" / "legacy" / "v3_synthetic.json"
        data = json.loads(fixture.read_text(encoding="utf8"))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "baseline.db"
            old = sqlite3.connect(path)
            for statement in data["schema"]:
                old.execute(statement)
            old.executemany("INSERT INTO items VALUES(?,?,?)", data["items"])
            old.executemany("INSERT INTO log VALUES(?,?,?,?,?,?,?)", data["log"])
            old.commit()
            old.close()
            for _ in range(2):
                db = open_db(path)
                self.assertEqual(["WAIT", "DONE", "PLAN"], [load(db, k)["state"] for k in ("W1", "W2", "W3")])
                self.assertEqual(data["log"], [list(r) for r in db.execute("SELECT * FROM log ORDER BY seq")])
                db.close()
            db = open_db(path)
            try:
                apply(db, dict(op="note", rev=1, id="W3", note="旧DB再開"), human=True)
                new_case(db, "new", "任意の新規案件", tmp)
                self.assertEqual(2, load(db, "W3")["rev"])
                self.assertEqual("ok", db.execute("pragma integrity_check").fetchone()[0])
                self.assertEqual(25, db.execute("select count(*) from log").fetchone()[0])
            finally:
                db.close()


class Reopen(Pair):
    def test_partial_invalidation_and_formal_restart(self):
        wave = self.wave()
        child = wave["id"]
        self.accept(child)
        before_r, before_c = self.get(), self.get("c")
        self.add("07")
        self.db.close()
        self.connect()
        self.assertNotIn("execute", context(self.db, "r")["available"])
        first = suggest(context(self.db, "r"))
        propose(self.db, first)
        with self.assertRaises(Invalid):
            propose(self.db, first)
        w = self.drive()
        self.assertEqual("48", w["candidate"]["terms"]["segment"]["value"])
        self.assertEqual("5", w["candidate"]["terms"]["segment"]["version"])
        self.assertEqual("WAIT", w["state"])
        self.assertFalse(w.get("accepted"))
        self.assertFalse(w.get("permission"))
        self.assertFalse(w.get("result"))
        self.assertGreater(w["basis"], before_r["basis"])
        self.assertIn("trial_offer", w)
        previous = json.loads(self.db.execute("select snapshot from log where id=? and rev=?",
                                               ("r", before_r["rev"])).fetchone()[0])
        self.assertEqual("130", previous["result"]["total"])
        self.assertTrue(previous["accepted"])
        self.assertEqual(before_c, self.drive("c"))
        adjusted = self.drive(child)
        self.assertEqual("WAIT", adjusted["state"])
        self.assertEqual(wave["observed"], adjusted["observed"])
        self.assertEqual(wave["upper"]["connection"], adjusted["upper"]["connection"])
        self.assertEqual(["V", "VC"], adjusted["stale_predictions"])
        self.assertEqual("refuted", adjusted["upper"]["status"])
        self.assertNotIn("accepted", adjusted)
        self.assertNotIn("result", adjusted)
        self.assertEqual(2, len([p for p in adjusted["upper"]["predictions"] if p["status"] == "stale"]))
        self.permit()
        updated = self.drive()
        self.assertEqual(("138", "-3"), (updated["result"]["total"], updated["result"]["margin"]))
        self.accept()
        self.add("08")
        final = self.drive()
        self.assertEqual("REVIEW", final["state"])
        self.assertEqual(("138", "132", "-6", "超過", "formal"),
                         tuple(final["result"][k] for k in ("total", "limit", "margin", "formal_verdict", "mode")))
        self.assertEqual("DONE", self.accept()["state"])
        self.assertEqual("refuted", self.drive(child)["upper"]["status"])
        self.assertEqual([child], self.children())
        self.assertEqual(3, self.get()["edition"])

    def test_active_permission_not_reusable_after_correction(self):
        self.offer()
        self.permit()
        self.step()
        original = self.get()["permission"]
        self.add("07")
        with self.assertRaises(Invalid):
            self.act("execute")
        w = self.drive()
        self.assertEqual("WAIT", w["state"])
        self.assertNotIn("permission", w)
        self.assertNotEqual(original["signature"], w["trial_offer"]["signature"])
        with self.assertRaises(Invalid):
            self.act("execute")

    def test_replacement_changes_only_affected_values(self):
        self.trial()
        self.accept()
        p = self.inbox / "02/measurement.csv"
        rewrite(p, [(",40,Ω", ",42,Ω")])
        w = self.drive()
        self.assertFalse(w.get("accepted"))
        self.assertEqual("42", w["candidate"]["terms"]["segment"]["value"])
        self.assertFalse(next(o["active"] for o in w["observations"]
                              if o["row"] == "D12" and o["columns"]["値"] == "40"))
        self.assertEqual(1, len([o for o in w["observations"] if o["row"] == "D13"]))

    def test_contradictory_corrections_do_not_silently_win(self):
        self.trial()
        self.accept()
        self.add("07")
        src = self.inbox / "07/correction.md"
        (self.inbox / "07/second.md").write_text(src.read_text(encoding="utf8").replace("48 Ω", "60 Ω"),
                                                encoding="utf8")
        w = self.drive()
        self.assertEqual("WAIT", w["state"])
        self.assertTrue(w["conflicts"])
        self.assertFalse(w.get("trial_offer"))
        self.assertFalse(w.get("accepted"))

    def test_extra_document_does_not_reopen_unrelated_receipt(self):
        self.trial()
        w = self.accept()
        self.add("04")
        self.assertEqual(w, self.drive())


class Reassessment(Pair):
    def test_reassessment_before_first_child_plan_survives_restart(self):
        from workloop.runner import run
        child = self.derive()
        self.add("07")
        self.add("08")
        self.drive()
        self.assertEqual("waiting", run(self.db, child)["stop"])
        self.accept()
        self.db.close()
        self.connect()
        manual = run(self.db, child)
        self.assertEqual("input", manual["stop"])
        self.assertIn("reassess", manual["packet"]["available"])
        event = dict(work_id=child, expected_rev=manual["rev"], action="reassess",
                     question="どの予測に影響するか", reason="親の測定値訂正", args=self.revision(child))
        self.assertEqual(1, run(self.db, child, replay=[event], max_steps=1)["applied"])
        self.assertEqual("PLAN", self.get(child)["state"])
        self.assertTrue(self.get(child)["upper"]["frozen_before_observation"])
        self.assertEqual("WAIT", self.drive(child)["state"])
        self.add("06")
        self.assertEqual("REVIEW", self.drive(child)["state"])

    def corrected(self, *, matching=False):
        child = self.derive()
        self.drive(child)
        self.add("06")
        if matching:
            rewrite(self.inbox / "06/wave.csv", [(",95,870", ",125,870"), (",97,930", ",127,930")])
        wave = self.drive(child)
        self.assertEqual("refuted", wave["upper"]["status"])
        self.accept(child)
        self.add("07")
        self.drive()
        self.assertNotIn("reassess", context(self.db, child)["available"])
        self.add("08")
        self.drive()
        self.assertNotIn("reassess", context(self.db, child)["available"])
        self.accept()
        return child, wave

    def revision(self, child):
        ctx = context(self.db, child)
        self.assertIn("reassess", ctx["available"])
        revisions = {k: v["rev"] for k, v in ctx["parent_updates"].items()}
        self.assertEqual("138", ctx["parent_updates"]["r"]["value"])
        return dict(parent_revs=revisions, revision="訂正後の実測で差を比較する。旧近似の採用は保留")

    def test_explicit_reassessment_uses_only_corrected_parent(self):
        child, wave = self.corrected()
        held = self.get(child)
        self.assertEqual(held, self.drive(child))
        args = self.revision(child)
        with self.assertRaises(Invalid):
            self.act("reassess", child, **dict(args, parent_revs=held["parents"]))
        with self.assertRaises(Invalid):
            self.act("reassess", child, **dict(args, overrides={"V": 91}))
        self.db.close()
        self.connect()
        new = self.act("reassess", child, **args)
        self.assertEqual(["V", "VC"], new["reassessments"][-1]["affected"])
        self.assertFalse(new["upper"]["frozen_before_observation"])
        self.assertEqual("refuted", new["upper"]["status"])
        self.assertNotIn("accepted", new)
        self.assertEqual(wave["observed"], new["observed"])
        for i in (0, 2):
            self.assertEqual(wave["upper"]["predictions"][i], new["upper"]["predictions"][i])
        for i in (1, 3):
            self.assertEqual(138, new["upper"]["predictions"][i]["R_ohm"])
        with self.assertRaises(Invalid):
            self.act("reassess", child, **args)
        revised = self.drive(child)
        self.assertEqual(("REVIEW", 2), (revised["state"], revised["edition"]))
        self.assertEqual("96", revised["result"]["timing"][3]["observed_ps"])
        self.assertAlmostEqual(127.103, revised["result"]["timing"][3]["predicted_ps"], places=3)
        self.assertEqual("refuted", revised["upper"]["status"])
        self.assertEqual([], revised["upper"]["trial_parents"])
        self.assertEqual(2, self.get("c")["feedback"][child]["artifact"])
        with self.assertRaises(Invalid):
            self.act("accept", child, human=True, artifact=1, note="旧表の受領は拒否")
        self.assertEqual("DONE", self.accept(child)["state"])
        self.assertEqual([child], self.children())
        from workloop.report import export
        self.assertIn("事後", export(revised))

    def test_post_hoc_fit_cannot_revive_refuted_model(self):
        child, _ = self.corrected(matching=True)
        self.act("reassess", child, human=True, **self.revision(child))
        revised = self.drive(child)
        self.assertTrue(all(t["within_tolerance"] for t in revised["result"]["timing"]))
        self.assertEqual("undecided", revised["result"]["model_status"])
        self.assertEqual("undecided", self.get()["feedback"][child]["status"])
        self.assertFalse(self.accept(child)["reusable"]["approximation"])
        rewrite(self.inbox / "06/wave.csv", [("合成参照波形,1,", "合成参照波形,2,"),
                                             (",125,870", ",126,870"), (",127,930", ",128,930")])
        independent = self.drive(child)
        self.assertEqual("REVIEW", independent["state"])
        self.assertEqual("supported", independent["result"]["model_status"])
        self.assertEqual("127", independent["observed"]["VC"]["observed_ps"])
        self.assertNotIn("accepted", independent)

    def test_cannot_reassess_after_unreviewed_input_change(self):
        child, _ = self.corrected()
        args = self.revision(child)
        rewrite(self.inbox / "07/correction.md", [("48 Ω", "50 Ω")])
        with self.assertRaises(Invalid):
            self.act("reassess", child, **args)
        self.assertTrue(self.get(child)["stale"])
