#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI играч за runtime игру са више нивоа тежине.

Користи исти приступ као симулације: генерише кандидате преко анаграм индекса,
а сваки кандидат пролази кроз прави validate_and_score.
"""
import gzip
import math
import random
import threading
import time
from collections import Counter, OrderedDict, defaultdict
from itertools import combinations
from pathlib import Path

from game_engine import (BLANK, BOARD_SIZE, CENTER, MoveError, Placement,
                         PREMIUMS, validate_and_score)

ROOT = Path(__file__).resolve().parent.parent
MAX_SPAN = 8
AZBUKA = list("АБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШ")
VOWELS = set("АЕИОУ")
PREMIUM_WEIGHTS = {"TW": 3, "DW": 2, "TL": 2, "DL": 1}
DEFAULT_DIFFICULTY = "normal"
AI_SEARCH_LIMITS = {
    "easy": {"seconds": 0.45, "validations": 1200},
    "normal": {"seconds": 0.65, "validations": 1800},
    "hard": {"seconds": 0.90, "validations": 2600},
    "expert": {"seconds": 1.20, "validations": 3600},
}
AI_DIFFICULTIES = {
    "easy": {"label": "Лак", "primary": (0.35, 1.0), "fallback": (0.0, 0.35),
             "fallbackChance": 0.10, "bestChance": 0.0,
             "name": "Бака Мара", "avatar": "👵",
             "description": "Опуштена партија — кратке, познате речи.",
             "style": "short", "styleChance": 0.8},
    "normal": {"label": "Нормалан", "primary": (0.15, 0.65), "fallback": (0.0, 0.15),
               "fallbackChance": 0.20, "bestChance": 0.0,
               "name": "Лука", "avatar": "🎓",
               "description": "Студент — уравнотежен противник.",
               "style": None, "styleChance": 0.0},
    "hard": {"label": "Јак", "primary": (0.0, 0.35), "fallback": (0.35, 0.60),
             "fallbackChance": 0.12, "bestChance": 0.0,
             "name": "Вук", "avatar": "🐺",
             "description": "Лови премијум поља и дуже речи.",
             "style": "premium", "styleChance": 0.7},
    "expert": {"label": "Експерт", "primary": (0.0, 0.20), "fallback": (0.10, 0.35),
               "fallbackChance": 0.10, "bestChance": 0.20,
               "name": "Софија", "avatar": "🦉",
               "description": "Мајстор табле — јака, али не непобедива.",
               "style": "leave", "styleChance": 1.0},
}


def normalize_difficulty(difficulty):
    return difficulty if difficulty in AI_DIFFICULTIES else DEFAULT_DIFFICULTY


def rack_after(rack, placements):
    """Сталак после потеза: одиграна слова се скидају (бланко као BLANK)."""
    leave = list(rack)
    for p in placements:
        tile = BLANK if p.is_blank else p.letter
        if tile in leave:
            leave.remove(tile)
    return leave


def leave_quality(leave):
    """Квалитет преосталог сталка: казна за дупликате и неравнотежу
    самогласник/сугласник, бонус за бланко."""
    dupes = len(leave) - len(set(leave))
    vowels = sum(1 for t in leave if t in VOWELS)
    consonants = sum(1 for t in leave if t != BLANK and t not in VOWELS)
    blanks = leave.count(BLANK)
    return -2.0 * dupes - 1.5 * abs(vowels - consonants) + 2.0 * blanks


def premium_weight(placements):
    """Колико потез искоришћава премијум поља."""
    return sum(PREMIUM_WEIGHTS.get(PREMIUMS.get((p.row, p.col)), 0)
               for p in placements)


_SIG_WORDS_CACHE = OrderedDict()
_SIG_WORDS_CACHE_LOCK = threading.Lock()
_SIG_WORDS_CACHE_SIZE = 4


def _build_sig_words(mode):
    if mode == "pravi":
        path = ROOT / ".local" / "lexicon" / "pravi-recnik" / "accepted-pravi-recnik.txt.gz"
        if path.exists():
            sig = defaultdict(list)
            with gzip.open(path, "rt", encoding="utf-8") as f:
                for line in f:
                    word = line.strip()
                    if 2 <= len(word) <= MAX_SPAN:
                        sig["".join(sorted(word))].append(word)
            return dict(sig)

    names = ["accepted-competition-v1.txt.gz"]
    if mode in ("home", "beta"):
        names.append("home-beta-only-forms-v1.txt.gz")
    sig = defaultdict(list)
    for name in names:
        path = ROOT / "data" / "lexicon" / "processed" / name
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                word = line.strip()
                if 2 <= len(word) <= MAX_SPAN:
                    sig["".join(sorted(word))].append(word)
    return dict(sig)


def load_sig_words(mode="home"):
    """Load one immutable anagram index per mode, including concurrent misses.

    functools.lru_cache protects its metadata but can execute the wrapped
    function more than once when two threads miss the same key concurrently.
    Building this index is memory-heavy, so the cache lock intentionally covers
    the cold load and prevents a duplicate peak allocation during startup.
    """
    with _SIG_WORDS_CACHE_LOCK:
        cached = _SIG_WORDS_CACHE.get(mode)
        if cached is not None:
            _SIG_WORDS_CACHE.move_to_end(mode)
            return cached
        value = _build_sig_words(mode)
        _SIG_WORDS_CACHE[mode] = value
        _SIG_WORDS_CACHE.move_to_end(mode)
        while len(_SIG_WORDS_CACHE) > _SIG_WORDS_CACHE_SIZE:
            _SIG_WORDS_CACHE.popitem(last=False)
        return value


def _clear_sig_words_cache():
    with _SIG_WORDS_CACHE_LOCK:
        _SIG_WORDS_CACHE.clear()


load_sig_words.cache_clear = _clear_sig_words_cache


class MoveGenerator:
    def __init__(self, sig_words, word_status, mode="home"):
        self.sig_words = sig_words
        self.word_status = word_status
        self.mode = mode
        self._sigs_by_len = defaultdict(list)
        self._wild_cache = {}
        for sig in sig_words:
            self._sigs_by_len[len(sig)].append(sig)

    @staticmethod
    def _signature_residual(signature, base_signature, expected):
        """Return the sorted letters left after removing a sorted base."""
        residual = []
        base_index = 0
        for letter in signature:
            if (base_index < len(base_signature)
                    and letter == base_signature[base_index]):
                base_index += 1
            else:
                residual.append(letter)
                if len(residual) > expected:
                    return None
        if base_index != len(base_signature) or len(residual) != expected:
            return None
        return tuple(residual)

    def _wild_extensions(self, base_sig, count, blank_pool):
        key = (base_sig, count, tuple(blank_pool))
        if key in self._wild_cache:
            return self._wild_cache[key]
        allowed = set(blank_pool)
        out = set()
        for sig in self._sigs_by_len.get(len(base_sig) + count, ()):
            residual = self._signature_residual(sig, base_sig, count)
            if residual is None:
                continue
            if all(ch in allowed for ch in residual):
                out.add(residual)
        if len(self._wild_cache) >= 256:
            self._wild_cache.clear()
        self._wild_cache[key] = tuple(sorted(out))
        return self._wild_cache[key]

    def _lines(self, board):
        for r in range(BOARD_SIZE):
            yield [(r, c) for c in range(BOARD_SIZE)]
        for c in range(BOARD_SIZE):
            yield [(r, c) for r in range(BOARD_SIZE)]

    def _span_candidates(self, board, first_move):
        for line in self._lines(board):
            tiles = [board.get(r, c) for r, c in line]
            for a in range(BOARD_SIZE):
                for length in range(2, MAX_SPAN + 1):
                    b = a + length - 1
                    if b >= BOARD_SIZE:
                        break
                    if a > 0 and tiles[a - 1] is not None:
                        continue
                    if b + 1 < BOARD_SIZE and tiles[b + 1] is not None:
                        break
                    cells = line[a:b + 1]
                    fixed = {i: tiles[a + i].letter
                             for i in range(length) if tiles[a + i] is not None}
                    empties = [i for i in range(length) if tiles[a + i] is None]
                    k = len(empties)
                    if k == 0 or k > 7:
                        continue
                    if first_move:
                        if CENTER not in cells:
                            continue
                    else:
                        touches = bool(fixed) or any(
                            0 <= rr + dr < BOARD_SIZE and 0 <= cc + dc < BOARD_SIZE
                            and board.get(rr + dr, cc + dc)
                            for i in empties
                            for rr, cc in [cells[i]]
                            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                        if not touches:
                            continue
                    yield cells, fixed, empties

    def all_moves(self, board, rack, cap_blank_letters=None,
                  deadline=None, max_validations=None):
        first_move = board.is_empty()
        letters = sorted(t for t in rack if t != BLANK)
        n_blanks = rack.count(BLANK)
        blank_pool = cap_blank_letters or AZBUKA
        validation_count = 0
        # Исти подскупови сталка и бланко варијанте су се раније поново
        # правили за сваки могући распон на табли. Сталак се током једног
        # AI потеза не мења, па их израчунавамо само једном.
        subsets_by_need = {
            need: tuple(sorted(set(combinations(letters, need))))
            for need in range(0, min(7, len(letters)) + 1)
        }
        wilds_by_count = {0: ((),)}
        if n_blanks >= 1:
            wilds_by_count[1] = tuple((x,) for x in blank_pool)
        if n_blanks >= 2:
            wilds_by_count[2] = tuple(
                (x, y) for x in blank_pool for y in blank_pool)
        moves = []
        seen = set()
        for cells, fixed, empties in self._span_candidates(board, first_move):
            k = len(empties)
            fixed_letters = "".join(fixed.values())
            for nb in range(0, min(n_blanks, k) + 1):
                need = k - nb
                if need > len(letters):
                    continue
                for sub in subsets_by_need[need]:
                    base = fixed_letters + "".join(sub)
                    wilds = (wilds_by_count[0] if nb == 0
                             else self._wild_extensions(
                                 "".join(sorted(base)), nb, tuple(blank_pool)))
                    for wild in wilds:
                        sig = "".join(sorted(fixed_letters + "".join(sub) + "".join(wild)))
                        for word in self.sig_words.get(sig, ()):
                            if moves:
                                if max_validations and validation_count >= max_validations:
                                    return moves
                                if (deadline and validation_count % 64 == 0
                                        and time.perf_counter() >= deadline):
                                    return moves
                            if any(word[i] != ch for i, ch in fixed.items()):
                                continue
                            placements = self._build(cells, fixed, empties,
                                                     word, sub, wild)
                            if placements is None:
                                continue
                            validation_count += 1
                            move_key = tuple(
                                (p.row, p.col, p.letter, p.is_blank)
                                for p in placements)
                            if move_key in seen:
                                continue
                            seen.add(move_key)
                            try:
                                result = validate_and_score(
                                    board, placements, self.word_status,
                                    mode=self.mode)
                            except MoveError:
                                continue
                            moves.append((result, placements))
        return moves

    @staticmethod
    def _build(cells, fixed, empties, word, sub, wild):
        pool = list(sub)
        wild_pool = list(wild)
        placements = []
        for i in empties:
            ch = word[i]
            if ch in pool:
                pool.remove(ch)
                placements.append(Placement(cells[i][0], cells[i][1], ch))
            elif ch in wild_pool:
                wild_pool.remove(ch)
                placements.append(Placement(cells[i][0], cells[i][1], ch, is_blank=True))
            else:
                return None
        return placements


class MediumAI:
    def __init__(self, word_status, mode="home", seed=None, difficulty=DEFAULT_DIFFICULTY):
        self.rng = random.Random(seed)
        self.difficulty = normalize_difficulty(difficulty)
        self.generator = MoveGenerator(load_sig_words(mode), word_status, mode=mode)

    def _rank_slice(self, moves, start_pct, end_pct):
        n = len(moves)
        start = min(n - 1, max(0, int(math.floor(n * start_pct))))
        end = min(n, max(start + 1, int(math.ceil(n * end_pct))))
        return moves[start:end]

    def _style_score(self, style, item, rack):
        result, placements = item
        if style == "short":
            return -len(placements)
        if style == "premium":
            return premium_weight(placements) + 0.3 * len(placements)
        if style == "leave":
            return leave_quality(rack_after(rack, placements))
        return 0.0

    def _pick_move(self, moves, rack):
        profile = AI_DIFFICULTIES[self.difficulty]
        if profile["bestChance"] and self.rng.random() < profile["bestChance"]:
            return moves[0]
        span = profile["fallback"] if self.rng.random() < profile["fallbackChance"] else profile["primary"]
        pool = self._rank_slice(moves, span[0], span[1])
        style = profile.get("style")
        if style and len(pool) > 1 and self.rng.random() < profile["styleChance"]:
            return max(pool, key=lambda item: (self._style_score(style, item, rack),
                                               self.rng.random()))
        return self.rng.choice(pool)

    def choose(self, game):
        rack = game.current.rack
        limits = AI_SEARCH_LIMITS[self.difficulty]
        deadline = time.perf_counter() + limits["seconds"]
        try:
            moves = self.generator.all_moves(
                game.board, rack, deadline=deadline,
                max_validations=limits["validations"])
        except TypeError:
            moves = self.generator.all_moves(game.board, rack)
        if not moves:
            return {"action": "exchange" if len(game.bag) >= 7 else "pass",
                    "tiles": list(rack)}
        moves.sort(key=lambda item: item[0].score, reverse=True)
        result, placements = self._pick_move(moves, rack)
        return {"action": "move", "result": result, "placements": placements}
