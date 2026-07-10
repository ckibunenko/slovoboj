import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DECISIONS = ROOT / "reports/homograph-review-pending-425-decisions-v1.json"
OVERRIDES = ROOT / "data/lexicon/overrides/homograph-decisions-v1.json"


class PendingHomographDecisionTests(unittest.TestCase):
    def test_all_425_user_decisions_are_persisted_in_overrides(self):
        decisions = json.loads(DECISIONS.read_text(encoding="utf-8"))["items"]
        self.assertEqual(425, len(decisions))
        self.assertEqual(425, len({item["lemma"] for item in decisions}))

        override_items = json.loads(
            OVERRIDES.read_text(encoding="utf-8")
        )["entries"]
        overrides = {item["lemma"]: item for item in override_items}
        for item in decisions:
            with self.subTest(lemma=item["lemma"]):
                self.assertIn(item["lemma"], overrides)
                self.assertEqual(
                    item["classification"],
                    overrides[item["lemma"]]["classification"],
                )

    def test_no_user_decision_remains_ambiguous(self):
        decisions = json.loads(DECISIONS.read_text(encoding="utf-8"))["items"]
        self.assertNotIn(
            "AMBIGUOUS_NEEDS_REVIEW",
            {item["classification"] for item in decisions},
        )


if __name__ == "__main__":
    unittest.main()
