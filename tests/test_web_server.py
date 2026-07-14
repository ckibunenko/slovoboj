# -*- coding: utf-8 -*-
"""Тестови hot-seat web сервера кроз прави HTTP (ephemeral порт)."""
import json
import http.client
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.request
from urllib.parse import parse_qs, urlparse
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import web_server  # noqa: E402
from serbian_text import to_canonical  # noqa: E402

TMP = tempfile.TemporaryDirectory()
SAVE_PATH = Path(TMP.name) / "hotseat-current.json"
web_server.HOTSEAT = web_server.HotSeat(save_path=SAVE_PATH, autoload=False)
ONLINE_DB = Path(TMP.name) / "online.sqlite"
web_server.ONLINE = web_server.OnlineStore(db_path=ONLINE_DB,
                                           word_status=web_server.SqliteWordStatus())


def start_server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), web_server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


SRV, BASE = start_server()


def call(path, body=None):
    if body is None:
        req = urllib.request.Request(BASE + path)
    else:
        req = urllib.request.Request(
            BASE + path, data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req) as res:
            return json.loads(res.read()), res.status
    except urllib.error.HTTPError as e:
        return json.loads(e.read()), e.code


def raw_call(path):
    try:
        with urllib.request.urlopen(BASE + path) as res:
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


def online_call(path, game, token, body=None):
    payload = {"game": game, "token": token}
    if body:
        payload.update(body)
    return call(path, payload)


class PassingAI:
    def __init__(self, *args, **kwargs):
        pass

    def choose(self, game):
        return {"action": "pass"}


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
        self.assertEqual(set(unchanged), {"active", "unchanged", "revision"})
        res, status = online_call("/api/online/pass", game, token1)
        self.assertEqual(status, 409)
        self.assertEqual(res["code"], "NOT_YOUR_TURN")
        res, status = online_call("/api/online/pass", game, "bad-token")
        self.assertEqual(status, 403)
        self.assertEqual(res["code"], "BAD_TOKEN")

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
        self.assertNotIn("token", json.dumps(active, ensure_ascii=False).lower())

        for token in [token0, token1] * 3:
            res, status = online_call("/api/online/pass", game, token)
            self.assertEqual(status, 200)
            self.assertTrue(res["ok"])

        history, status = call("/api/player/history", {"playerId": "ana-local"})
        self.assertEqual(status, 200)
        self.assertTrue(history["ok"])
        matching = [item for item in history["games"] if item["gameId"] == game]
        self.assertEqual(len(matching), 1)
        self.assertIn(matching[0]["result"], {"win", "loss", "tie"})

        history_again, _ = call("/api/player/history", {"playerId": "ana-local"})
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

    def test_six_scoreless_ends_game(self):
        for _ in range(6):
            call("/api/pass", {})
        st, _ = call("/api/state")
        self.assertTrue(st["over"])
        self.assertIsNone(st["finisher"])
        self.assertEqual(len(st["standings"]), 2)

    def test_static_index_served(self):
        req = urllib.request.Request(BASE + "/")
        with urllib.request.urlopen(req) as res:
            body = res.read().decode("utf-8")
        self.assertIn("Српска игра речи", body)
        self.assertIn("Правила игре", body)
        self.assertEqual(res.headers["Content-Type"], "text/html; charset=utf-8")

    def test_frontend_history_routes_serve_app_shell(self):
        for path in ("/igraj", "/botovi", "/pravila", "/partije", "/igra"):
            with urllib.request.urlopen(BASE + path) as res:
                body = res.read().decode("utf-8")
            self.assertIn('id="content-screen"', body)
            self.assertEqual(res.headers["Content-Type"],
                             "text/html; charset=utf-8")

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


if __name__ == "__main__":
    unittest.main()
