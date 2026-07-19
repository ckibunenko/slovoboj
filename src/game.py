#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ток партије за 2–4 играча (правила у docs/game-rules.md).

  * сваки играч држи 7 плочица; извлачење из кесе (100 слова + 2 бланка);
  * потез = полагање (validate_and_score), замена плочица или прескакање;
  * замена дозвољена само док у кеси има ≥7 плочица;
  * нелегалан потез: у опуштеном режиму се одбија без последица, у строгом
    (strict_invalid_loses_turn=True) играч губи потез;
  * крај партије: (а) кеса празна и један играч потроши све плочице, или
    (б) 6 узастопних потеза без поена (прескакање/замена/изгубљен потез);
  * завршно бодовање: свако одузима збир поена преосталих плочица; играч који
    је „изашао” добија збир поена свих туђих преосталих плочица.
"""
import random
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from game_engine import (BLANK, LETTER_POINTS, RACK_SIZE, Board, MoveError,  # noqa: E402
                         PlacedTile, load_tile_distribution, validate_and_score)

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"
SCORELESS_LIMIT = 6


class SqliteWordStatus:
    """word_status callable над runtime индексом (read-only, офлајн)."""

    def __init__(self, db_path=DEFAULT_DB):
        # check_same_thread=False: web сервер зове из различитих нити, а
        # сваки приступ је серијализован спољним lock-ом (read-only база)
        self._con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True,
                                    check_same_thread=False)

    def __call__(self, word):
        row = self._con.execute("SELECT status FROM words WHERE word = ?",
                                (word,)).fetchone()
        return row[0] if row else None


class TileBag:
    def __init__(self, rng, tiles=None, blanks=None):
        """Подразумевано: финална расподела (100) + 2 бланка; tiles/blanks
        омогућавају варијанте кесе (нпр. краћа партија)."""
        if tiles is None:
            dist, default_blanks = load_tile_distribution()
        else:
            dist, default_blanks = tiles, 2
        n_blanks = default_blanks if blanks is None else blanks
        self._tiles = [l for l, n in dist.items() for _ in range(n)] + [BLANK] * n_blanks
        rng.shuffle(self._tiles)

    def __len__(self):
        return len(self._tiles)

    def draw(self, n):
        drawn, self._tiles = self._tiles[:n], self._tiles[n:]
        return drawn

    def put_back(self, tiles, rng):
        self._tiles.extend(tiles)
        rng.shuffle(self._tiles)

    def snapshot(self):
        return list(self._tiles)

    def restore(self, tiles):
        self._tiles = list(tiles)


@dataclass
class Player:
    name: str
    rack: list = field(default_factory=list)
    score: int = 0

    def rack_points(self):
        return sum(0 if t == BLANK else LETTER_POINTS[t] for t in self.rack)


class GameOver(Exception):
    pass


class Game:
    def __init__(self, num_players, seed=None, mode="home", allow_vulgar=False,
                 word_status=None, strict_invalid_loses_turn=False,
                 bag_tiles=None, bag_blanks=None):
        if not 2 <= num_players <= 4:
            raise ValueError("игра је за 2 до 4 играча")
        self.rng = random.Random(seed)
        self.mode = mode
        self.allow_vulgar = allow_vulgar
        self.word_status = word_status or SqliteWordStatus()
        self.strict = strict_invalid_loses_turn
        self.board = Board()
        self.bag = TileBag(self.rng, tiles=bag_tiles, blanks=bag_blanks)
        self.players = [Player(f"Играч {i + 1}") for i in range(num_players)]
        for p in self.players:
            p.rack = self.bag.draw(RACK_SIZE)
        self.turn_index = 0
        self.scoreless_streak = 0
        self.over = False
        self.finisher = None      # играч који је „изашао”
        self.end_reason = None
        self.winner_index = None
        self.history = []
        self.best_word = None
        self.end_breakdown = None  # рашчламба завршног бодовања по играчу

    # ------------------------------------------------------------------ helpers
    @property
    def current(self):
        return self.players[self.turn_index]

    def _require_active(self):
        if self.over:
            raise GameOver("партија је завршена")

    def _rack_has(self, rack, placements):
        need = []
        for p in placements:
            need.append(BLANK if p.is_blank else p.letter)
        pool = list(rack)
        for t in need:
            if t not in pool:
                return None
            pool.remove(t)
        return need

    def _advance(self, scored):
        self.scoreless_streak = 0 if scored else self.scoreless_streak + 1
        if self.scoreless_streak >= SCORELESS_LIMIT:
            self._finish(finisher=None)
            return
        self.turn_index = (self.turn_index + 1) % len(self.players)

    def _finish(self, finisher):
        self.over = True
        self.finisher = finisher
        self.end_reason = "tile_out" if finisher is not None else "scoreless"
        leftovers = sum(p.rack_points() for p in self.players)
        self.end_breakdown = [{
            "movePoints": p.score,
            "rackPenalty": p.rack_points(),
            "rackTiles": list(p.rack),
            "leftoverBonus": leftovers if p is finisher else 0,
        } for p in self.players]
        for p in self.players:
            p.score -= p.rack_points()
        if finisher is not None:
            finisher.score += leftovers  # своје преостале нема, дода туђе

    # ------------------------------------------------------------------ actions
    def play_move(self, placements):
        """Потез тренутног играча. Враћа MoveResult; диже MoveError ако је
        нелегалан (у strict режиму нелегалан потез троши ред)."""
        self._require_active()
        player = self.current
        used = self._rack_has(player.rack, placements)
        if used is None:
            err = MoveError("TILE_NOT_ON_RACK", "плочица није на сталку")
            if self.strict:
                self.history.append((player.name, "invalid", err.code, 0))
                self._advance(scored=False)
            raise err
        try:
            result = validate_and_score(self.board, placements, self.word_status,
                                        mode=self.mode, allow_vulgar=self.allow_vulgar)
        except MoveError as err:
            if self.strict:
                self.history.append((player.name, "invalid", err.code, 0))
                self._advance(scored=False)
            raise
        self.board.place(placements)
        for t in used:
            player.rack.remove(t)
        player.rack.extend(self.bag.draw(RACK_SIZE - len(player.rack)))
        player.score += result.score
        history_detail = ", ".join(word for word, _ in result.words)
        self.history.append((player.name, "play", history_detail, result.score))
        for word, score in result.words:
            if self.best_word is None or score > self.best_word["score"]:
                self.best_word = {"word": word, "score": score, "player": player.name}
        if not player.rack and len(self.bag) == 0:
            self._finish(finisher=player)
        else:
            self._advance(scored=True)
        return result

    def exchange(self, tiles):
        """Замена 1–7 плочица; дозвољена само док кеса има ≥7 плочица."""
        self._require_active()
        player = self.current
        if not tiles or len(tiles) > RACK_SIZE:
            raise MoveError("EXCHANGE_COUNT", "замена 1–7 плочица")
        if len(self.bag) < RACK_SIZE:
            raise MoveError("EXCHANGE_BAG_LOW", "замена тражи ≥7 плочица у кеси")
        pool = list(player.rack)
        for t in tiles:
            if t not in pool:
                raise MoveError("TILE_NOT_ON_RACK", t)
            pool.remove(t)
        new = self.bag.draw(len(tiles))
        self.bag.put_back(list(tiles), self.rng)
        player.rack = pool + new
        self.history.append((player.name, "exchange", len(tiles), 0))
        self._advance(scored=False)

    def pass_turn(self):
        self._require_active()
        self.history.append((self.current.name, "pass", "", 0))
        self._advance(scored=False)

    def timeout_turn(self, forfeit=False, reason="quick_timeout"):
        """Бележи серверски истек времена као посебан потез."""
        self._require_active()
        player_index = self.turn_index
        self.history.append((self.current.name, "timeout", "", 0))
        if forfeit:
            self.finish_by_time(player_index, reason)
        else:
            self._advance(scored=False)

    def finish_by_time(self, loser_index, reason):
        """Завршава меч на време без rack одбитака; победник је експлицитан."""
        self.over = True
        self.finisher = None
        self.end_reason = str(reason)
        self.winner_index = (int(loser_index) + 1) % len(self.players)
        self.end_breakdown = [{
            "movePoints": p.score, "rackPenalty": 0,
            "rackTiles": [], "leftoverBonus": 0,
        } for p in self.players]

    # ------------------------------------------------------------------ results
    def standings(self):
        indexed = list(enumerate(self.players))
        if self.winner_index is not None:
            indexed.sort(key=lambda item: (item[0] != self.winner_index,
                                           -item[1].score))
        else:
            indexed.sort(key=lambda item: -item[1].score)
        return [(player.name, player.score) for _, player in indexed]

    def snapshot(self):
        finisher_index = None
        if self.finisher is not None:
            finisher_index = self.players.index(self.finisher)
        board = []
        for row in self.board.grid:
            board.append([
                {"letter": t.letter, "points": t.points} if t else None
                for t in row
            ])
        return {
            "version": 1,
            "mode": self.mode,
            "allowVulgar": self.allow_vulgar,
            "strictInvalidLosesTurn": self.strict,
            "rngState": self.rng.getstate(),
            "board": board,
            "bag": self.bag.snapshot(),
            "players": [{"name": p.name, "rack": list(p.rack), "score": p.score}
                        for p in self.players],
            "turnIndex": self.turn_index,
            "scorelessStreak": self.scoreless_streak,
            "over": self.over,
            "finisherIndex": finisher_index,
            "endReason": self.end_reason,
            "winnerIndex": self.winner_index,
            "history": [list(h) for h in self.history],
            "bestWord": self.best_word,
            "endBreakdown": self.end_breakdown,
        }

    @classmethod
    def from_snapshot(cls, data, word_status=None):
        if data.get("version") != 1:
            raise ValueError("неподржана верзија snapshot-а")
        players = data["players"]
        game = cls(len(players), mode=data.get("mode", "home"),
                   allow_vulgar=bool(data.get("allowVulgar", False)),
                   word_status=word_status,
                   strict_invalid_loses_turn=bool(data.get("strictInvalidLosesTurn", False)))
        if "rngState" in data:
            game.rng.setstate(_tuplify(data["rngState"]))
        game.board = Board()
        for r, row in enumerate(data["board"]):
            for c, tile in enumerate(row):
                if tile:
                    game.board.grid[r][c] = PlacedTile(tile["letter"], int(tile["points"]))
        game.bag.restore(data["bag"])
        game.players = [Player(str(p["name"]), list(p["rack"]), int(p["score"]))
                        for p in players]
        game.turn_index = int(data["turnIndex"])
        game.scoreless_streak = int(data.get("scorelessStreak", 0))
        game.over = bool(data.get("over", False))
        finisher_index = data.get("finisherIndex")
        game.finisher = None if finisher_index is None else game.players[int(finisher_index)]
        game.end_reason = data.get("endReason")
        winner_index = data.get("winnerIndex")
        game.winner_index = None if winner_index is None else int(winner_index)
        game.history = [tuple(h) for h in data.get("history", [])]
        game.best_word = data.get("bestWord")
        game.end_breakdown = data.get("endBreakdown")
        return game


def _tuplify(value):
    if isinstance(value, list):
        return tuple(_tuplify(v) for v in value)
    return value
