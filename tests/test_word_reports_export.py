# -*- coding: utf-8 -*-
"""Предлози одлука за пријављене речи (scripts/export_word_reports.py)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from export_word_reports import render_markdown, suggest  # noqa: E402


class TestWordReportSuggestions(unittest.TestCase):
    def test_rejected_word(self):
        self.assertEqual(suggest("wrongly_rejected", "ok", 1, 50)[0], "DONE")
        self.assertEqual(suggest("wrongly_rejected", "vulgar", 5, 900)[0], "KEEP")
        self.assertEqual(suggest("wrongly_rejected", "review", 1, 120)[0], "UNBLOCK")
        self.assertEqual(suggest("wrongly_rejected", "review", 2, None)[0], "UNBLOCK")
        self.assertEqual(suggest("wrongly_rejected", "review", 1, None)[0], "CHECK")
        self.assertEqual(suggest("wrongly_rejected", None, 1, 300)[0], "ADD")
        self.assertEqual(suggest("wrongly_rejected", None, 3, None)[0], "CHECK")

    def test_accepted_word(self):
        self.assertEqual(suggest("wrongly_accepted", "review", 1, None)[0], "DONE")
        self.assertEqual(suggest("wrongly_accepted", "ok", 2, None)[0], "BLOCK")
        # једна пријава никад сама не блокира реч
        self.assertEqual(suggest("wrongly_accepted", "ok", 1, None)[0], "CHECK")
        self.assertEqual(suggest("wrongly_accepted", "ok", 4, 800)[0], "CHECK")

    def test_markdown_groups_by_suggestion(self):
        items = [
            {"word": "ЈУГ", "kind": "wrongly_rejected", "reports": 2,
             "freq_count": 300, "suggestion": "ADD", "suggestion_reason": "разлог"},
            {"word": "КСЈ", "kind": "wrongly_accepted", "reports": 1,
             "freq_count": None, "suggestion": "CHECK", "suggestion_reason": "разлог"},
        ]
        text = render_markdown(items, "тест", 3)
        self.assertLess(text.index("## Додати (1)"), text.index("## Проверити ручно (1)"))
        self.assertIn("**ЈУГ** (одбијена, пријава: 2, 300 пута у корпусу)", text)
        self.assertIn("**КСЈ** (прихваћена, пријава: 1, нема је у корпусу)", text)


if __name__ == "__main__":
    unittest.main()
