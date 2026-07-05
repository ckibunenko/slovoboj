# -*- coding: utf-8 -*-
"""Ивични случајеви легалности потеза (правила из docs/game-rules.md)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from game_engine import (Board, MoveError, Placement,  # noqa: E402
                         validate_and_score)

LEX = {w: "ok" for w in ["КУЋА", "ДА", "АУТО", "АЈ", "ЈА", "ЈУГ", "НАЈГОРИ"]}
LEX["МЕЛБУРН"] = "home_only"
LEX["ЈЕБАТИ"] = "vulgar"
LEX["БЕОГРАД"] = "review"


def status(word):
    return LEX.get(word)


def word(s, row, col, horizontal=True):
    return [Placement(row + (0 if horizontal else i),
                      col + (i if horizontal else 0), ch)
            for i, ch in enumerate(s)]


class TestMoveLegality(unittest.TestCase):
    def check_raises(self, board, placements, code, **kw):
        with self.assertRaises(MoveError) as ctx:
            validate_and_score(board, placements, status, **kw)
        self.assertEqual(ctx.exception.code, code)

    def test_first_move_must_cover_center(self):
        self.check_raises(Board(), word("КУЋА", 0, 0), "FIRST_MOVE_CENTER")

    def test_first_move_needs_two_letters(self):
        self.check_raises(Board(), [Placement(7, 7, "А")], "FIRST_MOVE_TWO_LETTERS")

    def test_no_tiles(self):
        self.check_raises(Board(), [], "NO_TILES")

    def test_not_in_line(self):
        b = Board()
        self.check_raises(b, [Placement(7, 7, "Д"), Placement(8, 8, "А")],
                          "NOT_IN_LINE")

    def test_gap_in_word(self):
        b = Board()
        self.check_raises(b, [Placement(7, 6, "Д"), Placement(7, 8, "А")],
                          "GAP_IN_WORD")

    def test_gap_filled_by_existing_tile_is_legal(self):
        b = Board()
        b.place(word("КУЋА", 7, 4))
        # ЈУГ вертикално кроз постојеће У(7,5): Ј(6,5) + Г(8,5), рупу у
        # линији потеза попуњава постојећа плочица → легално
        r = validate_and_score(b, [Placement(6, 5, "Ј"), Placement(8, 5, "Г")],
                               status)
        self.assertEqual(r.main_word, "ЈУГ")

    def test_cell_occupied(self):
        b = Board()
        b.place(word("КУЋА", 7, 4))
        self.check_raises(b, [Placement(7, 7, "Д"), Placement(7, 8, "А")],
                          "CELL_OCCUPIED")

    def test_must_connect(self):
        b = Board()
        b.place(word("КУЋА", 7, 4))
        self.check_raises(b, word("ДА", 0, 0), "NOT_CONNECTED")

    def test_all_cross_words_must_be_valid(self):
        b = Board()
        b.place(word("КУЋА", 7, 4))
        # Ј(6,6): хоризонтално нема речи, вертикално ЈЋ? — не: Ј(6,6) изнад
        # Ћ(7,6) прави ЈЋ вертикално → невалидно
        self.check_raises(b, [Placement(6, 6, "Ј"), Placement(6, 7, "А")],
                          "WORD_NOT_VALID")

    def test_out_of_board(self):
        self.check_raises(Board(), [Placement(7, 14, "Д"), Placement(7, 15, "А")],
                          "OUT_OF_BOARD")

    def test_single_tile_no_word(self):
        b = Board()
        b.place(word("КУЋА", 7, 4))
        # плочица која додирује само дијагонално не постоји — додир преко
        # ивице: Ш(8,3) додирује? (7,3) празно, (8,2/4), (9,3) празно → не
        self.check_raises(b, [Placement(9, 9, "Ш")], "NOT_CONNECTED")


class TestModeGating(unittest.TestCase):
    """Гејтинг лексикона важи и у потезу, не само у валидатору."""

    def test_home_beta_word_in_home_only(self):
        b = Board()
        r = validate_and_score(b, word("МЕЛБУРН", 7, 4), status, mode="home")
        self.assertEqual(r.main_word, "МЕЛБУРН")
        with self.assertRaises(MoveError) as ctx:
            validate_and_score(b, word("МЕЛБУРН", 7, 4), status, mode="competition")
        self.assertEqual(ctx.exception.code, "WORD_NOT_VALID")

    def test_review_word_never_playable(self):
        b = Board()
        for mode in ("home", "competition"):
            with self.assertRaises(MoveError):
                validate_and_score(b, word("БЕОГРАД", 7, 4), status, mode=mode)

    def test_vulgar_needs_flag_and_home(self):
        b = Board()
        with self.assertRaises(MoveError):
            validate_and_score(b, word("ЈЕБАТИ", 7, 4), status, mode="home")
        r = validate_and_score(b, word("ЈЕБАТИ", 7, 4), status, mode="home",
                               allow_vulgar=True)
        self.assertEqual(r.main_word, "ЈЕБАТИ")
        with self.assertRaises(MoveError):
            validate_and_score(b, word("ЈЕБАТИ", 7, 4), status,
                               mode="competition", allow_vulgar=True)


if __name__ == "__main__":
    unittest.main()
