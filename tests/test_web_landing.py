# -*- coding: utf-8 -*-
"""Структурне регресионе провере за почетни game hub."""
import json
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
LETTER_VALUES = ROOT / "data" / "letter-values.json"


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
        letter_data = json.loads(LETTER_VALUES.read_text(encoding="utf-8"))
        cls.letter_points = {
            item["letter"]: item["points"] for item in letter_data["letters"]
        }
        cls.parser = IdCollector()
        cls.parser.feed(cls.html)

    def test_document_has_unique_ids(self):
        self.assertEqual(len(self.parser.ids), len(set(self.parser.ids)))

    def test_hub_has_all_three_game_modes(self):
        self.assertEqual(set(self.parser.game_modes), {"ai", "online", "local"})
        for label in ("Против AI", "Онлајн са пријатељем",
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
        self.assertIn("РЕЧМЕЧ — српска игра речи на ћирилици", self.html)
        self.assertIn('<span class="brand-name">РЕЧМЕЧ</span>', self.html)
        self.assertIn('class="brand-cluster"', self.html)
        self.assertIn('class="beta-status"', self.html)
        self.assertIn('aria-label="Бета верзија — више информација"', self.html)
        self.assertIn('РЕЧМЕЧ је у јавној бета фази.', self.html)
        self.assertIn('.beta-status:focus-within .beta-note', self.production_style)
        self.assertIn('.beta-status[open] .beta-note', self.production_style)
        legacy_names = ("slovo" + "boj", "слово" + "бој")
        for legacy_name in legacy_names:
            self.assertNotIn(legacy_name, self.html.lower())
        self.assertRegex(self.html, r'<meta name="description" content="[^"]+">')
        self.assertIn('property="og:title"', self.html)
        self.assertIn('href="app-icon.svg"', self.html)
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
        self.assertIn('link.setAttribute("aria-current", "page")', self.app)
        self.assertIn('[["btn-profile", "/partije"], ["btn-new", "/igraj"]]',
                      self.app)

    def test_public_views_have_main_landmarks_and_skip_link(self):
        self.assertIn(
            '<a id="skip-link" class="skip-link" href="#start-screen">',
            self.html,
        )
        self.assertIn(
            'id="start-screen" class="start-screen home-hub" role="main" '
            'tabindex="-1" aria-labelledby="hub-title"',
            self.html,
        )
        self.assertIn(
            'id="content-screen" class="content-screen" role="main" '
            'tabindex="-1" aria-labelledby="content-title"',
            self.html,
        )
        self.assertIn(
            '<main id="main" tabindex="-1" aria-labelledby="game-title" hidden>',
            self.html,
        )
        self.assertIn('id="game-title" class="sr-only"', self.html)
        self.assertIn("const VIEW_MAIN_TARGET = {", self.app)
        self.assertIn("function syncSkipLinkTarget(", self.app)
        self.assertIn("function focusSkipTarget(", self.app)
        self.assertIn('$("skip-link").addEventListener("click", focusSkipTarget)',
                      self.app)
        self.assertIn(".skip-link {", self.style)
        self.assertIn(".skip-link:focus", self.style)

    def test_content_pages_have_stable_heading_outline(self):
        self.assertIn('<h1 id="content-title">${title}</h1>', self.app)
        self.assertIn('aria-labelledby="bot-list-title"', self.app)
        self.assertIn('id="bot-list-title" class="sr-only"', self.app)
        self.assertLess(
            self.app.index('id="bot-list-title" class="sr-only"'),
            self.app.index('id="content-bot-grid"'),
        )

    def test_active_game_links_always_open_the_game_route(self):
        self.assertRegex(self.app, re.compile(
            r"function currentOnlineUrl\(gameId, token\) \{.*?"
            r"return `\$\{window\.location\.origin\}/igra\?\$\{q\}`;",
            re.S,
        ))
        self.assertNotIn(
            "${window.location.origin}${window.location.pathname}?${q}",
            self.app,
        )

    def test_all_static_buttons_have_explicit_type(self):
        self.assertNotRegex(self.html, re.compile(
            r"<button(?![^>]*\btype=)[^>]*>",
            re.I,
        ))

    def test_visible_copy_is_consistently_localized(self):
        visible_sources = self.html + self.app
        for prototype_copy in (
            "Online са пријатељем", "HOT-SEAT ПАРТИЈА", "auto-save",
            "мали recap", "Win rate", "Направи online партију",
        ):
            self.assertNotIn(prototype_copy, visible_sources)
        self.assertIn("ОНЛАЈН ПАРТИЈА", visible_sources)
        self.assertIn("ЛОКАЛНА ПАРТИЈА", visible_sources)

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
        self.assertIn('q.set("since", String(lastRevision))', self.app)
        self.assertIn("if (nextState?.unchanged)", self.app)
        self.assertIn("STATE.clock = nextState.clock", self.app)
        self.assertIn("await refreshState(res.state)", self.app)
        self.assertIn("new AbortController()", self.app)
        self.assertNotRegex(self.app, re.compile(
            r"pollTimer\s*=\s*setInterval", re.S,
        ))
        self.assertIn("grid-template-columns: minmax(0,1fr)",
                      self.production_style)
        self.assertIn(".preview.thinking", self.production_style)

    def test_timed_game_setup_and_accessibility_contract(self):
        for value in ("none", "quick60", "competitive"):
            self.assertIn(f'name="time-control" value="{value}"', self.html)
        self.assertIn('id="dlg-clock-ready"', self.html)
        self.assertIn('id="clock-countdown"', self.html)
        self.assertIn('role="timer" aria-live="polite"', self.html)
        self.assertIn('data-player-clock', self.app)
        self.assertIn('setInterval(renderClockTick, 250)', self.app)
        self.assertIn('prefers-reduced-motion: no-preference', self.style)
        self.assertIn('timeControl: selectedTimeControl()', self.app)

    def test_private_analytics_route_and_tracking_contract(self):
        self.assertIn('"/admin"]);', self.app)
        self.assertNotIn('data-route="/admin"', self.html)
        self.assertIn('fetch("/api/analytics/visit"', self.app)
        self.assertIn('body: JSON.stringify({path: route})', self.app)
        self.assertIn('keepalive: true', self.app)
        self.assertIn('route === lastTrackedRoute', self.app)
        self.assertIn('trackPageView(path)', self.app)

    def test_analytics_dashboard_accessibility_and_secret_handling(self):
        for identifier in (
            "analytics-login-form", "analytics-key", "analytics-auth-status",
            "analytics-dashboard", "analytics-kpis", "analytics-trend",
            "analytics-table-body",
        ):
            self.assertIn(f'id="{identifier}"', self.app)
        self.assertIn('type="password" autocomplete="current-password"', self.app)
        self.assertIn('role="status" aria-live="polite"', self.app)
        self.assertIn('role="group" aria-label="Период извештаја"', self.app)
        self.assertIn('role="img" aria-label=', self.app)
        self.assertIn('scope="col"', self.app)
        self.assertIn('let analyticsAdminKey = ""', self.app)
        self.assertNotRegex(self.app, re.compile(
            r"localStorage\.setItem\([^\n]*analytics", re.I))
        self.assertIn(".analytics-kpis", self.production_style)
        self.assertIn(".analytics-table-scroll", self.production_style)
        self.assertIn("@media (max-width: 560px)", self.production_style)

    def test_board_and_rack_have_keyboard_accessibility_contract(self):
        self.assertIn('id="board" role="grid"', self.html)
        self.assertIn('aria-rowcount="15" aria-colcount="15"', self.html)
        self.assertIn('id="rack" role="listbox"', self.html)
        self.assertIn('id="board-instructions" class="sr-only"', self.html)
        self.assertIn('id="rack-instructions" class="sr-only"', self.html)
        self.assertIn('cell.setAttribute("role", "gridcell")', self.app)
        self.assertIn('cell.setAttribute("aria-label", parts.join(", "))', self.app)
        self.assertIn('el.setAttribute("role", "option")', self.app)
        self.assertIn('function setBoardFocus(index, moveFocus = false)', self.app)
        self.assertIn('function onRackKeyDown(event)', self.app)
        self.assertIn('event.key === "ArrowRight"', self.app)
        self.assertIn('event.key === "Enter" || event.key === " "', self.app)
        self.assertIn('.cell:focus-visible {', self.style)
        self.assertIn('#rack [role="option"]:focus-visible {', self.style)

    def test_custom_modals_share_focus_management_contract(self):
        for function_name in (
            "openModal", "closeModal", "syncModalInert",
            "handleModalKeydown", "keepModalFocus",
        ):
            self.assertIn(f"function {function_name}(", self.app)
        self.assertIn('document.addEventListener("keydown", handleModalKeydown, true)',
                      self.app)
        self.assertIn('document.addEventListener("focusin", keepModalFocus, true)',
                      self.app)
        self.assertIn('element.toggleAttribute("inert", value)', self.app)
        self.assertIn('event.key !== "Tab"', self.app)
        self.assertIn('event.key === "Escape"', self.app)
        self.assertIn('onEscape: () => closeNewDialog()', self.app)
        self.assertIn('onEscape: closeProfileDialog', self.app)
        self.assertIn('onEscape: closeRules', self.app)
        for blocking_dialog in ("dlg-handover", "dlg-end", "dlg-deleted"):
            self.assertRegex(self.app, re.compile(
                rf'openModal\(\$\("{blocking_dialog}"\), \{{.*?'
                r'closeOnEscape: false,', re.S))
        self.assertNotRegex(self.app, re.compile(
            r'\$\("dlg-[^"]+"\)\.hidden\s*=\s*false'))

    def test_toast_live_regions_and_blank_recovery_are_accessible(self):
        self.assertIn('id="toast" aria-hidden="true" hidden', self.html)
        self.assertIn(
            'id="toast-status" class="sr-only" role="status" '
            'aria-live="polite" aria-atomic="true"', self.html)
        self.assertIn(
            'id="toast-alert" class="sr-only" role="alert" '
            'aria-live="assertive" aria-atomic="true"', self.html)
        self.assertIn('isErr ? 5200 : 3600', self.app)
        self.assertIn('target.textContent = msg', self.app)
        self.assertIn('id="blank-cancel"', self.html)
        self.assertIn('function cancelBlankPicker()', self.app)
        self.assertIn('onEscape: cancelBlankPicker', self.app)
        self.assertIn('focusRackTile(rackIndex)', self.app)
        self.assertIn('if (e.target === $("dlg-blank")) cancelBlankPicker()',
                      self.app)
        self.assertIn('.blank-cancel {', self.style)

    def test_online_invites_are_named_and_delete_uses_product_dialog(self):
        self.assertIn('`${inviteNames[i]} — ${isCreator ? "твој линк" : "пошаљи овај линк"}`',
                      self.app)
        self.assertIn('Копирај свој линк', self.app)
        self.assertIn('Копирај за слање', self.app)
        self.assertIn('Приватно: сваки линк даје приступ само једном месту у партији.',
                      self.app)
        self.assertIn('async function deleteOnlineGame()', self.app)
        self.assertIn('kicker: "Трајно брисање"', self.app)
        self.assertIn('confirmText: "Обриши партију"', self.app)
        self.assertIn('initialFocus: "cancel"', self.app)
        self.assertNotIn('confirm("Сигурно желиш да обришеш партију?', self.app)

    def test_game_history_stays_inside_panel(self):
        self.assertIn('body[data-view="game"] .history-panel {', self.style)
        self.assertIn("display: flex; flex-direction: column; overflow: hidden;",
                      self.style)
        self.assertIn("flex: 1 1 auto; min-height: 0; max-height: none;",
                      self.style)
        self.assertIn("max-height: none; overflow: visible; padding-right: 0;",
                      self.production_style)

    def test_final_rack_penalty_is_explicit_in_rules(self):
        self.assertIn("Зато завршни резултат може бити негативан.", self.html)
        self.assertIn("не плочица на табли", self.html)
        self.assertIn("0 поена и сталак вредан 16 дају −16", self.app)
        self.assertIn("одузета вредност неодиграних плочица на сталку", self.app)
        self.assertIn("overflow-x: hidden; overflow-y: auto;", self.style)

    def test_scoreless_limit_is_visible_without_move_success_toast(self):
        for element_id in ("scoreless-status", "scoreless-status-count",
                           "scoreless-status-detail"):
            self.assertIn(element_id, self.parser.ids)
        self.assertIn("function renderScorelessStatus(overrideCount = null)", self.app)
        self.assertIn('status.style.setProperty("--scoreless-hue"', self.app)
        self.assertIn('status.classList.toggle("is-danger", count >= 4)', self.app)
        self.assertIn(".scoreless-status", self.production_style)
        self.assertIn("Шести узастопни потез без поена завршава партију.",
                      self.html)
        self.assertIn("Потез са поенима враћа бројач на 0.", self.html)
        self.assertNotIn("scoreless-status-symbol", self.html)
        self.assertIn("renderScorelessStatus(Math.min(6", self.app)
        self.assertGreater(self.html.index('id="scoreless-status"'),
                           self.html.index('id="side"'))
        self.assertLess(self.html.index('id="scoreless-status"'),
                        self.html.index('id="game-info"'))
        self.assertNotIn("Одиграно:", self.app)

    def test_ai_turn_responds_immediately_and_keeps_tile_reveal(self):
        self.assertNotIn("AI_THINKING_RANGES", self.app)
        self.assertNotIn("finishAiThinkingWindow", self.app)
        self.assertIn("function prepareAiReveal()", self.app)
        self.assertIn("prepareAiReveal();", self.app)
        self.assertIn("el.classList.add(\"ai-reveal\")", self.app)
        self.assertIn("function playTileSequence(cells)", self.app)
        self.assertIn("if (aiReveal) playTileSequence", self.app)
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

    def test_header_and_hero_actions_share_premium_hierarchy(self):
        self.assertIn('class="header-utilities"', self.html)
        self.assertIn('class="ghost header-action"', self.html)
        self.assertIn('class="header-cta-arrow"', self.html)
        self.assertIn('class="hero-link" type="button"', self.html)
        self.assertIn(".header-right .header-action {", self.production_style)
        self.assertIn(".home-hub .hero-actions .hero-link {",
                      self.production_style)

    def test_move_preview_uses_a_stable_compact_hud(self):
        self.assertIn('class="preview-slot"', self.html)
        self.assertLess(self.html.index('class="preview-slot"'),
                        self.html.index('id="rack"'))
        board_markup = self.html.split('<section id="board-wrap">', 1)[1].split(
            "</section>", 1
        )[0]
        rack_markup = self.html.split('<section id="rack-area">', 1)[1].split(
            "</section>", 1
        )[0]
        self.assertIn('class="preview-slot"', board_markup)
        self.assertNotIn('class="preview-slot"', rack_markup)
        self.assertIn('"Важи"', self.app)
        self.assertNotIn('"Потез је спреман"', self.app)
        self.assertIn('body[data-view="game"] .preview {',
                      self.production_style)
        self.assertIn('body[data-view="game"] .preview-slot {',
                      self.production_style)
        self.assertIn("height: 42px; min-height: 42px; flex: 0 0 42px;",
                      self.production_style)
        self.assertIn("height: 38px; min-height: 38px;", self.production_style)
        self.assertIn("width: fit-content; max-width: 100%;",
                      self.production_style)
        self.assertIn('grid-template-areas: "rack" "controls";',
                      self.production_style)
        self.assertIn('body[data-view="game"] #board-wrap .preview-slot {',
                      self.production_style)
        self.assertNotIn("top: 72px;", self.production_style)
        self.assertIn("flex: 0 1 auto; justify-content: center; gap: 10px;",
                      self.production_style)
        self.assertIn("text-align: center;", self.production_style)
        self.assertNotIn("calc(100dvh - 390px)", self.production_style)
        self.assertIn("calc(100dvh - 340px)", self.production_style)
        self.assertNotIn("background: linear-gradient(135deg,#183f2b,#2d6543);",
                         self.production_style)

    def test_hero_tile_points_match_game_values(self):
        hero_scene = self.html.split(
            '<div class="hero-orbit-system"', 1
        )[1].split("</section>", 1)[0]
        hero_tiles = re.findall(
            r'class="space-tile">([^<]+)<small>(\d+)</small>', hero_scene
        )
        self.assertEqual(len(hero_tiles), 6)
        for letter, displayed_points in hero_tiles:
            self.assertIn(letter, self.letter_points)
            self.assertEqual(
                int(displayed_points),
                self.letter_points[letter],
                f"Hero poeni za {letter} ne odgovaraju igri",
            )

    def test_audio_graph_is_prewarmed_reused_and_disconnected(self):
        self.assertIn("const SFX_OUTPUT_GAIN = 3;", self.app)
        self.assertIn("function getAudioOutput(ctx)", self.app)
        self.assertIn("ctx.createDynamicsCompressor()", self.app)
        self.assertEqual(
            self.app.count("master.connect(getAudioOutput(ctx));"), 2
        )
        self.assertIn("let tileNoiseBuffer = null;", self.app)
        self.assertIn("function getTileNoiseBuffer(ctx)", self.app)
        self.assertIn("if (ctx) getTileNoiseBuffer(ctx);", self.app)
        self.assertIn("noise.buffer = getTileNoiseBuffer(ctx);", self.app)
        self.assertIn("function disconnectAudioNodes(nodes)", self.app)
        self.assertIn("disconnectAudioNodes(nodes);", self.app)

    def test_hub_uses_orbiting_tiles_without_dictionary_showcase(self):
        self.assertIn('class="hero-orbit-system"', self.html)
        self.assertEqual(self.html.count('class="space-orbit'), 6)
        self.assertRegex(
            self.html,
            r'Р<small>1</small>[\s\S]*Е<small>1</small>[\s\S]*Ч<small>5</small>'
            r'[\s\S]*М<small>2</small>[\s\S]*Е<small>1</small>[\s\S]*Ч<small>5</small>',
        )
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
            r"if \(IS_ONLINE \|\| path === \"/igra\"\) \{.*?"
            r"if \(STATE\?\.active\) \{ showGameView\(\); renderAll\(\); \}",
            re.S,
        ))
        self.assertIn("applyRoute();  // /igra грана сада сама рендерује",
                      self.app)

    def test_content_pages_share_global_footer(self):
        self.assertIn('class="content-footer"', self.html)
        self.assertIn(".content-footer", self.production_style)


