#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Валидација и оптимизација игре за 2 играча (главни формат).

Симулира конфигурације и стратегије да одговори:
  * да ли је кеса 100+2 оптимална за 2 играча (наспрам 80+2 и 60+2);
  * потези по играчу, скорови, бинго фреквенција, начин завршетка;
  * колико greedy надувава скорове (random-legal = доња граница; људи су
    између доње и горње);
  * експлозивност: дистрибуција поена по потезу (p50/p90/маx, удео ≥50/≥100);
  * предност првог играча.

Употреба:
    python3 scripts/analyze_two_player_experience.py [--games 30]
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from game import Game, SqliteWordStatus  # noqa: E402
from game_engine import MoveError  # noqa: E402
from simulate_full_games import MoveGenerator, load_sig_words  # noqa: E402

SEED = 20260704


def scaled_bag(target_letters):
    """Model C пропорционално скалиран на циљни број слова (largest
    remainder, мин. 1 по слову) — кандидат „краће кесе” за 2 играча."""
    from game_engine import load_tile_distribution
    dist, _ = load_tile_distribution()
    total = sum(dist.values())
    exact = {l: n * target_letters / total for l, n in dist.items()}
    out = {l: max(1, int(v)) for l, v in exact.items()}
    while sum(out.values()) < target_letters:
        l = max(exact, key=lambda x: exact[x] - out[x])
        out[l] += 1
    while sum(out.values()) > target_letters:
        cands = [l for l in out if out[l] > 1]
        l = min(cands, key=lambda x: exact[x] - out[x])
        out[l] -= 1
    return out


def play(gen, ws, seed, strategy="greedy", bag_tiles=None):
    g = Game(2, seed=seed, mode="home", word_status=ws, bag_tiles=bag_tiles)
    move_scores = []
    per_player_plays = [0, 0]
    bingos = 0
    safety = 0
    while not g.over and safety < 300:
        safety += 1
        idx = g.turn_index
        moves = gen.all_moves(g.board, g.current.rack)
        if moves:
            if strategy == "greedy":
                result, placements = max(moves, key=lambda m: m[0].score)
            else:  # random-legal: униформно преко свих легалних потеза
                result, placements = g.rng.choice(moves)
            g.play_move(placements)
            move_scores.append(result.score)
            per_player_plays[idx] += 1
            bingos += result.bingo
        else:
            try:
                g.exchange(list(g.current.rack))
            except MoveError:
                g.pass_turn()
    scores = [p.score for p in g.players]
    return {
        "scores": scores,
        "winner_is_first": scores[0] > scores[1],
        "tie": scores[0] == scores[1],
        "plays_per_player": per_player_plays,
        "move_scores": move_scores,
        "bingos": bingos,
        "ended_by": "izlazak" if g.finisher else "pasovi",
        "exchanges_passes": sum(1 for h in g.history if h[1] in ("exchange", "pass")),
    }


def aggregate(games):
    n = len(games)
    all_moves = [s for g in games for s in g["move_scores"]]
    all_moves.sort()
    def pct(v):
        return round(100 * sum(1 for s in all_moves if s >= v) / len(all_moves), 1)
    firsts = sum(1 for g in games if g["winner_is_first"])
    ties = sum(1 for g in games if g["tie"])
    return {
        "games": n,
        "avg_score_per_player": round(sum(sum(g["scores"]) for g in games) / (2 * n), 1),
        "avg_winner_score": round(sum(max(g["scores"]) for g in games) / n, 1),
        "avg_margin": round(sum(abs(g["scores"][0] - g["scores"][1]) for g in games) / n, 1),
        "avg_plays_per_player": round(sum(sum(g["plays_per_player"]) for g in games) / (2 * n), 1),
        "avg_bingos_per_game": round(sum(g["bingos"] for g in games) / n, 2),
        "pct_ended_by_going_out": round(100 * sum(1 for g in games
                                                  if g["ended_by"] == "izlazak") / n, 1),
        "avg_exchanges_passes": round(sum(g["exchanges_passes"] for g in games) / n, 2),
        "first_player_win_pct": round(100 * firsts / max(n - ties, 1), 1),
        "move_score": {
            "p50": all_moves[len(all_moves) // 2],
            "p90": all_moves[int(len(all_moves) * 0.9)],
            "max": all_moves[-1],
            "pct_ge_30": pct(30), "pct_ge_50": pct(50), "pct_ge_100": pct(100),
        },
    }


def main():
    games_n = 30
    if "--games" in sys.argv:
        games_n = int(sys.argv[sys.argv.index("--games") + 1])
    print("учитавам анаграм-индекс…")
    ws = SqliteWordStatus()
    gen = MoveGenerator(load_sig_words("home"), ws, mode="home")

    configs = [
        ("greedy_bag102", "greedy", None,
         "кеса 100+2 (default), greedy — горња граница вештине"),
        ("random_bag102", "random", None,
         "кеса 100+2, насумичан легалан потез — доња граница вештине"),
        ("greedy_bag82", "greedy", scaled_bag(80),
         "краћа кеса 80+2, greedy"),
        ("greedy_bag62", "greedy", scaled_bag(60),
         "кратка кеса 60+2, greedy"),
    ]
    out = {}
    for key, strategy, bag, label in configs:
        t0 = time.time()
        games = [play(gen, ws, SEED + i, strategy, bag) for i in range(games_n)]
        agg = aggregate(games)
        agg["label"] = label
        agg["wall_seconds"] = round(time.time() - t0, 1)
        out[key] = agg
        print(f"{key}: скор/играчу {agg['avg_score_per_player']}, "
              f"потеза/играчу {agg['avg_plays_per_player']}, "
              f"бинга {agg['avg_bingos_per_game']}, "
              f"излазак {agg['pct_ended_by_going_out']}%, "
              f"p90 потеза {agg['move_score']['p90']} ({agg['wall_seconds']}s)")

    path = ROOT / "reports" / "two-player-experience.json"
    path.write_text(json.dumps({
        "seed_base": SEED, "games_per_config": games_n,
        "note": ("greedy = горња граница (савршен играч); random-legal = доња "
                 "граница; стварни играчи су између"),
        "configs": out,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✓ {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
