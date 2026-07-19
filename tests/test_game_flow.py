# -*- coding: utf-8 -*-
"""Ток партије: кеса, сталци, замена, прескакање, крај, завршно бодовање."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from game import Game, GameOver, SCORELESS_LIMIT, TileBag  # noqa: E402
from game_engine import (BLANK, LETTER_POINTS, MoveError, PlacedTile,  # noqa: E402
                         Placement, RACK_SIZE)

LEX = {w: "ok" for w in ["ДА", "КУЋА", "АЈ", "ЈА", "НЕ", "ЋЕ", "ЋУ"]}


def status(word):
    return LEX.get(word)


def new_game(n=2, seed=7, **kw):
    return Game(n, seed=seed, mode="home", word_status=status, **kw)


def board_letters(game):
    return [[tile.letter if tile else None for tile in row]
            for row in game.board.grid]


class TestSetup(unittest.TestCase):
    def test_bag_composition(self):
        import random
        bag = TileBag(random.Random(0))
        self.assertEqual(len(bag), 102)                 # 100 слова + 2 бланка
        tiles = bag.draw(102)
        self.assertEqual(tiles.count(BLANK), 2)
        self.assertEqual(tiles.count("А"), 9)
        self.assertEqual(tiles.count("Џ"), 1)

    def test_players_get_seven_tiles(self):
        g = new_game(4)
        for p in g.players:
            self.assertEqual(len(p.rack), RACK_SIZE)
        self.assertEqual(len(g.bag), 102 - 4 * RACK_SIZE)

    def test_player_count_bounds(self):
        for bad in (1, 5):
            with self.assertRaises(ValueError):
                Game(bad, word_status=status)


class TestActions(unittest.TestCase):
    def play_first_word(self, g):
        """Одигра ДА или АЈ/ЈА/НЕ из стварног сталка ако може."""
        rack = g.current.rack
        for w in ("ДА", "АЈ", "ЈА", "НЕ"):
            if all(rack.count(ch) >= list(w).count(ch) for ch in set(w)):
                return g.play_move([Placement(7, 7, w[0]), Placement(7, 8, w[1])])
        return None

    def test_play_refills_rack_and_scores(self):
        g = new_game(seed=3)
        r = self.play_first_word(g)
        if r is None:
            self.skipTest("сталак без тест-речи за овај seed")
        self.assertEqual(len(g.players[0].rack), RACK_SIZE)   # допуњен
        self.assertGreater(g.players[0].score, 0)
        self.assertEqual(g.turn_index, 1)                     # ред следећег

    def test_cannot_play_tiles_not_on_rack(self):
        g = new_game(seed=3)
        missing = next(ch for ch in "АБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШ"
                       if ch not in g.current.rack)
        with self.assertRaises(MoveError) as ctx:
            g.play_move([Placement(7, 7, missing), Placement(7, 8, missing)])
        self.assertEqual(ctx.exception.code, "TILE_NOT_ON_RACK")
        self.assertEqual(g.turn_index, 0)   # опуштен режим: ред se не губи

    def test_strict_mode_invalid_loses_turn(self):
        g = new_game(seed=3, strict_invalid_loses_turn=True)
        with self.assertRaises(MoveError):
            g.play_move([Placement(0, 0, g.current.rack[0]),
                         Placement(0, 1, g.current.rack[1])])
        self.assertEqual(g.turn_index, 1)   # строг режим: потез потрошен

    def test_exchange_swaps_and_passes_turn(self):
        g = new_game(seed=3)
        before = list(g.current.rack)
        g.exchange(before[:3])
        self.assertEqual(len(g.players[0].rack), RACK_SIZE)
        self.assertEqual(g.turn_index, 1)
        self.assertEqual(len(g.bag), 102 - 2 * RACK_SIZE)     # нето непромењено

    def test_exchange_requires_seven_in_bag(self):
        g = new_game(seed=3)
        g.bag._tiles = g.bag._tiles[:6]
        with self.assertRaises(MoveError) as ctx:
            g.exchange(g.current.rack[:2])
        self.assertEqual(ctx.exception.code, "EXCHANGE_BAG_LOW")

    def test_history_lists_all_words_from_one_move(self):
        g = new_game(seed=3)
        g.board.grid[5][2] = PlacedTile("Е", LETTER_POINTS["Е"])
        g.board.grid[6][1] = PlacedTile("У", LETTER_POINTS["У"])
        g.players[0].rack = ["Ћ"]
        result = g.play_move([Placement(5, 1, "Ћ")])
        self.assertEqual(dict(result.words), {"ЋЕ": 19, "ЋУ": 20})
        self.assertEqual(result.score, 39)
        self.assertEqual(g.history[-1], ("Играч 1", "play", "ЋЕ, ЋУ", 39))
        self.assertEqual(g.best_word, {"word": "ЋУ", "score": 20, "player": "Играч 1"})

    def test_snapshot_restore_preserves_game_state(self):
        g = new_game(seed=3)
        r = self.play_first_word(g)
        if r is None:
            self.skipTest("сталак без тест-речи за овај seed")
        g.exchange(g.current.rack[:2])
        restored = Game.from_snapshot(g.snapshot(), word_status=status)
        self.assertEqual(restored.mode, g.mode)
        self.assertEqual(restored.allow_vulgar, g.allow_vulgar)
        self.assertEqual(restored.strict, g.strict)
        self.assertEqual(board_letters(restored), board_letters(g))
        self.assertEqual(restored.bag.snapshot(), g.bag.snapshot())
        self.assertEqual(restored.turn_index, g.turn_index)
        self.assertEqual(restored.scoreless_streak, g.scoreless_streak)
        self.assertEqual(restored.over, g.over)
        self.assertEqual(restored.history, g.history)
        self.assertEqual(restored.best_word, g.best_word)
        self.assertEqual([(p.name, p.rack, p.score) for p in restored.players],
                         [(p.name, p.rack, p.score) for p in g.players])


class TestGameEnd(unittest.TestCase):
    def test_scoreless_limit_ends_game(self):
        g = new_game(seed=3)
        for _ in range(SCORELESS_LIMIT):
            g.pass_turn()
        self.assertTrue(g.over)
        with self.assertRaises(GameOver):
            g.pass_turn()
        # сви одузимају своје преостале поене; нико не добија туђе
        for p in g.players:
            self.assertEqual(p.score, -p_rack_points_before(p))

    def test_going_out_collects_leftovers(self):
        g = new_game(seed=3)
        # наместимо завршницу: празна кеса, играч 1 има само Д и А
        g.bag._tiles = []
        g.players[0].rack = ["Д", "А"]
        g.players[1].rack = ["Џ", "Ф"]      # 10 + 7 = 17 поена
        r = g.play_move([Placement(7, 7, "Д"), Placement(7, 8, "А")])
        self.assertTrue(g.over)
        self.assertIs(g.finisher, g.players[0])
        self.assertEqual(g.players[0].score, r.score + 17)
        self.assertEqual(g.players[1].score, -17)

    def test_standings_sorted(self):
        g = new_game(seed=3)
        g.players[0].score, g.players[1].score = 10, 30
        self.assertEqual([n for n, _ in g.standings()], ["Играч 2", "Играч 1"])

    def test_end_breakdown_going_out(self):
        g = new_game(seed=3)
        g.bag._tiles = []
        g.players[0].rack = ["Д", "А"]
        g.players[1].rack = ["Џ", "Ф"]      # 10 + 7 = 17 поена
        r = g.play_move([Placement(7, 7, "Д"), Placement(7, 8, "А")])
        b = g.end_breakdown
        self.assertEqual(len(b), 2)
        self.assertEqual(b[0], {"movePoints": r.score, "rackPenalty": 0,
                                "rackTiles": [], "leftoverBonus": 17})
        self.assertEqual(b[1], {"movePoints": 0, "rackPenalty": 17,
                                "rackTiles": ["Џ", "Ф"], "leftoverBonus": 0})
        # рашчламба се слаже са коначним скором
        for item, p in zip(b, g.players):
            self.assertEqual(item["movePoints"] - item["rackPenalty"] +
                             item["leftoverBonus"], p.score)

    def test_end_breakdown_scoreless(self):
        g = new_game(seed=3)
        for _ in range(SCORELESS_LIMIT):
            g.pass_turn()
        for item, p in zip(g.end_breakdown, g.players):
            self.assertEqual(item["movePoints"], 0)
            self.assertEqual(item["leftoverBonus"], 0)
            self.assertEqual(item["rackPenalty"], p_rack_points_before(p))
            self.assertEqual(item["rackTiles"], p.rack)

    def test_end_breakdown_survives_snapshot(self):
        g = new_game(seed=3)
        for _ in range(SCORELESS_LIMIT):
            g.pass_turn()
        restored = Game.from_snapshot(g.snapshot(), word_status=status)
        self.assertEqual(restored.end_breakdown, g.end_breakdown)
        # стари snapshot без рашчламбе не сме да пукне
        old = g.snapshot()
        del old["endBreakdown"]
        self.assertIsNone(Game.from_snapshot(old, word_status=status).end_breakdown)


def p_rack_points_before(player):
    # после краја рачун је већ одузет; реконструкција из сталка
    from game_engine import LETTER_POINTS
    return sum(0 if t == BLANK else LETTER_POINTS[t] for t in player.rack)


if __name__ == "__main__":
    unittest.main()
