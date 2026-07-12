# -*- coding: utf-8 -*-
"""Структурне регресионе провере за почетни game hub."""
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "web" / "index.html"
APP = ROOT / "web" / "app.js"
STYLE = ROOT / "web" / "style.css"
LANDING_STYLE = ROOT / "web" / "landing-v3.css"
PRODUCTION_STYLE = ROOT / "web" / "production.css"


class IdCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.game_modes = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.ids.append(values["id"])
        if values.get("data-game-mode"):
            self.game_modes.append(values["data-game-mode"])


class TestLandingHub(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = INDEX.read_text(encoding="utf-8")
        cls.app = APP.read_text(encoding="utf-8")
        cls.style = STYLE.read_text(encoding="utf-8")
        cls.landing_style = LANDING_STYLE.read_text(encoding="utf-8")
        cls.production_style = PRODUCTION_STYLE.read_text(encoding="utf-8")
        cls.parser = IdCollector()
        cls.parser.feed(cls.html)

    def test_document_has_unique_ids(self):
        self.assertEqual(len(self.parser.ids), len(set(self.parser.ids)))

    def test_hub_has_all_three_game_modes(self):
        self.assertEqual(set(self.parser.game_modes), {"ai", "online", "local"})
        for label in ("Против AI", "Online са пријатељем",
                      "Двоје на истом уређају"):
            self.assertIn(label, self.html)

    def test_setup_keeps_shared_and_mode_specific_controls(self):
        required = {
            "dlg-new", "profile-name", "name2",
            "ai-difficulty-wrap", "online-key-wrap", "btn-start",
            "btn-ai-start", "btn-online-start", "setup-identity",
            "setup-mode-symbol", "setup-benefit-1", "setup-benefit-2",
            "setup-benefit-3", "btn-deleted-home", "btn-setup-prev",
            "btn-setup-next", "setup-review", "setup-form-scroll",
        }
        self.assertTrue(required <= set(self.parser.ids))
        self.assertIn('id="dlg-new" class="overlay" hidden', self.html)

    def test_client_has_explicit_view_state_and_resume_flow(self):
        self.assertIn('let APP_VIEW = "boot"', self.app)
        self.assertIn('APP_VIEW = "hub"', self.app)
        self.assertIn('APP_VIEW = "setup"', self.app)
        self.assertIn('APP_VIEW = "game"', self.app)
        self.assertIn("function continueCurrentGame()", self.app)
        self.assertNotIn("btn-open-new-empty", self.app)

    def test_public_metadata_is_product_specific(self):
        self.assertIn("Словобој — српска игра речи на ћирилици", self.html)
        self.assertRegex(self.html, r'<meta name="description" content="[^"]+">')
        self.assertIn('property="og:title"', self.html)
        self.assertIn('href="landing-v3.css"', self.html)
        self.assertIn('rel="canonical"', self.html)
        self.assertIn('application/ld+json', self.html)

    def test_public_navigation_and_routes_are_explicit(self):
        for route in ("/igraj", "/botovi", "/pravila", "/partije", "/igra"):
            self.assertIn(f'"{route}"', self.app)
        self.assertNotIn('"/recnici"', self.app)
        self.assertIn('id="content-screen"', self.html)
        self.assertIn('id="btn-mobile-menu"', self.html)
        self.assertIn("function navigateRoute", self.app)
        self.assertIn('window.addEventListener("popstate", applyRoute)', self.app)

    def test_bot_identity_uses_project_assets_with_fallback(self):
        for slug in ("baka-mara", "luka", "vuk", "sofija"):
            self.assertIn(slug, self.app)
            self.assertTrue((ROOT / "web" / "assets" / "bots" /
                             f"{slug}.webp").is_file())
        self.assertIn("bot-fallback", self.app)

    def test_production_styles_cover_mobile_and_reduced_motion(self):
        self.assertIn("@media (max-width: 700px)", self.production_style)
        self.assertIn("@media (prefers-reduced-motion: reduce)",
                      self.production_style)
        self.assertIn(".content-screen", self.production_style)

    def test_gameplay_responsiveness_and_polling_are_optimized(self):
        self.assertIn("const renderedBoardKeys", self.app)
        self.assertIn("let pollInFlight = false", self.app)
        self.assertIn("STATE.revision === oldRevision", self.app)
        self.assertIn("new AbortController()", self.app)
        self.assertNotRegex(self.app, re.compile(
            r"pollTimer\s*=\s*setInterval", re.S,
        ))
        self.assertIn("grid-template-columns: minmax(0,1fr)",
                      self.production_style)
        self.assertIn(".preview.thinking", self.production_style)

    def test_ai_turn_has_deliberate_thinking_and_tile_reveal(self):
        self.assertIn("const AI_THINKING_RANGES", self.app)
        for timing in ("easy: [500, 750]", "normal: [700, 1000]",
                       "hard: [900, 1200]", "expert: [1000, 1400]"):
            self.assertIn(timing, self.app)
        self.assertIn("await finishAiThinkingWindow()", self.app)
        self.assertIn("el.classList.add(\"ai-reveal\")", self.app)
        self.assertIn(".tile.ai-reveal", self.production_style)
        self.assertIn("@keyframes ai-tile-arrive", self.production_style)
        self.assertIn('role="status" aria-live="polite"', self.html)

    def test_active_game_refresh_preserves_state_on_api_errors(self):
        self.assertIn("async function handleNoActiveGame", self.app)
        self.assertIn('res?.code !== "NO_ACTIVE_GAME"', self.app)
        self.assertIn("nextState?.ok === false && nextState.active === undefined",
                      self.app)
        self.assertIn("STATE.active === false", self.app)
        self.assertNotIn("if (!STATE.active)", self.app)

    def test_dictionary_choice_ui_is_removed(self):
        removed = {"lexicon-badge", "lexicon-badge-text", "lexicon-popover",
                   "lexicon-popover-close", "lexicon-overview-list",
                   "lexicon-choice"}
        self.assertTrue(removed.isdisjoint(set(self.parser.ids)))
        self.assertNotIn("Који речник да изаберем?", self.html)
        self.assertNotIn("/recnici", self.html)

    def test_hub_has_mobile_layout(self):
        self.assertIn(".hub-hero", self.style)
        self.assertIn(".mode-grid", self.style)
        self.assertRegex(self.style, re.compile(
            r"@media \(max-width: 900px\).*?\.mode-grid\s*\{\s*grid-template-columns: 1fr;",
            re.S,
        ))

    def test_brand_tiles_stay_in_one_row(self):
        self.assertRegex(self.style, re.compile(
            r"\.hero-rack\s*\{[^}]*grid-template-columns:\s*repeat\(8,",
            re.S,
        ))

    def test_secondary_screens_share_product_styling(self):
        for class_name in (
            "setup-identity", "setup-form", "profile-hero", "profile-body",
            "rules-head", "rules-grid",
        ):
            self.assertIn(f'class="{class_name}', self.html)
            self.assertIn(f".{class_name}", self.style)

    def test_hub_exposes_fast_start_and_three_step_path(self):
        self.assertIn('class="hero-play"', self.html)
        self.assertIn('class="play-path"', self.html)
        for step in ("Изабери противника", "Подеси партију", "Освоји таблу"):
            self.assertIn(step, self.html)

    def test_landing_actions_follow_primary_to_secondary_hierarchy(self):
        self.assertNotIn("СРПСКА ИГРА РЕЧИ · 100% ЋИРИЛИЦА", self.html)
        nav = self.html.split('<nav id="site-nav"', 1)[1].split("</nav>", 1)[0]
        self.assertNotIn('data-route="/recnici"', nav)
        self.assertNotIn('href="/recnici"', nav)
        self.assertLess(nav.index('data-route="/botovi"'),
                        nav.index('data-route="/pravila"'))
        self.assertLess(nav.index('data-route="/pravila"'),
                        nav.index('id="btn-profile"'))
        self.assertLess(nav.index('id="btn-profile"'),
                        nav.index('id="btn-new"'))
        self.assertLess(self.html.index('class="hero-play"'),
                        self.html.index('class="hero-link"'))
        self.assertLess(self.html.index('id="btn-hub-rules"'),
                        self.html.index('id="btn-hub-profile"'))
        self.assertIn('class="section-action"', self.html)

    def test_hub_uses_orbiting_tiles_without_dictionary_showcase(self):
        self.assertIn('class="hero-orbit-system"', self.html)
        self.assertGreaterEqual(self.html.count('class="space-orbit'), 10)
        self.assertNotIn('class="hero-game-preview"', self.html)
        self.assertNotIn('class="mini-board"', self.html)
        self.assertNotIn('class="lexicon-landing-grid"', self.html)
        for mode in ("standard", "strict", "Шири фонд за playtest"):
            self.assertNotIn(mode, self.html)
        self.assertIn('class="hub-footer"', self.html)

    def test_orbit_scene_is_animated_and_respects_reduced_motion(self):
        self.assertIn("@keyframes space-orbit", self.landing_style)
        self.assertIn("@keyframes space-counter-orbit", self.landing_style)
        self.assertRegex(self.production_style, re.compile(
            r"prefers-reduced-motion.*?\.hero-orbit-system.*?animation:\s*none;",
            re.S,
        ))

    def test_plain_root_keeps_local_game_on_hub(self):
        self.assertRegex(self.app, re.compile(
            r"if \(IS_ONLINE\) \{.*?showGameView\(\);.*?\} else \{.*?showStartScreen\(\);",
            re.S,
        ))

    def test_view_state_is_reflected_on_body(self):
        for view in ("hub", "setup", "game"):
            self.assertIn(f'document.body.dataset.view = "{view}"', self.app)

    def test_mobile_navigation_and_setup_have_explicit_state(self):
        self.assertIn("function closeMobileMenu()", self.app)
        self.assertIn('body.menu-open::before', self.production_style)
        self.assertIn('var(--layer-nav)', self.production_style)
        self.assertIn("function syncSetupStep", self.app)
        self.assertIn('data-setup-panel="1"', self.html)
        self.assertIn('data-setup-panel="2"', self.html)
        self.assertIn('data-setup-panel="3"', self.html)

    def test_local_active_game_is_rendered_after_route_application(self):
        self.assertRegex(self.app, re.compile(
            r"else \{\s*stopTurnAlertLoop\(\);\s*applyRoute\(\);\s*"
            r"if \(APP_VIEW === \"game\"\) \{\s*renderAll\(\);",
            re.S,
        ))

    def test_content_pages_share_global_footer(self):
        self.assertIn('class="content-footer"', self.html)
        self.assertIn(".content-footer", self.production_style)


if __name__ == "__main__":
    unittest.main()
