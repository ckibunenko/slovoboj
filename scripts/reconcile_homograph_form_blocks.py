#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Разрешава привремене form-level блокаде после ручне одлуке о хомограф-леми.

Када је лема потврђена као GENERAL_WORD_CONFIRMED, старе кратке/четворословне
одлуке чији је разлог био недостатак сигнала више не смеју да држе облике те
парадигме у review скупу. Скрипта уклања само те две документоване групе
`remove_word_to_review` override-а и пребацује одговарајуће 2–3 словне речи
из short-word `remove` у `keep`.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

from classify_ambiguous_homographs import expand_paradigms  # noqa: E402

REMOVALS = ROOT / "data/lexicon/overrides/removals-v1.json"
SHORT_DECISIONS = ROOT / "reports/short-word-decisions-v1.json"
RECONCILABLE_SOURCES = {
    "строга ревизија четворословних речи, length4-decisions-v1",
    "ручна ревизија кратких речи (2-3 слова), short-word-decisions-v1",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path, required=True)
    args = parser.parse_args()
    decisions_path = args.decisions if args.decisions.is_absolute() \
        else ROOT / args.decisions
    decisions = json.loads(decisions_path.read_text(encoding="utf-8"))["items"]
    general = {
        item["lemma"] for item in decisions
        if item.get("classification") == "GENERAL_WORD_CONFIRMED"
    }
    paradigms = expand_paradigms(general)
    form_to_lemma = {
        form: lemma for lemma, forms in paradigms.items() for form in forms
    }

    removals = json.loads(REMOVALS.read_text(encoding="utf-8"))
    kept_entries = []
    removed_entries = []
    for entry in removals["entries"]:
        should_resolve = (
            entry.get("type") == "remove_word_to_review"
            and entry.get("source") in RECONCILABLE_SOURCES
            and entry.get("word") in form_to_lemma
        )
        (removed_entries if should_resolve else kept_entries).append(entry)
    removals["entries"] = kept_entries
    REMOVALS.write_text(
        json.dumps(removals, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    restored_short = {
        entry["word"] for entry in removed_entries
        if entry.get("source") ==
        "ручна ревизија кратких речи (2-3 слова), short-word-decisions-v1"
    }
    short_doc = json.loads(SHORT_DECISIONS.read_text(encoding="utf-8"))
    changed_short = 0
    for item in short_doc["items"]:
        if item.get("word") in restored_short and item.get("decision") != "keep":
            item["decision"] = "keep"
            item["note"] = (
                "потврђено као заједничка реч у ручној ревизији "
                "425 преостале хомограф-леме, 2026-07-10"
            )
            changed_short += 1
    SHORT_DECISIONS.write_text(
        json.dumps(short_doc, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    by_source = {}
    for entry in removed_entries:
        source = entry["source"]
        by_source[source] = by_source.get(source, 0) + 1
    print(f"уклоњено {len(removed_entries)} привремених form-level блокада: "
          f"{by_source}")
    print(f"short-word remove → keep: {changed_short}")


if __name__ == "__main__":
    main()
