# -*- coding: utf-8 -*-
"""Детерминистички тестови серверског сата."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from game import Game  # noqa: E402
from game_clock import (complete_turn, finalize_penalties, new_clock,  # noqa: E402
                        penalty_for_remaining, public_clock,
                        resolve_expirations, resume_handover,
                        start_countdown)


def game():
    return Game(2, seed=4, mode="competition", word_status=lambda _word: "ok")


class TestQuickClock(unittest.TestCase):
    def test_countdown_and_exact_deadline(self):
        g = game()
        clock = new_clock("quick60", "klasik")
        start_countdown(clock, 1_000)
        self.assertEqual(public_clock(clock, 3_999)["phase"], "countdown")
        self.assertEqual(public_clock(clock, 4_000)["phase"], "running")
        events = resolve_expirations(g, clock, 64_000, max_quick_timeouts=1)
        self.assertEqual(events, [{"playerIndex": 0, "forfeit": False}])
        self.assertEqual(g.turn_index, 1)
        self.assertEqual(g.history[-1][1], "timeout")

    def test_third_cumulative_timeout_is_forfeit(self):
        g = game()
        clock = new_clock("quick60", "klasik")
        start_countdown(clock, 0)
        for deadline in (63_000, 123_000, 183_000, 243_000, 303_000):
            resolve_expirations(g, clock, deadline, max_quick_timeouts=1)
        self.assertTrue(g.over)
        self.assertEqual(g.end_reason, "quick_timeout_forfeit")
        self.assertEqual(g.winner_index, 1)
        self.assertEqual(clock["timeouts"], [3, 2])


class TestCompetitiveClock(unittest.TestCase):
    def test_started_overtime_minute_penalty(self):
        self.assertEqual(penalty_for_remaining(0), 0)
        self.assertEqual(penalty_for_remaining(-1), 10)
        self.assertEqual(penalty_for_remaining(-60_000), 10)
        self.assertEqual(penalty_for_remaining(-60_001), 20)

    def test_forfeit_at_ten_minutes_overtime(self):
        g = game()
        clock = new_clock("competitive", "blic")
        start_countdown(clock, 0)
        # Блиц има 10 минута банке, па још тачно 10 минута прекорачења.
        events = resolve_expirations(g, clock, 3_000 + 20 * 60_000)
        self.assertTrue(events[0]["forfeit"])
        self.assertTrue(g.over)
        self.assertEqual(g.end_reason, "competitive_overtime_forfeit")

    def test_penalties_are_applied_only_once(self):
        g = game()
        g.players[0].score = 50
        clock = new_clock("competitive", "klasik")
        start_countdown(clock, 0)
        clock["remainingMs"][0] = -1
        clock["phase"] = "running"
        clock["turnStartedAtMs"] = 3_000
        finalize_penalties(g, clock, 3_000)
        finalize_penalties(g, clock, 3_000)
        self.assertEqual(g.players[0].score, 40)


class TestClockLifecycle(unittest.TestCase):
    def test_local_handover_pauses_until_ready(self):
        clock = new_clock("quick60", "klasik")
        start_countdown(clock, 0)
        complete_turn(clock, 0, 1, 10_000, pause_for_handover=True)
        self.assertEqual(clock["phase"], "handover")
        self.assertIsNone(clock["turnStartedAtMs"])
        self.assertTrue(resume_handover(clock, 20_000, 1))
        self.assertEqual(clock["turnStartedAtMs"], 20_000)

    def test_ai_turn_does_not_start_human_clock(self):
        clock = new_clock("quick60", "klasik", timed_players=(0,))
        start_countdown(clock, 0)
        complete_turn(clock, 0, 1, 12_000)
        self.assertIsNone(clock["turnStartedAtMs"])
        complete_turn(clock, 1, 0, 20_000)
        self.assertEqual(clock["turnStartedAtMs"], 20_000)

    def test_game_snapshot_preserves_time_winner(self):
        g = game()
        g.finish_by_time(0, "quick_timeout_forfeit")
        restored = Game.from_snapshot(g.snapshot(), word_status=lambda _word: "ok")
        self.assertEqual(restored.end_reason, "quick_timeout_forfeit")
        self.assertEqual(restored.winner_index, 1)
        self.assertEqual(restored.standings()[0][0], restored.players[1].name)


if __name__ == "__main__":
    unittest.main()
