# -*- coding: utf-8 -*-
import random
import sys
import unittest
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from ai_player import MediumAI, MoveGenerator  # noqa: E402
from game import Game  # noqa: E402
from game_engine import Placement  # noqa: E402


def status(word):
    return {"ДА": "ok", "АД": "ok"}.get(word)


@dataclass
class FakeResult:
    score: int


class FakeGenerator:
    def all_moves(self, board, rack):
        return [(FakeResult(score), [Placement(7, 7, "Д"), Placement(7, 8, "А")])
                for score in (100, 90, 80, 70, 60, 50, 40, 30, 20, 10)]


class TestAIPlayer(unittest.TestCase):
    def test_move_generator_returns_legal_move(self):
        game = Game(2, seed=1, mode="home", word_status=status)
        game.players[0].rack = ["Д", "А"]
        gen = MoveGenerator({"АД": ["ДА", "АД"]}, status, mode="home")
        moves = gen.all_moves(game.board, game.current.rack)
        self.assertTrue(moves)
        result, placements = moves[0]
        self.assertGreater(result.score, 0)
        self.assertEqual(len(placements), 2)

    def test_medium_ai_does_not_always_pick_best_move(self):
        ai = MediumAI.__new__(MediumAI)
        ai.rng = random.Random(1)
        ai.generator = FakeGenerator()
        game = Game(2, seed=1, mode="home", word_status=status)
        picked = [ai.choose(game)["result"].score for _ in range(30)]
        self.assertIn(100, picked)
        self.assertTrue(any(score < 100 for score in picked))
        self.assertGreaterEqual(sum(score >= 80 for score in picked), 20)


if __name__ == "__main__":
    unittest.main()
