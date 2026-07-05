# -*- coding: utf-8 -*-
"""Тестови lexicon-aware транслитерације: генерисање ћириличних кандидата.

Кључно: НЕ сме постојати наивно lj→љ пресликавање — сваки двознак грана
на обе интерпретације, а одлуку доноси лексикон (тестирано у
test_word_validator.py).
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from serbian_text import cyrillic_to_latin, latin_to_cyrillic_candidates as cand


class TestObligatoryExamples(unittest.TestCase):
    """Обавезни примери из спецификације фазе 3."""

    def test_ljubav(self):
        c = cand("ljubav")
        self.assertIn("љубав", c)
        self.assertEqual(c[0], "љубав")  # стандардно читање је прво

    def test_konj(self):
        c = cand("konj")
        self.assertIn("коњ", c)
        self.assertIn("конј", c)  # обе интерпретације постоје као кандидати

    def test_dzep(self):
        c = cand("džep")
        self.assertIn("џеп", c)

    def test_injekcija_never_only_naive(self):
        c = cand("injekcija")
        self.assertIn("инјекција", c)  # исправан облик МОРА бити кандидат
        self.assertIn("ињекција", c)   # наивно читање је такође кандидат
        # наивна транслитерација би дала САМО ињекција — то је грешка

    def test_nadziveti(self):
        c = cand("nadživeti")
        self.assertIn("надживети", c)  # исправно: над + живети
        self.assertIn("наџивети", c)   # наивно читање постоји као кандидат

    def test_dj_branches_to_dje_and_dj(self):
        c = cand("odjava")
        self.assertIn("одјава", c)  # исправно
        self.assertIn("ођава", c)   # dj → ђ грана

    def test_konjugacija(self):
        c = cand("konjugacija")
        self.assertIn("конјугација", c)


class TestCandidateGeneration(unittest.TestCase):
    def test_no_digraph_single_candidate(self):
        self.assertEqual(cand("voda"), ["вода"])

    def test_foreign_letters_rejected(self):
        for w in ("qwert", "xylo", "wash", "yacht"):
            self.assertEqual(cand(w), [], w)

    def test_mixed_script_rejected(self):
        self.assertEqual(cand("љubav"), [])

    def test_unicode_digraph_characters(self):
        self.assertIn("љубав", cand("ǉubav"))

    def test_decomposed_diacritics(self):
        # z + комбинујући карон (NFD) мора да се тумачи као ž
        self.assertIn("џеп", cand("džep"))

    def test_multiple_digraphs_branch(self):
        c = cand("njegovanje")  # nj на почетку и nj унутра → 4 кандидата
        self.assertIn("његовање", c)
        self.assertGreaterEqual(len(c), 4)

    def test_candidate_cap(self):
        # 8 двознака не сме да експлодира преко ограничења
        c = cand("lj" * 8)
        self.assertLessEqual(len(c), 64)

    def test_case_insensitive(self):
        self.assertIn("љубав", cand("LJUBAV"))
        self.assertIn("љубав", cand("Ljubav"))


class TestCyrillicToLatin(unittest.TestCase):
    def test_digraph_letters(self):
        self.assertEqual(cyrillic_to_latin("ЉУБАВ"), "LJUBAV")
        self.assertEqual(cyrillic_to_latin("ЏЕП"), "DŽEP")
        self.assertEqual(cyrillic_to_latin("ЊИВА"), "NJIVA")

    def test_diacritics(self):
        self.assertEqual(cyrillic_to_latin("ЧАША"), "ČAŠA")
        self.assertEqual(cyrillic_to_latin("ЂАК"), "ĐAK")
        self.assertEqual(cyrillic_to_latin("ЋУП"), "ĆUP")
        self.assertEqual(cyrillic_to_latin("ЖИВОТ"), "ŽIVOT")


if __name__ == "__main__":
    unittest.main()
