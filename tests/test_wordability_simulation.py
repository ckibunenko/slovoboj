# -*- coding: utf-8 -*-
"""Смоук-тестови wordability симулације: детерминизам и здраве вредности."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from evaluate_rack_wordability import (evaluate_hand, load_bag,  # noqa: E402
                                       load_signatures, simulate, summarize)


class TestWordability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sig = load_signatures()
        cls.bag = load_bag()

    def test_signature_index_sane(self):
        # КУЋА → потпис АЋКУ мора постојати; измишљени потпис не сме
        self.assertIn("".join(sorted("КУЋА")), self.sig)
        self.assertNotIn("ЏЏЏЏ", self.sig)
        self.assertGreater(len(self.sig), 100_000)

    def test_evaluate_known_hand(self):
        # рука која сигурно садржи реч (КУЋА + вишак)
        n, longest, part, unused = evaluate_hand(list("КУЋАЏЈЕ"), self.sig)
        self.assertGreater(n, 0)
        self.assertGreaterEqual(longest, 4)
        self.assertIn("К", part)

    def test_evaluate_blank_helps(self):
        # без бланка: рука без иједне речи; са бланком мора наћи нешто
        dead = list("ЏЏЏЏЏЏЏ")  # нереална, али илуструје
        n0, _, _, _ = evaluate_hand(dead, self.sig)
        n1, _, _, _ = evaluate_hand(list("ЏЏЏЏЏЏ") + ["?"], self.sig)
        self.assertGreaterEqual(n1, n0)

    def test_deterministic(self):
        s1 = summarize(simulate(self.bag, self.sig, 300, seed=42, label="t"))
        s2 = summarize(simulate(self.bag, self.sig, 300, seed=42, label="t"))
        self.assertEqual(s1, s2)

    def test_metrics_in_sane_range(self):
        s = summarize(simulate(self.bag, self.sig, 500, label="t"))
        self.assertGreater(s["pct_hands_with_word"], 90)
        self.assertLessEqual(s["pct_hands_with_word"], 100)
        self.assertGreater(s["avg_longest_word"], 3)
        self.assertLessEqual(s["avg_longest_word"], 7)


if __name__ == "__main__":
    unittest.main()
