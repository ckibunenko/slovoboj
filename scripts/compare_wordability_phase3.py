#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Пореди играбилност руку ПРЕ и ПОСЛЕ фазе 3 (масовна AI адјудикација).

„Пре” снапшот се чита из git HEAD (committed стање пре ове сесије); „после”
је тренутни радни фајл. Иста методологија као
scripts/evaluate_rack_wordability.py (егзактна анаграм-провера, 2–7 слова),
примењена на оба снапшота ради директног поређења — игра не сме постати
фрустрирајућа (пад играбилности) нити превише лака (нагли скок).

Употреба:
    python3 scripts/compare_wordability_phase3.py [--hands 100000]
"""
import gzip
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from evaluate_rack_wordability import load_bag, simulate, summarize  # noqa: E402

CURRENT = ROOT / "data" / "lexicon" / "processed" / "accepted-competition-v1.txt.gz"


def load_sig_from_bytes(gz_bytes, max_len=7):
    import io
    sig = Counter()
    with gzip.open(io.BytesIO(gz_bytes), "rt", encoding="utf-8") as f:
        for line in f:
            w = line.strip()
            if 2 <= len(w) <= max_len:
                sig["".join(sorted(w))] += 1
    return dict(sig)


def git_show_bytes(path_rel):
    return subprocess.run(
        ["git", "show", f"HEAD:{path_rel}"], cwd=ROOT, capture_output=True, check=True
    ).stdout


def main():
    num = 100_000
    if "--hands" in sys.argv:
        num = int(sys.argv[sys.argv.index("--hands") + 1])

    print("учитавам ПРЕ (git HEAD) снапшот...")
    pre_bytes = git_show_bytes("data/lexicon/processed/accepted-competition-v1.txt.gz")
    sig_pre = load_sig_from_bytes(pre_bytes)
    print(f"  {len(sig_pre):,} потписа (ПРЕ)")

    print("учитавам ПОСЛЕ (радна копија) снапшот...")
    sig_post = load_sig_from_bytes(CURRENT.read_bytes())
    print(f"  {len(sig_post):,} потписа (ПОСЛЕ)")

    bag = load_bag()
    results = {}
    for label, sig in (("pre_phase3", sig_pre), ("post_phase3", sig_post)):
        print(f"симулирам {num:,} руку без бланка — {label}...")
        results[label] = summarize(simulate(bag, sig, num, seed=20260704, label=label))

    bag2 = load_bag(blanks=2)
    for label, sig in (("pre_phase3_blanks", sig_pre), ("post_phase3_blanks", sig_post)):
        print(f"симулирам {num:,} руку са 2 бланка — {label}...")
        results[label] = summarize(simulate(bag2, sig, num, seed=20260704, label=label))

    out = ROOT / "reports" / "phase3-wordability-comparison-v1.json"
    out.write_text(json.dumps({
        "description": "Играбилност руку пре/после фазе 3 (масовна AI "
                       "адјудикација хомографа уз srLex). Иста методологија "
                       "као evaluate_rack_wordability.py.",
        "hands_per_run": num,
        "results": results,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nwrote {out.relative_to(ROOT)}")

    for kind, a, b in (("без бланка", "pre_phase3", "post_phase3"),
                       ("са 2 бланка", "pre_phase3_blanks", "post_phase3_blanks")):
        pa, pb = results[a], results[b]
        print(f"\n=== {kind} ===")
        print(f"  % рука са речју:      {pa['pct_hands_with_word']:.2f} → "
              f"{pb['pct_hands_with_word']:.2f}")
        print(f"  просек речи/руци:     {pa['avg_words_per_hand']:.1f} → "
              f"{pb['avg_words_per_hand']:.1f}")
        print(f"  просек најдуже речи:  {pa['avg_longest_word']:.2f} → "
              f"{pb['avg_longest_word']:.2f}")
        print(f"  % најдужа ≥5:         {pa['pct_longest_ge5']:.2f} → "
              f"{pb['pct_longest_ge5']:.2f}")


if __name__ == "__main__":
    main()
