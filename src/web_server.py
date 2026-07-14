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
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import secrets
import signal
import sqlite3
import sys
import threading
import time
from collections import OrderedDict
from http.cookies import CookieError, SimpleCookie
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
from turso_http import TursoBatchError, TursoConnection, TursoHTTPError  # noqa: E402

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
    "STALE_REVISION": "Партија је у међувремену промењена. Учитај најновије стање.",
    "IDEMPOTENCY_CONFLICT": "Овај захтев је већ употребљен за други потез.",
    "BAD_ACTION_REQUEST": "Освежи страницу пре следећег онлајн потеза.",
    "BAD_PLAYER_AUTH": "Профил није потврђен на овом уређају.",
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
    if err.code in ("BAD_TOKEN", "CREATE_FORBIDDEN", "BAD_PLAYER_AUTH"):
        return 403
    if err.code == "GAME_NOT_FOUND":
        return 404
    if err.code in ("NOT_YOUR_TURN", "NO_ACTIVE_GAME", "STALE_REVISION",
                    "IDEMPOTENCY_CONFLICT"):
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


HOTSEAT_SESSION_COOKIE = "recmec_hotseat"
HOTSEAT_SESSION_TTL_SECONDS = 24 * 60 * 60
HOTSEAT_SESSION_MAX = 256


