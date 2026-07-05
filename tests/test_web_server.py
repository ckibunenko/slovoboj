# -*- coding: utf-8 -*-
"""Тестови hot-seat web сервера кроз прави HTTP (ephemeral порт)."""
import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import web_server  # noqa: E402

TMP = tempfile.TemporaryDirectory()
SAVE_PATH = Path(TMP.name) / "hotseat-current.json"
web_server.HOTSEAT = web_server.HotSeat(save_path=SAVE_PATH, autoload=False)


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


class TestWebServer(unittest.TestCase):
    def setUp(self):
        # свака тест-метода креће од свеже партије са фиксним seed-ом
        res, status = call("/api/new-game",
                           {"preset": "klasik", "playerNames": ["Ана", "Бојан"],
                            "seed": 42})
        self.assertEqual(status, 200)
        self.assertTrue(res["ok"])

    def test_config(self):
        res, status = call("/api/config")
        self.assertEqual(status, 200)
        self.assertEqual(res["letterPoints"]["Џ"], 10)
        self.assertEqual(res["premiums"]["0,0"], "TW")
        self.assertIn("klasik", res["presets"])
        self.assertIn("BETA", res["lexicon"])

    def test_state_shape_and_hotseat_privacy(self):
        st, _ = call("/api/state")
        self.assertTrue(st["active"])
        self.assertEqual([p["name"] for p in st["players"]], ["Ана", "Бојан"])
        self.assertEqual(len(st["rack"]), 7)          # само тренутни играч
        self.assertEqual(st["bagCount"], 102 - 14)
        self.assertEqual(st["currentIndex"], 0)
        self.assertFalse(st["over"])
        self.assertIn("BETA", st["lexicon"])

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
        st2, _ = call("/api/state")
        self.assertEqual(st2["currentIndex"], 1)
        self.assertEqual(st2["bagCount"], 102 - 14)   # нето непромењено
        res, status = call("/api/pass", {})
        self.assertEqual(status, 200)
        st3, _ = call("/api/state")
        self.assertEqual(st3["currentIndex"], 0)
        self.assertEqual(st3["scorelessStreak"], 2)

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

    def test_corrupt_save_starts_without_active_game(self):
        bad_path = Path(TMP.name) / "broken-save.json"
        bad_path.write_text("{ није JSON", encoding="utf-8")
        seat = web_server.HotSeat(save_path=bad_path, autoload=True)
        self.assertEqual(seat.state(), {"active": False})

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
        self.assertEqual(res.headers["Content-Type"], "text/html; charset=utf-8")

    def test_path_traversal_blocked(self):
        req = urllib.request.Request(BASE + "/../CLAUDE.md")
        try:
            with urllib.request.urlopen(req) as res:
                self.assertEqual(res.status, 404)
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 404)


if __name__ == "__main__":
    unittest.main()
