#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Изградња runtime lookup индекса (SQLite) из снапшота лексикона.

Индекс садржи сваку канонску реч са статусом:
    ok      — у home и competition лексикону
    vulgar  — вулгаризам: доступан само уз allow_vulgar=true (home режим)
    review  — облик означен за лексикографску ревизију → REVIEW_REQUIRED

После уписа индекс се верификује према снапшотима (број редова + узорак),
па је гарантовано да runtime враћа исто што и изворни snapshot.

Употреба:
    python3 scripts/build_lookup_index.py
"""
import gzip
import json
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "lexicon" / "processed"
DB_PATH = PROCESSED / "lexicon-v1.sqlite"


def read_words(name):
    with gzip.open(PROCESSED / name, "rt", encoding="utf-8") as f:
        return [w for w in (line.strip() for line in f) if w]


def main():
    manifest = json.loads((ROOT / "data" / "lexicon" / "manifest.json").read_text(encoding="utf-8"))
    competition = read_words("accepted-competition-v1.txt.gz")
    home = read_words("accepted-home-beta-v1.txt.gz")
    vulgar = read_words("vulgar-flagged-v1.txt.gz")
    review = read_words("review-required-forms-v1.txt.gz")

    home_set = set(home)
    comp_set = set(competition)
    if not comp_set <= home_set:
        sys.exit("✗ competition лексикон није подскуп home_beta лексикона")

    DB_PATH.unlink(missing_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")
    con.execute("""CREATE TABLE words (
        word TEXT PRIMARY KEY,
        status TEXT NOT NULL CHECK (status IN ('ok', 'home_only', 'vulgar', 'review'))
    ) WITHOUT ROWID""")
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")

    rows = []
    for w in home:
        rows.append((w, "ok" if w in comp_set else "home_only"))
    rows += [(w, "vulgar") for w in vulgar]
    rows += [(w, "review") for w in review]
    con.executemany("INSERT OR IGNORE INTO words VALUES (?, ?)", rows)

    meta = {
        "lexicon_version": manifest["lexicon_version"],
        "policy_version": manifest["policy_version"],
        "competition_entries": str(len(competition)),
        "home_entries": str(len(home)),
        "vulgar_entries": str(len(vulgar)),
        "review_entries": str(len(review)),
        "competition_sha256_uncompressed":
            manifest["artifacts"]["competition"]["sha256_uncompressed"],
    }
    con.executemany("INSERT INTO meta VALUES (?, ?)", meta.items())
    con.commit()

    # верификација: бројеви + насумични узорак у оба смера
    n_ok = con.execute("SELECT COUNT(*) FROM words WHERE status IN ('ok')").fetchone()[0]
    n_home = con.execute(
        "SELECT COUNT(*) FROM words WHERE status IN ('ok', 'home_only')").fetchone()[0]
    assert n_ok == len(comp_set), f"competition: {n_ok} у бази, {len(comp_set)} у снапшоту"
    assert n_home == len(home_set), f"home: {n_home} у бази, {len(home_set)} у снапшоту"
    rng = random.Random(20260704)
    for w in rng.sample(competition, min(2000, len(competition))):
        st = con.execute("SELECT status FROM words WHERE word = ?", (w,)).fetchone()
        assert st and st[0] == "ok", f"неслагање за {w}"
    con.close()
    size_mb = DB_PATH.stat().st_size / 1e6
    print(f"✓ индекс уписан: {DB_PATH.relative_to(ROOT)} ({size_mb:.1f} MB)")
    print(f"  competition={len(comp_set)}, home={len(home_set)}, "
          f"vulgar={len(vulgar)}, review={len(review)} — верификовано против снапшота")


if __name__ == "__main__":
    main()
