#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Локални hot-seat сервер за 2 играча (фаза 5). Без спољних зависности.

    python3 src/web_server.py [--port 8787]

Сервира web/ (frontend) и JSON API над game engine-ом из фазе 4:

    POST /api/new-game   {preset, playerNames}
    GET  /api/state
    POST /api/preview    {placements}    — суви прорачун потеза (casual UX)
    POST /api/move       {placements}
    POST /api/exchange   {tiles}
    POST /api/pass

Hot-seat приватност: state враћа плочице САМО играча који је на потезу.
Подразумевано: 2 играча, кеса 100+2 (класик), home_beta речник (beta ознака),
casual валидација — нелегалан потез се одбија без казне.
"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from game import Game, SqliteWordStatus  # noqa: E402
from game_engine import (BLANK, BOARD_SIZE, LETTER_POINTS, MoveError,  # noqa: E402
                         Placement, load_premiums, validate_and_score)

WEB_DIR = ROOT / "web"
SAVE_PATH = ROOT / ".local" / "saves" / "hotseat-current.json"
LEXICON_LABEL = "home_beta (BETA — неауторитативан речник)"

PRESETS = {
    "klasik": {"label": "Класик (100+2)", "tiles": None},
    "brza": {"label": "Брза (80+2)", "tiles": 80},
    "blic": {"label": "Блиц (60+2)", "tiles": 60},
}

# поруке за играча (машински код → српски)
FRIENDLY = {
    "NO_TILES": "Постави бар једну плочицу.",
    "TOO_MANY_TILES": "Највише 7 плочица по потезу.",
    "DUPLICATE_CELL": "Две плочице су на истом пољу.",
    "OUT_OF_BOARD": "Плочица је ван табле.",
    "CELL_OCCUPIED": "Поље је већ заузето.",
    "NOT_IN_LINE": "Плочице морају бити у једном реду или колони.",
    "GAP_IN_WORD": "У линији потеза постоји празно поље.",
    "FIRST_MOVE_CENTER": "Први потез мора прећи преко центра (★).",
    "FIRST_MOVE_TWO_LETTERS": "Први потез мора имати најмање 2 слова.",
    "NOT_CONNECTED": "Потез мора додиривати постојеће плочице.",
    "NO_WORD_FORMED": "Потез не формира ниједну реч од најмање 2 слова.",
    "WORD_NOT_VALID": "Реч није у речнику: ",
    "TILE_NOT_ON_RACK": "Та плочица није на твом сталку.",
    "EXCHANGE_COUNT": "Замена мења 1 до 7 плочица.",
    "EXCHANGE_BAG_LOW": "Замена је могућа само док у кеси има бар 7 плочица.",
    "INVALID_LETTER": "Непознато слово.",
}


def friendly_error_message(err):
    if err.code == "WORD_NOT_VALID":
        word = (err.detail or "").split(" ", 1)[0]
        return f"Реч „{word}” није у речнику." if word else "Реч није у речнику."
    return FRIENDLY.get(err.code, "Потез није дозвољен.")


def scaled_bag(target):
    from analyze_two_player_experience import scaled_bag as _s
    return _s(target)


