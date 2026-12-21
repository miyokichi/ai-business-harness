"""Exercise both synthetic conversations without invoking any model."""
import unittest
from checks.replay_ai import archive, replay


class Archive(unittest.TestCase):
    def test_proposals_and_responses_separate(self):
        for dataset, count in (("p7", 48), ("drop", 7)):
            entries, prompts = archive(dataset)
            self.assertEqual(count, len(prompts))
            for record in entries:
                if record["kind"] == "ai":
                    self.assertNotIn(record["proposal"]["action"], ("allow", "accept", "return", "reject"))
            self.assertFalse(any("inbox" in prompt for prompt in prompts))

    def test_known_case_replay(self):
        summary = replay(strict=True)
        self.assertEqual((48, 9, "refuted"), (summary["normalized_matches"], summary["simulated_human"], summary["model"]))
        self.assertAlmostEqual(23.734, summary["original_error_ps"], places=3)
        self.assertAlmostEqual(31.103, summary["reassessed_error_ps"], places=3)

    def test_other_quantity_replay(self):
        summary = replay(strict=True, dataset="drop")
        self.assertEqual((7, "-2"), (summary["normalized_matches"], summary["margin_mV"]))
