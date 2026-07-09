#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Примењује одлуке из ревизије хомографа у homograph-decisions-v1.json.

Чита reports/homograph-review-decisions-v1.json (уређен ручно или снимљен из
HTML review алата) и додаје у data/lexicon/overrides/homograph-decisions-
v1.json записе за леме са донетом одлуком (GENERAL_WORD_CONFIRMED или
PROPER_NOUN_CONFIRMED). Леме са AMBIGUOUS_NEEDS_REVIEW се прескачу (то значи
„још без одлуке"), као и леме које у overrides већ имају запис.

После примене покренути rebuild:
    python3 scripts/build_lexicon.py
    python3 scripts/build_lookup_index.py
    python3 scripts/classify_lexicon_status.py
    python3 scripts/validate_lexicon_integrity.py
    python3 scripts/run_manual_quality_gate.py
"""
import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DECISIONS = ROOT / "reports" / "homograph-review-decisions-v1.json"
OVERRIDES = ROOT / "data" / "lexicon" / "overrides" / "homograph-decisions-v1.json"

APPLY = ("GENERAL_WORD_CONFIRMED", "PROPER_NOUN_CONFIRMED")
DEFAULT_REASON = {
    "GENERAL_WORD_CONFIRMED": "потврђена као општа реч у ревизији хомографа",
    "PROPER_NOUN_CONFIRMED": "потврђено властито име у ревизији хомографа",
}


def main():
    decisions = json.loads(DECISIONS.read_text(encoding="utf-8"))["items"]
    overrides = json.loads(OVERRIDES.read_text(encoding="utf-8"))
    existing = {e["lemma"] for e in overrides["entries"] if e.get("lemma")}

    today = date.today().isoformat()
    added = 0
    skipped_existing = 0
    for d in decisions:
        lemma = d.get("lemma", "")
        classification = d.get("classification", "")
        if classification not in APPLY:
            continue
        if lemma in existing:
            skipped_existing += 1
            continue
        note = str(d.get("note", "")).strip()
        overrides["entries"].append({
            "lemma": lemma,
            "classification": classification,
            "reason": note or DEFAULT_REASON[classification],
            "date": today,
            "source": "ревизија хомографа, homograph-review-decisions-v1",
            "author": "Claude (Fable 5), одобрио Aleksandar",
        })
        existing.add(lemma)
        added += 1

    OVERRIDES.write_text(
        json.dumps(overrides, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(f"додато {added} одлука у {OVERRIDES.relative_to(ROOT)}"
          + (f" (прескочено {skipped_existing} већ одлучених)"
             if skipped_existing else ""))
    if added:
        print("следеће: python3 scripts/build_lexicon.py && "
              "python3 scripts/build_lookup_index.py && "
              "python3 scripts/classify_lexicon_status.py")


if __name__ == "__main__":
    main()
