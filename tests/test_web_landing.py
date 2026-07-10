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
            "dlg-new", "profile-name", "name2", "lexicon-choice",
            "ai-difficulty-wrap", "online-key-wrap", "btn-start",
            "btn-ai-start", "btn-online-start", "setup-identity",
            "setup-mode-symbol", "setup-benefit-1", "setup-benefit-2",
            "setup-benefit-3", "btn-deleted-home",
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

    def test_header_explains_available_lexicons(self):
        required = {"lexicon-badge", "lexicon-badge-text", "lexicon-popover",
                    "lexicon-popover-close", "lexicon-overview-list"}
        self.assertTrue(required <= set(self.parser.ids))
        self.assertIn("Који речник да изаберем?", self.html)
        self.assertIn("За озбиљну игру:", self.html)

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

    def test_hub_uses_gameplay_preview_and_full_lexicon_showcase(self):
        self.assertIn('class="hero-game-preview"', self.html)
        self.assertIn('class="mini-board"', self.html)
        self.assertIn('class="preview-tactics"', self.html)
        self.assertIn("РАД · ЛАВ", self.html)
        self.assertIn('class="lexicon-landing-grid"', self.html)
        for mode in ("Прави", "standard", "strict", "beta"):
            self.assertIn(mode, self.html)
        self.assertIn('class="hero-atmosphere"', self.html)
        self.assertIn('class="hub-footer"', self.html)

    def test_tactical_preview_is_dense_and_static(self):
        self.assertGreaterEqual(self.html.count('class="mini-tile'), 11)
        self.assertNotIn("v3-board-float", self.landing_style)
        self.assertRegex(self.landing_style, re.compile(
            r"\.home-hub \.hero-game-preview\s*\{.*?animation:\s*none;",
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


if __name__ == "__main__":
    unittest.main()
