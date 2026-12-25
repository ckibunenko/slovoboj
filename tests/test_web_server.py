# -*- coding: utf-8 -*-
"""Тестови hot-seat web сервера кроз прави HTTP (ephemeral порт)."""
import json
import http.client
import itertools
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.cookiejar import CookieJar
from urllib.parse import parse_qs, urlparse
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import web_server  # noqa: E402
from serbian_text import to_canonical  # noqa: E402

TMP = tempfile.TemporaryDirectory()
SAVE_PATH = Path(TMP.name) / "hotseat-current.json"
web_server.HOTSEAT = web_server.HotSeat(save_path=SAVE_PATH, autoload=False)
web_server.HOTSEAT_SESSIONS = web_server.HotSeatSessions(
    save_dir=Path(TMP.name) / "hotseat-sessions", initial=web_server.HOTSEAT)
ONLINE_DB = Path(TMP.name) / "online.sqlite"
web_server.ONLINE = web_server.OnlineStore(db_path=ONLINE_DB,
                                           word_status=web_server.SqliteWordStatus())
web_server.RATE_LIMITER.enabled = False


def start_server():
    srv = web_server.BoundedThreadingHTTPServer(
        ("127.0.0.1", 0), web_server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


SRV, BASE = start_server()
COOKIE_JAR = CookieJar()
OPENER = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(COOKIE_JAR))


