"""Causal proposal, evidence gates, and prediction before observation."""
from pathlib import Path
from harness import Invalid
from tests.test_workloop import Sandbox
from workloop.core import context
from workloop.guide import suggest


def rewrite(path, pairs):
    text = Path(path).read_text(encoding="utf8")
    for before, after in pairs:
        assert before in text
        text = text.replace(before, after)
    Path(path).write_text(text, encoding="utf8")


class Pair(Sandbox):
    def parents(self):
        self.trial()
        self.accept()
        self.start("c", "04")
        self.drive("c")
        self.accept("c")
        return self.drive("c")

    def children(self):
        return [r[0] for r in self.db.execute("select id from items where id not in ('c','r')")]

    def derive(self):
        self.parents()
        self.add("05")
        self.drive("c")
        ids = self.children()
        self.assertEqual(1, len(ids))
        return ids[0]

    def wave(self):
        child = self.derive()
        self.drive(child)
        self.add("06")
        return self.drive(child)


class Relations(Pair):
    def test_connection_needed_then_one_derived_task(self):
        w = self.parents()
        pending = w["relations"]["r"]
        self.assertEqual("waiting", pending["status"])
        self.assertTrue(pending["missing"])
        self.assertFalse(self.children())
        self.assertNotIn("predictions", pending)
        self.add("05")
        self.drive("c")
        child, = self.children()
        plan = self.get(child)
        self.assertEqual("PLAN", plan["state"])
        upper = plan["upper"]
        self.assertEqual("untested", upper["status"])
        self.assertEqual({"c", "r"}, set(plan["parents"]))
        self.assertEqual(["r"], upper["trial_parents"])
        self.assertEqual("L17", upper["connection"]["terminal"])
        self.assertEqual("P7", upper["connection"]["path"])
        self.assertTrue(upper["alternative"])
        self.assertTrue(upper["falsify"])
        self.assertEqual([69.1, 89.8, 92.1, 119.7],
                         [round(p["ps"], 1) for p in upper["predictions"]])
        self.assertAlmostEqual(108.6, upper["constraints"]["max_R_ohm"], places=1)
        self.assertAlmostEqual(334.1, upper["constraints"]["max_C_fF"], places=1)
        self.assertFalse(upper["constraints"]["official"])
        self.drive("c")
        self.drive("r")
        self.assertEqual([child], self.children())
        w = self.drive(child)
        self.assertEqual("WAIT", w["state"])
        self.assertIn("波形", "".join(w["pending"]))
        self.assertNotIn("result", w)
        self.assertEqual(2, len(w["hypotheses"]))

    def test_wrong_destination_only(self):
        self.parents()
        self.add("05")
        rewrite(self.inbox / "05/routing.md", [("受信側端子L17である", "受信側端子L18である")])
        self.drive("c")
        self.assertFalse(self.children())
        self.assertIn("接続", str(self.get("c")["relations"]["r"]["missing"]))

    def test_incompatible(self):
        self.parents()
        self.add("05")
        rewrite(self.inbox / "05/routing.md", [("併用できる", "併用できない")])
        self.drive("c")
        self.assertFalse(self.children())
        self.assertIn("併用", str(self.get("c")["relations"]["r"]["missing"]))

    def test_missing_change_ticket(self):
        self.parents()
        self.add("05")
        p = self.inbox / "05/routing.md"
        p.write_text(p.read_text(encoding="utf8").split("## 変更管理票")[0], encoding="utf8")
        self.drive("c")
        self.assertFalse(self.children())

    def test_only_one_party(self):
        self.start("c", "04")
        self.drive("c")
        self.accept("c")
        self.add("05")
        self.drive("c")
        self.assertFalse(self.children())
        self.assertNotIn("relate", context(self.db, "c")["available"])

    def test_parent_rev_guard(self):
        self.parents()
        self.add("05")
        self.drive("c", stop_at="relate")
        p = suggest(context(self.db, "c"))
        self.assertEqual("relate", p["action"])
        self.act("hypothesis", human=True, note="入力を再確認")
        from workloop.core import propose
        with self.assertRaises(Invalid):
            propose(self.db, p)
        self.assertFalse(self.children())


