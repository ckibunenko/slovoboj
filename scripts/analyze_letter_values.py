#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Анализа поена слова (data/letter-values.json).

Испис: фонд поена по поенским разредима, укупан фонд, просек по плочици,
симулирана просечна вредност руке од 7 плочица (фиксни seed) и поређење
са енглеским Scrabble сетом. Проверава и монотоност: чешће слово никад
није скупље од ређег (осим документованих морфолошких попуста).
"""
import json
import random
from collections import defaultdict
from pathlib import Path

SEED = 20260704
NUM_HANDS = 100_000

# енглески сет ради поређења (слово: (количина, поени))
ENGLISH = {"E": (12, 1), "A": (9, 1), "I": (9, 1), "O": (8, 1), "N": (6, 1),
           "R": (6, 1), "T": (6, 1), "L": (4, 1), "S": (4, 1), "U": (4, 1),
           "D": (4, 2), "G": (3, 2), "B": (2, 3), "C": (2, 3), "M": (2, 3),
           "P": (2, 3), "F": (2, 4), "H": (2, 4), "V": (2, 4), "W": (2, 4),
           "Y": (2, 4), "K": (1, 5), "J": (1, 8), "X": (1, 8), "Q": (1, 10),
           "Z": (1, 10)}


def main():
    root = Path(__file__).resolve().parent.parent
    spec = json.load(open(root / "data" / "letter-values.json", encoding="utf-8"))
    letters = spec["letters"]

    print("ФОНД ПОЕНА ПО РАЗРЕДИМА")
    by_points = defaultdict(list)
    for t in letters:
        by_points[t["points"]].append(t)
    total = 0
    tiles = 0
    for p in sorted(by_points):
        group = by_points[p]
        cnt = sum(t["count"] for t in group)
        pts = cnt * p
        total += pts
        tiles += cnt
        names = " ".join(t["letter"] for t in group)
        print(f"  {p:>2} поена: {names:<28} {cnt:>3} плочица = {pts:>3} поена")
    print(f"  укупно: {tiles} плочица, {total} поена, просек {total / tiles:.2f}/плочици")

    eng_total = sum(c * p for c, p in ENGLISH.values())
    eng_tiles = sum(c for c, _ in ENGLISH.values())
    print(f"  енглески сет: {eng_tiles} плочица, {eng_total} поена, "
          f"просек {eng_total / eng_tiles:.2f}/плочици")

    # монотоност: ређе слово не сме бити јефтиније од чешћег, осим ако је
    # појефтињење последица документованог морфолошког попуста
    print("\nПРОВЕРА МОНОТОНОСТИ (фреквенција ↓ → поени ↑)")
    srt = sorted(letters, key=lambda t: -t["source_frequency"])
    clean = True
    for a, b in zip(srt, srt[1:]):
        if b["points"] < a["points"]:
            if b.get("morphology_discount"):
                print(f"  ✓ {b['letter']} ({b['points']}п) јефтиније од чешћег "
                      f"{a['letter']} ({a['points']}п) — морфолошки попуст, намерно")
            else:
                clean = False
                print(f"  ⚠ {b['letter']} је ређе од {a['letter']}, а јефтиније "
                      f"без документованог попуста")
    if clean:
        print("  ✓ нема необјашњених одступања")

    # симулација вредности руке
    bag = []
    for t in letters:
        bag.extend([t["points"]] * t["count"])
    rng = random.Random(SEED)
    tot = 0
    hist = defaultdict(int)
    for _ in range(NUM_HANDS):
        v = sum(rng.sample(bag, 7))
        tot += v
        hist[min(v // 5, 6)] += 1
    print(f"\nСИМУЛАЦИЈА ВРЕДНОСТИ РУКЕ ({NUM_HANDS:,} руку, seed {SEED})")
    print(f"  просечна вредност руке од 7 плочица: {tot / NUM_HANDS:.2f} поена")
    for b in sorted(hist):
        lo, hi = b * 5, b * 5 + 4
        label = f"{lo}-{hi}" if b < 6 else f"{lo}+"
        print(f"  {label:>6} поена: {100 * hist[b] / NUM_HANDS:6.2f}%")


if __name__ == "__main__":
    main()