def client_call(opener, path, body=None):
    if body is None:
        req = urllib.request.Request(BASE + path)
    else:
        req = urllib.request.Request(
            BASE + path, data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
    try:
        with opener.open(req) as res:
            return json.loads(res.read()), res.status
    except urllib.error.HTTPError as e:
        return json.loads(e.read()), e.code


def call(path, body=None):
    return client_call(OPENER, path, body)


def raw_call(path):
    try:
        with OPENER.open(BASE + path) as res:
            return res.read(), res.status, res.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return e.read(), e.code, e.headers.get("Content-Type", "")


def find_legal_two_tile_move(rack):
    """Нађи легалан први потез (2 плочице преко центра) преко /api/preview."""
    letters = [t for t in rack if t != "?"]
    for i, a in enumerate(letters):
        for j, b in enumerate(letters):
            if i == j:
                continue
            placements = [{"row": 7, "col": 7, "letter": a},
                          {"row": 7, "col": 8, "letter": b}]
            res, _ = call("/api/preview", {"placements": placements})
            if res.get("ok"):
                return placements, res
    return None, None


def online_parts(url):
    q = parse_qs(urlparse(url).query)
    return q["game"][0], q["token"][0]


ONLINE_REQUESTS = itertools.count(1)


def online_call(path, game, token, body=None):
    payload = {"game": game, "token": token}
    if body:
        payload.update(body)
    if path in ("/api/online/move", "/api/online/exchange", "/api/online/pass"):
        if "revision" not in payload:
            state, status = call(
                f"/api/online/state?game={game}&token={token}")
            payload["revision"] = state.get("revision", 0) if status == 200 else 0
        payload.setdefault("requestId", f"test-request-{next(ONLINE_REQUESTS)}")
    return call(path, payload)


class PassingAI:
    def __init__(self, *args, **kwargs):
        pass

    def choose(self, game):
        return {"action": "pass"}


class RecordingTursoConnection(web_server.TursoConnection):
    """Turso contract test double backed by a local SQLite connection."""

    def __init__(self, backing):
        self.backing = backing
        self.execute_calls = []
        self.batch_calls = []

    def execute(self, sql, params=()):
        self.execute_calls.append((sql, params))
        return self.backing.execute(sql, params)

    def batch(self, statements, mode="immediate"):
        statements = list(statements)
        self.batch_calls.append((statements, mode))
        try:
            self.backing.execute(f"BEGIN {mode.upper()}")
            cursors = [self.backing.execute(sql, params)
                       for sql, params in statements]
            self.backing.commit()
            return cursors
        except Exception:
            self.backing.rollback()
            raise

    def commit(self):
        pass


class TestWebServer(unittest.TestCase):
    def setUp(self):
        self._old_create_key = os.environ.pop("RECMEC_ONLINE_CREATE_KEY", None)
        # свака тест-метода креће од свеже партије са фиксним seed-ом
        res, status = call("/api/new-game",
                           {"preset": "klasik", "playerNames": ["Ана", "Бојан"],
                            "seed": 42})
        self.assertEqual(status, 200)
        self.assertTrue(res["ok"])
        self.assertTrue(res["state"]["active"])
        self.assertEqual(res["state"]["currentIndex"], 0)
        web_server.ONLINE.con.execute("DELETE FROM daily_scores")
        web_server.ONLINE.con.commit()

    def tearDown(self):
        if self._old_create_key is None:
            os.environ.pop("RECMEC_ONLINE_CREATE_KEY", None)
        else:
            os.environ["RECMEC_ONLINE_CREATE_KEY"] = self._old_create_key

    def test_config(self):
        res, status = call("/api/config")
        self.assertEqual(status, 200)
        self.assertEqual(res["letterPoints"]["Џ"], 10)
        self.assertEqual(res["premiums"]["0,0"], "TW")
        self.assertIn("klasik", res["presets"])
        self.assertEqual(res["defaultLexiconMode"], web_server.DEFAULT_LEXICON_MODE)
        self.assertEqual(res["defaultLexiconMode"], "strict")
        self.assertEqual(list(res["lexicons"].keys()), ["strict"])
        self.assertEqual(res["lexicons"]["strict"]["label"], "strict")
        self.assertFalse(res["lexicons"]["strict"]["beta"])
        self.assertEqual(res["defaultAiDifficulty"], "normal")
        self.assertEqual(res["aiDifficulties"]["easy"]["label"], "Лак")
        self.assertEqual(res["aiDifficulties"]["normal"]["label"], "Нормалан")
        self.assertEqual(res["aiDifficulties"]["hard"]["label"], "Јак")
        self.assertEqual(res["aiDifficulties"]["expert"]["label"], "Експерт")
        for key in ("easy", "normal", "hard", "expert"):
            for field in ("name", "avatar", "description"):
                self.assertTrue(res["aiDifficulties"][key][field])
        self.assertEqual(res["aiDifficulties"]["normal"]["name"], "Лука")
        self.assertEqual(res["lexicons"]["strict"]["wordCount"],
                         web_server.STRICT_WORD_COUNT)
        self.assertTrue(res["timedGamesEnabled"])
        self.assertEqual(res["timeControls"]["quick60"]["turnSeconds"], 60)
        self.assertEqual(
            res["timeControls"]["competitive"]["minutesByPreset"],
            {"klasik": 20, "brza": 15, "blic": 10})
        self.assertEqual(res["contactEmail"], "recmec.igra@gmail.com")

    def test_optional_public_config_values(self):
        old_support = os.environ.pop("RECMEC_SUPPORT_URL", None)
        old_contact = os.environ.get("RECMEC_CONTACT_EMAIL")
        try:
            without_support, status = call("/api/config")
            self.assertEqual(status, 200)
            self.assertNotIn("supportUrl", without_support)
            os.environ["RECMEC_SUPPORT_URL"] = "https://ko-fi.com/recmec"
            os.environ["RECMEC_CONTACT_EMAIL"] = "privatnost@example.com"
            configured, status = call("/api/config")
            self.assertEqual(status, 200)
            self.assertEqual(configured["supportUrl"], "https://ko-fi.com/recmec")
            self.assertEqual(configured["contactEmail"], "privatnost@example.com")
        finally:
            if old_support is None:
                os.environ.pop("RECMEC_SUPPORT_URL", None)
            else:
                os.environ["RECMEC_SUPPORT_URL"] = old_support
            if old_contact is None:
                os.environ.pop("RECMEC_CONTACT_EMAIL", None)
            else:
                os.environ["RECMEC_CONTACT_EMAIL"] = old_contact

    def test_invalid_time_control_is_rejected(self):
        res, status = call("/api/new-game", {
            "preset": "klasik", "timeControl": "turbo30",
        })
        self.assertEqual(status, 400)
        self.assertEqual(res["code"], "BAD_TIME_CONTROL")

    def test_local_timed_game_waits_for_ready(self):
        created, status = call("/api/new-game", {
            "preset": "brza", "timeControl": "quick60", "seed": 7,
        })
        self.assertEqual(status, 200)
        self.assertEqual(created["state"]["clock"]["phase"], "waiting")
        self.assertFalse(created["state"]["canAct"])
        self.assertEqual(created["state"]["rack"], [])
        blocked, blocked_status = call("/api/pass", {})
        self.assertEqual(blocked_status, 409)
        self.assertEqual(blocked["code"], "GAME_NOT_STARTED")
        ready, ready_status = call("/api/clock/ready", {})
        self.assertEqual(ready_status, 200)
        self.assertEqual(ready["state"]["clock"]["phase"], "countdown")

    def test_unknown_frontend_route_returns_spa_404_shell(self):
        body, status, content_type = raw_call("/nepostojeca-stranica")
        self.assertEqual(status, 404)
        self.assertIn("text/html", content_type)
        self.assertIn("РЕЧМЕЧ".encode("utf-8"), body)

    def test_unknown_api_route_stays_json(self):
        body, status, content_type = raw_call("/api/nepostojeca-ruta")
        self.assertEqual(status, 404)
        self.assertIn("application/json", content_type)
        self.assertFalse(json.loads(body)["ok"])

    def test_state_shape_and_hotseat_privacy(self):
        st, _ = call("/api/state")
        self.assertTrue(st["active"])
        self.assertEqual([p["name"] for p in st["players"]], ["Ана", "Бојан"])
        self.assertEqual(len(st["rack"]), 7)          # само тренутни играч
        self.assertEqual(st["bagCount"], 102 - 14)
        self.assertEqual(st["currentIndex"], 0)
        self.assertFalse(st["over"])
        self.assertEqual(st["lexiconMode"], "strict")
        self.assertEqual(st["engineLexiconMode"], "competition")
        self.assertEqual(st["lexicon"], "strict")
        self.assertFalse(st["lexiconBeta"])

    def test_hotseat_is_isolated_between_browser_sessions(self):
        jar_a = CookieJar()
        jar_b = CookieJar()
        client_a = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar_a))
        client_b = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar_b))
        created_a, status_a = client_call(client_a, "/api/new-game", {
            "preset": "klasik", "playerNames": ["Ана А", "Бојан А"],
            "seed": 11,
        })
        created_b, status_b = client_call(client_b, "/api/new-game", {
            "preset": "klasik", "playerNames": ["Ана Б", "Бојан Б"],
            "seed": 12,
        })
        self.assertEqual(status_a, 200)
        self.assertEqual(status_b, 200)
        self.assertNotEqual(created_a["state"]["rack"], created_b["state"]["rack"])
        state_a, _ = client_call(client_a, "/api/state")
        state_b, _ = client_call(client_b, "/api/state")
        self.assertEqual([p["name"] for p in state_a["players"]],
                         ["Ана А", "Бојан А"])
        self.assertEqual([p["name"] for p in state_b["players"]],
                         ["Ана Б", "Бојан Б"])
        cookie_a = next(iter(jar_a))
        cookie_b = next(iter(jar_b))
        self.assertEqual(cookie_a.name, web_server.HOTSEAT_SESSION_COOKIE)
        self.assertNotEqual(cookie_a.value, cookie_b.value)
        self.assertIn("HttpOnly", cookie_a._rest)
        self.assertEqual(cookie_a._rest.get("SameSite"), "Lax")

    def test_rate_limiter_has_burst_and_bounded_key_storage(self):
        limiter = web_server.RequestRateLimiter(max_keys=64, enabled=True)
        self.assertTrue(limiter.allow(("route", "client"), 60, 2))
        self.assertTrue(limiter.allow(("route", "client"), 60, 2))
        self.assertFalse(limiter.allow(("route", "client"), 60, 2))
        for index in range(100):
            limiter.allow(("route", f"client-{index}"), 60, 1)
        self.assertLessEqual(len(limiter.buckets), 64)

    def test_bounded_server_rejects_request_above_worker_limit(self):
        release = threading.Event()
        all_started = threading.Event()
        started = 0
        started_lock = threading.Lock()

        class BlockingHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_GET(self):
                nonlocal started
                with started_lock:
                    started += 1
                    if started == 4:
                        all_started.set()
                release.wait(timeout=5)
                body = b"ok"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = web_server.BoundedThreadingHTTPServer(
            ("127.0.0.1", 0), BlockingHandler, max_workers=4)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        port = server.server_address[1]
        statuses = []

        def blocking_request():
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            connection.request("GET", "/")
            response = connection.getresponse()
            statuses.append(response.status)
            response.read()
            connection.close()

        workers = [threading.Thread(target=blocking_request) for _ in range(4)]
        try:
            for worker in workers:
                worker.start()
            self.assertTrue(all_started.wait(timeout=3))
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            connection.request("GET", "/")
            response = connection.getresponse()
            self.assertEqual(response.status, 503)
            self.assertEqual(json.loads(response.read())["code"], "SERVER_BUSY")
            connection.close()
        finally:
            release.set()
            for worker in workers:
                worker.join(timeout=5)
            server.shutdown()
            server.server_close()
        self.assertEqual(statuses, [200, 200, 200, 200])

    def test_state_history_returns_all_moves_and_play_words(self):
        web_server.HOTSEAT.game.history = [
            ("Ана", "play", f"РЕЧ{i}, ДАР{i}", i) for i in range(13)
        ]
        st, _ = call("/api/state")
        self.assertEqual(len(st["history"]), 13)
        self.assertEqual(st["history"][0]["words"], ["РЕЧ0", "ДАР0"])
        self.assertEqual(st["history"][-1]["words"], ["РЕЧ12", "ДАР12"])

    def test_can_start_strict_lexicon_game(self):
        res, status = call("/api/new-game",
                           {"preset": "klasik", "playerNames": ["Ана", "Бојан"],
                            "seed": 42, "lexiconMode": "strict"})
        self.assertEqual(status, 200)
        self.assertTrue(res["ok"])
        st, _ = call("/api/state")
        self.assertEqual(st["lexiconMode"], "strict")
        self.assertEqual(st["lexicon"], "strict")
        self.assertFalse(st["lexiconBeta"])
        placements = [
            {"row": 7, "col": 4 + i, "letter": ch}
            for i, ch in enumerate("МЕЛБУРН")
        ]
        res, status = call("/api/preview", {"placements": placements})
        self.assertEqual(status, 400)
        self.assertEqual(res["code"], "WORD_NOT_VALID")
        # дугме „Пријави реч” чита одбијену реч из detail поља
        self.assertTrue(res["detail"].startswith("МЕЛБУРН ("), res["detail"])

    def test_non_strict_lexicon_requests_are_forced_to_strict(self):
        for requested in ("standard", "pravi", "beta", "home", "home_beta", "v1"):
            res, status = call("/api/new-game",
                               {"preset": "klasik", "playerNames": ["Ана", "Бојан"],
                                "seed": 42, "lexiconMode": requested})
            self.assertEqual(status, 200)
            self.assertTrue(res["ok"])
            st, _ = call("/api/state")
            self.assertEqual(st["lexiconMode"], "strict", requested)
            self.assertEqual(st["engineLexiconMode"], "competition", requested)

    def test_legacy_lexicon_names_are_mapped(self):
        for legacy in ("v1", "competition", "home", "home_beta", "standard", "beta"):
            res, status = call("/api/new-game",
                               {"preset": "klasik", "playerNames": ["Ана", "Бојан"],
                                "seed": 42, "lexiconMode": legacy})
            self.assertEqual(status, 200)
            self.assertTrue(res["ok"])
            st, _ = call("/api/state")
            self.assertEqual(st["lexiconMode"], "strict")

    def test_presets_change_bag(self):
        for preset, expected in (("brza", 82 - 14), ("blic", 62 - 14)):
            call("/api/new-game", {"preset": preset, "seed": 1})
            st, _ = call("/api/state")
            self.assertEqual(st["bagCount"], expected, preset)

    def test_illegal_move_rejected_without_penalty(self):
        st, _ = call("/api/state")
        missing = next(ch for ch in "АБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШ"
                       if ch not in st["rack"])
        res, status = call("/api/move", {"placements": [
            {"row": 7, "col": 7, "letter": missing},
            {"row": 7, "col": 8, "letter": missing}]})
        self.assertEqual(status, 400)
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "TILE_NOT_ON_RACK")
        self.assertTrue(res["message"])               # српска порука за играча
        st2, _ = call("/api/state")
        self.assertEqual(st2["currentIndex"], 0)      # casual: нема казне

    def test_first_move_must_cover_center(self):
        st, _ = call("/api/state")
        a, b = st["rack"][0], st["rack"][1]
        res, status = call("/api/move", {"placements": [
            {"row": 0, "col": 0, "letter": a}, {"row": 0, "col": 1, "letter": b}]})
        self.assertEqual(status, 400)
        self.assertEqual(res["code"],
                         "FIRST_MOVE_CENTER" if a != "?" and b != "?" else res["code"])

    def test_invalid_word_message_is_user_friendly(self):
        placements = [
            {"row": 7, "col": 5, "letter": "Г"},
            {"row": 7, "col": 6, "letter": "А"},
            {"row": 7, "col": 7, "letter": "А"},
            {"row": 7, "col": 8, "letter": "Р"},
            {"row": 7, "col": 9, "letter": "Т"},
        ]
        res, status = call("/api/preview", {"placements": placements})
        self.assertEqual(status, 400)
        self.assertEqual(res["code"], "WORD_NOT_VALID")
        self.assertIn("ГААРТ", res["message"])
        self.assertNotIn("NOT_IN_LEXICON", res["message"])

    def test_review_word_message_is_user_friendly(self):
        err = web_server.MoveError("WORD_NOT_VALID", "СЕКТ (review)")
        msg = web_server.friendly_error_message(err)
        self.assertIn("СЕКТ", msg)
        self.assertIn("означена за ревизију", msg)
        self.assertNotIn("REVIEW_REQUIRED", msg)

    def test_legal_move_flow(self):
        placements = preview = None
        for seed in range(1, 30):   # неки сталци немају двословну реч — то је ок
            call("/api/new-game", {"preset": "klasik",
                                   "playerNames": ["Ана", "Бојан"], "seed": seed})
            st, _ = call("/api/state")
            placements, preview = find_legal_two_tile_move(st["rack"])
            if placements:
                break
        self.assertIsNotNone(placements, "ниједан seed 1–29 нема двословни потез?")
        res, status = call("/api/move", {"placements": placements})
        self.assertEqual(status, 200)
        self.assertTrue(res["ok"])
        self.assertEqual(res["score"], preview["score"])
        self.assertEqual(res["state"]["currentIndex"], 1)
        self.assertEqual(res["state"]["lastMove"]["score"], res["score"])
        st2, _ = call("/api/state")
        self.assertEqual(st2["currentIndex"], 1)      # ред другог играча
        self.assertEqual(st2["players"][0]["score"], res["score"])
        self.assertEqual(len(st2["rack"]), 7)          # сталак другог играча
        placed = sum(1 for row in st2["board"] for c in row if c)
        self.assertEqual(placed, 2)
        self.assertEqual(st2["lastMove"]["score"], res["score"])
        self.assertEqual(st2["lastMove"]["cells"],
                         [[p["row"], p["col"]] for p in placements])

    def test_exchange_and_pass(self):
        st, _ = call("/api/state")
        res, status = call("/api/exchange", {"tiles": st["rack"][:3]})
        self.assertEqual(status, 200)
        self.assertEqual(res["state"]["currentIndex"], 1)
        st2, _ = call("/api/state")
        self.assertEqual(st2["currentIndex"], 1)
        self.assertEqual(st2["bagCount"], 102 - 14)   # нето непромењено
        res, status = call("/api/pass", {})
        self.assertEqual(status, 200)
        self.assertEqual(res["state"]["currentIndex"], 0)
        self.assertEqual(res["state"]["scorelessStreak"], 2)
        st3, _ = call("/api/state")
        self.assertEqual(st3["currentIndex"], 0)
        self.assertEqual(st3["scorelessStreak"], 2)

    def test_ai_mode_plays_after_human_move(self):
        old_ai = web_server.MediumAI
        web_server.MediumAI = PassingAI
        try:
            placements = None
            for seed in range(1, 30):
                call("/api/new-game", {"preset": "klasik",
                                       "playerNames": ["Ана", "AI"],
                                       "seed": seed, "vsAi": True})
                st, _ = call("/api/state")
                placements, _ = find_legal_two_tile_move(st["rack"])
                if placements:
                    break
            self.assertIsNotNone(placements)
            res, status = call("/api/move", {"placements": placements})
            self.assertEqual(status, 200)
            self.assertTrue(res["ok"])
            st, _ = call("/api/state")
            self.assertEqual(st["mode"], "ai")
            self.assertEqual(st["aiDifficulty"], "normal")
            self.assertEqual(st["aiDifficultyLabel"], "Нормалан")
            self.assertEqual(st["currentIndex"], 0)
            self.assertTrue(st["lastMove"]["ai"])
            self.assertTrue(st["lastMove"]["pass"])
        finally:
            web_server.MediumAI = old_ai

    def test_autosave_restores_after_hotseat_recreate(self):
        placements = None
        for seed in range(1, 30):
            call("/api/new-game", {"preset": "klasik",
                                   "playerNames": ["Ана", "Бојан"], "seed": seed})
            st, _ = call("/api/state")
            placements, _ = find_legal_two_tile_move(st["rack"])
            if placements:
                break
        self.assertIsNotNone(placements)
        res, status = call("/api/move", {"placements": placements})
        self.assertEqual(status, 200)
        st, _ = call("/api/state")
        res, status = call("/api/exchange", {"tiles": st["rack"][:2]})
        self.assertEqual(status, 200)
        res, status = call("/api/pass", {})
        self.assertEqual(status, 200)
        before, _ = call("/api/state")

        web_server.HOTSEAT = web_server.HotSeat(save_path=SAVE_PATH, autoload=True)
        session_id = next(cookie.value for cookie in COOKIE_JAR
                          if cookie.name == web_server.HOTSEAT_SESSION_COOKIE)
        web_server.HOTSEAT_SESSIONS.replace_for_testing(
            session_id, web_server.HOTSEAT)
        after, _ = call("/api/state")
        self.assertEqual(after["active"], before["active"])
        self.assertEqual(after["currentIndex"], before["currentIndex"])
        self.assertEqual(after["bagCount"], before["bagCount"])
        self.assertEqual(after["scorelessStreak"], before["scorelessStreak"])
        self.assertEqual(after["players"], before["players"])
        self.assertEqual(after["board"], before["board"])
        self.assertEqual(after["history"], before["history"])
        self.assertEqual(after["lastMove"], before["lastMove"])

    def test_ai_difficulty_is_saved_and_restored(self):
        old_ai = web_server.MediumAI
        web_server.MediumAI = PassingAI
        try:
            res, status = call("/api/new-game",
                               {"preset": "klasik",
                                "playerNames": ["Ана", "AI"],
                                "seed": 42, "vsAi": True,
                                "aiDifficulty": "easy"})
            self.assertEqual(status, 200)
            self.assertTrue(res["ok"])
            before, _ = call("/api/state")
            self.assertEqual(before["aiDifficulty"], "easy")
            self.assertEqual(before["aiDifficultyLabel"], "Лак")
            bot = web_server.AI_DIFFICULTIES["easy"]
            self.assertEqual(before["aiBotName"], bot["name"])
            self.assertEqual(before["aiBotAvatar"], bot["avatar"])
            self.assertEqual(before["players"][1]["name"], bot["name"])

            web_server.HOTSEAT = web_server.HotSeat(save_path=SAVE_PATH,
                                                    autoload=True)
            session_id = next(cookie.value for cookie in COOKIE_JAR
                              if cookie.name == web_server.HOTSEAT_SESSION_COOKIE)
            web_server.HOTSEAT_SESSIONS.replace_for_testing(
                session_id, web_server.HOTSEAT)
            after, _ = call("/api/state")
            self.assertEqual(after["aiDifficulty"], "easy")
            self.assertEqual(after["aiDifficultyLabel"], "Лак")
            self.assertEqual(after["aiBotName"], bot["name"])
            self.assertEqual(after["players"][1]["name"], bot["name"])
        finally:
            web_server.MediumAI = old_ai

    def test_ai_action_recovers_from_saved_local_game(self):
        old_ai = web_server.MediumAI
        web_server.MediumAI = PassingAI
        try:
            res, status = call("/api/new-game",
                               {"preset": "klasik",
                                "playerNames": ["Ана", "AI"],
                                "seed": 42, "vsAi": True,
                                "aiDifficulty": "hard"})
            self.assertEqual(status, 200)
            self.assertTrue(res["ok"])

            web_server.HOTSEAT.game = None
            web_server.HOTSEAT.ai_enabled = False
            web_server.HOTSEAT.ai = None
            web_server.HOTSEAT.last_move = None

            res, status = call("/api/pass", {})
            self.assertEqual(status, 200)
            self.assertTrue(res["ok"])
            st, _ = call("/api/state")
            self.assertTrue(st["active"])
            self.assertEqual(st["mode"], "ai")
            self.assertEqual(st["aiDifficulty"], "hard")
            self.assertEqual(st["currentIndex"], 0)
            self.assertTrue(st["lastMove"]["ai"])
            self.assertTrue(st["lastMove"]["pass"])
        finally:
            web_server.MediumAI = old_ai

    def test_unknown_ai_difficulty_defaults_to_normal(self):
        old_ai = web_server.MediumAI
        web_server.MediumAI = PassingAI
        try:
            res, status = call("/api/new-game",
                               {"preset": "klasik",
                                "playerNames": ["Ана", "AI"],
                                "seed": 42, "vsAi": True,
                                "aiDifficulty": "nemoguce"})
            self.assertEqual(status, 200)
            self.assertTrue(res["ok"])
            st, _ = call("/api/state")
            self.assertEqual(st["aiDifficulty"], "normal")
            self.assertEqual(st["aiDifficultyLabel"], "Нормалан")
        finally:
            web_server.MediumAI = old_ai

    def test_corrupt_save_starts_without_active_game(self):
        bad_path = Path(TMP.name) / "broken-save.json"
        bad_path.write_text("{ није JSON", encoding="utf-8")
        seat = web_server.HotSeat(save_path=bad_path, autoload=True)
        self.assertEqual(seat.state(), {"active": False})

    def test_online_new_game_returns_private_links(self):
        res, status = call("/api/online/new-game",
                           {"preset": "klasik", "playerNames": ["Ана", "Бојан"],
                            "seed": 42, "lexiconMode": "strict"})
        self.assertEqual(status, 200)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["links"]), 2)
        game0, token0 = online_parts(res["links"][0])
        game1, token1 = online_parts(res["links"][1])
        self.assertEqual(game0, game1)
        self.assertNotEqual(token0, token1)
        st, _ = call(f"/api/online/state?game={game0}&token={token0}")
        self.assertEqual(st["lexiconMode"], "strict")

    def test_online_new_game_can_require_creator_key(self):
        old_key = os.environ.get("RECMEC_ONLINE_CREATE_KEY")
        os.environ["RECMEC_ONLINE_CREATE_KEY"] = "tajni-kod"
        try:
            cfg, _ = call("/api/config")
            self.assertTrue(cfg["onlineCreateProtected"])
            res, status = call("/api/online/new-game",
                               {"preset": "klasik", "playerNames": ["Ана", "Бојан"]})
            self.assertEqual(status, 403)
            self.assertEqual(res["code"], "CREATE_FORBIDDEN")
            res, status = call("/api/online/new-game",
                               {"preset": "klasik", "playerNames": ["Ана", "Бојан"],
                                "createKey": "pogresno"})
            self.assertEqual(status, 403)
            self.assertEqual(res["code"], "CREATE_FORBIDDEN")
            res, status = call("/api/online/new-game",
                               {"preset": "klasik", "playerNames": ["Ана", "Бојан"],
                                "createKey": "tajni-kod"})
            self.assertEqual(status, 200)
            self.assertTrue(res["ok"])
        finally:
            if old_key is None:
                os.environ.pop("RECMEC_ONLINE_CREATE_KEY", None)
            else:
                os.environ["RECMEC_ONLINE_CREATE_KEY"] = old_key

    def test_online_admin_games_requires_configured_creator_key(self):
        os.environ.pop("RECMEC_ONLINE_CREATE_KEY", None)
        res, status = call("/api/online/admin/games", {"createKey": "tajni-kod"})
        self.assertEqual(status, 403)
        self.assertEqual(res["code"], "CREATE_FORBIDDEN")

    def test_online_admin_games_requires_correct_creator_key(self):
        os.environ["RECMEC_ONLINE_CREATE_KEY"] = "tajni-kod"
        res, status = call("/api/online/admin/games", {"createKey": "pogresno"})
        self.assertEqual(status, 403)
        self.assertEqual(res["code"], "CREATE_FORBIDDEN")

    def test_online_admin_games_returns_active_links_only(self):
        os.environ["RECMEC_ONLINE_CREATE_KEY"] = "tajni-kod"
        active, status = call("/api/online/new-game",
                              {"preset": "klasik",
                               "playerNames": ["Ана", "Бојан"],
                               "seed": 42,
                               "createKey": "tajni-kod",
                               "lexiconMode": "strict"})
        self.assertEqual(status, 200)
        active_game, active_token0 = online_parts(active["links"][0])
        _, active_token1 = online_parts(active["links"][1])

        finished, status = call("/api/online/new-game",
                                {"preset": "klasik",
                                 "playerNames": ["Вера", "Горан"],
                                 "seed": 43,
                                 "createKey": "tajni-kod"})
        self.assertEqual(status, 200)
        finished_game, finished_token0 = online_parts(finished["links"][0])
        _, finished_token1 = online_parts(finished["links"][1])
        for token in [finished_token0, finished_token1] * 3:
            res, status = online_call("/api/online/pass", finished_game, token)
            self.assertEqual(status, 200)
            self.assertTrue(res["ok"])

        admin, status = call("/api/online/admin/games", {"createKey": "tajni-kod"})
        self.assertEqual(status, 200)
        self.assertTrue(admin["ok"])
        games = {game["gameId"]: game for game in admin["games"]}
        self.assertIn(active_game, games)
        self.assertNotIn(finished_game, games)

        item = games[active_game]
        self.assertEqual(item["preset"], "klasik")
        self.assertEqual(item["lexiconMode"], "strict")
        self.assertEqual([p["name"] for p in item["players"]], ["Ана", "Бојан"])
        self.assertEqual(len(item["links"]), 2)
        self.assertEqual(item["links"][0]["token"], active_token0)
        self.assertEqual(item["links"][1]["token"], active_token1)
        linked_game0, linked_token0 = online_parts(item["links"][0]["url"])
        linked_game1, linked_token1 = online_parts(item["links"][1]["url"])
        self.assertEqual(linked_game0, active_game)
        self.assertEqual(linked_game1, active_game)
        self.assertNotEqual(linked_token0, linked_token1)
        st0, status0 = call(f"/api/online/state?game={linked_game0}&token={linked_token0}")
        st1, status1 = call(f"/api/online/state?game={linked_game1}&token={linked_token1}")
        self.assertEqual(status0, 200)
        self.assertEqual(status1, 200)
        self.assertEqual(st0["yourIndex"], 0)
        self.assertEqual(st1["yourIndex"], 1)

    def test_report_word_is_stored(self):
        res, status = call("/api/report-word",
                           {"word": "југ", "kind": "wrongly_rejected",
                            "lexiconMode": "strict", "gameId": "g1",
                            "playerName": "Ана", "note": "основна реч"})
        self.assertEqual(status, 200)
        self.assertTrue(res["ok"])
        reports = web_server.ONLINE.word_reports()
        stored = [r for r in reports if r["word"] == "ЈУГ"]
        self.assertTrue(stored)
        self.assertEqual(stored[0]["kind"], "wrongly_rejected")
        self.assertEqual(stored[0]["lexiconMode"], "strict")
        self.assertEqual(stored[0]["playerName"], "Ана")
        self.assertEqual(stored[0]["note"], "основна реч")

    def test_report_word_rejects_junk(self):
        for bad in [{"word": "X1", "kind": "wrongly_rejected"},
                    {"word": "А", "kind": "wrongly_rejected"},
                    {"word": "ЈУГ", "kind": "nesto"},
                    {"word": "", "kind": "wrongly_accepted"},
                    {"word": "PACMAN", "kind": "wrongly_accepted"}]:
            res, status = call("/api/report-word", bad)
            self.assertEqual(status, 400, bad)
            self.assertEqual(res["code"], "BAD_WORD_REPORT", bad)

    def test_report_word_admin_listing_requires_key(self):
        os.environ["RECMEC_ONLINE_CREATE_KEY"] = "tajni-kod"
        res, status = call("/api/online/admin/word-reports",
                           {"createKey": "pogresno"})
        self.assertEqual(status, 403)
        self.assertEqual(res["code"], "CREATE_FORBIDDEN")
        res, status = call("/api/report-word",
                           {"word": "рак", "kind": "wrongly_rejected"})
        self.assertEqual(status, 200)
        res, status = call("/api/online/admin/word-reports",
                           {"createKey": "tajni-kod"})
        self.assertEqual(status, 200)
        self.assertTrue(res["ok"])
        self.assertIn("РАК", [r["word"] for r in res["reports"]])

    def test_online_rack_privacy_and_turn_enforcement(self):
        res, _ = call("/api/online/new-game",
                      {"preset": "klasik", "playerNames": ["Ана", "Бојан"],
                       "seed": 42})
        game, token0 = online_parts(res["links"][0])
        _, token1 = online_parts(res["links"][1])
        st0, status0 = call(f"/api/online/state?game={game}&token={token0}")
        st1, status1 = call(f"/api/online/state?game={game}&token={token1}")
        self.assertEqual(status0, 200)
        self.assertEqual(status1, 200)
        self.assertEqual(st0["yourIndex"], 0)
        self.assertEqual(st1["yourIndex"], 1)
        self.assertTrue(st0["canAct"])
        self.assertFalse(st1["canAct"])
        self.assertEqual(len(st0["rack"]), 7)
        self.assertEqual(len(st1["rack"]), 7)
        self.assertNotEqual(st0["rack"], st1["rack"])
        unchanged, unchanged_status = call(
            f"/api/online/state?game={game}&token={token0}&since={st0['revision']}")
        self.assertEqual(unchanged_status, 200)
        self.assertTrue(unchanged["unchanged"])
        self.assertEqual(set(unchanged), {
            "active", "unchanged", "revision", "clock", "timeControl",
        })
        self.assertIsNone(unchanged["clock"])
        res, status = online_call("/api/online/pass", game, token1)
        self.assertEqual(status, 409)
        self.assertEqual(res["code"], "NOT_YOUR_TURN")
        res, status = online_call("/api/online/pass", game, "bad-token")
        self.assertEqual(status, 403)
        self.assertEqual(res["code"], "BAD_TOKEN")

    def test_online_quick_clock_ready_and_timeout(self):
        created, status = call("/api/online/new-game", {
            "preset": "klasik", "playerNames": ["Ана", "Бојан"],
            "timeControl": "quick60", "seed": 42,
        })
        self.assertEqual(status, 200)
        game, token0 = online_parts(created["links"][0])
        _, token1 = online_parts(created["links"][1])
        initial, _ = call(f"/api/online/state?game={game}&token={token0}")
        self.assertEqual(initial["clock"]["phase"], "waiting")
        self.assertEqual(initial["rack"], [])
        first, _ = online_call("/api/online/ready", game, token0)
        self.assertEqual(first["state"]["clock"]["ready"], [True, False])
        second, _ = online_call("/api/online/ready", game, token1)
        self.assertEqual(second["state"]["clock"]["phase"], "countdown")
        stored = web_server.ONLINE.con.execute(
            "SELECT state FROM game_clocks WHERE game_id = ?", (game,)).fetchone()
        clock = json.loads(stored[0])
        clock["startsAtMs"] = web_server.now_ms() - 1
        web_server.ONLINE.con.execute(
            "UPDATE game_clocks SET state = ? WHERE game_id = ?",
            (json.dumps(clock), game))
        web_server.ONLINE.con.commit()
        started, _ = call(
            f"/api/online/state?game={game}&token={token0}&since={second['state']['revision']}")
        self.assertNotIn("unchanged", started)
        self.assertEqual(started["clock"]["phase"], "running")
        self.assertTrue(started["canAct"])
        self.assertEqual(len(started["rack"]), 7)
        stored = web_server.ONLINE.con.execute(
            "SELECT state FROM game_clocks WHERE game_id = ?", (game,)).fetchone()
        clock = json.loads(stored[0])
        clock["phase"] = "running"
        clock["activePlayerIndex"] = 0
        clock["turnStartedAtMs"] = web_server.now_ms() - 60_001
        web_server.ONLINE.con.execute(
            "UPDATE game_clocks SET state = ? WHERE game_id = ?",
            (json.dumps(clock), game))
        web_server.ONLINE.con.commit()
        after, after_status = call(
            f"/api/online/state?game={game}&token={token0}")
        self.assertEqual(after_status, 200)
        self.assertEqual(after["currentIndex"], 1)
        self.assertEqual(after["clock"]["players"][0]["timeouts"], 1)
        self.assertEqual(after["history"][-1]["action"], "timeout")
        self.assertTrue(after["lastMove"]["timeout"])

    def test_online_action_before_countdown_is_blocked(self):
        created, _ = call("/api/online/new-game", {
            "preset": "klasik", "timeControl": "competitive", "seed": 2,
        })
        game, token0 = online_parts(created["links"][0])
        blocked, status = online_call("/api/online/pass", game, token0)
        self.assertEqual(status, 409)
        self.assertEqual(blocked["code"], "GAME_NOT_STARTED")

    def test_online_third_timeout_records_forced_winner(self):
        created, _ = call("/api/online/new-game", {
            "preset": "klasik", "playerNames": ["Ана", "Бојан"],
            "timeControl": "quick60", "seed": 8,
        })
        game, token0 = online_parts(created["links"][0])
        stored = web_server.ONLINE.con.execute(
            "SELECT state FROM game_clocks WHERE game_id = ?", (game,)).fetchone()
        clock = json.loads(stored[0])
        clock.update({
            "phase": "running", "ready": [True, True],
            "activePlayerIndex": 0,
            "turnStartedAtMs": web_server.now_ms() - 60_001,
            "timeouts": [2, 0],
        })
        web_server.ONLINE.con.execute(
            "UPDATE game_clocks SET state = ? WHERE game_id = ?",
            (json.dumps(clock), game))
        web_server.ONLINE.con.commit()
        ended, status = call(
            f"/api/online/state?game={game}&token={token0}")
        self.assertEqual(status, 200)
        self.assertTrue(ended["over"])
        self.assertEqual(ended["winnerIndex"], 1)
        self.assertEqual(ended["endReason"], "quick_timeout_forfeit")
        completed = web_server.ONLINE.con.execute(
            "SELECT winner_name, time_control, end_reason FROM completed_games "
            "WHERE game_id = ?", (game,)).fetchone()
        self.assertEqual(completed, (
            "Бојан", "quick60", "quick_timeout_forfeit"))

    def test_online_action_requires_revision_and_idempotency_key(self):
        created, _ = call("/api/online/new-game",
                          {"preset": "klasik", "seed": 42})
        game, token0 = online_parts(created["links"][0])
        res, status = call("/api/online/pass", {
            "game": game, "token": token0,
        })
        self.assertEqual(status, 400)
        self.assertEqual(res["code"], "BAD_ACTION_REQUEST")

    def test_duplicate_online_action_returns_saved_response_once(self):
        created, _ = call("/api/online/new-game",
                          {"preset": "klasik", "seed": 42})
        game, token0 = online_parts(created["links"][0])
        state, _ = call(f"/api/online/state?game={game}&token={token0}")
        payload = {"revision": state["revision"],
                   "requestId": "duplicate-request-0001"}
        first, first_status = online_call(
            "/api/online/pass", game, token0, payload)
        second, second_status = online_call(
            "/api/online/pass", game, token0, payload)
        self.assertEqual(first_status, 200)
        self.assertEqual(second_status, 200)
        self.assertEqual(second, first)
        row = web_server.ONLINE.con.execute(
            "SELECT revision FROM games WHERE id = ?", (game,)).fetchone()
        events = web_server.ONLINE.con.execute(
            "SELECT COUNT(*) FROM game_events WHERE game_id = ?", (game,)).fetchone()
        requests = web_server.ONLINE.con.execute(
            "SELECT COUNT(*) FROM online_requests WHERE game_id = ?", (game,)).fetchone()
        self.assertEqual(row[0], state["revision"] + 1)
        self.assertEqual(events[0], 1)
        self.assertEqual(requests[0], 1)

    def test_stale_online_revision_is_rejected_without_writes(self):
        created, _ = call("/api/online/new-game",
                          {"preset": "klasik", "seed": 42})
        game, token0 = online_parts(created["links"][0])
        state, _ = call(f"/api/online/state?game={game}&token={token0}")
        first, status = online_call(
            "/api/online/pass", game, token0,
            {"revision": state["revision"], "requestId": "stale-first-0001"})
        self.assertEqual(status, 200)
        stale, stale_status = online_call(
            "/api/online/pass", game, token0,
            {"revision": state["revision"], "requestId": "stale-second-0002"})
        self.assertEqual(stale_status, 409)
        self.assertEqual(stale["code"], "STALE_REVISION")
        events = web_server.ONLINE.con.execute(
            "SELECT COUNT(*) FROM game_events WHERE game_id = ?", (game,)).fetchone()
        self.assertEqual(events[0], 1)
        self.assertEqual(first["state"]["revision"], state["revision"] + 1)

    def test_parallel_duplicate_cold_submission_commits_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "parallel.sqlite"
            first_store = web_server.OnlineStore(
                db_path=db, word_status=web_server.SqliteWordStatus())
            second_store = web_server.OnlineStore(
                db_path=db, word_status=web_server.SqliteWordStatus())
            created = first_store.create_game(seed=42)
            game = created["gameId"]
            token = created["tokens"][0]
            barrier = threading.Barrier(2)
            for store in (first_store, second_store):
                original = store._execute_transaction

                def synchronized(statements, execute=original):
                    barrier.wait(timeout=5)
                    return execute(statements)

                store._execute_transaction = synchronized
            results = []
            errors = []

            def submit(store):
                try:
                    results.append(store.pass_turn(
                        game, token, 0, "parallel-duplicate-0001"))
                except Exception as err:  # pragma: no cover - assertion below
                    errors.append(err)

            threads = [threading.Thread(target=submit, args=(store,))
                       for store in (first_store, second_store)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=10)
            self.assertFalse(errors)
            self.assertEqual(len(results), 2)
            self.assertEqual(results[0], results[1])
            row = first_store.con.execute(
                "SELECT revision FROM games WHERE id = ?", (game,)).fetchone()
            events = first_store.con.execute(
                "SELECT COUNT(*) FROM game_events WHERE game_id = ?",
                (game,)).fetchone()
            self.assertEqual(row[0], 1)
            self.assertEqual(events[0], 1)

    def test_parallel_cold_timeout_resolution_commits_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "parallel-clock.sqlite"
            first_store = web_server.OnlineStore(
                db_path=db, word_status=web_server.SqliteWordStatus())
            second_store = web_server.OnlineStore(
                db_path=db, word_status=web_server.SqliteWordStatus())
            created = first_store.create_game(seed=42, time_control="quick60")
            game = created["gameId"]
            token = created["tokens"][0]
            stored = first_store.con.execute(
                "SELECT state FROM game_clocks WHERE game_id = ?", (game,)).fetchone()
            clock = json.loads(stored[0])
            clock.update({
                "phase": "running",
                "ready": [True, True],
                "activePlayerIndex": 0,
                "turnStartedAtMs": web_server.now_ms() - 60_001,
            })
            first_store.con.execute(
                "UPDATE game_clocks SET state = ? WHERE game_id = ?",
                (json.dumps(clock), game))
            first_store.con.commit()
            barrier = threading.Barrier(2)
            for store in (first_store, second_store):
                original = store._execute_transaction

                def synchronized(statements, execute=original):
                    barrier.wait(timeout=5)
                    return execute(statements)

                store._execute_transaction = synchronized
            results = []
            errors = []

            def resolve(store):
                try:
                    results.append(store.state(game, token))
                except Exception as err:  # pragma: no cover - assertion below
                    errors.append(err)

            threads = [threading.Thread(target=resolve, args=(store,))
                       for store in (first_store, second_store)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=10)
            self.assertFalse(errors)
            self.assertEqual(len(results), 2)
            row = first_store.con.execute(
                "SELECT revision, snapshot FROM games WHERE id = ?", (game,)).fetchone()
            events = first_store.con.execute(
                "SELECT COUNT(*) FROM game_events WHERE game_id = ? AND action = 'timeout'",
                (game,)).fetchone()
            self.assertEqual(row[0], 1)
            self.assertEqual(json.loads(row[1])["turnIndex"], 1)
            self.assertEqual(events[0], 1)

    def test_sqlite_action_transaction_rolls_back_at_failure_boundary(self):
        valid = [
            ("INSERT INTO word_reports "
             "(word, kind, created_at) VALUES (?, ?, ?)",
             ("ТЕСТ", "wrongly_rejected", 1.0)),
            ("INSERT INTO word_reports "
             "(word, kind, created_at) VALUES (?, ?, ?)",
             ("ПРОБА", "wrongly_accepted", 2.0)),
        ]
        for failure_boundary in range(len(valid) + 1):
            with self.subTest(failure_boundary=failure_boundary), \
                    tempfile.TemporaryDirectory() as tmp:
                store = web_server.OnlineStore(
                    db_path=Path(tmp) / "rollback.sqlite",
                    word_status=web_server.SqliteWordStatus())
                statements = list(valid)
                statements.insert(
                    failure_boundary,
                    ("INSERT INTO table_that_does_not_exist VALUES (1)", ()))
                with self.assertRaises(sqlite3.OperationalError):
                    store._execute_transaction(statements)
                count = store.con.execute(
                    "SELECT COUNT(*) FROM word_reports").fetchone()[0]
                self.assertEqual(count, 0)

    def test_create_game_is_atomic_when_player_insert_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = web_server.OnlineStore(
                db_path=Path(tmp) / "create-rollback.sqlite",
                word_status=web_server.SqliteWordStatus())
            execute_transaction = store._execute_transaction

            def fail_after_game_insert(statements):
                statements = list(statements)
                statements.insert(
                    1, ("INSERT INTO table_that_does_not_exist VALUES (1)", ()))
                return execute_transaction(statements)

            store._execute_transaction = fail_after_game_insert
            with self.assertRaises(sqlite3.OperationalError):
                store.create_game(seed=42)
            game_count = store.con.execute(
                "SELECT COUNT(*) FROM games").fetchone()[0]
            player_count = store.con.execute(
                "SELECT COUNT(*) FROM game_players").fetchone()[0]
            self.assertEqual(game_count, 0)
            self.assertEqual(player_count, 0)

    def test_turso_create_and_action_each_use_minimal_remote_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = web_server.OnlineStore(
                db_path=Path(tmp) / "remote-calls.sqlite",
                word_status=web_server.SqliteWordStatus())
            backing = store.con
            remote = RecordingTursoConnection(backing)
            store.con = remote

            created = store.create_game(seed=42)
            self.assertEqual(len(remote.execute_calls), 0)
            self.assertEqual(len(remote.batch_calls), 1)
            self.assertEqual(remote.batch_calls[0][1], "immediate")
            self.assertEqual(len(remote.batch_calls[0][0]), 3)
            game_count = backing.execute(
                "SELECT COUNT(*) FROM games").fetchone()[0]
            player_count = backing.execute(
                "SELECT COUNT(*) FROM game_players").fetchone()[0]
            self.assertEqual(game_count, 1)
            self.assertEqual(player_count, 2)

            remote.execute_calls.clear()
            remote.batch_calls.clear()
            result = store.pass_turn(
                created["gameId"], created["tokens"][0], 0,
                "remote-roundtrip-0001")
            self.assertTrue(result["ok"])
            self.assertEqual(len(remote.execute_calls), 1)
            self.assertIn(
                "LEFT JOIN online_requests", remote.execute_calls[0][0])
            self.assertEqual(len(remote.batch_calls), 1)

    def test_online_move_is_visible_to_other_player_and_restored(self):
        created, _ = call("/api/online/new-game",
                          {"preset": "klasik", "playerNames": ["Ана", "Бојан"]})
        game, token0 = online_parts(created["links"][0])
        _, token1 = online_parts(created["links"][1])
        placements = None
        for seed in range(1, 30):
            created, _ = call("/api/online/new-game",
                              {"preset": "klasik",
                               "playerNames": ["Ана", "Бојан"], "seed": seed})
            game, token0 = online_parts(created["links"][0])
            _, token1 = online_parts(created["links"][1])
            st0, _ = call(f"/api/online/state?game={game}&token={token0}")
            letters = [t for t in st0["rack"] if t != "?"]
            for i, a in enumerate(letters):
                for j, b in enumerate(letters):
                    if i == j:
                        continue
                    cand = [{"row": 7, "col": 7, "letter": a},
                            {"row": 7, "col": 8, "letter": b}]
                    prev, _ = online_call("/api/online/preview", game, token0,
                                          {"placements": cand})
                    if prev.get("ok"):
                        placements = cand
                        break
                if placements:
                    break
            if placements:
                break
        self.assertIsNotNone(placements)
        res, status = online_call("/api/online/move", game, token0,
                                  {"placements": placements})
        self.assertEqual(status, 200)
        self.assertTrue(res["ok"])
        self.assertEqual(res["state"]["yourIndex"], 0)
        self.assertEqual(res["state"]["currentIndex"], 1)
        self.assertFalse(res["state"]["canAct"])
        self.assertEqual(res["state"]["lastMove"]["cells"],
                         [[p["row"], p["col"]] for p in placements])
        st1, _ = call(
            f"/api/online/state?game={game}&token={token1}&since={st0['revision']}")
        self.assertNotIn("unchanged", st1)
        self.assertEqual(st1["currentIndex"], 1)
        self.assertTrue(st1["canAct"])
        self.assertEqual(st1["lastMove"]["cells"],
                         [[p["row"], p["col"]] for p in placements])

        restored = web_server.OnlineStore(db_path=ONLINE_DB,
                                          word_status=web_server.SqliteWordStatus())
        old_store = web_server.ONLINE
        try:
            web_server.ONLINE = restored
            after, _ = call(f"/api/online/state?game={game}&token={token1}")
            self.assertEqual(after["board"], st1["board"])
            self.assertEqual(after["lastMove"], st1["lastMove"])
            self.assertEqual(after["players"], st1["players"])
        finally:
            web_server.ONLINE = old_store

    def test_player_active_games_history_and_leaderboard_hide_tokens(self):
        created, status = call("/api/online/new-game",
                               {"preset": "klasik",
                                "playerNames": ["Ана", "Бојан"],
                                "playerIds": ["ana-local", "bojan-local"],
                                "displayNames": ["Ана", "Бојан"],
                                "seed": 42})
        self.assertEqual(status, 200)
        game, token0 = online_parts(created["links"][0])
        _, token1 = online_parts(created["links"][1])

        active, status = call("/api/player/active-games",
                              {"playerId": "ana-local", "displayName": "Ана",
                               "games": [{"gameId": game, "token": token0},
                                         {"gameId": game, "token": "bad"}]})
        self.assertEqual(status, 200)
        self.assertTrue(active["ok"])
        self.assertEqual(len(active["activeGames"]), 1)
        self.assertEqual(active["activeGames"][0]["gameId"], game)
        player_auth = active["playerAuth"]
        self.assertGreaterEqual(len(player_auth), 32)
        self.assertNotIn("token", json.dumps(active, ensure_ascii=False).lower())

        wrong_player, wrong_status = call("/api/player/active-games", {
            "playerId": "ana-local", "playerAuth": "wrong-secret",
            "displayName": "Бојан",
            "games": [{"gameId": game, "token": token1}],
        })
        self.assertEqual(wrong_status, 200)
        self.assertNotIn("playerAuth", wrong_player)

        denied, denied_status = call(
            "/api/player/history",
            {"playerId": "ana-local", "playerAuth": "wrong-secret"})
        self.assertEqual(denied_status, 403)
        self.assertEqual(denied["code"], "BAD_PLAYER_AUTH")

        for token in [token0, token1] * 3:
            res, status = online_call("/api/online/pass", game, token)
            self.assertEqual(status, 200)
            self.assertTrue(res["ok"])

        history, status = call(
            "/api/player/history",
            {"playerId": "ana-local", "playerAuth": player_auth})
        self.assertEqual(status, 200)
        self.assertTrue(history["ok"])
        matching = [item for item in history["games"] if item["gameId"] == game]
        self.assertEqual(len(matching), 1)
        self.assertIn(matching[0]["result"], {"win", "loss", "tie"})

        history_again, _ = call(
            "/api/player/history",
            {"playerId": "ana-local", "playerAuth": player_auth})
        matching_again = [item for item in history_again["games"] if item["gameId"] == game]
        self.assertEqual(len(matching_again), 1)

        leaderboard, status = call("/api/leaderboard")
        self.assertEqual(status, 200)
        self.assertTrue(leaderboard["ok"])
        dumped = json.dumps(leaderboard, ensure_ascii=False)
        self.assertIn("highestScore", leaderboard["records"])
        self.assertNotIn(token0, dumped)
        self.assertNotIn(token1, dumped)
        self.assertNotIn("ana-local", dumped)
        self.assertNotIn("bojan-local", dumped)
        stored_hash = web_server.ONLINE.con.execute(
            "SELECT secret_hash FROM player_credentials WHERE player_id = ?",
            ("ana-local",)).fetchone()[0]
        self.assertNotEqual(stored_hash, player_auth)

    def test_six_scoreless_ends_game(self):
        for _ in range(6):
            call("/api/pass", {})
        st, _ = call("/api/state")
        self.assertTrue(st["over"])
        self.assertIsNone(st["finisher"])
        self.assertEqual(len(st["standings"]), 2)
        # рашчламба завршног резултата: потези − плочице = укупно
        breakdown = st["scoreBreakdown"]
        self.assertEqual(len(breakdown), 2)
        totals = dict(st["standings"])
        for item in breakdown:
            self.assertEqual(item["movePoints"], 0)
            self.assertEqual(item["leftoverBonus"], 0)
            self.assertEqual(item["timePenalty"], 0)
            self.assertGreaterEqual(item["rackPenalty"], 0)
            self.assertEqual(len(item["rackTiles"]), 7)
            self.assertEqual(item["movePoints"] - item["rackPenalty"] +
                             item["leftoverBonus"] - item["timePenalty"],
                             item["total"])
            self.assertEqual(item["total"], totals[item["name"]])

    def test_static_index_served(self):
        req = urllib.request.Request(BASE + "/")
        with urllib.request.urlopen(req) as res:
            body = res.read().decode("utf-8")
        self.assertIn("Српска игра речи", body)
        self.assertIn("Правила игре", body)
        self.assertEqual(res.headers["Content-Type"], "text/html; charset=utf-8")

    def test_frontend_history_routes_serve_app_shell(self):
        for path in ("/igraj", "/botovi", "/pravila", "/privatnost",
                     "/partije", "/igra"):
            with urllib.request.urlopen(BASE + path) as res:
                body = res.read().decode("utf-8")
            self.assertIn('id="content-screen"', body)
            self.assertEqual(res.headers["Content-Type"],
                             "text/html; charset=utf-8")

    def test_launch_static_files_have_types_and_manifest_contract(self):
        robots, status, content_type = raw_call("/robots.txt")
        self.assertEqual(status, 200)
        self.assertTrue(content_type.startswith("text/plain"))
        self.assertIn(b"Disallow: /api/", robots)
        sitemap, status, content_type = raw_call("/sitemap.xml")
        self.assertEqual(status, 200)
        self.assertTrue(content_type.startswith("application/xml"))
        self.assertIn(b"https://rec-mec.com/privatnost", sitemap)
        manifest, status, content_type = raw_call("/manifest.json")
        self.assertEqual(status, 200)
        self.assertTrue(content_type.startswith("application/json"))
        parsed = json.loads(manifest)
        self.assertEqual(parsed["name"], "РЕЧМЕЧ")
        self.assertTrue(parsed["icons"])

    def test_static_cache_headers_and_conditional_get(self):
        with urllib.request.urlopen(BASE + "/app-icon.png") as res:
            res.read()
            self.assertEqual(res.headers["Cache-Control"],
                             "public, max-age=604800")
        with urllib.request.urlopen(BASE + "/style.css") as res:
            res.read()
            last_modified = res.headers["Last-Modified"]
            self.assertEqual(res.headers["Cache-Control"], "no-cache")
        parsed = urlparse(BASE)
        con = http.client.HTTPConnection(parsed.hostname, parsed.port)
        try:
            con.request("GET", "/style.css", headers={
                "If-Modified-Since": last_modified,
            })
            response = con.getresponse()
            body = response.read()
        finally:
            con.close()
        self.assertEqual(response.status, 304)
        self.assertEqual(body, b"")
        self.assertEqual(response.headers["Cache-Control"], "no-cache")

    def test_daily_score_submission_validation_and_leaderboard(self):
        day = web_server.belgrade_day()
        first, status = call("/api/daily/score", {
            "day": day, "playerId": "daily-a", "name": "  Ана  ",
            "score": 140, "botScore": 90, "bestMove": 48,
        })
        self.assertEqual(status, 200)
        self.assertTrue(first["ok"])
        duplicate, status = call("/api/daily/score", {
            "day": day, "playerId": "daily-a", "name": "Ана",
            "score": 141, "botScore": 90, "bestMove": 48,
        })
        self.assertEqual(status, 409)
        self.assertEqual(duplicate["code"], "ALREADY_SUBMITTED")
        wrong_day, status = call("/api/daily/score", {
            "day": "2000-01-01", "playerId": "daily-old", "name": "Стари",
            "score": 10, "botScore": 20, "bestMove": 5,
        })
        self.assertEqual(status, 400)
        self.assertEqual(wrong_day["code"], "BAD_DAILY_SCORE")
        out_of_range, status = call("/api/daily/score", {
            "day": day, "playerId": "daily-high", "name": "Немогућ",
            "score": 1501, "botScore": 20, "bestMove": 5,
        })
        self.assertEqual(status, 400)
        self.assertEqual(out_of_range["code"], "BAD_DAILY_SCORE")
        for player_id, name, score, bot_score in (
                ("daily-b", "  Бојан  ", 220, 130),
                ("daily-c", "ВеомаДугачакНадимакКојиСеСкраћује", 180, 100)):
            result, status = call("/api/daily/score", {
                "day": day, "playerId": player_id, "name": name,
                "score": score, "botScore": bot_score, "bestMove": 60,
            })
            self.assertEqual(status, 200, result)
        leaderboard, status = call(
            f"/api/daily/leaderboard?day={day}&playerId=daily-a")
        self.assertEqual(status, 200)
        self.assertEqual([item["score"] for item in leaderboard["scores"]],
                         [220, 180, 140])
        self.assertEqual(leaderboard["scores"][0]["name"], "Бојан")
        self.assertLessEqual(len(leaderboard["scores"][1]["name"]), 20)
        self.assertEqual(leaderboard["placement"], 3)
        self.assertEqual(leaderboard["total"], 3)

    def test_daily_score_rate_limit_allows_first_two_requests(self):
        old_enabled = web_server.RATE_LIMITER.enabled
        with web_server.RATE_LIMITER.lock:
            web_server.RATE_LIMITER.buckets.clear()
        web_server.RATE_LIMITER.enabled = True
        try:
            for index in range(2):
                result, status = call("/api/daily/score", {
                    "day": web_server.belgrade_day(),
                    "playerId": f"rate-daily-{index}", "name": "Играч",
                    "score": index, "botScore": 0, "bestMove": 0,
                })
                self.assertEqual(status, 200, result)
        finally:
            web_server.RATE_LIMITER.enabled = old_enabled
            with web_server.RATE_LIMITER.lock:
                web_server.RATE_LIMITER.buckets.clear()

    def test_path_traversal_blocked(self):
        req = urllib.request.Request(BASE + "/../CLAUDE.md")
        try:
            with urllib.request.urlopen(req) as res:
                self.assertEqual(res.status, 404)
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 404)

    def test_health_endpoint(self):
        res, status = call("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(res, {"ok": True, "service": "recmec"})

    def test_api_security_headers_and_server_banner(self):
        with urllib.request.urlopen(BASE + "/api/health") as res:
            self.assertEqual(res.headers["Server"], "RecMec")
            self.assertEqual(res.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(res.headers["X-Frame-Options"], "DENY")
            self.assertEqual(res.headers["Referrer-Policy"], "no-referrer")
            self.assertEqual(res.headers["Cache-Control"], "no-store")
            self.assertTrue(res.headers["X-Request-ID"])

    def test_oversized_request_is_rejected_before_json_parsing(self):
        parsed = urlparse(BASE)
        con = http.client.HTTPConnection(parsed.hostname, parsed.port)
        try:
            con.request("POST", "/api/new-game",
                        body=b"x" * (web_server.MAX_REQUEST_BODY_BYTES + 1),
                        headers={"Content-Type": "application/json"})
            res = con.getresponse()
            body = json.loads(res.read())
        finally:
            con.close()
        self.assertEqual(res.status, 413)
        self.assertEqual(body["code"], "REQUEST_TOO_LARGE")

    def test_unexpected_get_error_is_safe_and_correlated(self):
        original = web_server.ONLINE.leaderboard
        web_server.ONLINE.leaderboard = lambda: (_ for _ in ()).throw(
            RuntimeError("secret-internal-detail"))
        try:
            with self.assertLogs("recmec.backend", level="ERROR") as logs:
                body, status = call("/api/leaderboard")
        finally:
            web_server.ONLINE.leaderboard = original
        self.assertEqual(status, 500)
        self.assertEqual(body["message"], "интерна грешка")
        self.assertTrue(body["requestId"])
        self.assertNotIn("secret-internal-detail", json.dumps(body))
        self.assertIn(body["requestId"], "\n".join(logs.output))

    def test_runtime_database_indexes_cover_growth_queries(self):
        indexes = {
            row[1] for row in web_server.ONLINE.con.execute(
                "PRAGMA index_list(completed_players)")
        }
        self.assertIn("idx_completed_players_player_id", indexes)
        event_indexes = {
            row[1] for row in web_server.ONLINE.con.execute(
                "PRAGMA index_list(game_events)")
        }
        self.assertIn("idx_game_events_game_player", event_indexes)

    def test_online_invite_link_uses_forwarded_proto(self):
        req = urllib.request.Request(
            BASE + "/api/online/new-game",
            data=json.dumps({"preset": "klasik",
                             "playerNames": ["Ана", "Бојан"]}).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "X-Forwarded-Proto": "https"},
            method="POST")
        with urllib.request.urlopen(req) as res:
            body = json.loads(res.read())
        self.assertTrue(body["links"][0].startswith("https://"))
        self.assertIn("/igra?", body["links"][0])

    def test_online_invite_prefers_configured_public_url_over_host_header(self):
        os.environ["RECMEC_PUBLIC_BASE_URL"] = "https://canonical.example/app"
        try:
            req = urllib.request.Request(
                BASE + "/api/online/new-game",
                data=json.dumps({"preset": "klasik"}).encode("utf-8"),
                headers={"Content-Type": "application/json",
                         "Host": "attacker.example",
                         "X-Forwarded-Proto": "https"},
                method="POST")
            with urllib.request.urlopen(req) as res:
                body = json.loads(res.read())
        finally:
            os.environ.pop("RECMEC_PUBLIC_BASE_URL", None)
        self.assertTrue(body["links"][0].startswith("https://canonical.example/"))
        self.assertNotIn("attacker.example", body["links"][0])


class TestTrafficAnalyticsHTTP(unittest.TestCase):
    ENV_KEYS = ("RECMEC_ANALYTICS_ENABLED", "RECMEC_ANALYTICS_SALT",
                "RECMEC_ADMIN_KEY", "RECMEC_ONLINE_CREATE_KEY",
                "RECMEC_TRUST_GEO_HEADERS")

    def setUp(self):
        self.old_env = {key: os.environ.get(key) for key in self.ENV_KEYS}
        os.environ["RECMEC_ANALYTICS_ENABLED"] = "1"
        os.environ["RECMEC_ANALYTICS_SALT"] = "test-analytics-salt"
        os.environ["RECMEC_ADMIN_KEY"] = "test-admin-key"
        os.environ.pop("RECMEC_ONLINE_CREATE_KEY", None)
        os.environ.pop("RECMEC_TRUST_GEO_HEADERS", None)
        self.visitor_opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar()))
        self.admin_opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar()))
        with web_server.ONLINE.lock:
            web_server.ONLINE.con.execute("DELETE FROM analytics_daily_visitors")
            web_server.ONLINE.con.execute("DELETE FROM analytics_daily_starters")
            web_server.ONLINE.con.execute("DELETE FROM analytics_daily_counters")
            web_server.ONLINE.con.execute("DELETE FROM analytics_daily_profiles")
            web_server.ONLINE.con.execute(
                "DELETE FROM analytics_daily_visitor_events")
            web_server.ONLINE.con.execute("DELETE FROM analytics_excluded_networks")
            web_server.ONLINE.con.commit()
            web_server.ONLINE.analytics_cleanup_day = None
            web_server.ONLINE.analytics_network_cache = (0.0, set())
            web_server.ONLINE.analytics_network_renewed = {}

    def tearDown(self):
        for key, value in self.old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def visit(self, path="/", user_agent="Mozilla/5.0 TestBrowser",
              opener=None, headers=None):
        request_headers = {
            "Content-Type": "application/json", "User-Agent": user_agent}
        request_headers.update(headers or {})
        req = urllib.request.Request(
            BASE + "/api/analytics/visit",
            data=json.dumps({"path": path}).encode("utf-8"),
            headers=request_headers,
            method="POST")
        with (opener or self.visitor_opener).open(req) as res:
            return json.loads(res.read()), res.status

    def report(self, days=30, key="test-admin-key"):
        return client_call(
            self.admin_opener, "/api/admin/analytics",
            {"adminKey": key, "days": days})

    def test_config_exposes_only_enabled_state(self):
        response, status = call("/api/config")
        self.assertEqual(status, 200)
        self.assertTrue(response["analyticsEnabled"])
        serialized = json.dumps(response)
        self.assertNotIn("test-analytics-salt", serialized)
        self.assertNotIn("test-admin-key", serialized)

    def test_admin_route_serves_shell_without_public_data(self):
        body, status, content_type = raw_call("/admin")
        self.assertEqual(status, 200)
        self.assertIn("text/html", content_type)
        self.assertIn(b"app.js", body)
        columns = [row[1] for row in web_server.ONLINE.con.execute(
            "PRAGMA table_info(analytics_daily_visitors)")]
        self.assertEqual(columns, ["day", "visitor_hash", "created_at"])

    def test_same_daily_visitor_counts_two_views_and_one_unique(self):
        first, status = self.visit("/igraj")
        second, _ = self.visit("/igraj")
        self.assertEqual(status, 200)
        self.assertTrue(first["tracked"])
        self.assertTrue(second["tracked"])
        report, status = self.report(7)
        self.assertEqual(status, 200)
        self.assertEqual(report["today"]["pageViews"], 2)
        self.assertEqual(report["today"]["uniqueVisitors"], 1)
        self.assertEqual(report["routes"], [{"route": "/igraj", "count": 2}])

    def test_different_browser_cookies_count_as_different_daily_visitors(self):
        other_opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar()))
        self.visit("/", "Mozilla/5.0 Browser-A")
        self.visit("/", "Mozilla/5.0 Browser-B", opener=other_opener)
        report, _ = self.report(7)
        self.assertEqual(report["today"]["uniqueVisitors"], 2)

    def test_report_identifies_recent_visitor_without_ip_or_raw_user_agent(self):
        os.environ["RECMEC_TRUST_GEO_HEADERS"] = "1"
        self.visit("/igraj", "Mozilla/5.0 Mobile Chrome/126.0", headers={
            "CF-IPCountry": "RS",
            "CF-Region": "Grad Beograd",
            "CF-IPCity": "Beograd",
        })
        self.visit("/pravila", "Mozilla/5.0 Mobile Chrome/126.0", headers={
            "CF-IPCountry": "RS",
            "CF-Region": "Grad Beograd",
            "CF-IPCity": "Beograd",
        })
        report, status = self.report(7)
        self.assertEqual(status, 200)
        visitor = report["recentVisitors"][0]
        self.assertRegex(visitor["id"], r"^V-[A-F0-9]{8}$")
        self.assertEqual(visitor["pageViews"], 2)
        self.assertEqual(visitor["lastRoute"], "/pravila")
        self.assertEqual(visitor["countryCode"], "RS")
        self.assertEqual(visitor["city"], "Beograd")
        self.assertEqual(visitor["deviceType"], "mobile")
        self.assertEqual(visitor["browserFamily"], "chrome")
        self.assertEqual(report["locations"][0]["visitors"], 1)
        dumped = json.dumps(report)
        self.assertNotIn("127.0.0.1", dumped)
        self.assertNotIn("Mozilla/5.0", dumped)

    def test_successful_admin_login_removes_and_excludes_own_browser(self):
        self.visit("/", opener=self.admin_opener)
        before = web_server.ONLINE.con.execute(
            "SELECT count FROM analytics_daily_counters "
            "WHERE event = 'page_view' AND dimension = '/' ").fetchone()[0]
        self.assertEqual(before, 1)
        report, status = self.report(7)
        self.assertEqual(status, 200)
        self.assertTrue(report["selfFilter"]["browserExcluded"])
        self.assertEqual(report["today"]["pageViews"], 0)
        response, status = self.visit("/", opener=self.admin_opener)
        self.assertEqual(status, 200)
        self.assertFalse(response["tracked"])
        self.assertTrue(response["excluded"])

    def test_admin_can_toggle_current_network_exclusion(self):
        enabled, status = client_call(
            self.admin_opener, "/api/admin/analytics/exclusion", {
                "adminKey": "test-admin-key", "networkExcluded": True})
        self.assertEqual(status, 200)
        self.assertTrue(enabled["selfFilter"]["networkExcluded"])
        other_opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar()))
        excluded, _ = self.visit("/", opener=other_opener)
        self.assertFalse(excluded["tracked"])
        self.assertTrue(excluded["excluded"])

        disabled, status = client_call(
            self.admin_opener, "/api/admin/analytics/exclusion", {
                "adminKey": "test-admin-key", "networkExcluded": False})
        self.assertEqual(status, 200)
        self.assertFalse(disabled["selfFilter"]["networkExcluded"])
        tracked, _ = self.visit("/", opener=other_opener)
        self.assertTrue(tracked["tracked"])

    def test_admin_visit_renews_existing_network_exclusion(self):
        _, status = client_call(
            self.admin_opener, "/api/admin/analytics/exclusion", {
                "adminKey": "test-admin-key", "networkExcluded": True})
        self.assertEqual(status, 200)
        soon = time.time() + 3600
        with web_server.ONLINE.lock:
            web_server.ONLINE.con.execute(
                "UPDATE analytics_excluded_networks SET expires_at = ?", (soon,))
            web_server.ONLINE.con.commit()
            web_server.ONLINE.analytics_network_cache = (0.0, set())
        report, status = self.report(7)
        self.assertEqual(status, 200)
        self.assertTrue(report["selfFilter"]["networkExcluded"])
        expires_at = web_server.ONLINE.con.execute(
            "SELECT expires_at FROM analytics_excluded_networks").fetchone()[0]
        self.assertGreater(float(expires_at), time.time() + 80 * 86400)

    def test_network_exclusion_is_renewed_at_most_once_a_day(self):
        client_call(self.admin_opener, "/api/admin/analytics/exclusion", {
            "adminKey": "test-admin-key", "networkExcluded": True})
        self.report(7)
        soon = time.time() + 3600
        with web_server.ONLINE.lock:
            web_server.ONLINE.con.execute(
                "UPDATE analytics_excluded_networks SET expires_at = ?", (soon,))
            web_server.ONLINE.con.commit()
        report, status = self.report(7)
        self.assertEqual(status, 200)
        self.assertTrue(report["selfFilter"]["networkExcluded"])
        expires_at = web_server.ONLINE.con.execute(
            "SELECT expires_at FROM analytics_excluded_networks").fetchone()[0]
        self.assertEqual(float(expires_at), soon)

    def test_repeat_admin_report_skips_cleanup_for_excluded_browser(self):
        self.visit("/", opener=self.admin_opener)
        first, _ = self.report(7)
        self.assertEqual(first["today"]["pageViews"], 0)
        calls = []
        original = web_server.ONLINE.exclude_visitor
        web_server.ONLINE.exclude_visitor = (
            lambda *args, **kwargs: calls.append(args) or original(*args, **kwargs))
        try:
            second, status = self.report(30)
        finally:
            web_server.ONLINE.exclude_visitor = original
        self.assertEqual(status, 200)
        self.assertEqual(calls, [])
        self.assertTrue(second["selfFilter"]["browserExcluded"])
        again, _ = self.visit("/", opener=self.admin_opener)
        self.assertFalse(again["tracked"])

    def test_report_does_not_create_network_exclusion_by_itself(self):
        report, status = self.report(7)
        self.assertEqual(status, 200)
        self.assertFalse(report["selfFilter"]["networkExcluded"])
        rows = web_server.ONLINE.con.execute(
            "SELECT COUNT(*) FROM analytics_excluded_networks").fetchone()[0]
        self.assertEqual(rows, 0)

    def test_bots_private_and_unknown_routes_do_not_write(self):
        bot, _ = self.visit("/", "Googlebot/2.1")
        private, _ = self.visit("/admin")
        unknown, _ = self.visit("/nepoznato")
        self.assertFalse(bot["tracked"])
        self.assertFalse(private["tracked"])
        self.assertFalse(unknown["tracked"])
        report, _ = self.report(7)
        self.assertEqual(report["totals"]["pageViews"], 0)
        self.assertEqual(report["totals"]["uniqueVisitors"], 0)

    def test_disabled_analytics_is_a_noop(self):
        os.environ["RECMEC_ANALYTICS_ENABLED"] = "0"
        response, status = self.visit("/")
        self.assertEqual(status, 200)
        self.assertFalse(response["tracked"])
        count = web_server.ONLINE.con.execute(
            "SELECT COUNT(*) FROM analytics_daily_counters").fetchone()[0]
        self.assertEqual(count, 0)

    def test_admin_key_and_range_are_enforced(self):
        denied, status = self.report(30, key="wrong")
        self.assertEqual(status, 403)
        self.assertEqual(denied["code"], "ADMIN_FORBIDDEN")
        invalid, status = self.report(14)
        self.assertEqual(status, 400)
        self.assertEqual(invalid["code"], "BAD_ANALYTICS_RANGE")

    def test_year_range_reports_daily_rows_and_monthly_totals(self):
        self.visit("/")
        report, status = self.report(365)
        self.assertEqual(status, 200)
        self.assertEqual(report["rangeDays"], 365)
        self.assertEqual(len(report["daily"]), 365)
        self.assertIn(len(report["monthly"]), (12, 13))
        self.assertEqual(sum(item["days"] for item in report["monthly"]), 365)
        self.assertEqual(
            sum(item["pageViews"] for item in report["monthly"]),
            report["totals"]["pageViews"])
        self.assertEqual(report["monthly"][-1]["pageViews"], 1)
        self.assertEqual(report["monthly"][-1]["uniqueVisitors"], 1)
        self.assertEqual(report["dataSince"], report["daily"][-1]["day"])

    def test_report_without_data_has_no_data_since(self):
        report, status = self.report(30)
        self.assertEqual(status, 200)
        self.assertIsNone(report["dataSince"])

    def test_successful_game_starts_are_counted_by_mode_and_time_control(self):
        local, status = call("/api/new-game", {
            "preset": "klasik", "seed": 91, "timeControl": "none"})
        self.assertEqual(status, 200)
        self.assertTrue(local["ok"])
        ai, status = call("/api/new-game", {
            "preset": "brza", "seed": 92, "vsAi": True,
            "timeControl": "quick60"})
        self.assertEqual(status, 200)
        self.assertTrue(ai["ok"])
        online, status = call("/api/online/new-game", {
            "preset": "blic", "seed": 93,
            "timeControl": "competitive"})
        self.assertEqual(status, 200)
        self.assertTrue(online["ok"])
        failed, status = call("/api/new-game", {"preset": "missing"})
        self.assertEqual(status, 400)
        self.assertFalse(failed["ok"])

        report, _ = self.report(7)
        self.assertEqual(report["totals"]["gameStarts"], 3)
        self.assertEqual(report["totals"]["uniqueVisitors"], 1)
        self.assertEqual(report["totals"]["uniqueStarters"], 1)
        self.assertEqual(report["totals"]["conversionRate"], 100.0)
        self.assertEqual(
            {item["mode"]: item["count"] for item in report["gameModes"]},
            {"ai": 1, "local": 1, "online": 1})
        self.assertEqual(
            {item["timeControl"]: item["count"]
             for item in report["timeControls"]},
            {"competitive": 1, "none": 1, "quick60": 1})

    def test_parallel_cold_visits_create_one_unique_visitor(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = web_server.OnlineStore(
                db_path=Path(tmp) / "analytics-concurrency.sqlite",
                word_status=web_server.SqliteWordStatus())
            errors = []

            def record():
                try:
                    store.track_visit("2026-07-15", "same-hash", "/", 1.0)
                except Exception as err:  # pragma: no cover - asserted below
                    errors.append(err)

            threads = [threading.Thread(target=record) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=5)
            self.assertFalse(errors)
            visitors = store.con.execute(
                "SELECT COUNT(*) FROM analytics_daily_visitors").fetchone()[0]
            views = store.con.execute(
                "SELECT count FROM analytics_daily_counters "
                "WHERE event = 'page_view'").fetchone()[0]
            self.assertEqual(visitors, 1)
            self.assertEqual(views, 8)

    def test_cleanup_removes_old_hashes_but_keeps_aggregates(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = web_server.OnlineStore(
                db_path=Path(tmp) / "analytics-retention.sqlite",
                word_status=web_server.SqliteWordStatus())
            store.con.execute(
                "INSERT INTO analytics_daily_visitors VALUES (?, ?, ?)",
                ("2026-06-10", "old-hash", 1.0))
            store.con.execute(
                "INSERT INTO analytics_daily_counters VALUES (?, ?, ?, ?, ?)",
                ("2026-06-10", "page_view", "/", 4, 1.0))
            store.con.commit()
            store.track_visit("2026-07-15", "new-hash", "/igra", 2.0)
            visitor_days = [row[0] for row in store.con.execute(
                "SELECT day FROM analytics_daily_visitors ORDER BY day")]
            old_counter = store.con.execute(
                "SELECT count FROM analytics_daily_counters "
                "WHERE day = ? AND event = 'page_view'",
                ("2026-06-10",)).fetchone()[0]
            report = store.analytics_report(90, today="2026-07-15")
            old_day = next(item for item in report["daily"]
                           if item["day"] == "2026-06-10")
            self.assertEqual(visitor_days, ["2026-07-15"])
            self.assertEqual(old_counter, 4)
            self.assertEqual(old_day["uniqueVisitors"], 1)
            year = store.analytics_report(365, today="2026-07-15")
            months = {item["month"]: item for item in year["monthly"]}
            self.assertEqual(months["2026-06"]["pageViews"], 4)
            self.assertEqual(months["2026-06"]["uniqueVisitors"], 1)
            self.assertEqual(months["2026-06"]["days"], 30)
            self.assertEqual(months["2026-07"]["pageViews"], 1)
            self.assertEqual(months["2026-07"]["days"], 15)
            self.assertEqual(year["dataSince"], "2026-06-10")

    def test_requested_reset_runs_once_and_preserves_exclusion_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "analytics-reset.sqlite"
            store = web_server.OnlineStore(
                db_path=path, word_status=web_server.SqliteWordStatus())
            store.con.execute(
                "DELETE FROM analytics_migrations WHERE name = ?",
                (web_server.ANALYTICS_RESET_MIGRATION,))
            store.con.commit()
            store.track_visit(
                "2026-07-18", "old-daily-hash", "/", created_at=1.0,
                visitor_key="old-visitor", metadata={})
            store.set_network_excluded(
                "admin-network", excluded=True, current_time=1.0)
            store.con.close()

            reset_store = web_server.OnlineStore(
                db_path=path, word_status=web_server.SqliteWordStatus())
            for table in (
                    "analytics_daily_counters", "analytics_daily_visitors",
                    "analytics_daily_starters", "analytics_daily_profiles",
                    "analytics_daily_visitor_events"):
                count = reset_store.con.execute(
                    f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                self.assertEqual(count, 0, table)
            exclusions = reset_store.con.execute(
                "SELECT COUNT(*) FROM analytics_excluded_networks").fetchone()[0]
            self.assertEqual(exclusions, 1)
            reset_store.track_visit(
                "2026-07-18", "new-daily-hash", "/igraj", created_at=2.0,
                visitor_key="new-visitor", metadata={})
            reset_store.con.close()

            reopened = web_server.OnlineStore(
                db_path=path, word_status=web_server.SqliteWordStatus())
            page_views = reopened.con.execute(
                "SELECT count FROM analytics_daily_counters "
                "WHERE event = 'page_view'").fetchone()[0]
            marker_count = reopened.con.execute(
                "SELECT COUNT(*) FROM analytics_migrations WHERE name = ?",
                (web_server.ANALYTICS_RESET_MIGRATION,)).fetchone()[0]
            self.assertEqual(page_views, 1)
            self.assertEqual(marker_count, 1)
            reopened.con.close()

    def test_turso_visit_uses_one_atomic_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = web_server.OnlineStore(
                db_path=Path(tmp) / "analytics-turso.sqlite",
                word_status=web_server.SqliteWordStatus())
            backing = store.con
            remote = RecordingTursoConnection(backing)
            store.con = remote
            store.track_visit("2026-07-15", "hash", "/", 1.0)
            self.assertEqual(len(remote.execute_calls), 0)
            self.assertEqual(len(remote.batch_calls), 1)
            self.assertEqual(remote.batch_calls[0][1], "immediate")
            self.assertEqual(len(remote.batch_calls[0][0]), 7)

    def test_enabled_configuration_requires_both_secrets(self):
        os.environ.pop("RECMEC_ANALYTICS_SALT")
        with self.assertRaises(RuntimeError):
            web_server.validate_analytics_configuration()
        os.environ["RECMEC_ANALYTICS_SALT"] = "test-analytics-salt"
        os.environ.pop("RECMEC_ADMIN_KEY")
        with self.assertRaises(RuntimeError):
            web_server.validate_analytics_configuration()


if __name__ == "__main__":
    unittest.main()
