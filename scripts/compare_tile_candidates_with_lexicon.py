#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Поређење кандидат-расподела плочица над СТВАРНИМ competition лексиконом.

Фаза 1 је бирала Model C хеуристиком (биграми); ово је прва егзактна провера:
иста wordability симулација за три кандидата:

  1. Model C — финална расподела (100 плочица);
  2. Варијанта „З/Ш ×2” — З и Ш по 2 (на рачун Н→6, М→4, С→6 остаје);
  3. Варијанта 106 — облик Model B скалиран на 106 плочица (из фазе 1, §5).

Употреба:
    python3 scripts/compare_tile_candidates_with_lexicon.py [--hands 100000]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from evaluate_rack_wordability import (load_bag, load_signatures,  # noqa: E402
                                       merge_results, simulate, summarize)

# из фазе 1 (docs/serbian-tile-distribution-research.md, симулациони кандидати)
VAR_ZS2 = {"а": 9, "б": 1, "в": 3, "г": 1, "д": 4, "ђ": 1, "е": 9, "ж": 1,
           "з": 2, "и": 9, "ј": 4, "к": 3, "л": 3, "љ": 1, "м": 4, "н": 6,
           "њ": 1, "о": 9, "п": 2, "р": 4, "с": 6, "т": 5, "ћ": 1, "у": 4,
           "ф": 1, "х": 1, "ц": 1, "ч": 1, "џ": 1, "ш": 2}
VAR_106 = {"а": 11, "б": 2, "в": 3, "г": 1, "д": 4, "ђ": 1, "е": 9, "ж": 1,
           "з": 2, "и": 10, "ј": 4, "к": 3, "л": 3, "љ": 1, "м": 4, "н": 6,
           "њ": 1, "о": 10, "п": 3, "р": 5, "с": 6, "т": 5, "ћ": 1, "у": 4,
           "ф": 1, "х": 1, "ц": 1, "ч": 1, "џ": 1, "ш": 1}


def main():
    num = 100_000
    if "--hands" in sys.argv:
        num = int(sys.argv[sys.argv.index("--hands") + 1])
    print("учитавам анаграм-потписе…")
    sig = load_signatures()

    variants = {
        "model_c": (load_bag(), "Model C (финална, 100)"),
        "variant_zs2": (load_bag(VAR_ZS2), "Варијанта З/Ш×2 (100)"),
        "variant_106": (load_bag(VAR_106), "Варијанта 106 плочица"),
    }
    out = {}
    for key, (bag, label) in variants.items():
        assert sum(1 for _ in bag) == len(bag)
        print(f"симулирам {num:,} руку: {label} (кеса {len(bag)})…")
        out[key] = summarize(simulate(bag, sig, num, label=label))
        print(f"  ≥1 реч: {out[key]['pct_hands_with_word']}% | "
              f"просек речи: {out[key]['avg_words_per_hand']} | "
              f"7-словна: {out[key]['pct_longest_eq7']}%")

    merge_results("tile_variant_comparison", {
        "methodology": "иста симулација као rack_wordability; једина разлика је кеса",
        "results": out,
    })
    print("✓ секција tile_variant_comparison уписана")


if __name__ == "__main__":
    main()
