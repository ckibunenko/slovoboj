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
Подразумевано: 2 играча, кеса 100+2 (класик), strict фонд речи,
casual валидација — нелегалан потез се одбија без казне.
"""
import json
import logging
import os
import secrets
import signal
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from ai_player import (AI_DIFFICULTIES, DEFAULT_DIFFICULTY, MediumAI,  # noqa: E402
                       load_sig_words, normalize_difficulty)
from game import Game, SqliteWordStatus  # noqa: E402
from serbian_text import CYR_UPPER, to_canonical  # noqa: E402
from game_engine import (BLANK, BOARD_SIZE, LETTER_POINTS, PREMIUMS, MoveError,  # noqa: E402
                         Placement, validate_and_score)
from turso_http import TursoConnection, TursoHTTPError  # noqa: E402

WEB_DIR = ROOT / "web"
LOCAL_DIR = Path(os.environ.get("RECMEC_LOCAL_DIR", ROOT / ".local"))
SAVE_PATH = LOCAL_DIR / "saves" / "hotseat-current.json"
ONLINE_DB = Path(os.environ.get(
    "RECMEC_ONLINE_DB",
    LOCAL_DIR / "online" / "recmec-online.sqlite"))
LOCAL_REFERENCE_LEXICON_DB = Path(os.environ.get(
    "RECMEC_LOCAL_REFERENCE_LEXICON_DB",
    LOCAL_DIR / "lexicon" / "local-reference-filtered-v1" / "lexicon.sqlite"))
PRAVI_RECNIK_DB = Path(os.environ.get(
    "RECMEC_PRAVI_RECNIK_DB",
    LOCAL_DIR / "lexicon" / "pravi-recnik" / "lexicon.sqlite"))
LEXICON_MANIFEST = ROOT / "data" / "lexicon" / "manifest.json"
TURSO_DATABASE_URL = os.environ.get("TURSO_DATABASE_URL", "").strip()
TURSO_AUTH_TOKEN = os.environ.get("TURSO_AUTH_TOKEN", "").strip()
MAX_REQUEST_BODY_BYTES = 64 * 1024
LOGGER = logging.getLogger("recmec.backend")


class RequestBodyTooLarge(Exception):
    """Request body exceeded the small JSON API's documented safety limit."""


def lexicon_sqlite_word_count(path):
    if not path.exists():
        return None
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        row = con.execute("SELECT COUNT(*) FROM words").fetchone()
        return int(row[0]) if row else None
    finally:
        con.close()


def manifest_artifact_entries(key):
    try:
        with LEXICON_MANIFEST.open(encoding="utf-8") as f:
            manifest = json.load(f)
        entries = manifest.get("artifacts", {}).get(key, {}).get("entries")
        return int(entries) if entries is not None else None
    except (OSError, ValueError, TypeError):
        return None


def count_label(count):
    if count is None:
        return ""
    return f"{count:,}".replace(",", ".") + " речи"


STRICT_WORD_COUNT = manifest_artifact_entries("competition")
LEXICONS = {
    "strict": {
        "label": "strict",
        "badge": "strict",
        "short": "Једини фонд речи",
        "description": "Игра увек користи strict фонд речи.",
        "beta": False,
        "available": True,
        "wordCount": STRICT_WORD_COUNT,
        "wordCountLabel": count_label(STRICT_WORD_COUNT),
    },
}
LEGACY_LEXICON_ALIASES = {
    "v1": "strict",
    "competition": "strict",
    "home": "strict",
    "home_beta": "strict",
    "pravi": "strict",
    "standard": "strict",
    "beta": "strict",
}
ENGINE_LEXICON_MODES = {
    "strict": "competition",
}
DEFAULT_LEXICON_MODE = "strict"

PRESETS = {
    "klasik": {"label": "Класик (100+2)", "tiles": None},
    "brza": {"label": "Брза (80+2)", "tiles": 80},
    "blic": {"label": "Блиц (60+2)", "tiles": 60},
}
AI_DIFFICULTY_OPTIONS = {
    key: {"label": value["label"], "name": value["name"],
          "avatar": value["avatar"], "description": value["description"]}
    for key, value in AI_DIFFICULTIES.items()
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
    "WORD_NOT_VALID": "Реч није дозвољена: ",
    "TILE_NOT_ON_RACK": "Та плочица није на твом сталку.",
    "EXCHANGE_COUNT": "Замена мења 1 до 7 плочица.",
    "EXCHANGE_BAG_LOW": "Замена је могућа само док у кеси има бар 7 плочица.",
    "INVALID_LETTER": "Непознато слово.",
    "GAME_NOT_FOUND": "Партија није пронађена.",
    "BAD_TOKEN": "Линк није исправан.",
    "NOT_YOUR_TURN": "Није твој потез.",
    "NO_ACTIVE_GAME": "Нема активне партије. Покушај да наставиш са почетне стране.",
    "CREATE_FORBIDDEN": "Online партију може да направи само власник beta кода.",
    "AI_UNAVAILABLE": "AI тренутно нема потез.",
    "ONLINE_STORAGE_UNAVAILABLE": "Онлајн партија тренутно није доступна "
                                  "(мрежни проблем). Покушај поново за тренутак.",
    "BAD_WORD_REPORT": "Пријава речи није исправна.",
}


def friendly_error_message(err):
    if err.code == "WORD_NOT_VALID":
        word = (err.detail or "").split(" ", 1)[0]
        if "(review)" in (err.detail or ""):
            return (f"Реч „{word}” је означена за ревизију и тренутно се не признаје."
                    if word else "Реч је означена за ревизију и тренутно се не признаје.")
        return f"Реч „{word}” није дозвољена." if word else "Реч није дозвољена."
    return FRIENDLY.get(err.code, "Потез није дозвољен.")


def error_status(err):
    if err.code in ("BAD_TOKEN", "CREATE_FORBIDDEN"):
        return 403
    if err.code == "GAME_NOT_FOUND":
        return 404
    if err.code in ("NOT_YOUR_TURN", "NO_ACTIVE_GAME"):
        return 409
    if err.code == "ONLINE_STORAGE_UNAVAILABLE":
        return 503
    return 400


def online_create_key():
    return os.environ.get("RECMEC_ONLINE_CREATE_KEY", "").strip()


def require_online_create_key(data, headers):
    expected = online_create_key()
    if not expected:
        return
    supplied = str(data.get("createKey") or headers.get("X-RecMec-Create-Key") or "")
    if not secrets.compare_digest(supplied, expected):
        raise MoveError("CREATE_FORBIDDEN")


