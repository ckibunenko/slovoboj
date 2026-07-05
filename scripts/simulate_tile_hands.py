#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Симулација руку од 7 плочица за кандидат-моделе српске Scrabble расподеле.

Употреба:
    python3 scripts/simulate_tile_hands.py [putanja/do/model.json ...]

Без аргумената симулира сва три кандидат-модела из data/ (и финалну
расподелу ако постоји). За сваки модел извлачи NUM_HANDS насумичних руку
од по 7 плочица из пуне кесе (без враћања), са фиксним seed-ом ради
поновљивости.

ВАЖНО: Оцена „играбилности” руке је ХЕУРИСТИКА (број самогласника, ретка
слова, покривеност честих биграма), а НЕ потпуна провера да ли се из руке
може сложити реч из речника. Служи за поређење модела, не као апсолутна мера.
"""
import json
import random
import sys
from collections import Counter
from pathlib import Path

NUM_HANDS = 100_000
HAND_SIZE = 7
SEED = 20260704

VOWELS = set("АЕИОУ")
# Ретка слова: композитна корпусна фреквенција < 1% (sttmedia + OpenSubtitles).
RARE = set("ЦЧЋЖХЊЉФЂЏ")
# Изразито ретка: композитна фреквенција < 0.5%.
VERY_RARE = set("ЉФЂЏ")
# 20 најчешћих биграма из завршетака и кратких речи (OpenSubtitles sr_50k):
# -ам/-им/-ом/-ем, -мо, -ти/-те/-та/-то, -ла/-ло/-ли, је/не/ни/на/но, да/ма/ко/ра.
TOP_BIGRAMS = ["АМ", "МО", "КО", "ЛИ", "ТИ", "ТЕ", "ЛА", "НА", "НО", "ТА",
               "ЈЕ", "ТО", "ДА", "МА", "ЛО", "НЕ", "НИ", "РА", "ВА", "ОМ"]


def load_bag(path):
    with open(path, encoding="utf-8") as f:
        spec = json.load(f)
    bag = []
    for t in spec["tiles"]:
        bag.extend([t["letter"]] * t["count"])
    return spec, bag


def bigram_coverage(hand_set):
    """Број честих биграма чија су оба слова присутна у руци."""
    return sum(1 for bg in TOP_BIGRAMS if bg[0] in hand_set and bg[1] in hand_set)


def classify(hand):
    """Хеуристичка класификација руке: 'mrtva' / 'problematicna' / 'igriva'."""
    vowels = sum(1 for c in hand if c in VOWELS)
    rare = sum(1 for c in hand if c in RARE)
    very_rare = sum(1 for c in hand if c in VERY_RARE)
    cov = bigram_coverage(set(hand))
    dead = (vowels == 0 or vowels >= 6 or rare >= 4 or very_rare >= 3
            or (vowels == 1 and rare >= 3) or cov == 0)
    if dead:
        return "mrtva", vowels, rare, very_rare, cov
    if vowels == 1 or vowels == 5 or rare == 3 or cov <= 2:
        return "problematicna", vowels, rare, very_rare, cov
    return "igriva", vowels, rare, very_rare, cov


def simulate(path):
    spec, bag = load_bag(path)
    rng = random.Random(SEED)
    n = len(bag)

    vowel_hist = Counter()          # 0,1,2,3,4,5+ самогласника
    klasa = Counter()
    problem_combo = Counter()
    tot_vowels = tot_rare = tot_cov = 0
    hands_with_vrare = 0

    for _ in range(NUM_HANDS):
        hand = rng.sample(bag, HAND_SIZE)
        k, v, r, vr, cov = classify(hand)
        klasa[k] += 1
        vowel_hist[min(v, 5)] += 1
        tot_vowels += v
        tot_rare += r
        tot_cov += cov
        if vr:
            hands_with_vrare += 1
        # проблематичне комбинације
        if v == 0:
            problem_combo["0 samoglasnika"] += 1
        if v >= 6:
            problem_combo["6-7 samoglasnika"] += 1
        if r >= 3:
            problem_combo[">=3 retka slova"] += 1
        if v <= 1 and r >= 2:
            problem_combo["<=1 samoglasnik i >=2 retka"] += 1
        if max(Counter(hand).values()) >= 4:
            problem_combo[">=4 ista slova"] += 1

    name = spec.get("model", Path(path).stem)
    vshare = 100 * spec["vowel_count"] / spec["tile_count_excluding_blanks"]
    print(f"\n{'=' * 64}")
    print(f"MODEL: {name}  ({Path(path).name})")
    print(f"  кеса: {n} плочица | самогласници у кеси: {spec['vowel_count']} ({vshare:.1f}%)")
    print(f"  симулирано руку: {NUM_HANDS:,} | seed: {SEED}")
    print(f"  просечно самогласника по руци : {tot_vowels / NUM_HANDS:.3f}")
    print(f"  просечно ретких слова по руци : {tot_rare / NUM_HANDS:.3f}")
    print(f"  просечна покривеност биграма  : {tot_cov / NUM_HANDS:.2f} / {len(TOP_BIGRAMS)}")
    print(f"  руке са бар 1 изразито ретким (Љ,Ф,Ђ,Џ): {100 * hands_with_vrare / NUM_HANDS:.2f}%")
    print("  дистрибуција самогласника по руци:")
    for v in range(6):
        label = f"{v}" if v < 5 else "5+"
        print(f"    {label:>2} самогласника: {100 * vowel_hist[v] / NUM_HANDS:6.2f}%")
    print("  проблематичне комбинације:")
    for combo, cnt in problem_combo.most_common():
        print(f"    {combo:<30} {100 * cnt / NUM_HANDS:6.2f}%")
    print("  хеуристичка оцена руку:")
    for k in ("igriva", "problematicna", "mrtva"):
        print(f"    {k:<14} {100 * klasa[k] / NUM_HANDS:6.2f}%")
    return {
        "name": name, "path": str(path),
        "dead_pct": 100 * klasa["mrtva"] / NUM_HANDS,
        "problem_pct": 100 * klasa["problematicna"] / NUM_HANDS,
        "playable_pct": 100 * klasa["igriva"] / NUM_HANDS,
        "avg_vowels": tot_vowels / NUM_HANDS,
        "no_vowel_pct": 100 * vowel_hist[0] / NUM_HANDS,
        "excess_vowel_pct": 100 * vowel_hist[5] / NUM_HANDS,
    }


def main():
    root = Path(__file__).resolve().parent.parent
    if len(sys.argv) > 1:
        paths = [Path(p) for p in sys.argv[1:]]
    else:
        paths = [root / "data" / f"tile-distribution-model-{m}.json" for m in "abc"]
        final = root / "data" / "final-serbian-tile-distribution.json"
        if final.exists():
            paths.append(final)

    print("Симулација руку од 7 плочица — ХЕУРИСТИЧКА процена играбилности")
    print("(није провера могућности слагања речи из речника)")
    results = [simulate(p) for p in paths]

    print(f"\n{'=' * 64}")
    print("УПОРЕДНИ ЗАКЉУЧАК (ниже = боље за 'mrtva', више = боље за 'igriva'):")
    print(f"  {'model':<28} {'igriva%':>8} {'probl.%':>8} {'mrtva%':>8} {'0 sam.%':>8} {'5+ sam.%':>9}")
    for r in results:
        print(f"  {r['name']:<28} {r['playable_pct']:8.2f} {r['problem_pct']:8.2f} "
              f"{r['dead_pct']:8.2f} {r['no_vowel_pct']:8.2f} {r['excess_vowel_pct']:9.2f}")
    best = min(results, key=lambda r: (r["dead_pct"], -r["playable_pct"]))
    print(f"\n  Најбољи баланс (најмање мртвих руку, највише игривих): {best['name']}")


if __name__ == "__main__":
    main()
