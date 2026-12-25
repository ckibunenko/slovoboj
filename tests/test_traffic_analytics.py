# -*- coding: utf-8 -*-
"""Deterministic tests for privacy-preserving traffic analytics helpers."""
from datetime import datetime, timezone
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from traffic_analytics import (belgrade_day, clean_range_days,  # noqa: E402
                               daily_hash_for_visitor, daily_visitor_hash,
                               is_probable_bot, network_visitor_hash,
                               normalize_public_route, retention_cutoff,
                               stable_visitor_hash, visitor_client,
                               visitor_label, visitor_location)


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

    def test_first_party_visitor_key_is_stable_but_daily_key_rotates(self):
        stable = stable_visitor_hash("private-salt", "cookie-secret")
        self.assertEqual(
            stable, stable_visitor_hash("private-salt", "cookie-secret"))
        self.assertNotEqual(
            daily_hash_for_visitor("private-salt", "2026-07-15", stable),
            daily_hash_for_visitor("private-salt", "2026-07-16", stable))
        self.assertEqual(visitor_label(stable), f"V-{stable[:8].upper()}")
        self.assertNotIn("cookie-secret", stable)

    def test_network_exclusion_key_does_not_retain_address(self):
        value = network_visitor_hash("private-salt", "203.0.113.17")
        self.assertEqual(len(value), 64)
        self.assertNotIn("203.0.113.17", value)

    def test_coarse_location_requires_trusted_proxy_headers(self):
        headers = {
            "CF-IPCountry": "rs",
            "CF-Region": "  Grad  Beograd ",
            "CF-IPCity": "Beograd<script>",
        }
        self.assertEqual(visitor_location(headers), {
            "countryCode": "", "region": "", "city": ""})
        self.assertEqual(visitor_location(headers, trusted=True), {
            "countryCode": "RS",
            "region": "Grad Beograd",
            "city": "Beogradscript",
        })

    def test_client_profile_is_coarse_and_omits_raw_user_agent(self):
        mobile = visitor_client(
            "Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Version/18 Safari/605")
        desktop = visitor_client(
            "Mozilla/5.0 (Macintosh) Chrome/126.0 Safari/537.36")
        self.assertEqual(mobile, {
            "deviceType": "mobile", "browserFamily": "safari"})
        self.assertEqual(desktop, {
            "deviceType": "desktop", "browserFamily": "chrome"})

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

    def test_automation_and_monitoring_clients_are_ignored(self):
        for user_agent in (
                "Mozilla/5.0 Chrome/126.0 Safari/537.36 Playwright/1.44",
                "Mozilla/5.0 (X11; Linux x86_64) PhantomJS/2.1.1 Safari/538.1",
                "Mozilla/5.0 Chrome/126.0 Safari/537.36 Chrome-Lighthouse",
                "Mozilla/5.0 (compatible; Google-InspectionTool/1.0)",
                "Mozilla/5.0 Chrome/126.0 GTmetrix",
                "python-requests/2.32.3", "Go-http-client/2.0", "okhttp/4.12.0",
                "axios/1.7.2", "Mozilla/5.0 (compatible; StatusCake)"):
            self.assertTrue(is_probable_bot(user_agent), user_agent)
        for user_agent in (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 "
                "Mobile/15E148 Safari/604.1",
                "Mozilla/5.0 (Linux; Android 14; SM-A546B) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:127.0) "
                "Gecko/20100101 Firefox/127.0",
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 "
                "Safari/537.36 Edg/126.0.0.0"):
            self.assertFalse(is_probable_bot(user_agent), user_agent)

    def test_retention_cutoff_keeps_exactly_35_calendar_days(self):
        self.assertEqual(retention_cutoff("2026-07-15"), "2026-06-11")

    def test_range_accepts_only_dashboard_options(self):
        self.assertEqual(clean_range_days("30"), 30)
        self.assertEqual(clean_range_days(365), 365)
        with self.assertRaises(ValueError):
            clean_range_days(14)


if __name__ == "__main__":
    unittest.main()
