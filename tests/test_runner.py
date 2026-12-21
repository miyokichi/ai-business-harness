import json
import sys

from tests.test_workloop import Sandbox
from workloop.core import context
from workloop.guide import suggest
from workloop.runner import run, runs


class Providers(Sandbox):
    def test_explicit_replay_of_revised_hypothesis_in_wait(self):
        self.start()
        w = self.drive()
        p = dict(work_id="r", expected_rev=w["rev"], action="revise",
                 reason="前提の範囲を明確化", question="新たな入力は必要か",
                 args=dict(purpose=w["purpose"], scope=w["scope"], questions=w["questions"],
                           model=dict(w["plan"]["model"], assumptions=["配線分岐のない区間に限定"]),
                           criterion=w["plan"]["criterion"]))
        out = run(self.db, "r", replay=[p], max_steps=1)
        self.assertEqual(1, out["applied"])
        self.assertEqual("COLLECT", self.get()["state"])

    def test_save_packet_replay_and_budget(self):
        self.start()
        before = context(self.db, "r")
        pending = run(self.db, "r")
        self.assertEqual("input", pending["stop"])
        self.assertEqual(before, runs(self.db, "r", full=True)[0]["packet"])
        p = suggest(before)
        out = run(self.db, "r", replay=[p], max_steps=1)
        self.assertEqual(("budget", 1), (out["stop"], out["steps"]))
        self.assertEqual("COLLECT", self.get()["state"])
        self.db.close()
        self.connect()
        self.assertEqual("waiting", run(self.db, "r", guide=True)["stop"])
        self.assertEqual(0, run(self.db, "r", guide=True)["steps"])

    def test_invalid_then_repair_and_wrong_work(self):
        self.start()
        p = suggest(context(self.db, "r"))
        failed = run(self.db, "r", replay=[dict(p, action="accept"), p], retries=0)
        self.assertEqual("retry_limit", failed["stop"])
        self.assertEqual(1, self.get()["rev"])
        out = run(self.db, "r", replay=[dict(p, work_id="unrelated"), p], retries=1)
        self.assertEqual(("exhausted", 1, 2), (out["stop"], out["applied"], out["steps"]))
        self.assertIn("error", out["events"][0])
        self.assertEqual("replay", runs(self.db, "r")[-1]["provider"])

    def test_explicit_program_exchanges_only_json(self):
        self.start()
        prog = self.root / "program.py"
        prog.write_text("""import json,sys
ctx = json.load(sys.stdin)
assert "inbox" not in ctx
if "last_error" in ctx:
    print(json.dumps(%r))
else:
    print('{"action":"accept"}')
""" % suggest(context(self.db, "r")), encoding="utf8")
        out = run(self.db, "r", program=[sys.executable, str(prog)], retries=1, max_steps=2)
        self.assertEqual(1, out["applied"])
        self.assertEqual("budget", out["stop"])
        self.assertEqual("COLLECT", self.get()["state"])

    def test_independent_work_during_wait(self):
        self.start()
        self.drive()
        self.start("c", "04")
        first = run(self.db, "r", guide=True)
        self.assertEqual("WAIT", self.get()["state"])
        self.assertEqual("waiting", first["stop"])
        second = run(self.db, "c", guide=True, max_steps=1)
        self.assertEqual(1, second["applied"])

    def test_example_provider_and_approval_stop(self):
        from pathlib import Path
        self.start()
        config = Path(__file__).resolve().parents[1] / "examples" / "provider.json"
        program = [sys.executable, *json.loads(config.read_text(encoding="utf-8"))[1:]]
        self.assertEqual("waiting", run(self.db, "r", program=program)["stop"])
        self.add("02")
        self.add("03")
        run(self.db, "r", program=program)
        self.assertTrue(self.get()["trial_offer"])
        self.assertEqual(0, run(self.db, "r", program=program)["steps"])
        self.permit()
        self.assertEqual("review", run(self.db, "r", program=program)["stop"])
        self.assertNotIn("accepted", self.get())

    def test_human_can_submit_structured_alternative(self):
        from pathlib import Path
        import subprocess
        self.start()
        self.step()
        proc = subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).resolve().parents[1] / "harness.py"),
                               "--db", str(self.filename), "human", "r", "2", "hypothesis",
                               "並列経路の可能性", "--kind", "counterexample", "--target", "H1",
                               "--falsify", "切断図で分岐を確認"], capture_output=True, encoding="utf8")
        self.assertEqual(0, proc.returncode, proc.stderr)
        h = self.get()["hypotheses"][-1]
        self.assertEqual(("human", "counterexample", "H1"), (h["by"], h["kind"], h["target"]))
