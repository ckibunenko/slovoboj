#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Board-aware мини-тестови: рука у стварним ситуацијама на табли.

Три сценарија (сви против стварног competition лексикона):
  1. anchor: на табли стоји једно слово; рука мора да сложи реч 2–8 слова
     која САДРЖИ то слово (укрштање);
  2. екстензија: на табли постоји кратка реч (ДА, СТО, РАТ, ЛУК, ОКО);
     рука је продужава спреда или позади у дужу постојећу реч (hook);
  3. детерминистичка мини-табла: један ред стандардне табле са премијум
     пољима (ред 7: TW–DL–★–DL–TW) и anchor словом на центру; рачуна се
     најбољи могући скор потеза са стварним поенима из фазе 2.

Употреба:
    python3 scripts/evaluate_anchor_wordability.py [--hands 20000]
"""
import gzip
import json
import random
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from evaluate_rack_wordability import BLANK, load_bag, merge_results  # noqa: E402

SEED = 20260704
HAND = 7
MAX_LEN = 8  # 7 из руке + 1 са табле
# најчешћа слова као anchor узорак (пондерисаћемо стварним извлачењем из кесе)
BASE_WORDS = ["ДА", "СТО", "РАТ", "ЛУК", "ОКО"]

# ред 7 стандардне табле: [TW . . DL . . . ★ . . . DL . . TW]
ROW7_LETTER_MULT = {0: 1, 3: 2, 11: 2}          # DL на 3 и 11
ROW7_WORD_MULT = {0: 3, 14: 3}                   # TW на ивицама
CENTER = 7


def load_words(max_len=MAX_LEN):
    words = []
    path = ROOT / "data" / "lexicon" / "processed" / "accepted-competition-v1.txt.gz"
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            w = line.strip()
            if 2 <= len(w) <= max_len:
                words.append(w)
    return words


def load_points():
    spec = json.loads((ROOT / "data" / "letter-values.json").read_text(encoding="utf-8"))
    return {t["letter"]: t["points"] for t in spec["letters"]}


def sig(s):
    return "".join(sorted(s))


def can_make(rest_counter, hand_counter, blanks):
    """Да ли се мултимножина rest може сложити из руке уз blanks џокера."""
    need = 0
    for c, n in rest_counter.items():
        short = n - hand_counter.get(c, 0)
        if short > 0:
            need += short
    return need <= blanks


def main():
    num = 20_000
    if "--hands" in sys.argv:
        num = int(sys.argv[sys.argv.index("--hands") + 1])

    print("учитавам речи 2–8 слова из competition лексикона…")
    words = load_words()
    points = load_points()
    print(f"  {len(words):,} речи")

    # индекси
    sig_words = defaultdict(list)     # потпис → речи (за anchor и мини-таблу)
    for w in words:
        sig_words[sig(w)].append(w)
    ext_index = {b: [] for b in BASE_WORDS}   # база → (остатак Counter, цела реч)
    for w in words:
        for b in BASE_WORDS:
            if len(w) > len(b):
                if w.startswith(b):
                    ext_index[b].append((Counter(w[len(b):]), w))
                elif w.endswith(b):
                    ext_index[b].append((Counter(w[:-len(b)]), w))

    bag = load_bag(blanks=2)
    rng = random.Random(SEED)

    anchor_ok = 0
    ext_ok = Counter()
    board_scores = []
    board_no_move = 0

    for hi in range(num):
        hand = rng.sample(bag, HAND)
        blanks = hand.count(BLANK)
        letters = [c for c in hand if c != BLANK]
        hand_counter = Counter(letters)
        # anchor слово: насумично из преостале кесе (реална дистрибуција)
        rest_bag = list(bag)
        for c in hand:
            rest_bag.remove(c)
        anchor = rng.choice([c for c in rest_bag if c != BLANK])

        # 1) anchor тест: реч 2–8 која садржи anchor, остатак из руке
        found = False
        for size in range(1, len(letters) + blanks + 1):
            for k in range(max(0, size - blanks), min(size, len(letters)) + 1):
                for combo in set(combinations(sorted(letters), k)):
                    s = sig("".join(combo) + anchor)
                    # џокери: једноставно — без џокера потпис директно; са
                    # џокерима користимо can_make над кандидатима исте дужине
                    if blanks == 0 or k == size:
                        if s in sig_words:
                            found = True
                            break
                else:
                    continue
                break
            if found:
                break
        if not found and blanks:
            # спорији пут само за руке са бланком (ретко)
            target_len = None
            for w in words:
                if anchor in w:
                    wc = Counter(w)
                    wc[anchor] -= 1
                    if wc[anchor] == 0:
                        del wc[anchor]
                    if can_make(wc, hand_counter, blanks):
                        found = True
                        break
        if found:
            anchor_ok += 1

        # 2) екстензија кратке речи (без џокера ради брзине; конзервативно)
        for b in BASE_WORDS:
            for rest_counter, _w in ext_index[b]:
                if can_make(rest_counter, hand_counter, blanks):
                    ext_ok[b] += 1
                    break

        # 3) мини-табла (узорак првих 2000 руку ради времена)
        if hi < 2000:
            best = 0
            for size in range(1, len(letters) + 1):
                for combo in set(combinations(sorted(letters), size)):
                    s = sig("".join(combo) + anchor)
                    for w in sig_words.get(s, []):
                        # позиционирај реч тако да anchor буде на CENTER
                        for ai, ch in enumerate(w):
                            if ch != anchor:
                                continue
                            start = CENTER - ai
                            if start < 0 or start + len(w) > 15:
                                continue
                            score = 0
                            wmult = 1
                            for i, wc_ in enumerate(w):
                                col = start + i
                                lm = 1 if col == CENTER else ROW7_LETTER_MULT.get(col, 1)
                                score += points.get(wc_, 0) * lm
                                if col != CENTER and col in ROW7_WORD_MULT:
                                    wmult *= ROW7_WORD_MULT[col]
                            best = max(best, score * wmult)
            if best:
                board_scores.append(best)
            else:
                board_no_move += 1

    result = {
        "hands": num, "seed": SEED, "bag": "Model C + 2 бланка (102)",
        "anchor_test": {
            "description": "реч 2–8 слова која укршта једно постојеће слово на табли",
            "pct_hands_with_crossing_word": round(100 * anchor_ok / num, 2),
        },
        "extension_test": {
            "description": "продужење постојеће кратке речи (hook) спреда или позади",
            "pct_hands_extending": {b: round(100 * ext_ok[b] / num, 2)
                                    for b in BASE_WORDS},
        },
        "mini_board_test": {
            "description": ("ред 7 табле (TW–DL–★–DL–TW), anchor на центру; "
                            "најбољи скор потеза, поени из фазе 2 (узорак 2.000 руку)"),
            "hands_sampled": 2000,
            "pct_no_move": round(100 * board_no_move / 2000, 2),
            "avg_best_score": round(sum(board_scores) / max(len(board_scores), 1), 2),
            "max_best_score": max(board_scores, default=0),
            "median_best_score": sorted(board_scores)[len(board_scores) // 2]
            if board_scores else 0,
        },
    }
    merge_results("anchor_and_board", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("✓ секција anchor_and_board уписана")


if __name__ == "__main__":
    main()
