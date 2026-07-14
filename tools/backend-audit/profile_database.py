#!/usr/bin/env python3
"""Exercise the two growth-sensitive SQLite query paths with realistic volume."""
import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def percentile(values, pct):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round((len(ordered) - 1) * pct))]


def measure(con, sql, params, count=100):
    samples = []
    rows = 0
    for _ in range(count):
        started = time.perf_counter()
        result = con.execute(sql, params).fetchall()
        samples.append((time.perf_counter() - started) * 1000)
        rows = len(result)
    return {
        "count": count,
        "rows": rows,
        "p50_ms": round(percentile(samples, 0.50), 3),
        "p95_ms": round(percentile(samples, 0.95), 3),
        "mean_ms": round(statistics.fmean(samples), 3),
        "samples_ms": samples,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--games", type=int, default=10000)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="recmec-db-profile-") as tmp:
        os.environ["RECMEC_LOCAL_DIR"] = tmp
        import web_server  # noqa: E402

        store = web_server.OnlineStore(db_path=Path(tmp) / "profile.sqlite",
                                       word_status=web_server.SqliteWordStatus())
        con = store.con
        now = time.time()
        games = []
        players = []
        events = []
        for index in range(args.games):
            game_id = f"g{index:08d}"
            games.append((game_id, "klasik", "strict", "[]", "[]", None, "",
                          None, 10, 0, 100, 10, "{}", None, now - index, now - index))
            players.append((game_id, 0, f"player-{index % 100}", "А", 100, "win"))
            players.append((game_id, 1, f"opponent-{index}", "Б", 90, "loss"))
            for event_index in range(12):
                events.append((game_id, event_index % 2, "А", "play", "[]",
                               event_index, 1 if event_index == 0 else 0,
                               now - index))
        con.executemany("INSERT INTO completed_games VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        games)
        con.executemany("INSERT INTO completed_players VALUES (?,?,?,?,?,?)", players)
        con.executemany(
            "INSERT INTO game_events "
            "(game_id, player_index, player_name, action, words, score, bingo, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)", events)
        con.commit()

        history_sql = (
            "SELECT cg.game_id, cg.completed_at, cp.result, cp.score "
            "FROM completed_games cg JOIN completed_players cp ON cg.game_id = cp.game_id "
            "WHERE cp.player_id = ? ORDER BY cg.completed_at DESC LIMIT 50")
        bingos_sql = (
            "SELECT player_index, SUM(bingo) FROM game_events "
            "WHERE game_id = ? GROUP BY player_index")
        output = {
            "row_counts": {
                "completed_games": args.games,
                "completed_players": len(players),
                "game_events": len(events),
            },
            "indexes": {
                table: [list(row) for row in con.execute(f"PRAGMA index_list({table})")]
                for table in ("completed_players", "game_events")
            },
            "history": {
                "plan": [list(row) for row in con.execute(
                    "EXPLAIN QUERY PLAN " + history_sql, ("player-42",))],
                "benchmark": measure(con, history_sql, ("player-42",)),
            },
            "game_bingos": {
                "plan": [list(row) for row in con.execute(
                    "EXPLAIN QUERY PLAN " + bingos_sql, ("g00005000",))],
                "benchmark": measure(con, bingos_sql, ("g00005000",)),
            },
        }
        path = ROOT / args.output
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({
            "output": str(path),
            "history_plan": output["history"]["plan"],
            "history_p95_ms": output["history"]["benchmark"]["p95_ms"],
            "bingos_plan": output["game_bingos"]["plan"],
            "bingos_p95_ms": output["game_bingos"]["benchmark"]["p95_ms"],
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
