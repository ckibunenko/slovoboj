#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Game-play валидација: колико су руке од 7 плочица СТВАРНО играбилне.

За разлику од хеуристике из фазе 1 (самогласници/биграми), овде се свака рука
проверава против стварног competition лексикона: реч дужине 2–7 је „играбилна
из руке” ако се њена мултимножина слова може сложити од плочица у руци
(бланко = џокер за било које слово).

Метод: анаграм-потписи. Све речи 2–7 слова се групишу по сортираном потпису;
за руку се набројe сви подскупови величине 2–7 (≤120 јединствених) и потпис
се тражи у индексу — егзактно, без хеуристике.

Употреба:
    python3 scripts/evaluate_rack_wordability.py [--hands 100000] [--with-blanks]
"""
import gzip
import json
import random
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = 20260704
HAND = 7
MAX_WORD = 7
BLANK = "?"
AZBUKA = list("АБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШ")


def load_signatures(max_len=MAX_WORD):
    """Потпис (сортирана слова) → број речи у competition лексикону."""
    sig = Counter()
    path = ROOT / "data" / "lexicon" / "processed" / "accepted-competition-v1.txt.gz"
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            w = line.strip()
            if 2 <= len(w) <= max_len:
                sig["".join(sorted(w))] += 1
    return dict(sig)


def load_bag(tiles=None, blanks=0):
    """Кеса из финалне расподеле (Model C) или задатог dict-а слово→број."""
    if tiles is None:
        spec = json.loads((ROOT / "data" / "final-serbian-tile-distribution.json")
                          .read_text(encoding="utf-8"))
        bag = [t["letter"] for t in spec["tiles"] for _ in range(t["count"])]
    else:
        bag = [l.upper() for l, n in tiles.items() for _ in range(n)]
    bag += [BLANK] * blanks
    return bag


def evaluate_hand(hand, sig_index):
    """Врати (број_речи, најдужа, слова_учесници, слова_неискоришћена)."""
    n_words = 0
    longest = 0
    participating = set()
    seen_subsets = set()
    letters = [c for c in hand if c != BLANK]
    n_blanks = hand.count(BLANK)
    for size in range(2, len(hand) + 1):
        take_blanks_options = range(0, min(n_blanks, size) + 1)
        for nb in take_blanks_options:
            k = size - nb
            if k > len(letters) or k < 0:
                continue
            for combo in set(combinations(sorted(letters), k)):
                if nb == 0:
                    sigs = ["".join(combo)]
                elif nb == 1:
                    sigs = ["".join(sorted(combo + (x,))) for x in AZBUKA]
                else:  # nb == 2 (максимум у сету)
                    sigs = ["".join(sorted(combo + (x, y)))
                            for x in AZBUKA for y in AZBUKA]
                for s in sigs:
                    if s in seen_subsets:
                        continue
                    seen_subsets.add(s)
                    cnt = sig_index.get(s)
                    if cnt:
                        n_words += cnt
                        longest = max(longest, len(s))
                        participating |= set(s)
    unused = [c for c in letters if c not in participating]
    return n_words, longest, participating, unused


def simulate(bag, sig_index, num_hands, seed=SEED, label=""):
    rng = random.Random(seed)
    stats = {
        "label": label, "hands": num_hands, "bag_size": len(bag), "seed": seed,
        "hands_with_word": 0, "total_words": 0, "total_longest": 0,
        "len_ge": {5: 0, 6: 0, 7: 0}, "no_word_hands": [],
        "letter_unused": Counter(), "letter_participates": Counter(),
        "letter_drawn": Counter(),
        "blank_hands": 0, "blank_hands_with_word": 0,
    }
    for _ in range(num_hands):
        hand = rng.sample(bag, HAND)
        for c in hand:
            stats["letter_drawn"][c] += 1
        n_words, longest, participating, unused = evaluate_hand(hand, sig_index)
        has_blank = BLANK in hand
        if has_blank:
            stats["blank_hands"] += 1
        if n_words:
            stats["hands_with_word"] += 1
            if has_blank:
                stats["blank_hands_with_word"] += 1
            stats["total_words"] += n_words
            stats["total_longest"] += longest
            for t in (5, 6, 7):
                if longest >= t:
                    stats["len_ge"][t] += 1
            for c in participating:
                stats["letter_participates"][c] += 1
            for c in unused:
                stats["letter_unused"][c] += 1
        else:
            for c in set(hand) - {BLANK}:
                stats["letter_unused"][c] += 1
            if len(stats["no_word_hands"]) < 30:
                stats["no_word_hands"].append("".join(sorted(hand)))
    return stats


def summarize(s):
    n = s["hands"]
    ok = s["hands_with_word"]
    out = {
        "label": s["label"], "hands": n, "bag_size": s["bag_size"],
        "pct_hands_with_word": round(100 * ok / n, 2),
        "avg_words_per_hand": round(s["total_words"] / n, 1),
        "avg_longest_word": round(s["total_longest"] / max(ok, 1), 2),
        "pct_longest_ge5": round(100 * s["len_ge"][5] / n, 2),
        "pct_longest_ge6": round(100 * s["len_ge"][6] / n, 2),
        "pct_longest_eq7": round(100 * s["len_ge"][7] / n, 2),
        "no_word_hand_samples": s["no_word_hands"],
    }
    # неискоришћеност по слову: нормализовано бројем извлачења тог слова
    unused_rate = {}
    for c, drawn in s["letter_drawn"].items():
        if c == BLANK:
            continue
        unused_rate[c] = round(100 * s["letter_unused"][c] / drawn, 1)
    out["letter_unused_rate_pct"] = dict(
        sorted(unused_rate.items(), key=lambda kv: -kv[1]))
    out["letter_participation_top"] = [
        c for c, _ in s["letter_participates"].most_common(10)]
    if s["blank_hands"]:
        out["blank_hands"] = s["blank_hands"]
        out["pct_blank_hands_with_word"] = round(
            100 * s["blank_hands_with_word"] / s["blank_hands"], 2)
    return out


def merge_results(section, data):
    """Упиши секцију у reports/gameplay-wordability-results.json."""
    path = ROOT / "reports" / "gameplay-wordability-results.json"
    path.parent.mkdir(exist_ok=True)
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    doc[section] = data
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    num = 100_000
    if "--hands" in sys.argv:
        num = int(sys.argv[sys.argv.index("--hands") + 1])
    print("учитавам анаграм-потписе competition лексикона (2–7 слова)…")
    sig = load_signatures()
    print(f"  {len(sig):,} потписа")

    results = {}
    bag = load_bag()
    print(f"симулирам {num:,} руку без бланка (кеса {len(bag)})…")
    results["model_c_no_blanks"] = summarize(
        simulate(bag, sig, num, label="Model C, 100 плочица, без бланка"))
    print(json.dumps(results["model_c_no_blanks"], ensure_ascii=False)[:200])

    bag2 = load_bag(blanks=2)
    print(f"симулирам {num:,} руку са 2 бланка (кеса {len(bag2)})…")
    results["model_c_with_blanks"] = summarize(
        simulate(bag2, sig, num, label="Model C, 100 плочица + 2 бланка"))

    merge_results("rack_wordability", {
        "methodology": ("егзактна провера против competition лексикона "
                        "(анаграм-потписи, речи 2–7 слова); бланко = џокер"),
        "lexicon": "accepted-competition-v1",
        "results": results,
    })
    print("✓ reports/gameplay-wordability-results.json (секција rack_wordability)")


if __name__ == "__main__":
    main()