def require_online_admin_key(data, headers):
    expected = online_create_key()
    supplied = str(data.get("createKey") or headers.get("X-RecMec-Create-Key") or "")
    if not expected or not secrets.compare_digest(supplied, expected):
        raise MoveError("CREATE_FORBIDDEN")


WORD_REPORT_KINDS = ("wrongly_rejected", "wrongly_accepted")
WORD_REPORT_MAX_ROWS = 5000


def clean_report_word(value):
    word = to_canonical(str(value or "").strip())
    if not (2 <= len(word) <= 15) or any(ch not in CYR_UPPER for ch in word):
        raise MoveError("BAD_WORD_REPORT", "реч мора имати 2–15 ћириличних слова")
    return word


def clean_report_kind(value):
    kind = str(value or "").strip()
    if kind not in WORD_REPORT_KINDS:
        raise MoveError("BAD_WORD_REPORT", "непозната врста пријаве")
    return kind


def clean_player_id(value):
    text = str(value or "").strip()
    if not text:
        return ""
    allowed = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-:"
    return "".join(ch for ch in text[:80] if ch in allowed)


def clean_player_name(value, fallback="Играч"):
    text = str(value or "").strip()
    return text[:20] or fallback


def scaled_bag(target):
    from analyze_two_player_experience import scaled_bag as _s
    return _s(target)


def normalize_lexicon_mode(mode):
    mode = LEGACY_LEXICON_ALIASES.get(mode, mode)
    return DEFAULT_LEXICON_MODE


def engine_lexicon_mode(mode):
    return ENGINE_LEXICON_MODES[normalize_lexicon_mode(mode)]


WORD_STATUS_CACHE = {}


def word_status_for_mode(mode):
    mode = normalize_lexicon_mode(mode)
    cache_key = mode
    if cache_key not in WORD_STATUS_CACHE:
        WORD_STATUS_CACHE[cache_key] = SqliteWordStatus()
    return WORD_STATUS_CACHE[cache_key]


def board_state(game):
    board = []
    for r in range(BOARD_SIZE):
        row = []
        for c in range(BOARD_SIZE):
            tile = game.board.get(r, c)
            row.append({"l": tile.letter, "p": tile.points} if tile else None)
        board.append(row)
    return board


def public_state(game, preset, last_move, rack_index=None, can_act=True,
                 mode="hotseat", player_index=None, revision=None,
                 ai_difficulty=None):
    if game is None:
        return {"active": False}
    rack_owner = game.turn_index if rack_index is None else rack_index
    lexicon_mode = normalize_lexicon_mode(game.mode)
    lexicon = LEXICONS[lexicon_mode]

    def history_item(h):
        item = {"player": h[0], "action": h[1], "detail": str(h[2]), "score": h[3]}
        if h[1] == "play":
            item["words"] = [w.strip() for w in str(h[2]).split(",") if w.strip()]
        return item

    state = {
        "active": True,
        "mode": mode,
        "lexiconMode": lexicon_mode,
        "engineLexiconMode": engine_lexicon_mode(lexicon_mode),
        "lexicon": lexicon["label"],
        "lexiconBadge": lexicon["badge"],
        "lexiconDescription": lexicon["description"],
        "lexiconBeta": lexicon["beta"],
        "aiDifficulty": normalize_difficulty(ai_difficulty) if mode == "ai" else None,
        "aiDifficultyLabel": AI_DIFFICULTIES[normalize_difficulty(ai_difficulty)]["label"]
                             if mode == "ai" else None,
        "aiBotName": AI_DIFFICULTIES[normalize_difficulty(ai_difficulty)]["name"]
                     if mode == "ai" else None,
        "aiBotAvatar": AI_DIFFICULTIES[normalize_difficulty(ai_difficulty)]["avatar"]
                       if mode == "ai" else None,
        "preset": preset,
        "presetLabel": PRESETS[preset]["label"],
        "board": board_state(game),
        "players": [{"name": p.name, "score": p.score,
                     "rackCount": len(p.rack)} for p in game.players],
        "currentIndex": game.turn_index,
        "yourIndex": player_index if player_index is not None else rack_owner,
        "rack": list(game.players[rack_owner].rack) if not game.over else [],
        "bagCount": len(game.bag),
        "over": game.over,
        "finisher": game.finisher.name if game.finisher else None,
        "standings": game.standings() if game.over else None,
        "scorelessStreak": game.scoreless_streak,
        "canExchange": len(game.bag) >= 7 and not game.over and can_act,
        "canAct": bool(can_act and not game.over),
        "lastMove": last_move,
        "bestWord": game.best_word,
        "history": [history_item(h) for h in game.history],
        "revision": revision if revision is not None else len(game.history),
    }
    return state


