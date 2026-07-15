# -*- coding: utf-8 -*-
"""Deterministic tests for privacy-preserving traffic analytics helpers."""
from datetime import datetime, timezone
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from traffic_analytics import (belgrade_day, clean_range_days,  # noqa: E402
                               daily_visitor_hash, is_probable_bot,
                               normalize_public_route, retention_cutoff)


class TestTrafficAnalyticsHelpers(unittest.TestCase):
    def test_belgrade_day_rolls_over_at_local_midnight_during_dst(self):
        before = datetime(2026, 3, 29, 21, 59, tzinfo=timezone.utc).timestamp()
        after = datetime(2026, 3, 29, 22, 0, tzinfo=timezone.utc).timestamp()
        self.assertEqual(belgrade_day(before), "2026-03-29")
        self.assertEqual(belgrade_day(after), "2026-03-30")

    def test_daily_hash_rotates_without_exposing_inputs(self):
        first = daily_visitor_hash(
            "private-salt", "2026-07-15", "203.0.113.17", "Mozilla/5.0")
        same = daily_visitor_hash(
            "private-salt", "2026-07-15", "203.0.113.17", "Mozilla/5.0")
        next_day = daily_visitor_hash(
            "private-salt", "2026-07-16", "203.0.113.17", "Mozilla/5.0")
        self.assertEqual(first, same)
        self.assertNotEqual(first, next_day)
        self.assertNotIn("203.0.113.17", first)
        self.assertNotIn("Mozilla", first)
        self.assertEqual(len(first), 64)

    def test_only_known_public_routes_are_tracked(self):
        self.assertEqual(normalize_public_route("/igraj?rezim=ai"), "/igraj")
        self.assertEqual(normalize_public_route("/pravila/"), "/pravila")
        self.assertIsNone(normalize_public_route("/admin"))
        self.assertIsNone(normalize_public_route("/api/state"))
        self.assertIsNone(normalize_public_route("/nepoznato"))

    def test_probable_bots_and_empty_user_agents_are_ignored(self):
        self.assertTrue(is_probable_bot("Googlebot/2.1"))
        self.assertTrue(is_probable_bot("Mozilla/5.0 HeadlessChrome"))
        self.assertTrue(is_probable_bot(""))
        self.assertFalse(is_probable_bot("Mozilla/5.0 Safari/605.1.15"))

    def test_retention_cutoff_keeps_exactly_35_calendar_days(self):
        self.assertEqual(retention_cutoff("2026-07-15"), "2026-06-11")

    def test_range_accepts_only_dashboard_options(self):
        self.assertEqual(clean_range_days("30"), 30)
        with self.assertRaises(ValueError):
            clean_range_days(14)


if __name__ == "__main__":
    unittest.main()
