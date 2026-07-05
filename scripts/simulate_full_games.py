#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Симулација целих партија (2 и 4 играча) са greedy играчима.

Генератор потеза: за сваку линију табле и сваки могући распон (2–8 поља)
комбинује фиксирана постојећа слова са подскуповима сталка преко
анаграм-потписа лексикона, а сваки кандидат пролази кроз прави
validate_and_score (исти код који игра стварну партију — генератор не може
да „прошверцује” нелегалан потез). Бланко = џокер (проба сва слова азбуке).

Играч: greedy (потез са највише поена); без потеза → замена целог сталка
(ако кеса дозвољава) или пас.

Употреба:
    python3 scripts/simulate_full_games.py [--games 40] [--players 2] [--quick]
"""
import gzip
import json
import sys
import time
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from game import Game, SqliteWordStatus  # noqa: E402
from game_engine import (BLANK, BOARD_SIZE, CENTER, MoveError, Placement,  # noqa: E402
                         validate_and_score)

SEED = 20260704
MAX_SPAN = 8
AZBUKA = list("АБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШ")


def load_sig_words(mode="home"):
    """Потпис → листа речи (2–8 слова) прихваћених у датом режиму."""
    names = ["accepted-competition-v1.txt.gz"]
    if mode == "home":
        names.append("home-beta-only-forms-v1.txt.gz")
    sig = defaultdict(list)
    for name in names:
        path = ROOT / "data" / "lexicon" / "processed" / name
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                w = line.strip()
                if 2 <= len(w) <= MAX_SPAN:
                    sig["".join(sorted(w))].append(w)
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
        """(ћелије распона, фиксна слова по офсету, празни офсети)."""
        for line in self._lines(board):
            tiles = [board.get(r, c) for r, c in line]
            for a in range(BOARD_SIZE):
                for length in range(2, MAX_SPAN + 1):
                    b = a + length - 1
                    if b >= BOARD_SIZE:
                        break
                    # распон мора бити максималан низ после потеза
                    if a > 0 and tiles[a - 1] is not None:
                        continue
                    if b + 1 < BOARD_SIZE and tiles[b + 1] is not None:
                        break
                    cells = line[a:b + 1]
                    fixed = {i: tiles[a + i].letter
                             for i in range(length) if tiles[a + i] is not None}
                    empties = [i for i in range(length) if a + i not in ()
                               and tiles[a + i] is None]
                    k = len(empties)
                    if k == 0 or k > 7:
                        continue
                    if first_move:
                        if CENTER not in cells:
                            continue
                    else:
                        # бржи прекид: распон без везе са постојећим не може
                        # проћи (додир проверава и сам engine)
                        touches = bool(fixed) or any(
                            0 <= rr + dr < BOARD_SIZE and 0 <= cc + dc < BOARD_SIZE
                            and board.get(rr + dr, cc + dc)
                            for i in empties
                            for rr, cc in [cells[i]]
                            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                        if not touches:
                            continue
                    yield cells, fixed, empties

    def best_move(self, board, rack, cap_blank_letters=None):
        """Најбољи легалан потез (MoveResult, placements) или None."""
        moves = self.all_moves(board, rack, cap_blank_letters)
        return max(moves, key=lambda m: m[0].score) if moves else None

    def all_moves(self, board, rack, cap_blank_letters=None):
        """Сви легални потези [(MoveResult, placements)] — сваки кандидат
        пролази прави validate_and_score."""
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
                subsets = set(combinations(letters, need))
                for sub in subsets:
                    if nb == 0:
                        wilds = [()]
                    elif nb == 1:
                        wilds = [(x,) for x in blank_pool]
                    else:
                        wilds = [(x, y) for x in blank_pool for y in blank_pool]
                    for wild in wilds:
                        sig = "".join(sorted(fixed_letters + "".join(sub) + "".join(wild)))
                        for w in self.sig_words.get(sig, ()):
                            if any(w[i] != ch for i, ch in fixed.items()):
                                continue
                            placements = self._build(cells, fixed, empties,
                                                     w, sub, wild)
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
        """Placements за реч: празни офсети добијају слова из sub/wild."""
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
                placements.append(Placement(cells[i][0], cells[i][1], ch,
                                            is_blank=True))
            else:
                return None
        return placements


def play_game(num_players, seed, gen, word_status, mode="home"):
    g = Game(num_players, seed=seed, mode=mode, word_status=word_status)
    stats = Counter()
    move_scores = []
    word_lengths = Counter()
    bingos = 0
    safety = 0
    while not g.over and safety < 300:
        safety += 1
        found = gen.best_move(g.board, g.current.rack)
        if found:
            result, placements = found
            g.play_move(placements)
            stats["plays"] += 1
            move_scores.append(result.score)
            bingos += result.bingo
            for w, _ in result.words:
                word_lengths[len(w)] += 1
        else:
            try:
                g.exchange(list(g.current.rack))
                stats["exchanges"] += 1
            except MoveError:
                g.pass_turn()
                stats["passes"] += 1
    scores = [p.score for p in g.players]
    return {
        "players": num_players,
        "scores": scores,
        "winner_score": max(scores),
        "turns": stats["plays"] + stats["exchanges"] + stats["passes"],
        "plays": stats["plays"], "exchanges": stats["exchanges"],
        "passes": stats["passes"], "bingos": bingos,
        "avg_move_score": round(sum(move_scores) / max(len(move_scores), 1), 2),
        "max_move_score": max(move_scores, default=0),
        "bag_left": len(g.bag),
        "ended_by": "izlazak" if g.finisher else "6 poteza bez poena",
        "word_lengths": dict(word_lengths),
    }


def aggregate(games):
    n = len(games)
    lengths = Counter()
    for g in games:
        lengths.update({int(k): v for k, v in g["word_lengths"].items()})
    return {
        "games": n,
        "avg_winner_score": round(sum(g["winner_score"] for g in games) / n, 1),
        "avg_player_score": round(sum(sum(g["scores"]) for g in games)
                                  / sum(g["players"] for g in games), 1),
        "avg_turns": round(sum(g["turns"] for g in games) / n, 1),
        "avg_plays": round(sum(g["plays"] for g in games) / n, 1),
        "avg_move_score": round(sum(g["avg_move_score"] for g in games) / n, 2),
        "max_move_score": max(g["max_move_score"] for g in games),
        "avg_bingos_per_game": round(sum(g["bingos"] for g in games) / n, 2),
        "pct_ended_by_going_out": round(
            100 * sum(1 for g in games if g["ended_by"] == "izlazak") / n, 1),
        "avg_bag_left": round(sum(g["bag_left"] for g in games) / n, 1),
        "avg_exchanges": round(sum(g["exchanges"] for g in games) / n, 2),
        "avg_passes": round(sum(g["passes"] for g in games) / n, 2),
        "word_length_distribution": {str(k): lengths[k] for k in sorted(lengths)},
    }


def main():
    games_n = 40
    only_players = None
    if "--games" in sys.argv:
        games_n = int(sys.argv[sys.argv.index("--games") + 1])
    if "--players" in sys.argv:
        only_players = int(sys.argv[sys.argv.index("--players") + 1])

    print("учитавам анаграм-индекс речи 2–8 слова (home_beta режим)…")
    ws = SqliteWordStatus()
    gen = MoveGenerator(load_sig_words("home"), ws, mode="home")

    out = {}
    for players in ([only_players] if only_players else [2, 4]):
        games = []
        t0 = time.time()
        for i in range(games_n):
            g = play_game(players, SEED + i, gen, ws)
            games.append(g)
            print(f"  {players}p партија {i + 1}/{games_n}: скорови {g['scores']}, "
                  f"потеза {g['turns']}, бинга {g['bingos']}, крај: {g['ended_by']}")
        agg = aggregate(games)
        agg["wall_seconds"] = round(time.time() - t0, 1)
        out[f"{players}_players"] = {"aggregate": agg, "games": games}
        print(f"{players} играча: просек победника {agg['avg_winner_score']}, "
              f"потеза {agg['avg_turns']}, бинга/партији {agg['avg_bingos_per_game']}")

    path = ROOT / "reports" / "full-game-simulation.json"
    doc = {"seed_base": SEED, "mode": "home (beta лексикон)",
           "player_strategy": "greedy (највише поена; без потеза → замена/пас)",
           "results": out}
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✓ {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