class TestNarrowMobileGameplay(unittest.TestCase):
    """Фокусно увећање табле и HUD за уске екране (320–430 px)."""

    @classmethod
    def setUpClass(cls):
        cls.html = INDEX.read_text(encoding="utf-8")
        cls.app = APP.read_text(encoding="utf-8")
        cls.production_style = PRODUCTION_STYLE.read_text(encoding="utf-8")

    def test_board_has_zoom_stage_and_controls(self):
        self.assertIn('id="board-stage"', self.html)
        self.assertIn('id="board-viewport"', self.html)
        self.assertIn('id="btn-board-zoom"', self.html)
        self.assertIn('id="board-zoom-hint"', self.html)
        # тогл није двосмислена икона: носи текстуални label и aria-pressed
        self.assertIn('id="btn-board-zoom-text"', self.html)
        self.assertRegex(self.html, re.compile(
            r'id="btn-board-zoom"[^>]*aria-pressed="false"'))

    def test_focus_zoom_interaction_is_wired(self):
        self.assertIn("function boardZoomAimIntercept", self.app)
        self.assertIn("function setBoardZoom", self.app)
        self.assertIn("function centerBoardCell", self.app)
        self.assertIn("if (boardZoomAimIntercept(row, col)) return;", self.app)
        # зум се гаси када стигне ново стање партије
        self.assertIn("if (boardZoomed) setBoardZoom(false);", self.app)

    def test_zoom_layout_keeps_desktop_board_intact(self):
        # wrapper-и се на десктопу колабирају и не мењају layout табле
        self.assertIn(".board-stage, .board-viewport { display: contents; }",
                      self.production_style)
        # увећана табла даје поља од ~44 px унутар квадратног прозора
        self.assertRegex(self.production_style, re.compile(
            r'\.board-viewport\.is-zoomed #board \{[^}]*width: 700px',
            re.S))
        self.assertRegex(self.production_style, re.compile(
            r'\.board-viewport\.is-zoomed \{[^}]*overflow: auto', re.S))
        # зум правила живе само испод 560 px: унутар namespaced секције,
        # media query долази пре првог is-zoomed правила
        section_start = self.production_style.index("Narrow-mobile gameplay")
        section = self.production_style[section_start:]
        self.assertLess(section.index("@media (max-width: 560px)"),
                        section.index(".board-viewport.is-zoomed"))

    def test_mobile_hud_shows_players_score_and_clock(self):
        self.assertIn('id="mobile-hud"', self.html)
        self.assertIn('id="hud-players"', self.html)
        self.assertIn('id="hud-status"', self.html)
        # HUD је aria-hidden: исте податке чита #players панел
        self.assertRegex(self.html, re.compile(
            r'id="mobile-hud"[^>]*aria-hidden="true"'))
        self.assertIn("function renderMobileHud", self.app)
        self.assertIn("function syncHudStatus", self.app)
        # сат у HUD-у користи исти renderClockTick циклус
        self.assertIn('class="player-clock hud-clock" data-player-clock=',
                      self.app)
        # competitive скор се освежава на свим местима, не само првом
        self.assertIn('document.querySelectorAll(`[data-player-score="${index}"]`)',
                      self.app)

    def test_hud_status_covers_thinking_waiting_and_connection(self):
        self.assertIn('"AI размишља…"', self.app)
        self.assertIn('"Чека се потез противника…"', self.app)
        self.assertIn('"Веза је прекинута — покушавам поново…"', self.app)
        self.assertIn("function setOnlineConnectionLost", self.app)

    def test_blank_picker_fits_narrow_screens(self):
        self.assertRegex(self.production_style, re.compile(
            r'#blank-grid \{[^}]*repeat\(5, minmax\(44px, 1fr\)\)', re.S))

    def test_handover_privacy_survives_clock_dialog_sync(self):
        self.assertRegex(self.app, re.compile(
            r'\$\("dlg-handover"\)\.hidden\) \{\s*'
            r'\$\("main"\)\.style\.visibility = "visible";', re.S))

    def test_reduced_motion_disables_zoom_hint_and_aim(self):
        self.assertRegex(self.production_style, re.compile(
            r'@media \(prefers-reduced-motion: reduce\) \{[^}]*'
            r'\.board-zoom-hint:not\(\[hidden\]\) \{ animation: none; \}',
            re.S))
        self.assertIn("!prefersReducedMotion()", self.app)


if __name__ == "__main__":
    unittest.main()
