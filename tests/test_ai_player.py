# -*- coding: utf-8 -*-
import random
import sys
import unittest
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from ai_player import DEFAULT_DIFFICULTY, MediumAI, MoveGenerator  # noqa: E402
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
        ai.difficulty = DEFAULT_DIFFICULTY
        ai.generator = FakeGenerator()
        game = Game(2, seed=1, mode="home", word_status=status)
        picked = [ai.choose(game)["result"].score for _ in range(30)]
        self.assertIn(100, picked)
        self.assertTrue(any(score < 100 for score in picked))
        self.assertLess(sum(score >= 80 for score in picked), 30)

    def test_ai_difficulty_profiles_are_ordered(self):
        game = Game(2, seed=1, mode="home", word_status=status)
        averages = {}
        for difficulty in ("easy", "normal", "hard", "expert"):
            ai = MediumAI.__new__(MediumAI)
            ai.rng = random.Random(11)
            ai.difficulty = difficulty
            ai.generator = FakeGenerator()
            picked = [ai.choose(game)["result"].score for _ in range(80)]
            averages[difficulty] = sum(picked) / len(picked)
        self.assertLess(averages["easy"], averages["normal"])
        self.assertLess(averages["normal"], averages["hard"])
        self.assertLess(averages["hard"], averages["expert"])

    def test_expert_ai_strongly_prefers_best_move(self):
        ai = MediumAI.__new__(MediumAI)
        ai.rng = random.Random(7)
        ai.difficulty = "expert"
        ai.generator = FakeGenerator()
        game = Game(2, seed=1, mode="home", word_status=status)
        picked = [ai.choose(game)["result"].score for _ in range(30)]
        self.assertGreaterEqual(sum(score == 100 for score in picked), 25)


if __name__ == "__main__":
    unittest.main()
