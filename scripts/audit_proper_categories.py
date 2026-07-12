#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Класа C: ре-аудит хеуристике великог слова — генерализација демонима.

phase3 адјудикација означила је ~5365 лема као PROPER_NOUN_CONFIRMED. Демоними
(Енглез, Немац…) су били СИСТЕМАТСКИ погрешни — цела категорија обичних
именица третирана као властита имена. Питање: има ли ДРУГИХ таквих категорија?

Метод: групиши PROPER леме по морфолошком суфиксу и укрсти са srLex common
сигналом. Категорија где МНОГО PROPER лема има јак common (не-Np) srLex
сигнал = сумњиво систематски погрешна (као демоними). НИЈЕ аутоматска одлука —
излаз је преглед по категорији за политичку одлуку.

Употреба:
    python3 scripts/audit_proper_categories.py [--min-common 20]
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from parse_srlex import load_srlex_lemma_index  # noqa: E402
from serbian_text import nfc  # noqa: E402

OVERRIDES = ROOT / "data" / "lexicon" / "overrides"
REPORTS = ROOT / "reports"
OUT = REPORTS / "proper-category-audit-v1.json"
OUT_MD = REPORTS / "proper-category-audit-v1.md"

# морфолошке категорије (суфикс леме → назив); редослед битан (прво специфичније)
CATEGORIES = [
    ("-анин/-јанин (становник/припадник)", re.compile(r"(ан|јан)ин$")),
    ("-чанин (становник)", re.compile(r"чанин$")),
    ("-ист(а) (следбеник/струка)", re.compile(r"ист(а)?$")),
    ("-ац (становник/припадник)", re.compile(r"ац$")),
    ("-ин (припадник)", re.compile(r"ин$")),
    ("-ер", re.compile(r"ер$")),
    ("-ски/-шки/-чки (придев)", re.compile(r"(ск|шк|чк)и$")),
]


def categorize(lemma):
    for name, rx in CATEGORIES:
        if rx.search(lemma):
            return name
    return "остало"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--min-common", type=int, default=20)
    args = ap.parse_args()

    homograph = json.loads((OVERRIDES / "homograph-decisions-v1.json")
                           .read_text(encoding="utf-8"))["entries"]
    proper = sorted({nfc(e["lemma"]) for e in homograph
                     if e["classification"] == "PROPER_NOUN_CONFIRMED"})
    print(f"PROPER_NOUN_CONFIRMED лема: {len(proper):,}")

    print("учитавам srLex лема-индекс…")
    srlex = load_srlex_lemma_index()["lemmas"]

    cats = defaultdict(lambda: {"total": 0, "with_common": 0, "examples": []})
    flagged = []  # леме са јаким common сигналом (сумњиво погрешан PROPER)
    for lemma in proper:
        cat = categorize(lemma)
        c = cats[cat]
        c["total"] += 1
        info = srlex.get(lemma)
        common = info["common_freq_sum"] if info else 0
        if common >= args.min_common:
            c["with_common"] += 1
            if len(c["examples"]) < 12:
                c["examples"].append(f"{lemma}({common})")
            flagged.append({"lemma": lemma, "category": cat, "common_freq": common,
                            "has_common_reading": bool(info and info.get("has_common_reading"))})
    flagged.sort(key=lambda x: -x["common_freq"])

    summary = sorted(
        ({"category": name, "total": c["total"], "with_common": c["with_common"],
          "pct": round(100 * c["with_common"] / c["total"], 1) if c["total"] else 0,
          "examples": c["examples"]}
         for name, c in cats.items()),
        key=lambda x: -x["with_common"])

    OUT.write_text(json.dumps({
        "description": ("Класа C: PROPER леме груписане по суфиксу, укрштене са "
                        "srLex common сигналом. Категорија са много common-сигнал "
                        "лема је кандидат за политичку реклasifikaciju (као "
                        "демоними). НИЈЕ аутоматска одлука."),
        "min_common": args.min_common,
        "proper_total": len(proper),
        "flagged_total": len(flagged),
        "by_category": summary,
        "flagged_lemmas": flagged,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = ["# Ре-аудит PROPER категорија (класа C)", "",
             f"PROPER лема: {len(proper):,} · са common srLex сигналом "
             f"(≥{args.min_common}): **{len(flagged):,}**", "",
             "## По категорији (сумњиво = висок 'са common')", "",
             "| категорија | укупно | са common | % | примери |",
             "|---|---|---|---|---|"]
    for s in summary:
        lines.append(f"| {s['category']} | {s['total']} | {s['with_common']} | "
                     f"{s['pct']}% | {', '.join(s['examples'][:8])} |")
    lines += ["", "## Топ 120 сумњивих лема по common фреквенцији", ""]
    for f in flagged[:120]:
        lines.append(f"- **{f['lemma']}** · {f['category']} · common={f['common_freq']:,}")
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"сумњивих (PROPER али common сигнал): {len(flagged):,}")
    print(f"wrote {OUT.relative_to(ROOT)} + .md")


if __name__ == "__main__":
    main()
