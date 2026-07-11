#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Симулација бот-против-бота за калибрацију AI тежина.

Сваки пар тежина игра серију целих партија (стране се смењују сваку другу
партију да се поништи предност првог потеза). „greedy" је плафон снаге:
увек игра потез са највише поена.

Употреба:
    python3 scripts/simulate_bot_matchups.py [--games 30] [--quick]
        [--pairs easy:normal,normal:hard,hard:expert,expert:greedy]
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from ai_player import AI_DIFFICULTIES, MediumAI  # noqa: E402
from game import Game, SqliteWordStatus  # noqa: E402
from game_engine import MoveError  # noqa: E402

SEED_BASE = 20260711
DEFAULT_PAIRS = "easy:normal,normal:hard,hard:expert,expert:greedy"
MODE = "home"


class GreedyBot:
    """Увек најбољи потез — прокси за оптималну (по потезу) игру."""

    def __init__(self, word_status, mode=MODE, seed=None):
        self._ai = MediumAI(word_status, mode=mode, seed=seed)

    def choose(self, game):
        moves = self._ai.generator.all_moves(game.board, game.current.rack)
        if not moves:
            return {"action": "exchange" if len(game.bag) >= 7 else "pass",
                    "tiles": list(game.current.rack)}
        result, placements = max(moves, key=lambda m: m[0].score)
        return {"action": "move", "result": result, "placements": placements}


def make_bot(kind, word_status, seed):
    if kind == "greedy":
        return GreedyBot(word_status, seed=seed)
    if kind not in AI_DIFFICULTIES:
        raise SystemExit(f"непозната тежина: {kind}")
    return MediumAI(word_status, mode=MODE, seed=seed, difficulty=kind)


def play_bot_game(bots, seed, word_status):
    """bots[0] игра прво седиште, bots[1] друго."""
    g = Game(2, seed=seed, mode=MODE, word_status=word_status)
    stats = [Counter(), Counter()]
    move_scores = [[], []]
    safety = 0
    while not g.over and safety < 300:
        safety += 1
        idx = g.turn_index
        choice = bots[idx].choose(g)
        if choice["action"] == "move":
            result = g.play_move(choice["placements"])
            stats[idx]["plays"] += 1
            stats[idx]["bingos"] += result.bingo
            move_scores[idx].append(result.score)
        elif choice["action"] == "exchange":
            try:
                g.exchange(choice["tiles"])
                stats[idx]["exchanges"] += 1
            except MoveError:
                g.pass_turn()
                stats[idx]["passes"] += 1
        else:
            g.pass_turn()
            stats[idx]["passes"] += 1
    return {
        "scores": [p.score for p in g.players],
        "plays": [stats[i]["plays"] for i in (0, 1)],
        "bingos": [stats[i]["bingos"] for i in (0, 1)],
        "exchanges": [stats[i]["exchanges"] for i in (0, 1)],
        "passes": [stats[i]["passes"] for i in (0, 1)],
        "avg_move_score": [
            round(sum(move_scores[i]) / max(len(move_scores[i]), 1), 2)
            for i in (0, 1)],
    }


def run_matchup(kind_a, kind_b, games_n, word_status, seed_base):
    """kind_a и kind_b смењују седишта; враћа агрегат из угла kind_a."""
    per_kind = {kind_a: Counter(), kind_b: Counter()}
    sums = {kind_a: Counter(), kind_b: Counter()}
    t0 = time.time()
    for i in range(games_n):
        seat_of_a = i % 2  # a игра прво седиште у парним партијама
        kinds = [kind_a, kind_b] if seat_of_a == 0 else [kind_b, kind_a]
        bots = [make_bot(kinds[s], word_status, seed_base + i * 2 + s)
                for s in (0, 1)]
        g = play_bot_game(bots, seed_base + 100_000 + i, word_status)
        for s in (0, 1):
            k = kinds[s]
            sums[k]["score"] += g["scores"][s]
            sums[k]["bingos"] += g["bingos"][s]
            sums[k]["exchanges"] += g["exchanges"][s]
            sums[k]["passes"] += g["passes"][s]
            sums[k]["move_score_x100"] += int(g["avg_move_score"][s] * 100)
        a_score = g["scores"][seat_of_a]
        b_score = g["scores"][1 - seat_of_a]
        if a_score > b_score:
            per_kind[kind_a]["wins"] += 1
        elif b_score > a_score:
            per_kind[kind_b]["wins"] += 1
        else:
            per_kind[kind_a]["draws"] += 1
        print(f"  {kind_a} vs {kind_b} партија {i + 1}/{games_n}: "
              f"{kind_a}={a_score} {kind_b}={b_score}")
    n = games_n
    out = {
        "games": n,
        "wins": {kind_a: per_kind[kind_a]["wins"],
                 kind_b: per_kind[kind_b]["wins"],
                 "draws": per_kind[kind_a]["draws"]},
        "win_rate": {kind_a: round(per_kind[kind_a]["wins"] / n, 3),
                     kind_b: round(per_kind[kind_b]["wins"] / n, 3)},
        "avg_score": {k: round(sums[k]["score"] / n, 1) for k in (kind_a, kind_b)},
        "avg_move_score": {k: round(sums[k]["move_score_x100"] / n / 100, 2)
                           for k in (kind_a, kind_b)},
        "avg_bingos": {k: round(sums[k]["bingos"] / n, 2) for k in (kind_a, kind_b)},
        "avg_exchanges": {k: round(sums[k]["exchanges"] / n, 2)
                          for k in (kind_a, kind_b)},
        "avg_passes": {k: round(sums[k]["passes"] / n, 2) for k in (kind_a, kind_b)},
        "wall_seconds": round(time.time() - t0, 1),
    }
    return out


def main():
    games_n = 30
    pairs_arg = DEFAULT_PAIRS
    if "--quick" in sys.argv:
        games_n = 10
    if "--games" in sys.argv:
        games_n = int(sys.argv[sys.argv.index("--games") + 1])
    if "--pairs" in sys.argv:
        pairs_arg = sys.argv[sys.argv.index("--pairs") + 1]
    pairs = [tuple(p.split(":")) for p in pairs_arg.split(",") if p]

    print(f"учитавам лексикон ({MODE} режим)…")
    ws = SqliteWordStatus()

    results = {}
    for kind_a, kind_b in pairs:
        print(f"пар {kind_a} vs {kind_b} ({games_n} партија):")
        agg = run_matchup(kind_a, kind_b, games_n, ws, SEED_BASE)
        results[f"{kind_a}_vs_{kind_b}"] = agg
        print(f"  → победе {kind_a}: {agg['wins'][kind_a]}/{games_n} "
              f"({agg['win_rate'][kind_a]:.0%}), просек скора "
              f"{agg['avg_score'][kind_a]} : {agg['avg_score'][kind_b]}, "
              f"{agg['wall_seconds']}s")

    path = ROOT / "reports" / "bot-matchups.json"
    doc = {"seed_base": SEED_BASE, "mode": MODE, "games_per_pair": games_n,
           "difficulties": {k: {kk: vv for kk, vv in v.items()
                                if kk not in ("name", "avatar", "description")}
                            for k, v in AI_DIFFICULTIES.items()},
           "results": results}
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2, default=str),
                    encoding="utf-8")
    print(f"✓ {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
