#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Класа B (тип „равно"): облици тренутно у review статусу које srLex
независно потврђује као ОБИЧНЕ (не-властите) речи са значајном фреквенцијом.

„равно" је блокиран јер га у Hunspell-у изводи само лема „равни" (топоним),
иако је то обичан прилог/придев. Овај детектор мери колико још таквих има:
за сваки review облик рачуна srLex common (не-Np/Y/X) наспрам proper
фреквенције. Кандидат = претежно-common облик изнад прага. НИЈЕ аутоматска
одлука — излаз је ранг-листа за верификацију (граматика + значење), после
које прихваћени иду кроз additions override.

Опрезност:
  * само облици чији је status 'review' (не vulgar — вулгарно је засебна
    политика; не ok);
  * common_freq ≥ --min-freq И common_freq > proper_freq (претежно обичан);
  * транслитерација гајица→ћирилица преко постојећег механизма.

Употреба:
    python3 scripts/find_blocked_common.py [--min-freq 20]
"""
import argparse
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from parse_srlex import cyrillic_key_for, iter_entries  # noqa: E402
from serbian_text import to_canonical  # noqa: E402

DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"
REPORTS = ROOT / "reports"
OUT = REPORTS / "blocked-common-candidates-v1.json"
OUT_MD = REPORTS / "blocked-common-candidates-v1.md"

MSD_LABELS = [
    ("Rgp", "прилог"), ("Rgc", "прилог (компаратив)"), ("Agp", "придев"),
    ("Agc", "придев (компаратив)"), ("Ncf", "именица ж.р."),
    ("Ncm", "именица м.р."), ("Ncn", "именица с.р."), ("Vmr", "глагол (презент)"),
    ("Vmm", "глагол (императив)"), ("Vmp", "глаголски придев"),
]


def msd_label(msd):
    for pre, lab in MSD_LABELS:
        if msd.startswith(pre):
            return lab
    return f"MSD {msd[:4]}"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--min-freq", type=int, default=20)
    args = ap.parse_args()

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    review = {r[0] for r in con.execute(
        "SELECT word FROM words WHERE status='review'")}
    print(f"review облика: {len(review):,}")

    agg = defaultdict(lambda: {"common": 0, "proper": 0, "msd": set(), "lemma": set()})
    n = 0
    for e in iter_entries():
        n += 1
        key = cyrillic_key_for(e.wordform.lower())
        if key is None:
            continue
        canon = to_canonical(key)
        if canon not in review:
            continue
        a = agg[canon]
        if e.is_flagged:
            a["proper"] += e.freq
        else:
            a["common"] += e.freq
            a["msd"].add(e.msd[:4])
            a["lemma"].add(e.lemma)
    print(f"srLex улаза прегледано: {n:,}")

    cands = []
    for w, a in agg.items():
        if a["common"] >= args.min_freq and a["common"] > a["proper"]:
            cands.append({
                "form": w, "common_freq": a["common"], "proper_freq": a["proper"],
                "msd": sorted(a["msd"]),
                "gram": msd_label(sorted(a["msd"])[0]) if a["msd"] else "",
                "srlex_lemmas": sorted(a["lemma"])[:4],
            })
    cands.sort(key=lambda c: -c["common_freq"])

    stats = {
        "review_total": len(review),
        "review_with_any_common_srlex": sum(1 for a in agg.values() if a["common"] > 0),
        "candidates_predominantly_common": len(cands),
        "min_freq": args.min_freq,
    }
    OUT.write_text(json.dumps({
        "description": ("Класа B: review облици које srLex потврђује као претежно "
                        "обичне речи. НИЈЕ коначна одлука — сваки тражи граматичку "
                        "верификацију пре additions override."),
        "stats": stats, "candidates": cands,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = ["# Блокирани а обични — кандидати (класа B)", "",
             f"review облика: {stats['review_total']:,} · са било каквим srLex "
             f"common сигналом: {stats['review_with_any_common_srlex']:,} · "
             f"претежно-common (freq≥{args.min_freq}): "
             f"**{stats['candidates_predominantly_common']:,}**", "",
             "## Топ 150 по common фреквенцији", ""]
    for c in cands[:150]:
        lines.append(f"- **{c['form']}** · {c['gram']} ({','.join(c['msd'])}) · "
                     f"common={c['common_freq']:,} proper={c['proper_freq']:,} · "
                     f"лема {', '.join(c['srlex_lemmas'])}")
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print(f"wrote {OUT.relative_to(ROOT)} + .md")


if __name__ == "__main__":
    main()
