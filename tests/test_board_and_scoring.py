# -*- coding: utf-8 -*-
"""Златни случајеви бодовања: премијуми, укрштања, бинго, бланко.

Користи се мини-лексикон (механика не сме зависити од садржаја правог
речника); поени слова су стварни из фазе 2.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from game_engine import (BINGO_BONUS, LETTER_POINTS, Board, PlacedTile,  # noqa: E402
                         Placement, _score_word, validate_and_score)

LEX = {w: "ok" for w in
       ["КУЋА", "КУЋАМА", "ДА", "ДАМ", "АУТО", "РАДОСТИ", "АЈ", "ЋА",
        "ЋЕ", "ЋУ", "АЋЕ", "АЋУ", "ЈА", "АБВДА"]}


def status(word):
    return LEX.get(word)


def word(s, row, col, horizontal=True, blanks=()):
    return [Placement(row + (0 if horizontal else i),
                      col + (i if horizontal else 0), ch, is_blank=(i in blanks))
            for i, ch in enumerate(s)]


def pts(s):
    return sum(LETTER_POINTS[c] for c in s)


class TestScoreWordMath(unittest.TestCase):
    """Директни тестови премијум-аритметике (без табле)."""

    def cells(self, s, row, col0):
        return [(row, col0 + i, PlacedTile(ch, LETTER_POINTS[ch]))
                for i, ch in enumerate(s)]

    def test_tw_triples_word(self):
        cells = self.cells("ДА", 7, 0)          # (7,0) је TW
        new = {(7, 0), (7, 1)}
        self.assertEqual(_score_word(cells, new), pts("ДА") * 3)

    def test_dl_doubles_letter(self):
        cells = self.cells("ДА", 7, 3)          # (7,3) је DL → Д се дуплира
        new = {(7, 3), (7, 4)}
        self.assertEqual(_score_word(cells, new),
                         LETTER_POINTS["Д"] * 2 + LETTER_POINTS["А"])

    def test_tl_triples_letter(self):
        cells = self.cells("ДА", 5, 1)          # (5,1) је TL
        new = {(5, 1), (5, 2)}
        self.assertEqual(_score_word(cells, new),
                         LETTER_POINTS["Д"] * 3 + LETTER_POINTS["А"])

    def test_tl_triples_new_six_point_tile(self):
        cells = [(5, 1, PlacedTile("Ћ", LETTER_POINTS["Ћ"]))]
        self.assertEqual(_score_word(cells, {(5, 1)}), 18)

    def test_premium_ignored_for_old_tiles(self):
        cells = self.cells("ДА", 7, 0)          # TW поље, али Д је стара плочица
        new = {(7, 1)}
        self.assertEqual(_score_word(cells, new), pts("ДА"))

    def test_old_tile_on_tl_uses_base_value_later(self):
        cells = [(5, 0, PlacedTile("А", LETTER_POINTS["А"])),
                 (5, 1, PlacedTile("Ћ", LETTER_POINTS["Ћ"])),
                 (5, 2, PlacedTile("Е", LETTER_POINTS["Е"]))]
        self.assertEqual(_score_word(cells, {(5, 0)}), pts("АЋЕ"))

    def test_two_word_multipliers_stack(self):
        # реч преко два DW поља: (10,4) и (10,10) су DW
        cells = self.cells("АУТОАУТ", 10, 4)    # 7 слова: (10,4)..(10,10)
        new = {(10, c) for c in range(4, 11)}
        self.assertEqual(_score_word(cells, new), pts("АУТОАУТ") * 4)


class TestMoveScoring(unittest.TestCase):
    def test_first_move_center_doubles(self):
        b = Board()
        r = validate_and_score(b, word("КУЋА", 7, 4), status)
        self.assertEqual(r.score, pts("КУЋА") * 2)      # 12 × 2 = 24
        self.assertEqual(r.words, [("КУЋА", 24)])

    def test_center_premium_consumed(self):
        b = Board()
        b.place(word("КУЋА", 7, 4))
        r = validate_and_score(b, [Placement(6, 7, "Д")], status)  # ДА вертикално
        self.assertEqual(r.words, [("ДА", pts("ДА"))])   # без множења

    def test_preview_does_not_consume_premium(self):
        b = Board()
        placements = word("КУЋА", 7, 4)
        preview1 = validate_and_score(b, placements, status)
        preview2 = validate_and_score(b, placements, status)
        self.assertEqual(preview1.score, pts("КУЋА") * 2)
        self.assertEqual(preview2.score, pts("КУЋА") * 2)
        self.assertTrue(b.is_empty())
        b.place(placements)
        r = validate_and_score(b, [Placement(6, 7, "Д")], status)
        self.assertEqual(r.words, [("ДА", pts("ДА"))])

    def test_extension_uses_existing_letters(self):
        b = Board()
        b.place(word("КУЋА", 7, 4))
        # продужетак у КУЋАМА: М(7,8) А(7,9) — цео низ се бодује, без премијума
        r = validate_and_score(b, word("МА", 7, 8), status)
        self.assertEqual(r.words, [("КУЋАМА", pts("КУЋАМА"))])

    def test_existing_tile_on_word_multiplier_does_not_retrigger(self):
        b = Board()
        b.place(word("ДА", 7, 7))   # Д је на center DW, али је стара плочица
        r = validate_and_score(b, [Placement(7, 9, "М")], status)
        self.assertEqual(r.words, [("ДАМ", pts("ДАМ"))])

    def test_dl_on_cross_word(self):
        b = Board()
        b.place(word("КУЋА", 7, 4))
        # У на (8,6): DL поље; вертикална реч ЋУ (Ћ стара + У нова)
        r = validate_and_score(b, [Placement(8, 6, "У")], status)
        self.assertEqual(r.words,
                         [("ЋУ", LETTER_POINTS["Ћ"] + LETTER_POINTS["У"] * 2)])

    def test_one_tile_multiple_words_each_scored(self):
        b = Board()
        b.place(word("КУЋА", 7, 4))
        # А(8,6) и Ј(8,7): главна АЈ + укрштене ЋА и АЈ; (8,6) је DL и
        # дуплира А у ОБЕ речи које прелазе преко тог поља
        r = validate_and_score(b, word("АЈ", 8, 6), status)
        got = dict(r.words)
        self.assertEqual(len(r.words), 3)
        self.assertEqual(got["ЋА"], LETTER_POINTS["Ћ"] + 2 * LETTER_POINTS["А"])
        self.assertEqual(r.score, sum(p for _, p in r.words))

    def test_new_tl_tile_scores_in_horizontal_and_vertical_words(self):
        b = Board()
        b.grid[5][2] = PlacedTile("Е", LETTER_POINTS["Е"])
        b.grid[6][1] = PlacedTile("У", LETTER_POINTS["У"])
        r = validate_and_score(b, [Placement(5, 1, "Ћ")], status)
        self.assertEqual(dict(r.words), {"ЋЕ": 19, "ЋУ": 20})
        self.assertEqual(r.score, 39)

        b.place([Placement(5, 1, "Ћ")])
        horizontal = validate_and_score(b, [Placement(5, 0, "А")], status)
        vertical = validate_and_score(b, [Placement(4, 1, "А")], status)
        self.assertEqual(horizontal.words, [("АЋЕ", pts("АЋЕ"))])
        self.assertEqual(vertical.words, [("АЋУ", pts("АЋУ"))])

    def test_multiple_premiums_apply_only_for_new_tiles_in_word(self):
        b = Board()
        b.grid[0][4] = PlacedTile("А", LETTER_POINTS["А"])
        placements = word("АБВД", 0, 0)
        r = validate_and_score(b, placements, status)
        expected = (LETTER_POINTS["А"] + LETTER_POINTS["Б"] +
                    LETTER_POINTS["В"] + LETTER_POINTS["Д"] * 2 +
                    LETTER_POINTS["А"]) * 3
        self.assertEqual(r.words, [("АБВДА", expected)])

    def test_bingo_bonus(self):
        b = Board()
        r = validate_and_score(b, word("РАДОСТИ", 7, 4), status)
        self.assertTrue(r.bingo)
        self.assertEqual(r.score, pts("РАДОСТИ") * 2 + BINGO_BONUS)

    def test_blank_scores_zero_forever(self):
        b = Board()
        r = validate_and_score(b, word("КУЋА", 7, 4, blanks=(2,)), status)
        self.assertEqual(r.score, (pts("КУЋА") - LETTER_POINTS["Ћ"]) * 2)
        b.place(word("КУЋА", 7, 4, blanks=(2,)))
        # бланко-Ћ у укрштеној речи и даље вреди 0
        r2 = validate_and_score(b, [Placement(8, 6, "У")], status)
        self.assertEqual(r2.words, [("ЋУ", LETTER_POINTS["У"] * 2)])


if __name__ == "__main__":
    unittest.main()
