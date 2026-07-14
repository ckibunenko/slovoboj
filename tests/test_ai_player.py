# -*- coding: utf-8 -*-
import inspect
import random
import sys
import threading
import time
import unittest
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import ai_player  # noqa: E402
from ai_player import (AI_DIFFICULTIES, AI_SEARCH_LIMITS, DEFAULT_DIFFICULTY,  # noqa: E402
                       MediumAI, MoveGenerator, leave_quality, load_sig_words,
                       premium_weight)
from game import Game  # noqa: E402
from game_engine import BLANK, PREMIUMS, Placement  # noqa: E402


def status(word):
    return {"ДА": "ok", "АД": "ok"}.get(word)


@dataclass
class FakeResult:
    score: int


class FakeGenerator:
    def all_moves(self, board, rack):
        return [(FakeResult(score), [Placement(7, 7, "Д"), Placement(7, 8, "А")])
                for score in (100, 90, 80, 70, 60, 50, 40, 30, 20, 10)]


def fake_ai(difficulty, generator, seed):
    ai = MediumAI.__new__(MediumAI)
    ai.rng = random.Random(seed)
    ai.difficulty = difficulty
    ai.generator = generator
    return ai


class TestAIPlayer(unittest.TestCase):
    def test_concurrent_cache_miss_builds_anagram_index_once(self):
        calls = []
        started = threading.Barrier(2)

        def fake_build(mode):
            calls.append(mode)
            time.sleep(0.03)
            return {"АД": ["ДА"]}

        load_sig_words.cache_clear()
        original = ai_player._build_sig_words
        ai_player._build_sig_words = fake_build
        results = []
        try:
            def load():
                started.wait()
                results.append(load_sig_words("strict"))

            threads = [threading.Thread(target=load) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        finally:
            ai_player._build_sig_words = original
            load_sig_words.cache_clear()

        self.assertEqual(calls, ["strict"])
        self.assertIs(results[0], results[1])

    def test_move_generator_returns_legal_move(self):
        game = Game(2, seed=1, mode="home", word_status=status)
        game.players[0].rack = ["Д", "А"]
        gen = MoveGenerator({"АД": ["ДА", "АД"]}, status, mode="home")
        moves = gen.all_moves(game.board, game.current.rack)
        self.assertTrue(moves)
        result, placements = moves[0]
        self.assertGreater(result.score, 0)
        self.assertEqual(len(placements), 2)

    def test_wildcard_index_does_not_duplicate_signature_counters(self):
        gen = MoveGenerator({
            "AB": ["AB"],
            "ABC": ["ABC"],
            "ABD": ["ABD"],
            "ACC": ["ACC"],
        }, status, mode="home")
        self.assertFalse(hasattr(gen, "_sig_counts"))
        self.assertEqual(gen._wild_extensions("AB", 1, ("C", "D")),
                         (("C",), ("D",)))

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

    def test_expert_ai_plays_near_top_but_not_always_best(self):
        # expert: bestChance 0.20, primary = топ 20% (2 од 10 потеза),
        # fallback = потези 1..3 (10% времена) → увек ≥ 70, али не увек 100
        ai = fake_ai("expert", FakeGenerator(), seed=7)
        game = Game(2, seed=1, mode="home", word_status=status)
        picked = [ai.choose(game)["result"].score for _ in range(30)]
        self.assertGreaterEqual(min(picked), 70)
        self.assertGreaterEqual(sum(score == 100 for score in picked), 8)
        self.assertLess(sum(score == 100 for score in picked), 30)

    def test_easy_style_prefers_fewer_tiles(self):
        class EqualScoreGenerator:
            def all_moves(self, board, rack):
                moves = []
                for i in range(10):
                    if i % 2 == 0:
                        placements = [Placement(7, 7, "Д"), Placement(7, 8, "А")]
                    else:
                        placements = [Placement(7, c, "Д") for c in range(3, 8)]
                    moves.append((FakeResult(50), placements))
                return moves

        ai = fake_ai("easy", EqualScoreGenerator(), seed=3)
        game = Game(2, seed=1, mode="home", word_status=status)
        picks = [len(ai.choose(game)["placements"]) for _ in range(30)]
        # styleChance 0.8 → углавном бира краћи потез (2 плочице)
        self.assertGreaterEqual(sum(n == 2 for n in picks), 21)

    def test_expert_leave_prefers_balanced_rack(self):
        good = [Placement(7, 7, "А"), Placement(7, 8, "Б")]
        bad = [Placement(7, 7, "В"), Placement(7, 8, "Г")]

        class LeaveGenerator:
            def all_moves(self, board, rack):
                return [(FakeResult(50), good if i == 1 else bad)
                        for i in range(10)]

        ai = fake_ai("expert", LeaveGenerator(), seed=5)
        game = Game(2, seed=1, mode="home", word_status=status)
        # сталак: играње А+Б оставља балансиран остатак,
        # играње В+Г оставља дупли А (лошији leave)
        game.players[0].rack = ["А", "А", "Б", "В", "Г", "Д", "Е"]
        picks = [ai.choose(game)["placements"][0].letter for _ in range(40)]
        # стил увек бира бољи leave кад је у пулу; bestChance враћа индекс 0
        self.assertGreater(picks.count("А"), picks.count("В"))
        self.assertGreaterEqual(picks.count("А"), 20)

    def test_leave_quality_and_premium_weight(self):
        self.assertEqual(leave_quality([]), 0.0)
        self.assertEqual(leave_quality(["А", "Б"]), 0.0)
        self.assertEqual(leave_quality(["А", "А"]), -5.0)  # дупликат + 2 самогласника
        self.assertEqual(leave_quality([BLANK]), 2.0)
        tw_cell = next(cell for cell, typ in PREMIUMS.items() if typ == "TW")
        self.assertEqual(premium_weight([Placement(tw_cell[0], tw_cell[1], "А")]), 3)
        empty = next((r, c) for r in range(15) for c in range(15)
                     if (r, c) not in PREMIUMS)
        self.assertEqual(premium_weight([Placement(empty[0], empty[1], "А")]), 0)

    def test_difficulty_metadata_complete(self):
        labels = {"easy": "Лак", "normal": "Нормалан",
                  "hard": "Јак", "expert": "Експерт"}
        self.assertEqual(set(AI_DIFFICULTIES), set(labels))
        for key, profile in AI_DIFFICULTIES.items():
            self.assertEqual(profile["label"], labels[key])
            for field in ("name", "avatar", "description"):
                self.assertTrue(profile[field], f"{key}.{field} празно")
            self.assertIn("style", profile)
            self.assertIn("styleChance", profile)

    def test_default_seed_is_not_fixed(self):
        default = inspect.signature(MediumAI.__init__).parameters["seed"].default
        self.assertIsNone(default)

    def test_ai_search_limits_cover_every_difficulty(self):
        self.assertEqual(set(AI_SEARCH_LIMITS), set(AI_DIFFICULTIES))
        for difficulty, limits in AI_SEARCH_LIMITS.items():
            self.assertGreater(limits["seconds"], 0, difficulty)
            self.assertGreater(limits["validations"], 0, difficulty)


if __name__ == "__main__":
    unittest.main()
