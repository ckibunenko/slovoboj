# -*- coding: utf-8 -*-
"""Quality gate као аутоматизован тест: свих 500+ ручних очекивања мора проћи."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from run_manual_quality_gate import GATE, run  # noqa: E402


class TestManualQualityGate(unittest.TestCase):
    def test_gate_file_shape(self):
        doc = json.loads(GATE.read_text(encoding="utf-8"))
        self.assertGreaterEqual(doc["entry_count"], 500)
        cats = {}
        for e in doc["entries"]:
            cats[e["category"]] = cats.get(e["category"], 0) + 1
            for f in ("word", "expectedHome", "expectedCompetition",
                      "expectedReasonCode", "rationale", "reviewedBy"):
                self.assertIn(f, e)
        self.assertGreaterEqual(cats["common"], 250)
        self.assertGreaterEqual(cats["diacritic_letters"], 100)
        self.assertGreaterEqual(cats["flexive"], 50)
        self.assertGreaterEqual(cats["verbal"], 25)
        self.assertGreaterEqual(cats["comparative_superlative"], 25)
        self.assertGreaterEqual(cats["loanword"], 25)
        self.assertGreaterEqual(cats["must_reject"], 25)

    def test_all_expectations_pass(self):
        _, failures, _ = run()
        msgs = [f"{e['word']!r}: {p}" for e, p in failures]
        self.assertEqual(failures, [], "\n".join(msgs))


if __name__ == "__main__":
    unittest.main()