class HotSeatSessions:
    """Bounded LRU registry; једна локална партија по browser сесији."""

    def __init__(self, save_dir=None, max_sessions=HOTSEAT_SESSION_MAX,
                 ttl_seconds=HOTSEAT_SESSION_TTL_SECONDS, initial=None):
        self.save_dir = Path(save_dir or (LOCAL_DIR / "saves" / "sessions"))
        self.save_dir.mkdir(parents=True, exist_ok=True)
        self.max_sessions = max(1, int(max_sessions))
        self.ttl_seconds = max(60, int(ttl_seconds))
        self.initial = initial
        self.lock = threading.Lock()
        self.sessions = OrderedDict()
        self._remove_expired_files()

    @staticmethod
    def _valid_id(session_id):
        return (24 <= len(session_id or "") <= 64 and
                all(ch.isalnum() or ch in "-_" for ch in session_id))

    def _path(self, session_id):
        return self.save_dir / f"{session_id}.json"

    def _delete_snapshot(self, hotseat):
        path = Path(hotseat.save_path)
        if path.parent == self.save_dir:
            try:
                path.unlink()
            except FileNotFoundError:
                pass

    def _remove_expired_files(self):
        cutoff = time.time() - self.ttl_seconds
        for path in self.save_dir.glob("*.json"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
            except FileNotFoundError:
                pass

    def _prune(self, now):
        expired = [session_id for session_id, (seen, _, active) in self.sessions.items()
                   if active == 0 and now - seen > self.ttl_seconds]
        for session_id in expired:
            _, hotseat, _ = self.sessions.pop(session_id)
            self._delete_snapshot(hotseat)
        while len(self.sessions) >= self.max_sessions:
            removable = next((session_id for session_id, (_, _, active)
                              in self.sessions.items() if active == 0), None)
            if removable is None:
                break
            _, hotseat, _ = self.sessions.pop(removable)
            self._delete_snapshot(hotseat)

    def get(self, supplied_id=None):
        now = time.time()
        supplied_valid = self._valid_id(supplied_id)
        session_id = supplied_id if supplied_valid else secrets.token_urlsafe(24)
        with self.lock:
            existing = self.sessions.pop(session_id, None)
            if existing is not None:
                hotseat = existing[1]
                self.sessions[session_id] = (now, hotseat, existing[2] + 1)
                return session_id, hotseat, False
            self._prune(now)
            if self.initial is not None and not self.sessions:
                hotseat = self.initial
                self.initial = None
            else:
                hotseat = HotSeat(save_path=self._path(session_id), autoload=True)
            self.sessions[session_id] = (now, hotseat, 1)
            return session_id, hotseat, not supplied_valid

    def release(self, session_id):
        with self.lock:
            existing = self.sessions.get(session_id)
            if existing is None:
                return
            self.sessions[session_id] = (
                time.time(), existing[1], max(0, existing[2] - 1))

    def replace_for_testing(self, session_id, hotseat):
        """Test hook за проверу reload-а без мењања production API-ја."""
        with self.lock:
            existing = self.sessions.get(session_id)
            if existing is None:
                self.initial = hotseat
                return
            self.sessions[session_id] = (existing[0], hotseat, existing[2])


HOTSEAT = HotSeat()
HOTSEAT_SESSIONS = HotSeatSessions()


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
        game_columns = set()
        game_column_rows = self.con.execute("PRAGMA table_info(games)")
        while True:
            column = game_column_rows.fetchone()
            if column is None:
                break
            game_columns.add(str(column[1]))
        if "revision" not in game_columns:
            self.con.execute(
                "ALTER TABLE games ADD COLUMN revision INTEGER NOT NULL DEFAULT 0")
        self.con.execute("""
            CREATE TABLE IF NOT EXISTS online_requests (
                game_id TEXT NOT NULL,
                request_id TEXT NOT NULL,
                player_index INTEGER NOT NULL,
                action TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                base_revision INTEGER NOT NULL,
                response TEXT NOT NULL,
                created_at REAL NOT NULL,
                PRIMARY KEY (game_id, request_id)
            )
        """)
        self.con.execute("""
            CREATE TRIGGER IF NOT EXISTS trg_online_requests_revision_guard
            BEFORE INSERT ON online_requests
            FOR EACH ROW
            WHEN COALESCE(
                (SELECT revision FROM games WHERE id = NEW.game_id), -1
            ) != NEW.base_revision
            BEGIN
                SELECT RAISE(ABORT, 'STALE_REVISION');
            END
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
            CREATE TABLE IF NOT EXISTS player_credentials (
                player_id TEXT PRIMARY KEY,
                secret_hash TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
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
            statements = [(
                "INSERT INTO games "
                "(id, token0, token1, preset, snapshot, last_move, created_at, "
                "updated_at, revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (game_id, token0, token1, preset,
                 json.dumps(game.snapshot(), ensure_ascii=False),
                 json.dumps(None), now, now, 0),
            )]
            for index, player in enumerate(game.players):
                player_id = clean_player_id(player_ids[index] if index < len(player_ids) else "")
                display_name = clean_player_name(
                    display_names[index] if index < len(display_names) else player.name,
                    player.name)
                statements.append((
                    "INSERT INTO game_players "
                    "(game_id, player_index, player_id, display_name, updated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (game_id, index, player_id, display_name, now),
                ))
            self._execute_transaction(statements)
        return {"gameId": game_id, "tokens": [token0, token1]}

    def _row(self, game_id):
        row = self.con.execute(
            "SELECT id, token0, token1, preset, snapshot, last_move, updated_at, "
            "created_at, revision "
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
            current_player_id = clean_player_id(current[0])
            next_player_id = current_player_id or clean_player_id(player_id)
            self.con.execute(
                "UPDATE game_players SET player_id = ?, display_name = ?, updated_at = ? "
                "WHERE game_id = ? AND player_index = ?",
                (next_player_id, display_name, now, game_id, int(player_index)))
        else:
            self.con.execute(
                "INSERT INTO game_players VALUES (?, ?, ?, ?, ?)",
                (game_id, int(player_index), clean_player_id(player_id),
                 display_name, now))
            next_player_id = clean_player_id(player_id)
        return next_player_id

    @staticmethod
    def _player_secret_hash(secret):
        return hashlib.sha256(str(secret or "").encode("utf-8")).hexdigest()

    def _ensure_player_credential(self, player_id, supplied_secret, has_proof):
        if not player_id:
            return None
        current = self.con.execute(
            "SELECT secret_hash FROM player_credentials WHERE player_id = ?",
            (player_id,)).fetchone()
        supplied_hash = self._player_secret_hash(supplied_secret)
        if current and supplied_secret and hmac.compare_digest(
                str(current[0]), supplied_hash):
            return None
        if not has_proof:
            return None
        secret = secrets.token_urlsafe(32)
        now = time.time()
        self.con.execute(
            "INSERT INTO player_credentials "
            "(player_id, secret_hash, created_at, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(player_id) DO UPDATE SET "
            "secret_hash = excluded.secret_hash, updated_at = excluded.updated_at",
            (player_id, self._player_secret_hash(secret), now, now))
        self.con.commit()
        return secret

    def _require_player_credential(self, player_id, supplied_secret):
        current = self.con.execute(
            "SELECT secret_hash FROM player_credentials WHERE player_id = ?",
            (player_id,)).fetchone()
        supplied_hash = self._player_secret_hash(supplied_secret)
        if (not current or not supplied_secret or not hmac.compare_digest(
                str(current[0]), supplied_hash)):
            raise MoveError("BAD_PLAYER_AUTH")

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

    @staticmethod
    def _action_request(expected_revision, request_id):
        if isinstance(expected_revision, bool):
            raise MoveError("BAD_ACTION_REQUEST")
        try:
            revision = int(expected_revision)
        except (TypeError, ValueError):
            raise MoveError("BAD_ACTION_REQUEST")
        if revision < 0 or str(expected_revision).strip() != str(revision):
            raise MoveError("BAD_ACTION_REQUEST")
        request_id = str(request_id or "")
        if not 8 <= len(request_id) <= 100 or not all(
                ch.isalnum() or ch in "-_.:" for ch in request_id):
            raise MoveError("BAD_ACTION_REQUEST")
        return revision, request_id

    @staticmethod
    def _action_payload_hash(action, payload):
        canonical = json.dumps(
            {"action": action, "payload": payload}, ensure_ascii=False,
            sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _stored_action_response(self, game_id, player_index, request_id,
                                action, payload_hash, base_revision):
        stored = self.con.execute(
            "SELECT player_index, action, payload_hash, base_revision, response "
            "FROM online_requests WHERE game_id = ? AND request_id = ?",
            (game_id, request_id)).fetchone()
        return self._validate_stored_action(
            stored, player_index, action, payload_hash, base_revision)

    @staticmethod
    def _validate_stored_action(stored, player_index, action, payload_hash,
                                base_revision):
        if stored is None:
            return None
        if (int(stored[0]) != int(player_index) or stored[1] != action or
                stored[2] != payload_hash or int(stored[3]) != int(base_revision)):
            raise MoveError("IDEMPOTENCY_CONFLICT")
        return json.loads(stored[4])

    def _action_row(self, game_id, request_id):
        joined = self.con.execute(
            "SELECT g.id, g.token0, g.token1, g.preset, g.snapshot, "
            "g.last_move, g.updated_at, g.created_at, g.revision, "
            "r.player_index, r.action, r.payload_hash, r.base_revision, r.response "
            "FROM games g LEFT JOIN online_requests r "
            "ON r.game_id = g.id AND r.request_id = ? WHERE g.id = ?",
            (request_id, game_id)).fetchone()
        if joined is None:
            raise MoveError("GAME_NOT_FOUND")
        row = tuple(joined[:9])
        stored = tuple(joined[9:]) if joined[9] is not None else None
        return row, stored

    def _execute_transaction(self, statements):
        if isinstance(self.con, TursoConnection):
            self.con.batch(statements, mode="immediate")
            return
        try:
            self.con.execute("BEGIN IMMEDIATE")
            for sql, params in statements:
                self.con.execute(sql, params)
            self.con.commit()
        except Exception:
            self.con.rollback()
            raise

    @staticmethod
    def _event_statement(game_id, player_index, player_name, action,
                         words=None, score=0, bingo=False, created_at=None):
        return (
            "INSERT INTO game_events "
            "(game_id, player_index, player_name, action, words, score, bingo, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (game_id, int(player_index), clean_player_name(player_name), action,
             json.dumps(words or [], ensure_ascii=False), int(score),
             1 if bingo else 0,
             created_at if created_at is not None else time.time()),
        )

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

    @staticmethod
    def _player_stats_statement(player, result, best_word, bingos, updated_at):
        wins = 1 if result == "win" else 0
        losses = 1 if result == "loss" else 0
        ties = 1 if result == "tie" else 0
        best_word_text = best_word["word"] if best_word else None
        best_word_score = int(best_word["score"]) if best_word else 0
        return (
            "INSERT INTO player_stats "
            "(player_id, display_name, games, wins, losses, ties, total_score, "
            "best_game_score, best_word, best_word_score, bingos, updated_at) "
            "VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(player_id) DO UPDATE SET "
            "display_name = excluded.display_name, "
            "games = player_stats.games + 1, "
            "wins = player_stats.wins + excluded.wins, "
            "losses = player_stats.losses + excluded.losses, "
            "ties = player_stats.ties + excluded.ties, "
            "total_score = player_stats.total_score + excluded.total_score, "
            "best_game_score = MAX(player_stats.best_game_score, "
            "excluded.best_game_score), "
            "best_word = CASE WHEN excluded.best_word_score > "
            "player_stats.best_word_score THEN excluded.best_word "
            "ELSE player_stats.best_word END, "
            "best_word_score = MAX(player_stats.best_word_score, "
            "excluded.best_word_score), "
            "bingos = player_stats.bingos + excluded.bingos, "
            "updated_at = excluded.updated_at",
            (player["playerId"], player["name"], wins, losses, ties,
             int(player["score"]), int(player["score"]), best_word_text,
             best_word_score, int(bingos), updated_at),
        )

    def _completion_statements(self, row, game, last_move,
                               event_player_index, event_bingo, completed_at):
        if not game.over:
            return []
        game_id = row[0]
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
        if event_bingo:
            bingos[event_player_index] = bingos.get(event_player_index, 0) + 1
        statements = [(
            "INSERT INTO completed_games VALUES "
            "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (game_id, row[3], normalize_lexicon_mode(game.mode),
             json.dumps(players, ensure_ascii=False),
             json.dumps(standings, ensure_ascii=False),
             winner["playerId"] if winner else None, winner_name,
             json.dumps(best_word, ensure_ascii=False), len(game.history),
             sum(bingos.values()), score_values[0] if score_values else 0,
             score_margin, json.dumps(game.snapshot(), ensure_ascii=False),
             json.dumps(last_move, ensure_ascii=False), row[7], completed_at),
        )]
        for player in players:
            if len(winners) != 1:
                result = "tie"
            else:
                result = "win" if player["name"] == winner_name else "loss"
            statements.append((
                "INSERT INTO completed_players VALUES (?, ?, ?, ?, ?, ?)",
                (game_id, player["index"], player["playerId"], player["name"],
                 player["score"], result)))
            player_best = best_word if best_word and best_word.get("player") == player["name"] else None
            statements.append(self._player_stats_statement(
                player, result, player_best, bingos.get(player["index"], 0),
                completed_at))
        return statements

    def _commit_action(self, row, game, player_index, player_name, action,
                       payload_hash, base_revision, request_id, last_move,
                       response, words=None, score=0, bingo=False):
        game_id = row[0]
        updated_at = time.time()
        next_revision = base_revision + 1
        response_json = json.dumps(response, ensure_ascii=False)
        statements = [(
            "INSERT INTO online_requests "
            "(game_id, request_id, player_index, action, payload_hash, "
            "base_revision, response, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (game_id, request_id, int(player_index), action, payload_hash,
             int(base_revision), response_json, updated_at),
        ), (
            "UPDATE games SET snapshot = ?, last_move = ?, updated_at = ?, "
            "revision = ? WHERE id = ? AND revision = ?",
            (json.dumps(game.snapshot(), ensure_ascii=False),
             json.dumps(last_move, ensure_ascii=False), updated_at,
             next_revision, game_id, base_revision),
        ), self._event_statement(
            game_id, player_index, player_name, action, words, score, bingo,
            created_at=updated_at)]
        statements.extend(self._completion_statements(
            row, game, last_move, player_index, bingo, updated_at))
        statements.append((
            "DELETE FROM online_requests WHERE game_id = ? AND request_id NOT IN "
            "(SELECT request_id FROM online_requests WHERE game_id = ? "
            "ORDER BY created_at DESC LIMIT 64)",
            (game_id, game_id),
        ))
        try:
            self._execute_transaction(statements)
        except (sqlite3.IntegrityError, TursoBatchError) as err:
            duplicate = self._stored_action_response(
                game_id, player_index, request_id, action, payload_hash,
                base_revision)
            if duplicate is not None:
                return duplicate
            latest = self._row(game_id)
            if int(latest[8]) != int(base_revision) or "STALE_REVISION" in str(err):
                raise MoveError("STALE_REVISION") from err
            raise
        return response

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

    def player_active_games(self, entries, player_id="", display_name="",
                            player_auth=""):
        player_id = clean_player_id(player_id)
        display_name = clean_player_name(display_name, "Играч")
        active = []
        missing = []
        has_credential_proof = False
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
                    effective_player_id = self._upsert_game_player(
                        game_id, player_index, player_id, display_name)
                    has_credential_proof = (has_credential_proof or
                                            effective_player_id == player_id)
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
            issued_auth = self._ensure_player_credential(
                player_id, player_auth, has_credential_proof)
        response = {"ok": True, "activeGames": active,
                    "missingGameIds": missing}
        if issued_auth:
            response["playerAuth"] = issued_auth
        return response

    def player_history(self, player_id, player_auth=""):
        player_id = clean_player_id(player_id)
        if not player_id:
            return {"ok": True, "games": []}
        games = []
        with self.lock:
            self._require_player_credential(player_id, player_auth)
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
                since_value = int(since) if since not in (None, "") else None
            except (TypeError, ValueError):
                since_value = None
            if since_value is None:
                row = self._row(game_id)
            else:
                # Један лаган упит: када је rev исти, Turso не враћа велики
                # snapshot/last_move; када се променио, исти ред већ садржи стање.
                row = self.con.execute(
                    "SELECT id, token0, token1, preset, "
                    "CASE WHEN revision = ? THEN NULL ELSE snapshot END, "
                    "CASE WHEN revision = ? THEN NULL ELSE last_move END, "
                    "updated_at, created_at, revision FROM games WHERE id = ?",
                    (since_value, since_value, game_id)).fetchone()
                if not row:
                    raise MoveError("GAME_NOT_FOUND")
            player_index = self._player_index(row, token)
            if since_value is not None and row[4] is None:
                return {"active": True, "unchanged": True,
                        "revision": row[8]}
            game = self._load_game(row)
            last_move = json.loads(row[5]) if row[5] else None
            return public_state(game, row[3], last_move, rack_index=player_index,
                                can_act=(game.turn_index == player_index),
                                mode="online", player_index=player_index,
                                revision=row[8])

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

    def move(self, game_id, token, placements, expected_revision, request_id):
        with self.lock:
            base_revision, request_id = self._action_request(
                expected_revision, request_id)
            row, stored = self._action_row(game_id, request_id)
            player_index = self._player_index(row, token)
            payload = [[p.row, p.col, p.letter, bool(p.is_blank)]
                       for p in placements]
            payload_hash = self._action_payload_hash("play", payload)
            duplicate = self._validate_stored_action(
                stored, player_index, "play", payload_hash, base_revision)
            if duplicate is not None:
                return duplicate
            if int(row[8]) != base_revision:
                raise MoveError("STALE_REVISION")
            game = self._load_game(row)
            if game.turn_index != player_index:
                raise MoveError("NOT_YOUR_TURN")
            player_name = game.current.name
            result = game.play_move(placements)
            last_move = {"player": game.history[-1][0],
                         "words": [{"word": w, "score": s} for w, s in result.words],
                         "cells": [[p.row, p.col] for p in placements],
                         "score": result.score, "bingo": result.bingo}
            words = [{"word": w, "score": s} for w, s in result.words]
            response = {
                "ok": True, "score": result.score, "words": words,
                "bingo": result.bingo,
                "state": public_state(
                    game, row[3], last_move, rack_index=player_index,
                    can_act=(game.turn_index == player_index), mode="online",
                    player_index=player_index, revision=base_revision + 1),
            }
            return self._commit_action(
                row, game, player_index, player_name, "play", payload_hash,
                base_revision, request_id, last_move, response, words,
                result.score, result.bingo)

    def exchange(self, game_id, token, tiles, expected_revision, request_id):
        with self.lock:
            base_revision, request_id = self._action_request(
                expected_revision, request_id)
            row, stored = self._action_row(game_id, request_id)
            player_index = self._player_index(row, token)
            payload_hash = self._action_payload_hash("exchange", list(tiles))
            duplicate = self._validate_stored_action(
                stored, player_index, "exchange", payload_hash, base_revision)
            if duplicate is not None:
                return duplicate
            if int(row[8]) != base_revision:
                raise MoveError("STALE_REVISION")
            game = self._load_game(row)
            if game.turn_index != player_index:
                raise MoveError("NOT_YOUR_TURN")
            player_name = game.current.name
            game.exchange(tiles)
            last_move = {"player": game.history[-1][0], "exchange": len(tiles)}
            response = {"ok": True, "state": public_state(
                game, row[3], last_move, rack_index=player_index,
                can_act=(game.turn_index == player_index), mode="online",
                player_index=player_index, revision=base_revision + 1)}
            return self._commit_action(
                row, game, player_index, player_name, "exchange", payload_hash,
                base_revision, request_id, last_move, response)

    def pass_turn(self, game_id, token, expected_revision, request_id):
        with self.lock:
            base_revision, request_id = self._action_request(
                expected_revision, request_id)
            row, stored = self._action_row(game_id, request_id)
            player_index = self._player_index(row, token)
            payload_hash = self._action_payload_hash("pass", {})
            duplicate = self._validate_stored_action(
                stored, player_index, "pass", payload_hash, base_revision)
            if duplicate is not None:
                return duplicate
            if int(row[8]) != base_revision:
                raise MoveError("STALE_REVISION")
            game = self._load_game(row)
            if game.turn_index != player_index:
                raise MoveError("NOT_YOUR_TURN")
            player_name = game.current.name
            game.pass_turn()
            last_move = {"player": game.history[-1][0], "pass": True}
            response = {"ok": True, "state": public_state(
                game, row[3], last_move, rack_index=player_index,
                can_act=(game.turn_index == player_index), mode="online",
                player_index=player_index, revision=base_revision + 1)}
            return self._commit_action(
                row, game, player_index, player_name, "pass", payload_hash,
                base_revision, request_id, last_move, response)

    def delete_game(self, game_id, token):
        with self.lock:
            row = self._row(game_id)
            self._player_index(row, token)  # само провера да токен важи
            self.con.execute("DELETE FROM games WHERE id = ?", (game_id,))
            self.con.commit()
            return {"ok": True}


ONLINE = OnlineStore()


class RequestRateLimiter:
    def __init__(self, max_keys=4096, enabled=True):
        self.max_keys = max(64, int(max_keys))
        self.enabled = bool(enabled)
        self.lock = threading.Lock()
        self.buckets = OrderedDict()

    def allow(self, key, per_minute, burst):
        if not self.enabled:
            return True
        now = time.monotonic()
        rate = float(per_minute) / 60.0
        burst = float(burst)
        with self.lock:
            previous = self.buckets.pop(key, None)
            if previous is None:
                tokens = burst
            else:
                tokens = min(burst, previous[0] + (now - previous[1]) * rate)
            allowed = tokens >= 1.0
            if allowed:
                tokens -= 1.0
            self.buckets[key] = (tokens, now)
            while len(self.buckets) > self.max_keys:
                self.buckets.popitem(last=False)
            return allowed


RATE_LIMITER = RequestRateLimiter(
    enabled=os.environ.get("RECMEC_RATE_LIMITING", "1") != "0")


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, server_address, handler_class, max_workers=None):
        if max_workers is None:
            try:
                max_workers = int(os.environ.get("RECMEC_MAX_REQUESTS", "32"))
            except ValueError:
                max_workers = 32
        self.max_workers = max(4, min(int(max_workers), 128))
        self._request_slots = threading.BoundedSemaphore(self.max_workers)
        super().__init__(server_address, handler_class)

    def process_request(self, request, client_address):
        if not self._request_slots.acquire(blocking=False):
            body = json.dumps({
                "ok": False,
                "code": "SERVER_BUSY",
                "message": "Сервер је тренутно заузет. Покушај поново.",
            }, ensure_ascii=False).encode("utf-8")
            response = (
                "HTTP/1.1 503 Service Unavailable\r\n"
                "Content-Type: application/json; charset=utf-8\r\n"
                f"Content-Length: {len(body)}\r\n"
                "Cache-Control: no-store\r\n"
                "Retry-After: 1\r\n"
                "X-Content-Type-Options: nosniff\r\n"
                "Connection: close\r\n\r\n"
            ).encode("ascii") + body
            try:
                request.sendall(response)
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._request_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._request_slots.release()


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

    def _hotseat(self):
        current = getattr(self, "_recmec_hotseat", None)
        if current is not None:
            return current
        supplied_id = None
        raw_cookie = self.headers.get("Cookie") or ""
        if raw_cookie:
            try:
                cookies = SimpleCookie()
                cookies.load(raw_cookie)
                morsel = cookies.get(HOTSEAT_SESSION_COOKIE)
                supplied_id = morsel.value if morsel else None
            except CookieError:
                supplied_id = None
        session_id, hotseat, set_cookie = HOTSEAT_SESSIONS.get(supplied_id)
        if set_cookie:
            secure = (self.headers.get("X-Forwarded-Proto") == "https")
            value = (f"{HOTSEAT_SESSION_COOKIE}={session_id}; Path=/; "
                     f"Max-Age={HOTSEAT_SESSION_TTL_SECONDS}; HttpOnly; "
                     "SameSite=Lax")
            if secure:
                value += "; Secure"
            self._recmec_hotseat_cookie = value
        self._recmec_hotseat_session_id = session_id
        self._recmec_hotseat = hotseat
        return hotseat

    def _release_hotseat(self):
        session_id = getattr(self, "_recmec_hotseat_session_id", None)
        if session_id:
            HOTSEAT_SESSIONS.release(session_id)
            self._recmec_hotseat_session_id = None

    def _rate_identity(self, data=None):
        token = ""
        parsed = urlparse(self.path)
        if data:
            token = str(data.get("token") or "")
        elif parsed.path == "/api/online/state":
            token = (parse_qs(parsed.query).get("token") or [""])[0]
        address = str(self.client_address[0])
        if os.environ.get("RENDER"):
            forwarded = (self.headers.get("X-Forwarded-For") or "").split(",")[-1].strip()
            try:
                address = str(ipaddress.ip_address(forwarded))
            except ValueError:
                pass
        identities = [f"ip:{address}"]
        if token:
            digest = hashlib.sha256(token.encode("utf-8")).hexdigest()[:24]
            identities.append(f"token:{digest}")
        return identities

    def _allow_request(self, data=None):
        path = urlparse(self.path).path
        if path == "/api/health" or not path.startswith("/api/"):
            return True
        if path in ("/api/state", "/api/online/state"):
            per_minute, burst = 600, 120
        elif path in ("/api/preview", "/api/online/preview"):
            per_minute, burst = 600, 120
        elif path in ("/api/move", "/api/exchange", "/api/pass",
                      "/api/online/move", "/api/online/exchange",
                      "/api/online/pass", "/api/online/delete"):
            per_minute, burst = 120, 30
        elif path in ("/api/new-game", "/api/online/new-game"):
            per_minute, burst = 30, 10
        elif path == "/api/report-word":
            per_minute, burst = 12, 4
        else:
            per_minute, burst = 120, 30
        return all(RATE_LIMITER.allow((path, identity), per_minute, burst)
                   for identity in self._rate_identity(data))

    def _rate_limited(self):
        return self._json({
            "ok": False,
            "code": "RATE_LIMITED",
            "message": "Превише захтева. Покушај поново за тренутак.",
        }, 429)

    def _common_headers(self, api=False):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Content-Security-Policy",
                         "frame-ancestors 'none'; base-uri 'self'; object-src 'none'")
        self.send_header("X-Request-ID", self._request_id())
        session_cookie = getattr(self, "_recmec_hotseat_cookie", None)
        if session_cookie:
            self.send_header("Set-Cookie", session_cookie)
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
            if not self._allow_request():
                return self._rate_limited()
            return self._do_GET()
        except Exception:  # noqa: BLE001 — safe recovery at HTTP boundary
            return self._internal_error()
        finally:
            self._release_hotseat()

    def _do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/state":
            hotseat = self._hotseat()
            with hotseat.lock:
                return self._json(hotseat.state())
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
        if not self._allow_request(data):
            return self._rate_limited()
        try:
            if self.path == "/api/new-game":
                hotseat = self._hotseat()
                with hotseat.lock:
                    hotseat.new_game(data.get("preset", "klasik"),
                                     data.get("playerNames"), seed=data.get("seed"),
                                     vs_ai=bool(data.get("vsAi")),
                                     lexicon_mode=data.get(
                                         "lexiconMode", DEFAULT_LEXICON_MODE),
                                     ai_difficulty=data.get(
                                         "aiDifficulty", DEFAULT_DIFFICULTY))
                    return self._json({"ok": True, "state": hotseat.state()})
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
                    data.get("games") or [], data.get("playerId"),
                    data.get("displayName"), data.get("playerAuth")))
            if self.path == "/api/player/history":
                return self._json(ONLINE.player_history(
                    data.get("playerId"), data.get("playerAuth")))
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
                    return self._json(ONLINE.move(
                        game_id, token, self._placements(data),
                        data.get("revision"), data.get("requestId")))
                if action == "exchange":
                    return self._json(ONLINE.exchange(game_id, token,
                                                      [str(t) for t in data.get("tiles", [])],
                                                      data.get("revision"),
                                                      data.get("requestId")))
                if action == "pass":
                    return self._json(ONLINE.pass_turn(
                        game_id, token, data.get("revision"),
                        data.get("requestId")))
                if action == "delete":
                    return self._json(ONLINE.delete_game(game_id, token))
                return self._json({"ok": False, "message": "непозната рута"}, 404)
            if self.path in {"/api/preview", "/api/move", "/api/exchange",
                             "/api/pass"}:
                hotseat = self._hotseat()
                with hotseat.lock:
                    if hotseat.game is None and not hotseat.ensure_loaded():
                        return self._error(MoveError("NO_ACTIVE_GAME"), 409)
                    if self.path == "/api/preview":
                        return self._json(hotseat.preview(data))
                    if self.path == "/api/move":
                        return self._json(hotseat.move(data))
                    if self.path == "/api/exchange":
                        return self._json(hotseat.exchange(data))
                    return self._json(hotseat.pass_turn())
            return self._json({"ok": False, "message": "непозната рута"}, 404)
        except MoveError as err:
            return self._error(err, error_status(err))
        except TursoHTTPError:
            return self._error(MoveError("ONLINE_STORAGE_UNAVAILABLE"), 503)
        except Exception:  # noqa: BLE001 — сервер не сме да падне
            return self._internal_error()
        finally:
            self._release_hotseat()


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
    server = BoundedThreadingHTTPServer((host, port), Handler)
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