class HotSeat:
    """Једна активна hot-seat партија (по процесу)."""

    def __init__(self, save_path=SAVE_PATH, autoload=True):
        self.lock = threading.Lock()
        self.game = None
        self.save_path = Path(save_path)
        self.preset = "klasik"
        self.names = ["Играч 1", "Играч 2"]
        self.last_move = None
        self.ai_enabled = False
        self.ai = None
        self.ai_difficulty = DEFAULT_DIFFICULTY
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
            "aiEnabled": self.ai_enabled,
            "aiDifficulty": self.ai_difficulty,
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
            self.ai_enabled = bool(data.get("aiEnabled", False))
            self.ai_difficulty = normalize_difficulty(data.get("aiDifficulty"))
            mode = normalize_lexicon_mode(data["game"].get("mode", DEFAULT_LEXICON_MODE))
            status = word_status_for_mode(mode)
            data["game"]["mode"] = mode
            self.game = Game.from_snapshot(data["game"], word_status=status)
            self.ai = (MediumAI(status, mode=self.game.mode,
                                difficulty=self.ai_difficulty)
                       if self.ai_enabled else None)
            return True
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            self.game = None
            self.preset = "klasik"
            self.names = ["Играч 1", "Играч 2"]
            self.last_move = None
            self.ai_enabled = False
            self.ai = None
            self.ai_difficulty = DEFAULT_DIFFICULTY
            return False

    def ensure_loaded(self):
        if self.game is not None:
            return True
        return self.load()

    def new_game(self, preset="klasik", names=None, seed=None, vs_ai=False,
                 lexicon_mode=DEFAULT_LEXICON_MODE, ai_difficulty=DEFAULT_DIFFICULTY):
        if preset not in PRESETS:
            raise MoveError("BAD_PRESET", "непознат пресет")
        lexicon_mode = normalize_lexicon_mode(lexicon_mode)
        status = word_status_for_mode(lexicon_mode)
        tiles = PRESETS[preset]["tiles"]
        self.game = Game(2, seed=seed, mode=lexicon_mode,
                         word_status=status,
                         bag_tiles=scaled_bag(tiles) if tiles else None)
        self.preset = preset
        self.names = (names or ["Играч 1", "Играч 2"])[:2]
        self.ai_enabled = bool(vs_ai)
        self.ai_difficulty = normalize_difficulty(ai_difficulty) if self.ai_enabled else DEFAULT_DIFFICULTY
        self.ai = (MediumAI(status, mode=lexicon_mode,
                            difficulty=self.ai_difficulty)
                   if self.ai_enabled else None)
        if self.ai_enabled and len(self.names) > 1 and self.names[1] in ("Играч 2", "AI"):
            self.names[1] = AI_DIFFICULTIES[self.ai_difficulty]["name"]
        for p, n in zip(self.game.players, self.names):
            p.name = (n or p.name).strip()[:20] or p.name
        self.last_move = None
        self.save()

    def state(self):
        self.ensure_loaded()
        mode = "ai" if self.ai_enabled else "hotseat"
        return public_state(self.game, self.preset, self.last_move,
                            rack_index=self.game.turn_index if self.game else 0,
                            can_act=True, mode=mode,
                            ai_difficulty=self.ai_difficulty)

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
        result = validate_and_score(g.board, placements, g.word_status,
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
        self._maybe_ai_turn()
        self.save()
        return {"ok": True, "score": result.score,
                "words": [{"word": w, "score": s} for w, s in result.words],
                "bingo": result.bingo, "state": self.state()}

    def exchange(self, data):
        self.game.exchange([str(t) for t in data.get("tiles", [])])
        self.last_move = {"player": self.game.history[-1][0],
                          "exchange": len(data.get("tiles", []))}
        self._maybe_ai_turn()
        self.save()
        return {"ok": True, "state": self.state()}

    def pass_turn(self):
        self.game.pass_turn()
        self.last_move = {"player": self.game.history[-1][0], "pass": True}
        self._maybe_ai_turn()
        self.save()
        return {"ok": True, "state": self.state()}

    def _maybe_ai_turn(self):
        if not self.ai_enabled or self.game is None or self.game.over:
            return
        if self.game.turn_index != 1:
            return
        choice = self.ai.choose(self.game)
        if choice["action"] == "move":
            result = self.game.play_move(choice["placements"])
            self.last_move = {"player": self.game.history[-1][0],
                              "words": [{"word": w, "score": s}
                                        for w, s in result.words],
                              "cells": [[p.row, p.col] for p in choice["placements"]],
                              "score": result.score, "bingo": result.bingo,
                              "ai": True}
        elif choice["action"] == "exchange":
            try:
                self.game.exchange(choice["tiles"])
                self.last_move = {"player": self.game.history[-1][0],
                                  "exchange": len(choice["tiles"]), "ai": True}
            except MoveError:
                self.game.pass_turn()
                self.last_move = {"player": self.game.history[-1][0],
                                  "pass": True, "ai": True}
        else:
            self.game.pass_turn()
            self.last_move = {"player": self.game.history[-1][0], "pass": True, "ai": True}


HOTSEAT = HotSeat()


class OnlineStore:
    def __init__(self, db_path=ONLINE_DB, word_status=None,
                 turso_url=None, turso_token=None):
        turso_url = turso_url or TURSO_DATABASE_URL
        turso_token = turso_token or TURSO_AUTH_TOKEN
        if bool(turso_url) != bool(turso_token):
            raise RuntimeError(
                "TURSO_DATABASE_URL и TURSO_AUTH_TOKEN морају бити "
                "постављени заједно.")
        self.word_status = word_status
        self.lock = threading.Lock()
        if turso_url and turso_token:
            self.db_path = None
            self.con = TursoConnection(turso_url, turso_token)
        else:
            self.db_path = Path(db_path)
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self.con = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.con.execute("""
            CREATE TABLE IF NOT EXISTS games (
                id TEXT PRIMARY KEY,
                token0 TEXT NOT NULL,
                token1 TEXT NOT NULL,
                preset TEXT NOT NULL,
                snapshot TEXT NOT NULL,
                last_move TEXT,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
        """)
        self.con.execute("""
            CREATE TABLE IF NOT EXISTS game_players (
                game_id TEXT NOT NULL,
                player_index INTEGER NOT NULL,
                player_id TEXT,
                display_name TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (game_id, player_index)
            )
        """)
        self.con.execute("""
            CREATE TABLE IF NOT EXISTS game_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id TEXT NOT NULL,
                player_index INTEGER NOT NULL,
                player_name TEXT NOT NULL,
                action TEXT NOT NULL,
                words TEXT,
                score INTEGER NOT NULL DEFAULT 0,
                bingo INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            )
        """)
        self.con.execute("""
            CREATE TABLE IF NOT EXISTS completed_games (
                game_id TEXT PRIMARY KEY,
                preset TEXT NOT NULL,
                lexicon_mode TEXT NOT NULL,
                players TEXT NOT NULL,
                standings TEXT NOT NULL,
                winner_player_id TEXT,
                winner_name TEXT,
                best_word TEXT,
                move_count INTEGER NOT NULL,
                bingo_count INTEGER NOT NULL,
                highest_score INTEGER NOT NULL,
                score_margin INTEGER NOT NULL,
                snapshot TEXT NOT NULL,
                last_move TEXT,
                created_at REAL NOT NULL,
                completed_at REAL NOT NULL
            )
        """)
        self.con.execute("""
            CREATE TABLE IF NOT EXISTS completed_players (
                game_id TEXT NOT NULL,
                player_index INTEGER NOT NULL,
                player_id TEXT NOT NULL,
                display_name TEXT NOT NULL,
                score INTEGER NOT NULL,
                result TEXT NOT NULL,
                PRIMARY KEY (game_id, player_index)
            )
        """)
        self.con.execute("""
            CREATE TABLE IF NOT EXISTS player_stats (
                player_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                games INTEGER NOT NULL DEFAULT 0,
                wins INTEGER NOT NULL DEFAULT 0,
                losses INTEGER NOT NULL DEFAULT 0,
                ties INTEGER NOT NULL DEFAULT 0,
                total_score INTEGER NOT NULL DEFAULT 0,
                best_game_score INTEGER NOT NULL DEFAULT 0,
                best_word TEXT,
                best_word_score INTEGER NOT NULL DEFAULT 0,
                bingos INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL
            )
        """)
        self.con.execute("""
            CREATE TABLE IF NOT EXISTS word_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT NOT NULL,
                kind TEXT NOT NULL,
                lexicon_mode TEXT,
                game_id TEXT,
                player_name TEXT,
                note TEXT,
                created_at REAL NOT NULL
            )
        """)
        self.con.execute(
            "CREATE INDEX IF NOT EXISTS idx_completed_players_player_id "
            "ON completed_players (player_id)")
        self.con.execute(
            "CREATE INDEX IF NOT EXISTS idx_game_events_game_player "
            "ON game_events (game_id, player_index)")
        self.con.commit()

    def add_word_report(self, word, kind, lexicon_mode="", game_id="",
                        player_name="", note=""):
        word = clean_report_word(word)
        kind = clean_report_kind(kind)
        lexicon_mode = str(lexicon_mode or "")[:20]
        game_id = str(game_id or "")[:40]
        player_name = clean_player_name(player_name, "")
        note = str(note or "").strip()[:200]
        with self.lock:
            total = self.con.execute(
                "SELECT COUNT(*) FROM word_reports").fetchone()
            if int(total[0] or 0) >= WORD_REPORT_MAX_ROWS:
                return  # тихи cap: не примамо нове пријаве преко лимита
            self.con.execute(
                "INSERT INTO word_reports "
                "(word, kind, lexicon_mode, game_id, player_name, note, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (word, kind, lexicon_mode, game_id, player_name, note, time.time()))
            self.con.commit()

    def word_reports(self):
        with self.lock:
            cursor = self.con.execute(
                "SELECT word, kind, lexicon_mode, game_id, player_name, note, created_at "
                "FROM word_reports ORDER BY created_at DESC")
            out = []
            while True:
                row = cursor.fetchone()
                if row is None:
                    break
                out.append({
                    "word": row[0], "kind": row[1], "lexiconMode": row[2],
                    "gameId": row[3], "playerName": row[4], "note": row[5],
                    "createdAt": row[6],
                })
            return out

    def create_game(self, preset="klasik", names=None, seed=None,
                    lexicon_mode=DEFAULT_LEXICON_MODE, player_ids=None,
                    display_names=None):
        if preset not in PRESETS:
            raise MoveError("BAD_PRESET", "непознат пресет")
        lexicon_mode = normalize_lexicon_mode(lexicon_mode)
        status = self.word_status or word_status_for_mode(lexicon_mode)
        tiles = PRESETS[preset]["tiles"]
        game = Game(2, seed=seed, mode=lexicon_mode, word_status=status,
                    bag_tiles=scaled_bag(tiles) if tiles else None)
        names = (names or ["Играч 1", "Играч 2"])[:2]
        display_names = (display_names or names)[:2]
        player_ids = (player_ids or [])[:2]
        for p, n in zip(game.players, names):
            p.name = clean_player_name(n, p.name)
        game_id = secrets.token_urlsafe(9)
        token0 = secrets.token_urlsafe(18)
        token1 = secrets.token_urlsafe(18)
        now = time.time()
        with self.lock:
            self.con.execute(
                "INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (game_id, token0, token1, preset,
                 json.dumps(game.snapshot(), ensure_ascii=False),
                 json.dumps(None), now, now))
            for index, player in enumerate(game.players):
                player_id = clean_player_id(player_ids[index] if index < len(player_ids) else "")
                display_name = clean_player_name(
                    display_names[index] if index < len(display_names) else player.name,
                    player.name)
                self._upsert_game_player(game_id, index, player_id, display_name, now)
            self.con.commit()
        return {"gameId": game_id, "tokens": [token0, token1]}

    def _row(self, game_id):
        row = self.con.execute(
            "SELECT id, token0, token1, preset, snapshot, last_move, updated_at, created_at "
            "FROM games WHERE id = ?", (game_id,)).fetchone()
        if not row:
            raise MoveError("GAME_NOT_FOUND")
        return row

    def _upsert_game_player(self, game_id, player_index, player_id, display_name, now=None):
        now = now if now is not None else time.time()
        display_name = clean_player_name(display_name, f"Играч {player_index + 1}")
        current = self.con.execute(
            "SELECT player_id, display_name FROM game_players "
            "WHERE game_id = ? AND player_index = ?",
            (game_id, int(player_index))).fetchone()
        if current:
            next_player_id = clean_player_id(player_id) or str(current[0] or "")
            self.con.execute(
                "UPDATE game_players SET player_id = ?, display_name = ?, updated_at = ? "
                "WHERE game_id = ? AND player_index = ?",
                (next_player_id, display_name, now, game_id, int(player_index)))
        else:
            self.con.execute(
                "INSERT INTO game_players VALUES (?, ?, ?, ?, ?)",
                (game_id, int(player_index), clean_player_id(player_id),
                 display_name, now))

    def _game_player_meta(self, game_id, game):
        rows = {}
        cursor = self.con.execute(
            "SELECT player_index, player_id, display_name FROM game_players "
            "WHERE game_id = ?", (game_id,))
        while True:
            row = cursor.fetchone()
            if row is None:
                break
            rows[int(row[0])] = {"playerId": str(row[1] or ""),
                                 "name": clean_player_name(row[2], f"Играч {int(row[0]) + 1}")}
        out = []
        for index, player in enumerate(game.players):
            meta = rows.get(index, {})
            out.append({
                "index": index,
                "playerId": meta.get("playerId") or f"game:{game_id}:{index}",
                "name": meta.get("name") or player.name,
                "score": int(player.score),
            })
        return out

    @staticmethod
    def _player_index(row, token):
        if token == row[1]:
            return 0
        if token == row[2]:
            return 1
        raise MoveError("BAD_TOKEN")

    def _load_game(self, row):
        data = json.loads(row[4])
        mode = normalize_lexicon_mode(data.get("mode", DEFAULT_LEXICON_MODE))
        status = self.word_status or word_status_for_mode(mode)
        data["mode"] = mode
        return Game.from_snapshot(data, word_status=status)

    def _save_game(self, game_id, game, last_move):
        updated_at = time.time()
        self.con.execute(
            "UPDATE games SET snapshot = ?, last_move = ?, updated_at = ? WHERE id = ?",
            (json.dumps(game.snapshot(), ensure_ascii=False),
             json.dumps(last_move, ensure_ascii=False), updated_at, game_id))
        self.con.commit()
        return updated_at

    def _record_event(self, game_id, player_index, player_name, action,
                      words=None, score=0, bingo=False):
        self.con.execute(
            "INSERT INTO game_events "
            "(game_id, player_index, player_name, action, words, score, bingo, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (game_id, int(player_index), clean_player_name(player_name),
             action, json.dumps(words or [], ensure_ascii=False), int(score),
             1 if bingo else 0, time.time()))

    def _player_bingos(self, game_id):
        out = {}
        cursor = self.con.execute(
            "SELECT player_index, SUM(bingo) FROM game_events "
            "WHERE game_id = ? GROUP BY player_index", (game_id,))
        while True:
            row = cursor.fetchone()
            if row is None:
                break
            out[int(row[0])] = int(row[1] or 0)
        return out

    def _update_player_stats(self, player, result, best_word, bingos):
        existing = self.con.execute(
            "SELECT games, wins, losses, ties, total_score, best_game_score, "
            "best_word, best_word_score, bingos FROM player_stats WHERE player_id = ?",
            (player["playerId"],)).fetchone()
        wins = 1 if result == "win" else 0
        losses = 1 if result == "loss" else 0
        ties = 1 if result == "tie" else 0
        best_word_text = best_word["word"] if best_word else None
        best_word_score = int(best_word["score"]) if best_word else 0
        if existing:
            games = int(existing[0]) + 1
            total_score = int(existing[4]) + int(player["score"])
            best_game_score = max(int(existing[5]), int(player["score"]))
            if int(existing[7] or 0) > best_word_score:
                best_word_text = existing[6]
                best_word_score = int(existing[7] or 0)
            self.con.execute(
                "UPDATE player_stats SET display_name = ?, games = ?, wins = ?, "
                "losses = ?, ties = ?, total_score = ?, best_game_score = ?, "
                "best_word = ?, best_word_score = ?, bingos = ?, updated_at = ? "
                "WHERE player_id = ?",
                (player["name"], games, int(existing[1]) + wins,
                 int(existing[2]) + losses, int(existing[3]) + ties, total_score,
                 best_game_score, best_word_text, best_word_score,
                 int(existing[8] or 0) + int(bingos), time.time(), player["playerId"]))
        else:
            self.con.execute(
                "INSERT INTO player_stats VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (player["playerId"], player["name"], 1, wins, losses, ties,
                 int(player["score"]), int(player["score"]), best_word_text,
                 best_word_score, int(bingos), time.time()))

    def _record_completion_if_needed(self, row, game, last_move):
        if not game.over:
            return
        game_id = row[0]
        if self.con.execute(
                "SELECT game_id FROM completed_games WHERE game_id = ?",
                (game_id,)).fetchone():
            return
        players = self._game_player_meta(game_id, game)
        standings = game.standings()
        top_score = standings[0][1] if standings else 0
        winners = [name for name, score in standings if score == top_score]
        score_values = sorted((p["score"] for p in players), reverse=True)
        score_margin = score_values[0] - score_values[1] if len(score_values) > 1 else 0
        winner_name = winners[0] if len(winners) == 1 else ""
        winner = next((p for p in players if p["name"] == winner_name), None)
        best_word = game.best_word or None
        bingos = self._player_bingos(game_id)
        completed_at = time.time()
        self.con.execute(
            "INSERT INTO completed_games VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (game_id, row[3], normalize_lexicon_mode(game.mode),
             json.dumps(players, ensure_ascii=False),
             json.dumps(standings, ensure_ascii=False),
             winner["playerId"] if winner else None, winner_name,
             json.dumps(best_word, ensure_ascii=False),
             len(game.history), sum(bingos.values()), score_values[0] if score_values else 0,
             score_margin, json.dumps(game.snapshot(), ensure_ascii=False),
             json.dumps(last_move, ensure_ascii=False), row[7], completed_at))
        for player in players:
            if len(winners) != 1:
                result = "tie"
            else:
                result = "win" if player["name"] == winner_name else "loss"
            self.con.execute(
                "INSERT INTO completed_players VALUES (?, ?, ?, ?, ?, ?)",
                (game_id, player["index"], player["playerId"], player["name"],
                 player["score"], result))
            player_best = best_word if best_word and best_word.get("player") == player["name"] else None
            self._update_player_stats(player, result, player_best,
                                      bingos.get(player["index"], 0))
        self.con.commit()

    def active_games(self):
        with self.lock:
            cursor = self.con.execute(
                "SELECT id, token0, token1, preset, snapshot, created_at, updated_at "
                "FROM games ORDER BY updated_at DESC")
            out = []
            while True:
                row = cursor.fetchone()
                if row is None:
                    break
                snapshot = json.loads(row[4])
                if snapshot.get("over"):
                    continue
                preset = row[3] if row[3] in PRESETS else "klasik"
                lexicon_mode = normalize_lexicon_mode(
                    snapshot.get("mode", DEFAULT_LEXICON_MODE))
                players = []
                for index, player in enumerate(snapshot.get("players", [])[:2]):
                    players.append({
                        "index": index,
                        "name": str(player.get("name") or f"Играч {index + 1}"),
                        "score": int(player.get("score") or 0),
                    })
                out.append({
                    "gameId": row[0],
                    "tokens": [row[1], row[2]],
                    "preset": preset,
                    "presetLabel": PRESETS[preset]["label"],
                    "lexiconMode": lexicon_mode,
                    "players": players,
                    "currentIndex": int(snapshot.get("turnIndex") or 0),
                    "over": False,
                    "createdAt": row[5],
                    "updatedAt": row[6],
                })
            return out

    def player_active_games(self, entries, player_id="", display_name=""):
        player_id = clean_player_id(player_id)
        display_name = clean_player_name(display_name, "Играч")
        active = []
        missing = []
        with self.lock:
            for entry in entries[:50]:
                game_id = str(entry.get("gameId") or entry.get("game") or "")
                token = str(entry.get("token") or "")
                if not game_id or not token:
                    continue
                try:
                    row = self._row(game_id)
                    player_index = self._player_index(row, token)
                except MoveError:
                    missing.append(game_id)
                    continue
                if player_id:
                    self._upsert_game_player(game_id, player_index, player_id, display_name)
                    self.con.commit()
                game = self._load_game(row)
                if game.over:
                    continue
                last_move = json.loads(row[5]) if row[5] else None
                active.append({
                    "gameId": game_id,
                    "playerIndex": player_index,
                    "preset": row[3],
                    "presetLabel": PRESETS.get(row[3], PRESETS["klasik"])["label"],
                    "lexiconMode": normalize_lexicon_mode(game.mode),
                    "lexicon": LEXICONS[normalize_lexicon_mode(game.mode)]["label"],
                    "players": [{"name": p.name, "score": p.score}
                                for p in game.players],
                    "currentIndex": game.turn_index,
                    "canAct": game.turn_index == player_index,
                    "lastMove": last_move,
                    "createdAt": row[7],
                    "updatedAt": row[6],
                })
        return {"ok": True, "activeGames": active, "missingGameIds": missing}

    def player_history(self, player_id):
        player_id = clean_player_id(player_id)
        if not player_id:
            return {"ok": True, "games": []}
        games = []
        with self.lock:
            cursor = self.con.execute(
                "SELECT cg.game_id, cg.preset, cg.lexicon_mode, cg.players, "
                "cg.standings, cg.winner_name, cg.best_word, cg.move_count, "
                "cg.bingo_count, cg.highest_score, cg.score_margin, cg.completed_at, "
                "cp.result, cp.score "
                "FROM completed_games cg JOIN completed_players cp ON cg.game_id = cp.game_id "
                "WHERE cp.player_id = ? ORDER BY cg.completed_at DESC LIMIT 50",
                (player_id,))
            while True:
                row = cursor.fetchone()
                if row is None:
                    break
                games.append({
                    "gameId": row[0],
                    "preset": row[1],
                    "presetLabel": PRESETS.get(row[1], PRESETS["klasik"])["label"],
                    "lexiconMode": row[2],
                    "players": json.loads(row[3]),
                    "standings": json.loads(row[4]),
                    "winnerName": row[5],
                    "bestWord": json.loads(row[6]) if row[6] else None,
                    "moveCount": int(row[7]),
                    "bingoCount": int(row[8]),
                    "highestScore": int(row[9]),
                    "scoreMargin": int(row[10]),
                    "completedAt": row[11],
                    "result": row[12],
                    "myScore": int(row[13]),
                })
        return {"ok": True, "games": games}

    def leaderboard(self):
        def rows(sql, params=()):
            out = []
            cursor = self.con.execute(sql, params)
            while True:
                row = cursor.fetchone()
                if row is None:
                    break
                out.append(row)
            return out

        with self.lock:
            highest_scores = [{
                "name": row[1], "score": int(row[2]),
            } for row in rows(
                "SELECT player_id, display_name, best_game_score FROM player_stats "
                "WHERE best_game_score > 0 ORDER BY best_game_score DESC, wins DESC LIMIT 10")]
            best_words = [{
                "name": row[1], "word": row[2], "score": int(row[3]),
            } for row in rows(
                "SELECT player_id, display_name, best_word, best_word_score FROM player_stats "
                "WHERE best_word_score > 0 ORDER BY best_word_score DESC LIMIT 10")]
            most_wins = [{
                "name": row[1], "wins": int(row[2]), "games": int(row[3]),
            } for row in rows(
                "SELECT player_id, display_name, wins, games FROM player_stats "
                "WHERE wins > 0 ORDER BY wins DESC, games ASC LIMIT 10")]
            best_win_rate = [{
                "name": row[1], "wins": int(row[2]), "games": int(row[3]),
                "winRate": round(float(row[2]) / float(row[3]), 3) if int(row[3]) else 0,
            } for row in rows(
                "SELECT player_id, display_name, wins, games FROM player_stats "
                "WHERE games >= 2 ORDER BY (wins * 1.0 / games) DESC, wins DESC LIMIT 10")]
            most_bingos = [{
                "name": row[1], "bingos": int(row[2]),
            } for row in rows(
                "SELECT player_id, display_name, bingos FROM player_stats "
                "WHERE bingos > 0 ORDER BY bingos DESC, wins DESC LIMIT 10")]
            biggest_margins = [{
                "gameId": row[0], "winner": row[1], "margin": int(row[2]),
                "completedAt": row[3],
            } for row in rows(
                "SELECT game_id, winner_name, score_margin, completed_at FROM completed_games "
                "WHERE winner_name IS NOT NULL AND winner_name != '' AND score_margin > 0 "
                "ORDER BY score_margin DESC LIMIT 10")]
        return {"ok": True, "records": {
            "highestScore": highest_scores,
            "bestWord": best_words,
            "mostWins": most_wins,
            "bestWinRate": best_win_rate,
            "mostBingos": most_bingos,
            "biggestMargin": biggest_margins,
        }}

    def state(self, game_id, token, since=None):
        with self.lock:
            try:
                since_value = float(since) if since not in (None, "") else None
            except (TypeError, ValueError):
                since_value = None
            if since_value is None:
                row = self._row(game_id)
            else:
                # Један лаган упит: када је rev исти, Turso не враћа велики
                # snapshot/last_move; када се променио, исти ред већ садржи стање.
                row = self.con.execute(
                    "SELECT id, token0, token1, preset, "
                    "CASE WHEN updated_at = ? THEN NULL ELSE snapshot END, "
                    "CASE WHEN updated_at = ? THEN NULL ELSE last_move END, "
                    "updated_at, created_at FROM games WHERE id = ?",
                    (since_value, since_value, game_id)).fetchone()
                if not row:
                    raise MoveError("GAME_NOT_FOUND")
            player_index = self._player_index(row, token)
            if since_value is not None and row[4] is None:
                return {"active": True, "unchanged": True,
                        "revision": row[6]}
            game = self._load_game(row)
            last_move = json.loads(row[5]) if row[5] else None
            return public_state(game, row[3], last_move, rack_index=player_index,
                                can_act=(game.turn_index == player_index),
                                mode="online", player_index=player_index,
                                revision=row[6])

    def preview(self, game_id, token, placements):
        with self.lock:
            row = self._row(game_id)
            player_index = self._player_index(row, token)
            game = self._load_game(row)
            if game.turn_index != player_index:
                raise MoveError("NOT_YOUR_TURN")
            result = validate_and_score(game.board, placements, game.word_status,
                                        mode=game.mode, allow_vulgar=game.allow_vulgar)
            return {"ok": True, "words": [{"word": w, "score": s}
                                          for w, s in result.words],
                    "score": result.score, "bingo": result.bingo}

    def move(self, game_id, token, placements):
        with self.lock:
            row = self._row(game_id)
            player_index = self._player_index(row, token)
            game = self._load_game(row)
            if game.turn_index != player_index:
                raise MoveError("NOT_YOUR_TURN")
            player_name = game.current.name
            result = game.play_move(placements)
            last_move = {"player": game.history[-1][0],
                         "words": [{"word": w, "score": s} for w, s in result.words],
                         "cells": [[p.row, p.col] for p in placements],
                         "score": result.score, "bingo": result.bingo}
            self._record_event(game_id, player_index, player_name, "play",
                               [{"word": w, "score": s} for w, s in result.words],
                               result.score, result.bingo)
            revision = self._save_game(game_id, game, last_move)
            self._record_completion_if_needed(row, game, last_move)
            return {"ok": True, "score": result.score,
                    "words": [{"word": w, "score": s} for w, s in result.words],
                    "bingo": result.bingo,
                    "state": public_state(
                        game, row[3], last_move, rack_index=player_index,
                        can_act=(game.turn_index == player_index), mode="online",
                        player_index=player_index, revision=revision)}

    def exchange(self, game_id, token, tiles):
        with self.lock:
            row = self._row(game_id)
            player_index = self._player_index(row, token)
            game = self._load_game(row)
            if game.turn_index != player_index:
                raise MoveError("NOT_YOUR_TURN")
            player_name = game.current.name
            game.exchange(tiles)
            last_move = {"player": game.history[-1][0], "exchange": len(tiles)}
            self._record_event(game_id, player_index, player_name, "exchange",
                               [], 0, False)
            revision = self._save_game(game_id, game, last_move)
            self._record_completion_if_needed(row, game, last_move)
            return {"ok": True, "state": public_state(
                game, row[3], last_move, rack_index=player_index,
                can_act=(game.turn_index == player_index), mode="online",
                player_index=player_index, revision=revision)}

    def pass_turn(self, game_id, token):
        with self.lock:
            row = self._row(game_id)
            player_index = self._player_index(row, token)
            game = self._load_game(row)
            if game.turn_index != player_index:
                raise MoveError("NOT_YOUR_TURN")
            player_name = game.current.name
            game.pass_turn()
            last_move = {"player": game.history[-1][0], "pass": True}
            self._record_event(game_id, player_index, player_name, "pass",
                               [], 0, False)
            revision = self._save_game(game_id, game, last_move)
            self._record_completion_if_needed(row, game, last_move)
            return {"ok": True, "state": public_state(
                game, row[3], last_move, rack_index=player_index,
                can_act=(game.turn_index == player_index), mode="online",
                player_index=player_index, revision=revision)}

    def delete_game(self, game_id, token):
        with self.lock:
            row = self._row(game_id)
            self._player_index(row, token)  # само провера да токен важи
            self.con.execute("DELETE FROM games WHERE id = ?", (game_id,))
            self.con.commit()
            return {"ok": True}