class Waves(Pair):
    def test_separate_requirement_and_model(self):
        w = self.wave()
        self.assertEqual("REVIEW", w["state"])
        rows = w["result"]["timing"]
        self.assertEqual(["70", "91", "93", "96"], [r["observed_ps"] for r in rows])
        self.assertTrue(all(r["within_requirement"] for r in rows))
        self.assertAlmostEqual(23.7, rows[-1]["error_ps"], places=1)
        self.assertFalse(rows[-1]["within_tolerance"])
        self.assertEqual("refuted", w["upper"]["status"])
        self.assertTrue(w["upper"]["next_observations"])
        self.assertTrue(w["upper"]["frozen_before_observation"])
        self.assertTrue(w["upper"]["causes"])
        self.assertTrue(w["verification"]["passed"])
        for p in ("r", "c"):
            self.assertEqual("refuted", self.get(p)["feedback"][w["id"]]["status"])
            self.assertTrue(self.get(p)["accepted"])
        self.assertEqual("DONE", self.accept(w["id"])["state"])
        from workloop.report import export
        report = export(w)
        for t in ("初回", "96", "反証", "要求", "誤差", "条件付き", "T14"):
            self.assertIn(t, report)

    def test_missing_group_is_undecided(self):
        child = self.derive()
        self.drive(child)
        self.add("06")
        p = self.inbox / "06/wave.csv"
        lines = p.read_text(encoding="utf8").splitlines()
        p.write_text("\n".join(s for s in lines if ",VC," not in s), encoding="utf8")
        w = self.drive(child)
        self.assertEqual("WAIT", w["state"])
        self.assertNotIn("result", w)
        self.assertEqual("undecided", w["upper"]["status"])

    def test_supported_model_can_fail_requirement(self):
        child = self.derive()
        self.drive(child)
        self.add("06")
        rewrite(self.inbox / "06/wave.csv", [(",95,870", ",119,870"), (",97,930", ",121,930")])
        w = self.drive(child)
        self.assertEqual("supported", w["upper"]["status"])
        self.assertFalse(w["result"]["timing"][-1]["within_requirement"])
        self.assertEqual("120", w["result"]["timing"][-1]["observed_ps"])
        self.assertEqual("超過", w["result"]["requirement"])
        self.assertEqual("supported", self.get("c")["feedback"][child]["status"])

    def test_waveform_verifier_catches_changed_crossing(self):
        import copy
        from workloop.waves import inspect_timing
        w = self.wave()
        t = copy.deepcopy(w["result"])
        t["timing"][-1]["observed_ps"] = "119.7"
        checks = {c["method"]: c for c in inspect_timing(w, t)}
        self.assertFalse(checks["waveform"]["passed"])

    def test_model_revision_needs_failed_waveform_evidence(self):
        w = self.wave()
        case = w["id"]
        diagnosis = dict(causes=["非線形な駆動で見かけの抵抗が変化"],
                         observations=["同時変更時の駆動点の波形を照合"],
                         revision="併用時の等価抵抗を一定とする仮定を再検討")
        with self.assertRaises(Invalid):
            self.act("diagnose", case, refs=[w["result"]["timing"][0]["bracket"][0]["ref"]], **diagnosis)
        refs = [p["ref"] for p in w["result"]["timing"][-1]["bracket"]]
        updated = self.act("diagnose", case, refs=refs, **diagnosis)
        self.assertEqual("refuted", updated["upper"]["status"])
        self.assertEqual(w["observed"], updated["observed"])
        self.assertEqual("REVIEW", updated["state"])
        self.assertEqual(diagnosis["revision"], self.get("c")["feedback"][case]["revision"])
        self.assertEqual("DONE", self.accept(case)["state"])
