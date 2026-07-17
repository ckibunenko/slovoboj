# -*- coding: utf-8 -*-
"""E2E smoke тестови gameplay интеракције у правом Chromium-у.

Покривају фокусно увећање табле на уским екранима, мобилни HUD, бланко
бирач, hot-seat приватност, тастатурно полагање, сатове и online reconnect
— понашања која статички guardrail тестови не могу да ухвате.

Захтеви окружења су опциони: ако Playwright (pip) или Chromium browser
није инсталиран, цела класа се прескаче, па `python3 -m unittest discover
tests` и CI без browser окружења и даље пролазе без иједне нове обавезне
зависности. Локално: `pip install playwright && playwright install chromium`.

Сервер се диже као subprocess са изолованим `RECMEC_LOCAL_DIR`, да се не
деле глобали са `tests/test_web_server.py` и не пипа стварни autosave.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

try:
    from playwright.sync_api import sync_playwright
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@unittest.skipUnless(HAS_PLAYWRIGHT, "Playwright није инсталиран (pip)")
class TestGameplayE2E(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.port = _free_port()
        env = dict(os.environ, RECMEC_LOCAL_DIR=cls.tmp.name)
        env.pop("TURSO_DATABASE_URL", None)
        env.pop("TURSO_AUTH_TOKEN", None)
        cls.server = subprocess.Popen(
            [sys.executable, str(ROOT / "src" / "web_server.py"),
             "--port", str(cls.port)],
            env=env, cwd=str(ROOT),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.base = f"http://127.0.0.1:{cls.port}"
        try:
            cls._wait_for_health()
        except Exception:
            cls._stop_server()
            raise
        cls._playwright = sync_playwright().start()
        try:
            cls.browser = cls._playwright.chromium.launch()
        except Exception as err:  # browser binarij није преузет
            cls._playwright.stop()
            cls._stop_server()
            raise unittest.SkipTest(
                f"Chromium није доступан ({err}); "
                "покрени `playwright install chromium`")

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "browser", None):
            cls.browser.close()
        if getattr(cls, "_playwright", None):
            cls._playwright.stop()
        cls._stop_server()
        cls.tmp.cleanup()

    @classmethod
    def _stop_server(cls):
        cls.server.terminate()
        try:
            cls.server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.server.kill()

    @classmethod
    def _wait_for_health(cls, timeout=15.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(
                        f"{cls.base}/api/health", timeout=2) as res:
                    if res.status == 200:
                        return
            except OSError:
                time.sleep(0.15)
        raise RuntimeError("web_server се није подигао на време")

    # ------------------------------------------------------------- helpers
    def _page(self, width=320, height=700, touch=True, reduced=False):
        ctx = self.browser.new_context(
            viewport={"width": width, "height": height},
            device_scale_factor=2, is_mobile=touch, has_touch=touch,
            reduced_motion="reduce" if reduced else "no-preference")
        self.addCleanup(ctx.close)
        return ctx.new_page()

    def _new_game(self, page, **overrides):
        body = {"preset": "klasik", "playerNames": ["Ана", "Бојан"],
                "timeControl": "none"}
        body.update(overrides)
        res = page.request.post(
            f"{self.base}/api/new-game", data=json.dumps(body),
            headers={"Content-Type": "application/json"})
        self.assertTrue(res.ok, res.text())
        return res.json()

    def _open_game(self, page, url=None):
        page.goto(url or f"{self.base}/igra")
        # табла постоји у свакој фази; сталак је празан нпр. док сат чека
        # потврду спремности, па се на њега чека посебно кроз _wait_rack
        page.wait_for_selector("#board .cell", state="attached",
                               timeout=10_000)

    def _wait_rack(self, page):
        page.wait_for_selector("#rack [role='option']", state="visible",
                               timeout=10_000)

    def _tap(self, page, selector):
        # tap за touch контексте, click за десктоп/тастатурне
        if page.context._impl_obj._options.get("hasTouch"):
            page.tap(selector)
        else:
            page.click(selector)

    def _is_zoomed(self, page):
        return page.evaluate(
            "document.getElementById('board-viewport')"
            ".classList.contains('is-zoomed')")

    # --------------------------------------------------------------- tests
    def test_desktop_board_geometry_and_chrome_untouched(self):
        page = self._page(width=1280, height=800, touch=False)
        self._new_game(page)
        self._open_game(page)
        metrics = page.evaluate("""() => {
          const board = document.getElementById('board').getBoundingClientRect();
          return {
            w: board.width, h: board.height, y: board.y,
            hud: getComputedStyle(document.getElementById('mobile-hud')).display,
            toggle: getComputedStyle(document.getElementById('btn-board-zoom')).display,
            viewport: getComputedStyle(document.getElementById('board-viewport')).display,
            scrollW: document.documentElement.scrollWidth,
          };
        }""")
        # табла остаје 460×460 на 1280×800 и почиње испод хедера
        self.assertAlmostEqual(metrics["w"], 460, delta=2)
        self.assertAlmostEqual(metrics["h"], 460, delta=2)
        self.assertGreater(metrics["y"], 0)
        # мобилни слојеви не постоје на десктопу; wrapper се колабира
        self.assertEqual(metrics["hud"], "none")
        self.assertEqual(metrics["toggle"], "none")
        self.assertEqual(metrics["viewport"], "contents")
        self.assertEqual(metrics["scrollW"], 1280)

    def test_narrow_focus_zoom_place_return_and_exit(self):
        page = self._page()
        self._new_game(page)
        self._open_game(page)
        self.assertEqual(
            page.evaluate("document.documentElement.scrollWidth"), 320)
        # HUD је видљив и означава активног играча
        hud = page.evaluate(
            "document.getElementById('hud-players').innerText")
        self.assertIn("НА ПОТЕЗУ", hud)
        self.assertIn("Ана", hud)

        self._wait_rack(page)
        self._tap(page, "#rack [role='option']")
        # хинт се појављује када је плочица изабрана а табла умањена
        page.wait_for_selector("#board-zoom-hint:not([hidden])",
                               timeout=3_000)
        small = page.evaluate(
            "document.querySelector('#board .cell')"
            ".getBoundingClientRect().width")
        self.assertLess(small, 20)

        # 1. тап: нишани и увећава
        self._tap(page, "#board .cell[data-row='7'][data-col='7']")
        page.wait_for_function(
            "document.getElementById('board-viewport')"
            ".classList.contains('is-zoomed')", timeout=3_000)
        big = page.evaluate(
            "document.querySelector('#board .cell')"
            ".getBoundingClientRect().width")
        self.assertGreaterEqual(big, 40)
        self.assertEqual(page.evaluate("temp.length"), 0)

        # 2. тап: прецизно полаже
        self._tap(page, "#board .cell[data-row='7'][data-col='7']")
        page.wait_for_function("temp.length === 1", timeout=3_000)
        self.assertTrue(self._is_zoomed(page))  # остаје за наставак речи

        # тап на привремену плочицу је враћа на сталак
        self._tap(page, "#board .cell[data-row='7'][data-col='7']")
        page.wait_for_function("temp.length === 0", timeout=3_000)

        # тогл враћа целу таблу
        self._tap(page, "#btn-board-zoom")
        page.wait_for_function(
            "!document.getElementById('board-viewport')"
            ".classList.contains('is-zoomed')", timeout=3_000)
        self.assertEqual(
            page.evaluate("document.documentElement.scrollWidth"), 320)

    def test_blank_picker_fits_cancels_and_places(self):
        page = self._page()
        self._new_game(page, seed=3)  # seed 3: бланко у почетном сталку
        self._open_game(page)
        self._wait_rack(page)
        self._tap(page, "#rack [aria-label*='бланко']")
        self._tap(page, "#board .cell[data-row='7'][data-col='7']")  # зум
        page.wait_for_function(
            "document.getElementById('board-viewport')"
            ".classList.contains('is-zoomed')", timeout=3_000)
        self._tap(page, "#board .cell[data-row='7'][data-col='7']")  # бирач
        page.wait_for_selector("#dlg-blank:not([hidden])", timeout=3_000)
        # мрежа слова не прелива картицу на 320 px
        overflow = page.evaluate("""() => {
          const grid = document.getElementById('blank-grid');
          const card = grid.closest('.blank-card');
          return grid.getBoundingClientRect().right -
                 card.getBoundingClientRect().right;
        }""")
        self.assertLessEqual(overflow, 1)
        # Одустани враћа стање без принудног избора слова (F-07)
        self._tap(page, "#blank-cancel")
        page.wait_for_selector("#dlg-blank", state="hidden", timeout=3_000)
        self.assertEqual(page.evaluate("temp.length"), 0)
        self.assertTrue(self._is_zoomed(page))
        # стварни избор слова полаже бланко као изабрано слово
        self._tap(page, "#rack [aria-label*='бланко']")
        self._tap(page, "#board .cell[data-row='7'][data-col='7']")
        page.wait_for_selector("#dlg-blank:not([hidden])", timeout=3_000)
        self._tap(page, "#blank-grid button >> nth=5")
        page.wait_for_function("temp.length === 1", timeout=3_000)
        self.assertTrue(page.evaluate("temp[0].isBlank"))

    def test_handover_keeps_opponent_rack_hidden(self):
        page = self._page()
        self._new_game(page)
        self._open_game(page)
        self._tap(page, "#btn-pass")
        page.wait_for_selector("#dlg-action:not([hidden])", timeout=3_000)
        self._tap(page, "#action-confirm")
        page.wait_for_selector("#dlg-handover:not([hidden])", timeout=5_000)
        # приватност: табла и сталак следећег играча не смеју бити видљиви
        # (регресија коју је syncClockDialog раније уносио)
        page.wait_for_function(
            "getComputedStyle(document.getElementById('main'))"
            ".visibility === 'hidden'", timeout=3_000)
        self._tap(page, "#btn-ready")
        page.wait_for_function(
            "getComputedStyle(document.getElementById('main'))"
            ".visibility === 'visible'", timeout=3_000)

    def test_keyboard_places_without_zoom_requirement(self):
        page = self._page(touch=False)
        self._new_game(page)
        self._open_game(page)
        self._wait_rack(page)
        page.focus("#rack [role='option']")
        page.keyboard.press("Enter")   # бира плочицу, фокус иде на таблу
        # фокус се премешта кроз requestAnimationFrame — сачекај да табла
        # стварно добије фокус пре другог Enter-а
        page.wait_for_function(
            "document.activeElement && "
            "document.activeElement.matches('#board .cell')", timeout=3_000)
        page.keyboard.press("Enter")   # полаже на фокусирано поље (центар)
        page.wait_for_function("temp.length === 1", timeout=3_000)
        # тастатура је прецизна и без фокусног увећања
        self.assertFalse(self._is_zoomed(page))
        focus_ring = page.evaluate("""() => {
          const active = document.activeElement;
          return active && active.matches('#board .cell');
        }""")
        self.assertTrue(focus_ring)

    def test_quick60_ready_countdown_running_in_hud(self):
        page = self._page()
        self._new_game(page, timeControl="quick60")
        self._open_game(page)
        page.wait_for_selector("#dlg-clock-ready:not([hidden])",
                               timeout=5_000)
        self._tap(page, "#btn-clock-ready")
        # 3 s заједничког одбројавања, затим партија тече
        page.wait_for_selector("#clock-countdown:not([hidden])",
                               timeout=5_000)
        page.wait_for_selector("#dlg-clock-ready", state="hidden",
                               timeout=15_000)
        page.wait_for_function(
            "/\\d\\d:\\d\\d/.test("
            "document.getElementById('hud-players').innerText)",
            timeout=5_000)
        hud = page.evaluate(
            "document.getElementById('hud-players').innerText")
        self.assertIn("01:00", hud)

    def test_online_waiting_connection_lost_and_restored(self):
        page = self._page()
        created = page.request.post(
            f"{self.base}/api/online/new-game",
            data=json.dumps({"preset": "klasik",
                             "playerNames": ["Ана", "Бојан"],
                             "timeControl": "none"}),
            headers={"Content-Type": "application/json"}).json()
        self.assertTrue(created.get("ok"), created)
        url = created["playerLinks"][1]["url"]
        if url.startswith("/"):
            url = self.base + url
        self._open_game(page, url)  # играч 2 чека противника
        page.wait_for_function(
            "document.getElementById('hud-status').textContent"
            ".includes('Чека се потез противника')", timeout=8_000)
        # прекид везе: сваки poll пада → HUD јасно каже шта се дешава
        page.route("**/api/online/state**", lambda route: route.abort())
        page.evaluate("wakeOnlinePolling()")
        page.wait_for_function(
            "document.getElementById('hud-status').textContent"
            ".includes('Веза је прекинута')", timeout=10_000)
        # опоравак: poll поново пролази → статус се враћа на чекање
        page.unroute("**/api/online/state**")
        page.evaluate("wakeOnlinePolling()")
        page.wait_for_function(
            "document.getElementById('hud-status').textContent"
            ".includes('Чека се потез противника')", timeout=10_000)

    def test_reduced_motion_disables_zoom_flourishes(self):
        page = self._page(reduced=True)
        self._new_game(page)
        self._open_game(page)
        self._wait_rack(page)
        self._tap(page, "#rack [role='option']")
        self._tap(page, "#board .cell[data-row='7'][data-col='7']")
        page.wait_for_function(
            "document.getElementById('board-viewport')"
            ".classList.contains('is-zoomed')", timeout=3_000)
        self.assertEqual(
            page.evaluate("document.querySelectorAll('.zoom-aim').length"), 0)
        self.assertEqual(page.evaluate(
            "getComputedStyle(document.getElementById('board-zoom-hint'))"
            ".animationName"), "none")


if __name__ == "__main__":
    unittest.main()
