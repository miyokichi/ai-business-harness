"""Regression tests using actual Little Agent proposals, run without any model."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from harness import Invalid
from checks.replay_little_agent import ARCHIVE, CASES, replay, replay_correction
from checks.verify_little_agent import prepare_relation
from workloop.little import dispatch


def recording(case):
    return json.loads((ARCHIVE / case / "trace.json").read_text(encoding="utf8"))


class RecordedSkill(unittest.TestCase):
    def test_prior_receipt_does_not_approve_changed_measurements(self):
        result = replay_correction()
        self.assertEqual(13, result["ai_writes"])
        self.assertEqual("REVIEW", result["state"])

    def test_reproduce_all_real_tool_responses_including_rejections(self):
        for case in CASES:
            with self.subTest(case=case):
                report = replay(case)
                self.assertEqual("REVIEW", report["state"])
                self.assertGreater(report["rejected"], 0)
                self.assertEqual("agent_and_host", recording(case)["report_retrieval"])

    def test_no_early_measurements_or_observations(self):
        for case in CASES:
            with self.subTest(case=case):
                first, second, *_ = recording(case)["turns"]
                if case == "relations":
                    self.assertNotIn("06/wave.csv", first["files"])
                    self.assertIn("06/wave.csv", second["files"])
                    self.assertEqual("untested", first["saved"]["status"])
                    self.assertEqual("refuted", second["saved"]["status"])
                else:
                    self.assertEqual(["01/request.md"], list(first["files"]))
                    self.assertEqual(["start", "plan"], first["saved"]["actions"])
                    self.assertEqual(["search", "revise", "fit"], second["saved"]["actions"][-3:])
                    self.assertGreater(len(second["files"]), 1)

    def test_reject_altered_observation_and_scope(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "drop"
            folder.mkdir()
            for key in ("through", "observations"):
                data = recording("drop")
                if key == "through":
                    data["turns"][0]["through"] = None
                else:
                    call, = (c for c in data["turns"][1]["calls"]
                             if c["arguments"].get("action") == "search")
                    call["response"]["observations"][0]["text"] = "異なる観測"
                (folder / "trace.json").write_text(json.dumps(data), encoding="utf8")
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, "工程|応答"):
                    replay("drop", tmp)

    def test_relation_requires_both_sources_and_a_timing_hypothesis(self):
        with TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            (ws / "inbox").mkdir()
            wid = prepare_relation(ws, 1)
            for call in recording("relations")["turns"][0]["calls"]:
                if "response" not in call:
                    continue
                args = call["arguments"]
                if args.get("action") == "relate":
                    break
                dispatch(call["tool"], ws, args)
            self.assertEqual("relate", args["action"])
            refs = args["evidence_refs"]
            for bad in ([], refs[:1], refs[1:], ["S1", "S2"]):
                with self.subTest(refs=bad), self.assertRaisesRegex(Invalid, "両方"):
                    dispatch("business_step", ws, dict(args, evidence_refs=bad))
            for field in ("prediction", "test"):
                with self.subTest(field=field), self.assertRaisesRegex(Invalid, "到達時間"):
                    dispatch("business_step", ws, dict(args, args=dict(args["args"], **{field: "容量の合計を測る"})))
            self.assertEqual(args["expected_rev"], dispatch("business_state", ws, dict(work_id=wid))["rev"])
            child = dispatch("business_step", ws, args)["relations"]["r"]["child"]
            self.assertEqual("PLAN", dispatch("business_state", ws, dict(work_id=child))["state"])
