#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Средње тежак AI играч за runtime игру.

Користи исти приступ као симулације: генерише кандидате преко анаграм индекса,
а сваки кандидат пролази кроз прави validate_and_score.
"""
import gzip
import random
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from game_engine import (BLANK, BOARD_SIZE, CENTER, MoveError, Placement,
                         validate_and_score)

ROOT = Path(__file__).resolve().parent.parent
MAX_SPAN = 8
AZBUKA = list("АБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШ")


def load_sig_words(mode="home"):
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


class MoveGenerator:
    def __init__(self, sig_words, word_status, mode="home"):
        self.sig_words = sig_words
        self.word_status = word_status
        self.mode = mode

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

    def all_moves(self, board, rack, cap_blank_letters=None):
        first_move = board.is_empty()
        letters = sorted(t for t in rack if t != BLANK)
        n_blanks = rack.count(BLANK)
        blank_pool = cap_blank_letters or AZBUKA
        moves = []
        for cells, fixed, empties in self._span_candidates(board, first_move):
            k = len(empties)
            fixed_letters = "".join(fixed.values())
            for nb in range(0, min(n_blanks, k) + 1):
                need = k - nb
                if need > len(letters):
                    continue
                for sub in set(combinations(letters, need)):
                    if nb == 0:
                        wilds = [()]
                    elif nb == 1:
                        wilds = [(x,) for x in blank_pool]
                    else:
                        wilds = [(x, y) for x in blank_pool for y in blank_pool]
                    for wild in wilds:
                        sig = "".join(sorted(fixed_letters + "".join(sub) + "".join(wild)))
                        for word in self.sig_words.get(sig, ()):
                            if any(word[i] != ch for i, ch in fixed.items()):
                                continue
                            placements = self._build(cells, fixed, empties,
                                                     word, sub, wild)
                            if placements is None:
                                continue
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
    def __init__(self, word_status, mode="home", seed=20260705):
        self.rng = random.Random(seed)
        self.generator = MoveGenerator(load_sig_words(mode), word_status, mode=mode)

    def choose(self, game):
        moves = self.generator.all_moves(game.board, game.current.rack)
        if not moves:
            return {"action": "exchange" if len(game.bag) >= 7 else "pass",
                    "tiles": list(game.current.rack)}
        moves.sort(key=lambda item: item[0].score, reverse=True)
        top_n = max(1, min(8, max(1, len(moves) * 3 // 10)))
        pool = moves[:top_n]
        if len(pool) > 1 and self.rng.random() < 0.12:
            pool = moves[:min(len(moves), top_n + 6)]
        result, placements = self.rng.choice(pool)
        return {"action": "move", "result": result, "placements": placements}