ONLINE = OnlineStore()


class Handler(BaseHTTPRequestHandler):
    server_version = "RecMec"
    sys_version = ""

    def version_string(self):
        return self.server_version

    def log_message(self, fmt, *args):  # тиши лог
        pass

    def _request_id(self):
        current = getattr(self, "_recmec_request_id", None)
        if current:
            return current
        supplied = str(self.headers.get("X-Request-ID") or "")[:80]
        if supplied and all(ch.isalnum() or ch in "-_." for ch in supplied):
            current = supplied
        else:
            current = secrets.token_hex(8)
        self._recmec_request_id = current
        return current

    def _common_headers(self, api=False):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Content-Security-Policy",
                         "frame-ancestors 'none'; base-uri 'self'; object-src 'none'")
        self.send_header("X-Request-ID", self._request_id())
        if api:
            self.send_header("Cache-Control", "no-store")

    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._common_headers(api=True)
        self.end_headers()
        self.wfile.write(body)

    def _error(self, err: MoveError, status=400):
        msg = friendly_error_message(err)
        self._json({"ok": False, "code": err.code, "message": msg,
                    "detail": err.detail}, status)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > MAX_REQUEST_BODY_BYTES:
            raise RequestBodyTooLarge()
        return json.loads(self.rfile.read(n) or b"{}")

    def _placements(self, data):
        out = []
        for p in data.get("placements", []):
            out.append(Placement(int(p["row"]), int(p["col"]),
                                 str(p["letter"]), bool(p.get("isBlank"))))
        return out

    def _base_url(self):
        configured = (os.environ.get("RECMEC_PUBLIC_BASE_URL") or
                      os.environ.get("RENDER_EXTERNAL_URL") or "").strip()
        if configured:
            parsed = urlparse(configured)
            if parsed.scheme in ("http", "https") and parsed.netloc:
                return f"{parsed.scheme}://{parsed.netloc}"
        host = self.headers.get("Host") or "127.0.0.1"
        proto = "https" if self.headers.get("X-Forwarded-Proto") == "https" else "http"
        return f"{proto}://{host}"

    def _internal_error(self):
        request_id = self._request_id()
        LOGGER.exception(
            "unhandled_request_error request_id=%s method=%s path=%s",
            request_id, self.command, urlparse(self.path).path)
        return self._json({"ok": False, "message": "интерна грешка",
                           "requestId": request_id}, 500)

    def _online_links(self, game_id, tokens):
        return [
            f"{self._base_url()}/igra?{urlencode({'game': game_id, 'token': token})}"
            for token in tokens
        ]

    def do_GET(self):
        try:
            return self._do_GET()
        except Exception:  # noqa: BLE001 — safe recovery at HTTP boundary
            return self._internal_error()

    def _do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/state":
            with HOTSEAT.lock:
                return self._json(HOTSEAT.state())
        if path == "/api/online/state":
            q = parse_qs(parsed.query)
            game_id = (q.get("game") or [""])[0]
            token = (q.get("token") or [""])[0]
            since = (q.get("since") or [None])[0]
            try:
                return self._json(ONLINE.state(game_id, token, since=since))
            except MoveError as err:
                return self._error(err, error_status(err))
            except TursoHTTPError:
                return self._error(MoveError("ONLINE_STORAGE_UNAVAILABLE"), 503)
        if path == "/api/config":
            return self._json({
                "letterPoints": LETTER_POINTS,
                "premiums": {f"{r},{c}": t for (r, c), t in PREMIUMS.items()},
                "presets": {k: v["label"] for k, v in PRESETS.items()},
                "lexicons": LEXICONS,
                "defaultLexiconMode": DEFAULT_LEXICON_MODE,
                "aiDifficulties": AI_DIFFICULTY_OPTIONS,
                "defaultAiDifficulty": DEFAULT_DIFFICULTY,
                "onlineCreateProtected": bool(online_create_key()),
                "blank": BLANK,
            })
        if path == "/api/leaderboard":
            return self._json(ONLINE.leaderboard())
        if path == "/api/health":
            return self._json({"ok": True, "service": "recmec"})
        # Статика и frontend history fallback. Све web руте без екстензије
        # добијају SPA shell; само непознате /api руте враћају JSON.
        frontend_routes = {"/", "/igraj", "/botovi", "/pravila",
                           "/partije", "/igra"}
        is_unknown_frontend_route = (
            path not in frontend_routes and
            not path.startswith("/api/") and not Path(path).suffix
        )
        is_frontend_route = path in frontend_routes or is_unknown_frontend_route
        rel = "index.html" if is_frontend_route else path.lstrip("/")
        file = (WEB_DIR / rel).resolve()
        if not str(file).startswith(str(WEB_DIR)) or not file.is_file():
            return self._json({"ok": False, "message": "не постоји"}, 404)
        ctype = {"html": "text/html", "js": "text/javascript",
                 "css": "text/css", "svg": "image/svg+xml",
                 "png": "image/png", "webp": "image/webp"}.get(
            file.suffix.lstrip("."), "application/octet-stream")
        body = file.read_bytes()
        self.send_response(404 if is_unknown_frontend_route else 200)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._common_headers()
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            data = self._body()
        except RequestBodyTooLarge:
            return self._json({"ok": False, "code": "REQUEST_TOO_LARGE",
                               "message": "захтев је превелик"}, 413)
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            return self._json({"ok": False, "message": "лош JSON"}, 400)
        try:
            with HOTSEAT.lock:
                if self.path == "/api/new-game":
                    HOTSEAT.new_game(data.get("preset", "klasik"),
                                     data.get("playerNames"),
                                     seed=data.get("seed"),
                                     vs_ai=bool(data.get("vsAi")),
                                     lexicon_mode=data.get("lexiconMode",
                                                           DEFAULT_LEXICON_MODE),
                                     ai_difficulty=data.get("aiDifficulty",
                                                            DEFAULT_DIFFICULTY))
                    return self._json({"ok": True, "state": HOTSEAT.state()})
            if self.path == "/api/online/new-game":
                require_online_create_key(data, self.headers)
                created = ONLINE.create_game(data.get("preset", "klasik"),
                                             data.get("playerNames"),
                                             seed=data.get("seed"),
                                             lexicon_mode=data.get("lexiconMode",
                                                                   DEFAULT_LEXICON_MODE),
                                             player_ids=data.get("playerIds"),
                                             display_names=data.get("displayNames"))
                links = self._online_links(created["gameId"], created["tokens"])
                return self._json({"ok": True, "gameId": created["gameId"],
                                   "links": links,
                                   "playerLinks": [{"player": i, "url": link}
                                                   for i, link in enumerate(links)]})
            if self.path == "/api/player/active-games":
                return self._json(ONLINE.player_active_games(
                    data.get("games") or [], data.get("playerId"), data.get("displayName")))
            if self.path == "/api/player/history":
                return self._json(ONLINE.player_history(data.get("playerId")))
            if self.path == "/api/online/admin/games":
                require_online_admin_key(data, self.headers)
                games = []
                for game in ONLINE.active_games():
                    links = self._online_links(game["gameId"], game["tokens"])
                    item = {k: v for k, v in game.items() if k != "tokens"}
                    item["links"] = [
                        {"player": i, "token": token, "url": links[i]}
                        for i, token in enumerate(game["tokens"])
                    ]
                    games.append(item)
                return self._json({"ok": True, "games": games})
            if self.path == "/api/report-word":
                ONLINE.add_word_report(data.get("word"), data.get("kind"),
                                       lexicon_mode=data.get("lexiconMode"),
                                       game_id=data.get("gameId"),
                                       player_name=data.get("playerName"),
                                       note=data.get("note"))
                return self._json({"ok": True})
            if self.path == "/api/online/admin/word-reports":
                require_online_admin_key(data, self.headers)
                return self._json({"ok": True, "reports": ONLINE.word_reports()})
            if self.path.startswith("/api/online/"):
                game_id = str(data.get("game") or "")
                token = str(data.get("token") or "")
                action = self.path.rsplit("/", 1)[-1]
                if action == "preview":
                    return self._json(ONLINE.preview(game_id, token, self._placements(data)))
                if action == "move":
                    return self._json(ONLINE.move(game_id, token, self._placements(data)))
                if action == "exchange":
                    return self._json(ONLINE.exchange(game_id, token,
                                                      [str(t) for t in data.get("tiles", [])]))
                if action == "pass":
                    return self._json(ONLINE.pass_turn(game_id, token))
                if action == "delete":
                    return self._json(ONLINE.delete_game(game_id, token))
                return self._json({"ok": False, "message": "непозната рута"}, 404)
            with HOTSEAT.lock:
                if HOTSEAT.game is None and not HOTSEAT.ensure_loaded():
                    return self._error(MoveError("NO_ACTIVE_GAME"), 409)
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
            return self._error(err, error_status(err))
        except TursoHTTPError:
            return self._error(MoveError("ONLINE_STORAGE_UNAVAILABLE"), 503)
        except Exception:  # noqa: BLE001 — сервер не сме да падне
            return self._internal_error()


def warm_ai_caches():
    """Учитава AI anagram-индекс унапред, у позадини, за активни фонд речи.

    load_sig_words чита цео (gzip) фонд и групише облике по анаграм-потпису;
    без овога тај трошак (десетине до стотине ms по режиму, знатно спорије на
    хладном Render диску) пада на први клик „Играј против AI" и делује као да
    се ништа не дешава.
    """
    for mode, info in LEXICONS.items():
        if not info.get("available", True):
            continue
        try:
            load_sig_words(mode)
        except OSError:
            pass


def main():
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8787"))
    if "--host" in sys.argv:
        host = sys.argv[sys.argv.index("--host") + 1]
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    threading.Thread(target=warm_ai_caches, daemon=True).start()
    server = ThreadingHTTPServer((host, port), Handler)
    if hasattr(signal, "SIGTERM"):
        signal.signal(
            signal.SIGTERM,
            lambda _signum, _frame: threading.Thread(
                target=server.shutdown, daemon=True).start())
    print(f"RečMeč server: http://{host}:{port}")
    print("Stop: Ctrl+C")
    LOGGER.info("server_started host=%s port=%s", host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        LOGGER.info("server_stopped")


if __name__ == "__main__":
    main()
