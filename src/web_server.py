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
Подразумевано: 2 играча, кеса 100+2 (класик), standard речник,
casual валидација — нелегалан потез се одбија без казне.
"""
import json
import os
import secrets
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
from ai_player import AI_DIFFICULTIES, DEFAULT_DIFFICULTY, MediumAI, normalize_difficulty  # noqa: E402
from game import Game, SqliteWordStatus  # noqa: E402
from game_engine import (BLANK, BOARD_SIZE, LETTER_POINTS, MoveError,  # noqa: E402
                         Placement, load_premiums, validate_and_score)
from turso_http import TursoConnection, TursoHTTPError  # noqa: E402

WEB_DIR = ROOT / "web"
LOCAL_DIR = Path(os.environ.get("SLOVOBOJ_LOCAL_DIR", ROOT / ".local"))
SAVE_PATH = LOCAL_DIR / "saves" / "hotseat-current.json"
ONLINE_DB = Path(os.environ.get(
    "SLOVOBOJ_ONLINE_DB",
    LOCAL_DIR / "online" / "slovoboj-online.sqlite"))
LOCAL_REFERENCE_LEXICON_DB = Path(os.environ.get(
    "SLOVOBOJ_LOCAL_REFERENCE_LEXICON_DB",
    LOCAL_DIR / "lexicon" / "local-reference-filtered-v1" / "lexicon.sqlite"))
PRAVI_RECNIK_DB = Path(os.environ.get(
    "SLOVOBOJ_PRAVI_RECNIK_DB",
    LOCAL_DIR / "lexicon" / "pravi-recnik" / "lexicon.sqlite"))
LEXICON_MANIFEST = ROOT / "data" / "lexicon" / "manifest.json"
TURSO_DATABASE_URL = os.environ.get("TURSO_DATABASE_URL", "").strip()
TURSO_AUTH_TOKEN = os.environ.get("TURSO_AUTH_TOKEN", "").strip()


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


STANDARD_WORD_COUNT = lexicon_sqlite_word_count(LOCAL_REFERENCE_LEXICON_DB)
PRAVI_WORD_COUNT = lexicon_sqlite_word_count(PRAVI_RECNIK_DB)
STRICT_WORD_COUNT = manifest_artifact_entries("competition")
BETA_WORD_COUNT = manifest_artifact_entries("home_beta")
LEXICONS = {
    "pravi": {
        "label": "Прави речник",
        "badge": "речник: Прави",
        "short": "Локални речник из Матице",
        "description": ("Локални речник направљен из приватног PDF-а Речника "
                        "српскога језика Матице српске. Садржи све издвојене "
                        "играчке одреднице и поуздано генерисане облике за њих, "
                        "без властитих имена и скраћеница; артефакт је само за "
                        "овај уређај."),
        "beta": False,
        "localOnly": True,
        "available": PRAVI_RECNIK_DB.exists(),
        "wordCount": PRAVI_WORD_COUNT,
        "wordCountLabel": count_label(PRAVI_WORD_COUNT),
    },
    "standard": {
        "label": "standard",
        "badge": "речник: standard",
        "short": "Основни речник",
        "description": ("Основни речник за нормалну игру: конзервативан, "
                        "верзионисан и без личних имена и топонима. На овом "
                        "уређају користи локални reference-filtered индекс "
                        "када је генерисан."),
        "beta": False,
        "localOnly": True,
        "available": LOCAL_REFERENCE_LEXICON_DB.exists(),
        "wordCount": STANDARD_WORD_COUNT,
        "wordCountLabel": count_label(STANDARD_WORD_COUNT),
    },
    "strict": {
        "label": "strict",
        "badge": "речник: strict",
        "short": "Строжи речник",
        "description": ("Прихвата само очишћене/потврђене облике. Не прихвата "
                        "beta, review_required, лична имена, топониме и "
                        "вулгарне речи."),
        "beta": False,
        "available": True,
        "wordCount": STRICT_WORD_COUNT,
        "wordCountLabel": count_label(STRICT_WORD_COUNT),
    },
    "beta": {
        "label": "beta",
        "badge": "речник: beta · PLAYTEST",
        "short": "Шири playtest речник",
        "description": ("Шири playtest речник за хватање спорних случајева. "
                        "Прихвата strict речи + нерешене beta облике; није "
                        "ауторитативан за озбиљне партије."),
        "beta": True,
        "available": True,
        "wordCount": BETA_WORD_COUNT,
        "wordCountLabel": count_label(BETA_WORD_COUNT),
    },
}
LEGACY_LEXICON_ALIASES = {
    "v1": "standard",
    "competition": "strict",
    "home": "beta",
    "home_beta": "beta",
}
ENGINE_LEXICON_MODES = {
    "pravi": "pravi",
    "standard": "standard",
    "strict": "competition",
    "beta": "home",
}
DEFAULT_LEXICON_MODE = ("pravi" if LEXICONS["pravi"]["available"]
                        else "standard" if LEXICONS["standard"]["available"]
                        else "strict")

PRESETS = {
    "klasik": {"label": "Класик (100+2)", "tiles": None},
    "brza": {"label": "Брза (80+2)", "tiles": 80},
    "blic": {"label": "Блиц (60+2)", "tiles": 60},
}
AI_DIFFICULTY_OPTIONS = {
    key: {"label": value["label"]}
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
    "WORD_NOT_VALID": "Реч није у речнику: ",
    "TILE_NOT_ON_RACK": "Та плочица није на твом сталку.",
    "EXCHANGE_COUNT": "Замена мења 1 до 7 плочица.",
    "EXCHANGE_BAG_LOW": "Замена је могућа само док у кеси има бар 7 плочица.",
    "INVALID_LETTER": "Непознато слово.",
    "GAME_NOT_FOUND": "Партија није пронађена.",
    "BAD_TOKEN": "Линк није исправан.",
    "NOT_YOUR_TURN": "Није твој потез.",
    "CREATE_FORBIDDEN": "Online партију може да направи само власник beta кода.",
    "AI_UNAVAILABLE": "AI тренутно нема потез.",
    "ONLINE_STORAGE_UNAVAILABLE": "Онлајн партија тренутно није доступна "
                                  "(мрежни проблем). Покушај поново за тренутак.",
}


def friendly_error_message(err):
    if err.code == "WORD_NOT_VALID":
        word = (err.detail or "").split(" ", 1)[0]
        if "(review)" in (err.detail or ""):
            return (f"Реч „{word}” је означена за ревизију и тренутно се не признаје."
                    if word else "Реч је означена за ревизију и тренутно се не признаје.")
        return f"Реч „{word}” није у речнику." if word else "Реч није у речнику."
    return FRIENDLY.get(err.code, "Потез није дозвољен.")


def error_status(err):
    if err.code in ("BAD_TOKEN", "CREATE_FORBIDDEN"):
        return 403
    if err.code == "GAME_NOT_FOUND":
        return 404
    if err.code == "NOT_YOUR_TURN":
        return 409
    if err.code == "ONLINE_STORAGE_UNAVAILABLE":
        return 503
    return 400


def online_create_key():
    return os.environ.get("SLOVOBOJ_ONLINE_CREATE_KEY", "").strip()


def require_online_create_key(data, headers):
    expected = online_create_key()
    if not expected:
        return
    supplied = str(data.get("createKey") or headers.get("X-Slovoboj-Create-Key") or "")
    if not secrets.compare_digest(supplied, expected):
        raise MoveError("CREATE_FORBIDDEN")


def require_online_admin_key(data, headers):
    expected = online_create_key()
    supplied = str(data.get("createKey") or headers.get("X-Slovoboj-Create-Key") or "")
    if not expected or not secrets.compare_digest(supplied, expected):
        raise MoveError("CREATE_FORBIDDEN")


def scaled_bag(target):
    from analyze_two_player_experience import scaled_bag as _s
    return _s(target)


def normalize_lexicon_mode(mode):
    mode = LEGACY_LEXICON_ALIASES.get(mode, mode)
    if mode in LEXICONS and LEXICONS[mode].get("available", True):
        return mode
    return DEFAULT_LEXICON_MODE


def engine_lexicon_mode(mode):
    return ENGINE_LEXICON_MODES[normalize_lexicon_mode(mode)]


WORD_STATUS_CACHE = {}


def word_status_for_mode(mode):
    mode = normalize_lexicon_mode(mode)
    cache_key = mode
    if cache_key not in WORD_STATUS_CACHE:
        if mode == "pravi":
            WORD_STATUS_CACHE[cache_key] = SqliteWordStatus(PRAVI_RECNIK_DB)
        elif mode == "standard":
            WORD_STATUS_CACHE[cache_key] = SqliteWordStatus(LOCAL_REFERENCE_LEXICON_DB)
        else:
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
        if self.ai_enabled and len(self.names) > 1:
            self.names[1] = self.names[1] if self.names[1] != "Играч 2" else "AI"
        for p, n in zip(self.game.players, self.names):
            p.name = (n or p.name).strip()[:20] or p.name
        self.last_move = None
        self.save()

    def state(self):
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
                "bingo": result.bingo}

    def exchange(self, data):
        self.game.exchange([str(t) for t in data.get("tiles", [])])
        self.last_move = {"player": self.game.history[-1][0],
                          "exchange": len(data.get("tiles", []))}
        self._maybe_ai_turn()
        self.save()
        return {"ok": True}

    def pass_turn(self):
        self.game.pass_turn()
        self.last_move = {"player": self.game.history[-1][0], "pass": True}
        self._maybe_ai_turn()
        self.save()
        return {"ok": True}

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
        self.con.commit()

    def create_game(self, preset="klasik", names=None, seed=None,
                    lexicon_mode=DEFAULT_LEXICON_MODE):
        if preset not in PRESETS:
            raise MoveError("BAD_PRESET", "непознат пресет")
        lexicon_mode = normalize_lexicon_mode(lexicon_mode)
        status = self.word_status or word_status_for_mode(lexicon_mode)
        tiles = PRESETS[preset]["tiles"]
        game = Game(2, seed=seed, mode=lexicon_mode, word_status=status,
                    bag_tiles=scaled_bag(tiles) if tiles else None)
        names = (names or ["Играч 1", "Играч 2"])[:2]
        for p, n in zip(game.players, names):
            p.name = (n or p.name).strip()[:20] or p.name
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
            self.con.commit()
        return {"gameId": game_id, "tokens": [token0, token1]}

    def _row(self, game_id):
        row = self.con.execute(
            "SELECT id, token0, token1, preset, snapshot, last_move, updated_at "
            "FROM games WHERE id = ?", (game_id,)).fetchone()
        if not row:
            raise MoveError("GAME_NOT_FOUND")
        return row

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
        self.con.execute(
            "UPDATE games SET snapshot = ?, last_move = ?, updated_at = ? WHERE id = ?",
            (json.dumps(game.snapshot(), ensure_ascii=False),
             json.dumps(last_move, ensure_ascii=False), time.time(), game_id))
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

    def state(self, game_id, token):
        with self.lock:
            row = self._row(game_id)
            player_index = self._player_index(row, token)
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
            result = game.play_move(placements)
            last_move = {"player": game.history[-1][0],
                         "words": [{"word": w, "score": s} for w, s in result.words],
                         "cells": [[p.row, p.col] for p in placements],
                         "score": result.score, "bingo": result.bingo}
            self._save_game(game_id, game, last_move)
            return {"ok": True, "score": result.score,
                    "words": [{"word": w, "score": s} for w, s in result.words],
                    "bingo": result.bingo}

    def exchange(self, game_id, token, tiles):
        with self.lock:
            row = self._row(game_id)
            player_index = self._player_index(row, token)
            game = self._load_game(row)
            if game.turn_index != player_index:
                raise MoveError("NOT_YOUR_TURN")
            game.exchange(tiles)
            last_move = {"player": game.history[-1][0], "exchange": len(tiles)}
            self._save_game(game_id, game, last_move)
            return {"ok": True}

    def pass_turn(self, game_id, token):
        with self.lock:
            row = self._row(game_id)
            player_index = self._player_index(row, token)
            game = self._load_game(row)
            if game.turn_index != player_index:
                raise MoveError("NOT_YOUR_TURN")
            game.pass_turn()
            last_move = {"player": game.history[-1][0], "pass": True}
            self._save_game(game_id, game, last_move)
            return {"ok": True}

    def delete_game(self, game_id, token):
        with self.lock:
            row = self._row(game_id)
            self._player_index(row, token)  # само провера да токен важи
            self.con.execute("DELETE FROM games WHERE id = ?", (game_id,))
            self.con.commit()
            return {"ok": True}


ONLINE = OnlineStore()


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

    def _placements(self, data):
        out = []
        for p in data.get("placements", []):
            out.append(Placement(int(p["row"]), int(p["col"]),
                                 str(p["letter"]), bool(p.get("isBlank"))))
        return out

    def _base_url(self):
        host = self.headers.get("Host") or "127.0.0.1"
        proto = self.headers.get("X-Forwarded-Proto") or "http"
        return f"{proto}://{host}"

    def _online_links(self, game_id, tokens):
        return [
            f"{self._base_url()}/?{urlencode({'game': game_id, 'token': token})}"
            for token in tokens
        ]

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/state":
            with HOTSEAT.lock:
                return self._json(HOTSEAT.state())
        if path == "/api/online/state":
            q = parse_qs(parsed.query)
            game_id = (q.get("game") or [""])[0]
            token = (q.get("token") or [""])[0]
            try:
                return self._json(ONLINE.state(game_id, token))
            except MoveError as err:
                return self._error(err, error_status(err))
            except TursoHTTPError:
                return self._error(MoveError("ONLINE_STORAGE_UNAVAILABLE"), 503)
        if path == "/api/config":
            prem = load_premiums()
            return self._json({
                "letterPoints": LETTER_POINTS,
                "premiums": {f"{r},{c}": t for (r, c), t in prem.items()},
                "presets": {k: v["label"] for k, v in PRESETS.items()},
                "lexicons": LEXICONS,
                "defaultLexiconMode": DEFAULT_LEXICON_MODE,
                "aiDifficulties": AI_DIFFICULTY_OPTIONS,
                "defaultAiDifficulty": DEFAULT_DIFFICULTY,
                "onlineCreateProtected": bool(online_create_key()),
                "blank": BLANK,
            })
        if path == "/api/health":
            return self._json({"ok": True, "service": "slovoboj"})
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
                                     seed=data.get("seed"),
                                     vs_ai=bool(data.get("vsAi")),
                                     lexicon_mode=data.get("lexiconMode",
                                                           DEFAULT_LEXICON_MODE),
                                     ai_difficulty=data.get("aiDifficulty",
                                                            DEFAULT_DIFFICULTY))
                    return self._json({"ok": True})
            if self.path == "/api/online/new-game":
                require_online_create_key(data, self.headers)
                created = ONLINE.create_game(data.get("preset", "klasik"),
                                             data.get("playerNames"),
                                             seed=data.get("seed"),
                                             lexicon_mode=data.get("lexiconMode",
                                                                   DEFAULT_LEXICON_MODE))
                links = self._online_links(created["gameId"], created["tokens"])
                return self._json({"ok": True, "gameId": created["gameId"],
                                   "links": links,
                                   "playerLinks": [{"player": i, "url": link}
                                                   for i, link in enumerate(links)]})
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
            return self._error(err, error_status(err))
        except TursoHTTPError:
            return self._error(MoveError("ONLINE_STORAGE_UNAVAILABLE"), 503)
        except Exception as err:  # noqa: BLE001 — сервер не сме да падне
            return self._json({"ok": False, "message": f"грешка: {err}"}, 500)


def main():
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8787"))
    if "--host" in sys.argv:
        host = sys.argv[sys.argv.index("--host") + 1]
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Српска игра речи — сервер: http://{host}:{port}")
    print("Заустављање: Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