class HotSeat:
    """Једна активна hot-seat партија (по процесу)."""

    def __init__(self, save_path=SAVE_PATH, autoload=True):
        self.lock = threading.Lock()
        self.word_status = SqliteWordStatus()
        self.game = None
        self.save_path = Path(save_path)
        self.preset = "klasik"
        self.names = ["Играч 1", "Играч 2"]
        self.last_move = None
        if autoload:
            self.load()

    def snapshot(self):
        if self.game is None:
            return {"version": 1, "active": False}
        return {
            "version": 1,
            "active": True,
            "preset": self.preset,
            "names": list(self.names),
            "lastMove": self.last_move,
            "game": self.game.snapshot(),
        }

    def save(self):
        self.save_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.save_path.with_name(self.save_path.name + ".tmp")
        tmp.write_text(json.dumps(self.snapshot(), ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(self.save_path)

    def load(self):
        if not self.save_path.exists():
            return False
        try:
            data = json.loads(self.save_path.read_text(encoding="utf-8"))
            if not data.get("active"):
                return False
            preset = data.get("preset", "klasik")
            self.preset = preset if preset in PRESETS else "klasik"
            self.names = list(data.get("names") or ["Играч 1", "Играч 2"])[:2]
            self.last_move = data.get("lastMove")
            self.game = Game.from_snapshot(data["game"], word_status=self.word_status)
            return True
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            self.game = None
            self.preset = "klasik"
            self.names = ["Играч 1", "Играч 2"]
            self.last_move = None
            return False

    def new_game(self, preset="klasik", names=None, seed=None):
        if preset not in PRESETS:
            raise MoveError("BAD_PRESET", "непознат пресет")
        tiles = PRESETS[preset]["tiles"]
        self.game = Game(2, seed=seed, mode="home",
                         word_status=self.word_status,
                         bag_tiles=scaled_bag(tiles) if tiles else None)
        self.preset = preset
        self.names = (names or ["Играч 1", "Играч 2"])[:2]
        for p, n in zip(self.game.players, self.names):
            p.name = (n or p.name).strip()[:20] or p.name
        self.last_move = None
        self.save()

    def state(self):
        g = self.game
        if g is None:
            return {"active": False}
        board = []
        for r in range(BOARD_SIZE):
            row = []
            for c in range(BOARD_SIZE):
                t = g.board.get(r, c)
                row.append({"l": t.letter, "p": t.points} if t else None)
            board.append(row)
        return {
            "active": True,
            "lexicon": LEXICON_LABEL,
            "preset": self.preset,
            "presetLabel": PRESETS[self.preset]["label"],
            "board": board,
            "players": [{"name": p.name, "score": p.score,
                         "rackCount": len(p.rack)} for p in g.players],
            "currentIndex": g.turn_index,
            "rack": list(g.current.rack) if not g.over else [],
            "bagCount": len(g.bag),
            "over": g.over,
            "finisher": g.finisher.name if g.finisher else None,
            "standings": g.standings() if g.over else None,
            "scorelessStreak": g.scoreless_streak,
            "canExchange": len(g.bag) >= 7 and not g.over,
            "lastMove": self.last_move,
            "history": [{"player": h[0], "action": h[1],
                         "detail": str(h[2]), "score": h[3]}
                        for h in g.history[-12:]],
        }

    def _placements(self, data):
        out = []
        for p in data.get("placements", []):
            out.append(Placement(int(p["row"]), int(p["col"]),
                                 str(p["letter"]), bool(p.get("isBlank"))))
        return out

    def preview(self, data):
        g = self.game
        placements = self._placements(data)
        # као validate_and_score, али без промене стања и без сталка
        result = validate_and_score(g.board, placements, self.word_status,
                                    mode=g.mode, allow_vulgar=g.allow_vulgar)
        return {"ok": True, "words": [{"word": w, "score": s}
                                      for w, s in result.words],
                "score": result.score, "bingo": result.bingo}

    def move(self, data):
        placements = self._placements(data)
        result = self.game.play_move(placements)
        self.last_move = {"player": self.game.history[-1][0],
                          "words": [{"word": w, "score": s}
                                    for w, s in result.words],
                          "cells": [[p.row, p.col] for p in placements],
                          "score": result.score, "bingo": result.bingo}
        self.save()
        return {"ok": True, "score": result.score,
                "words": [{"word": w, "score": s} for w, s in result.words],
                "bingo": result.bingo}

    def exchange(self, data):
        self.game.exchange([str(t) for t in data.get("tiles", [])])
        self.last_move = {"player": self.game.history[-1][0],
                          "exchange": len(data.get("tiles", []))}
        self.save()
        return {"ok": True}

    def pass_turn(self):
        self.game.pass_turn()
        self.last_move = {"player": self.game.history[-1][0], "pass": True}
        self.save()
        return {"ok": True}


HOTSEAT = HotSeat()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # тиши лог
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, err: MoveError, status=400):
        msg = friendly_error_message(err)
        self._json({"ok": False, "code": err.code, "message": msg,
                    "detail": err.detail}, status)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/state":
            with HOTSEAT.lock:
                return self._json(HOTSEAT.state())
        if path == "/api/config":
            prem = load_premiums()
            return self._json({
                "letterPoints": LETTER_POINTS,
                "premiums": {f"{r},{c}": t for (r, c), t in prem.items()},
                "presets": {k: v["label"] for k, v in PRESETS.items()},
                "lexicon": LEXICON_LABEL,
                "blank": BLANK,
            })
        # статика
        rel = "index.html" if path == "/" else path.lstrip("/")
        file = (WEB_DIR / rel).resolve()
        if not str(file).startswith(str(WEB_DIR)) or not file.is_file():
            return self._json({"ok": False, "message": "не постоји"}, 404)
        ctype = {"html": "text/html", "js": "text/javascript",
                 "css": "text/css", "svg": "image/svg+xml"}.get(
            file.suffix.lstrip("."), "application/octet-stream")
        body = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            data = self._body()
        except (ValueError, json.JSONDecodeError):
            return self._json({"ok": False, "message": "лош JSON"}, 400)
        try:
            with HOTSEAT.lock:
                if self.path == "/api/new-game":
                    HOTSEAT.new_game(data.get("preset", "klasik"),
                                     data.get("playerNames"),
                                     seed=data.get("seed"))
                    return self._json({"ok": True})
                if HOTSEAT.game is None:
                    return self._json({"ok": False,
                                       "message": "нема активне партије"}, 409)
                if self.path == "/api/preview":
                    return self._json(HOTSEAT.preview(data))
                if self.path == "/api/move":
                    return self._json(HOTSEAT.move(data))
                if self.path == "/api/exchange":
                    return self._json(HOTSEAT.exchange(data))
                if self.path == "/api/pass":
                    return self._json(HOTSEAT.pass_turn())
            return self._json({"ok": False, "message": "непозната рута"}, 404)
        except MoveError as err:
            return self._error(err)
        except Exception as err:  # noqa: BLE001 — сервер не сме да падне
            return self._json({"ok": False, "message": f"грешка: {err}"}, 500)


def main():
    port = 8787
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Српска игра речи — hot-seat сервер: http://127.0.0.1:{port}")
    print("Заустављање: Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
