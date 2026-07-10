# -*- coding: utf-8 -*-
"""Тестови competition hardening гејтинга (фаза 3.5).

Гарантује: ниједна нерешена, потенцијално недозвољена или нејасна реч не може
случајно постати валидна у competition режиму.
"""
import gzip
import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from word_validator import InMemoryLexicon, validate_word  # noqa: E402

LEX = ROOT / "data" / "lexicon"
DB = LEX / "processed" / "lexicon-v1.sqlite"


class TestCompetitionNeverAcceptsUnresolved(unittest.TestCase):
    """Правило 1: competition не сме прихватити ниједан review/нерешен унос."""

    @classmethod
    def setUpClass(cls):
        cls.con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)

    def test_no_review_word_valid_in_competition(self):
        rows = self.con.execute(
            "SELECT word FROM words WHERE status='review' LIMIT 500").fetchall()
        self.assertGreater(len(rows), 0)
        for (w,) in rows:
            r = validate_word(w, mode="competition")
            self.assertFalse(r.isValid, w)

    def test_no_beta_only_word_valid_in_competition(self):
        rows = self.con.execute(
            "SELECT word FROM words WHERE status='home_only' LIMIT 500").fetchall()
        self.assertGreater(len(rows), 0)
        for (w,) in rows:
            r = validate_word(w, mode="competition")
            self.assertFalse(r.isValid, w)
            self.assertEqual(r.reasonCode, "REVIEW_REQUIRED", w)

    def test_no_vulgar_word_valid_in_competition_even_with_flag(self):
        rows = self.con.execute(
            "SELECT word FROM words WHERE status='vulgar'").fetchall()
        for (w,) in rows:
            self.assertFalse(validate_word(w, mode="competition",
                                           allow_vulgar=True).isValid, w)

    def test_removed_toponyms_blocked_everywhere(self):
        for w in ("БЕОГРАД", "СРБИЈА", "ЊУЈОРК", "ДУНАВ"):
            for mode in ("home", "competition"):
                self.assertFalse(validate_word(w, mode=mode).isValid, f"{w}/{mode}")


class TestHomeBetaSemantics(unittest.TestCase):
    """Правило 3: home_beta је шири, али експлицитно означен као beta."""

    def test_beta_only_word_valid_in_home_with_beta_code(self):
        # цинцар: хомограф свесно остављен без одлуке у фази 3
        r = validate_word("цинцар", mode="home")
        self.assertTrue(r.isValid)
        self.assertEqual(r.reasonCode, "VALID_HOME_BETA_ONLY")

    def test_competition_word_valid_in_both_with_plain_code(self):
        for mode in ("home", "competition"):
            r = validate_word("кућа", mode=mode)
            self.assertTrue(r.isValid)
            self.assertEqual(r.reasonCode, "VALID")

    def test_policy_version_reported(self):
        r = validate_word("кућа", mode="competition")
        self.assertEqual(r.policyVersion, "competition-hardening-v2")
        self.assertIn("policyVersion", r.to_dict())


class TestInternalReviewFlag(unittest.TestCase):
    """review скуп је видљив само уз експлицитни интерни аналитички флег."""

    def test_review_visible_only_with_internal_flag(self):
        base = validate_word("београд", mode="competition")
        self.assertFalse(base.isValid)
        internal = validate_word("београд", mode="competition",
                                 internal_review_access=True)
        self.assertTrue(internal.isValid)
        self.assertEqual(internal.reasonCode, "REVIEW_INTERNAL_ONLY")


class TestHomographPolicy(unittest.TestCase):
    """GENERAL сме у competition; PROPER не сме; AMBIGUOUS чека одлуку."""

    def test_general_confirmed(self):
        for w in ("или", "џеп", "њива", "лука", "вук", "јагода", "новак"):
            r = validate_word(w, mode="competition")
            self.assertTrue(r.isValid, f"{w}: {r.reasonCode}")

    def test_proper_confirmed(self):
        for w in ("дунав", "американац", "божић"):
            self.assertFalse(validate_word(w, mode="competition").isValid, w)
            self.assertFalse(validate_word(w, mode="home").isValid, w)

    def test_ambiguous_pending(self):
        # хомографи свесно остављени без одлуке (фаза 3: AMBIGUOUS)
        for w in ("стол", "цинцар", "торник"):
            self.assertFalse(validate_word(w, mode="competition").isValid, w)
            self.assertTrue(validate_word(w, mode="home").isValid, w)

    def test_general_word_not_blocked_by_toponym_twin(self):
        # општа реч се НЕ блокира само зато што постоји истоимени топоним
        for w in ("град", "земља", "поље", "река", "сунце", "рак", "раке", "југ"):
            self.assertTrue(validate_word(w, mode="competition").isValid, w)

    def test_short_word_manual_decisions_are_authoritative(self):
        path = ROOT / "reports" / "short-word-decisions-v1.json"
        items = json.loads(path.read_text(encoding="utf-8"))["items"]
        for item in items:
            word = item["word"]
            result = validate_word(word, mode="competition")
            if item["decision"] == "keep":
                self.assertTrue(result.isValid, f"{word}: {result.reasonCode}")
            else:
                self.assertFalse(result.isValid, word)

    def test_ktetic_adjectives_allowed(self):
        for w in ("српски", "амерички", "београдски", "дунавски"):
            self.assertTrue(validate_word(w, mode="competition").isValid, w)


class TestStatusManifestConsistency(unittest.TestCase):
    def test_counts_add_up(self):
        sm = json.loads((LEX / "status-manifest-v1.json").read_text(encoding="utf-8"))
        c = sm["counts"]
        self.assertEqual(c["accepted_home_beta"],
                         c["accepted_competition"] + c["excluded_only_from_competition"])
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        for status, key in (("ok", "accepted_competition"),
                            ("review", "review_required_forms"),
                            ("vulgar", "vulgar_flagged"),
                            ("home_only", "excluded_only_from_competition")):
            n = con.execute("SELECT COUNT(*) FROM words WHERE status=?",
                            (status,)).fetchone()[0]
            self.assertEqual(n, c[key], key)

    def test_review_entries_have_required_fields(self):
        doc = json.loads((LEX / "review-required-v1.json").read_text(encoding="utf-8"))
        for section in doc["sections"].values():
            for e in section["entries"][:200]:
                for f in ("word", "reason", "source", "detectedBy",
                          "reviewPriority", "competitionAllowed", "homeAllowed"):
                    self.assertIn(f, e, e)
                self.assertFalse(e["competitionAllowed"], e["word"])


if __name__ == "__main__":
    unittest.main()
