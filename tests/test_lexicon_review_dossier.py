# -*- coding: utf-8 -*-
import sys
import unittest
from argparse import Namespace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from audit_lexicon_review_dossier import (  # noqa: E402
    add_signal,
    build_report,
    finalize_records,
    recommendation_for,
    render_markdown,
)


class TestLexiconReviewDossier(unittest.TestCase):
    def test_add_signal_merges_counts_and_keeps_limited_evidence(self):
        records = {}
        add_signal(records, "КАМ", "urgent_playtest", 95, {"source": "test"})
        add_signal(records, "КАМ", "urgent_playtest", 95, {"source": "test"})

        record = records["КАМ"]
        self.assertEqual(record["reviewScore"], 190)
        self.assertEqual(record["signalCounts"]["urgent_playtest"], 2)
        self.assertEqual(record["tags"], ["urgent_playtest"])
        self.assertEqual(len(record["signals"]), 2)

    def test_recommendation_prefers_high_review_over_generic(self):
        record = {
            "tags": ["urgent_playtest", "ai_high_score_word"],
            "status": "ok",
        }
        self.assertEqual(recommendation_for(record), "manual_review_high")

    def test_finalize_records_adds_status_and_sorts_high_priority_first(self):
        records = {}
        add_signal(records, "КАМ", "urgent_playtest", 95)
        add_signal(records, "ДА", "likely_keep_seed", 5)

        items = finalize_records(records)

        self.assertEqual(items[0]["word"], "КАМ")
        self.assertEqual(items[0]["recommendation"], "manual_review_high")
        self.assertIn("status", items[0])

    def test_build_report_can_skip_simulation(self):
        args = Namespace(games=0, max_turns=0, mode="standard", difficulty="normal")
        report = build_report(args)

        self.assertEqual(report["version"], 1)
        self.assertFalse(report["sources"]["simulation"]["enabled"])
        self.assertTrue(report["items"])

    def test_render_markdown_names_manual_workflow(self):
        report = {
            "seed": 1,
            "parameters": {
                "games": 0,
                "maxTurns": 0,
                "mode": "standard",
                "difficulty": "normal",
            },
            "counts": {"recommendation:manual_review_high": 1},
            "items": [{
                "word": "КАМ",
                "status": "ok",
                "reviewScore": 95,
                "tags": ["urgent_playtest"],
                "recommendation": "manual_review_high",
                "simulation": {"playCount": 0, "avgScore": 0, "maxScore": 0},
            }],
        }

        md = render_markdown(report)

        self.assertIn("override", md)
        self.assertIn("КАМ", md)


if __name__ == "__main__":
    unittest.main()
