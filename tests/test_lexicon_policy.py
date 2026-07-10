# -*- coding: utf-8 -*-
"""Тестови политике лексикона над стварним артефактима (SQLite + снапшоти)."""
import gzip
import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from serbian_text import CYR_UPPER  # noqa: E402

DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"


class TestLexiconPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)

    def status(self, w):
        row = self.con.execute("SELECT status FROM words WHERE word=?", (w,)).fetchone()
        return row[0] if row else None

    def test_no_single_letter_words(self):
        # А, И, О, У су речи српског језика, али минимум за игру је 2 слова
        n = self.con.execute("SELECT COUNT(*) FROM words WHERE LENGTH(word)<2").fetchone()[0]
        self.assertEqual(n, 0)
        for w in ("А", "И", "О", "У"):
            self.assertIsNone(self.status(w), w)

    def test_short_functional_words_present(self):
        # БИ, ЈЕ, НЕ, ДА, СЕ, ЛИ, ЋЕ, СМО, СТЕ — дозвољени по политици
        for w in ("БИ", "ЈЕ", "НЕ", "ДА", "СЕ", "ЛИ", "ЋЕ", "СМО", "СТЕ"):
            self.assertEqual(self.status(w), "ok", w)

    def test_removed_toponyms_are_review(self):
        for w in ("БЕОГРАД", "СРБИЈА", "ЊУЈОРК", "ЛОНДОН", "ПАРИЗ"):
            self.assertEqual(self.status(w), "review", w)

    def test_titlecase_only_proper_nouns_absent(self):
        # леме које у извору постоје САМО Titlecase не улазе нигде
        for w in ("МАРКОВИЋ", "АБАДИЋ"):
            self.assertIsNone(self.status(w), w)

    def test_vulgar_flagged_not_ok(self):
        for w in ("ЈЕБАТИ", "КУРАЦ", "ПИЧКА"):
            self.assertEqual(self.status(w), "vulgar", w)

    def test_home_beta_delta_is_empty_after_full_review(self):
        n = self.con.execute(
            "SELECT COUNT(*) FROM words WHERE status='home_only'").fetchone()[0]
        self.assertEqual(n, 0)

    def test_former_unresolved_homographs_are_confirmed(self):
        for w in ("ЦИНЦАР", "ТОРНИК"):
            self.assertEqual(self.status(w), "ok", w)

    def test_confirmed_general_homographs_in_competition(self):
        for w in ("ИЛИ", "ЏЕП", "ЊИВА", "ГРАД", "ЗЕМЉА", "ЛУКА", "ВУК"):
            self.assertEqual(self.status(w), "ok", w)

    def test_confirmed_frequency_gap_words_in_competition(self):
        for w in ("АЛ", "ЕН", "ИН", "ПИТ", "СПАСАО", "ТИНА", "ХО"):
            self.assertEqual(self.status(w), "ok", w)

    def test_rejected_frequency_noise_is_absent(self):
        for w in ("ЏОН", "НЕТКО", "НЕЗНАМ", "ДНК", "ЦОВЕК", "УСТВАРИ",
                  "БЕТ", "МОРГАН", "РЕЈ", "РОБИН"):
            self.assertIsNone(self.status(w), w)

    def test_ktetic_adjectives_in_competition(self):
        # придеви од топонима су мала слова по Правопису → општа реч
        for w in ("СРПСКИ", "АМЕРИЧКИ", "БЕОГРАДСКИ", "ДУНАВСКИ"):
            self.assertEqual(self.status(w), "ok", w)

    def test_all_words_pure_cyrillic_sample(self):
        rows = self.con.execute(
            "SELECT word FROM words ORDER BY word LIMIT 20000").fetchall()
        for (w,) in rows:
            self.assertTrue(set(w) <= CYR_UPPER, w)

    def test_no_spaces_hyphens_digits(self):
        for pattern in (" ", "-", "0", "1", "9", "."):
            n = self.con.execute(
                "SELECT COUNT(*) FROM words WHERE word LIKE ?", (f"%{pattern}%",)).fetchone()[0]
            self.assertEqual(n, 0, pattern)

    def test_statuses_are_known(self):
        rows = self.con.execute("SELECT DISTINCT status FROM words").fetchall()
        self.assertTrue({s for (s,) in rows} <= {"ok", "home_only", "vulgar", "review"})


class TestSnapshotPolicy(unittest.TestCase):
    def test_frequency_gap_decision_snapshot(self):
        doc = json.loads((ROOT / "data" / "lexicon" / "overrides" /
                          "frequency-gap-decisions-v1.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["snapshot"]["count"], 231)
        self.assertEqual(doc["counts"], {
            "ADD_WORD": 7,
            "REJECT_CANDIDATE": 224,
            "NEEDS_REVIEW": 0,
        })

    def test_snapshot_metadata(self):
        for name, set_name in (("accepted-competition-v1", "accepted_competition"),
                               ("accepted-home-beta-v1", "accepted_home_beta")):
            doc = json.loads((ROOT / "data" / "lexicon" /
                              f"{name}.json").read_text(encoding="utf-8"))
            self.assertEqual(doc["set"], set_name)
            self.assertGreater(doc["entry_count"], 1_000_000)
            self.assertEqual(len(doc["sample_words"]), 500)
        beta = json.loads((ROOT / "data" / "lexicon" /
                           "accepted-home-beta-v1.json").read_text(encoding="utf-8"))
        self.assertIn("beta", beta["beta_notice"].lower().replace("бета", "beta"))

    def test_review_snapshot_disjoint_from_lexicon(self):
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        with gzip.open(ROOT / "data" / "lexicon" / "processed" /
                       "review-required-forms-v1.txt.gz", "rt", encoding="utf-8") as f:
            for line in f:
                w = line.strip()
                if w:
                    st = con.execute(
                        "SELECT status FROM words WHERE word=?", (w,)).fetchone()
                    self.assertEqual(st[0], "review", w)


if __name__ == "__main__":
    unittest.main()
