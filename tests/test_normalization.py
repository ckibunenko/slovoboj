# -*- coding: utf-8 -*-
"""Тестови нормализације: NFC, канонски облик, дужина, детекција писма."""
import sys
import unicodedata
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from serbian_text import (detect_script, is_cyrillic_word, nfc, to_canonical,
                          word_length)


class TestCanonical(unittest.TestCase):
    def test_uppercase_cyrillic(self):
        self.assertEqual(to_canonical("љубав"), "ЉУБАВ")
        self.assertEqual(to_canonical("Њива"), "ЊИВА")
        self.assertEqual(to_canonical("џеп"), "ЏЕП")

    def test_nfc_normalization(self):
        # NFD раставља ж на з + комбинујући карон? Не — ћирилица нема
        # декомпозицију; тест иде преко NFD облика који мора остати исти.
        nfd = unicodedata.normalize("NFD", "љубав")
        self.assertEqual(to_canonical(nfd), "ЉУБАВ")

    def test_canonical_is_nfc(self):
        c = to_canonical("љубав")
        self.assertEqual(c, unicodedata.normalize("NFC", c))

    def test_lj_nj_dz_are_single_codepoints(self):
        self.assertEqual(len("Љ"), 1)
        self.assertEqual(len("Њ"), 1)
        self.assertEqual(len("Џ"), 1)
        self.assertNotIn("ЛЈ", to_canonical("љубав"))


class TestWordLength(unittest.TestCase):
    def test_required_examples(self):
        # обавезни примери из спецификације
        self.assertEqual(word_length(to_canonical("љубав")), 5)
        self.assertEqual(word_length(to_canonical("њива")), 4)
        self.assertEqual(word_length(to_canonical("џеп")), 3)

    def test_length_is_letters_not_bytes(self):
        # ЉУБАВ у UTF-8 има 10 бајтова, али 5 слова
        self.assertEqual(len(to_canonical("љубав").encode("utf-8")), 10)
        self.assertEqual(word_length(to_canonical("љубав")), 5)


class TestScriptDetection(unittest.TestCase):
    def test_cyrillic(self):
        self.assertEqual(detect_script("љубав"), "cyrillic")
        self.assertEqual(detect_script("КЊИГА"), "cyrillic")

    def test_latin(self):
        self.assertEqual(detect_script("ljubav"), "latin")
        self.assertEqual(detect_script("džep"), "latin")

    def test_mixed(self):
        self.assertEqual(detect_script("љubav"), "mixed")
        self.assertEqual(detect_script("kуća"), "mixed")

    def test_unknown(self):
        self.assertEqual(detect_script("12345"), "unknown")
        self.assertEqual(detect_script("!!!"), "unknown")
        self.assertEqual(detect_script(""), "unknown")

    def test_digits_do_not_change_script(self):
        self.assertEqual(detect_script("реч123"), "cyrillic")


class TestIsCyrillicWord(unittest.TestCase):
    def test_positive(self):
        for w in ("љубав", "ЊИВА", "џеп", "рђа"):
            self.assertTrue(is_cyrillic_word(w), w)

    def test_negative(self):
        for w in ("ljubav", "љубав1", "љу бав", "љу-бав", "", "ыть"):
            self.assertFalse(is_cyrillic_word(w), w)


if __name__ == "__main__":
    unittest.main()
