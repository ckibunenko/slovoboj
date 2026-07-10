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
import argparse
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
DEFAULT_SOURCE = "ревизија хомографа, homograph-review-decisions-v1"
DEFAULT_AUTHOR = "Claude (Fable 5), одобрио Aleksandar"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DECISIONS,
                        help="фајл одлука (default: reports/homograph-review-decisions-v1.json)")
    parser.add_argument("--source", default=None,
                        help="source поље за override записе (default по улазном фајлу)")
    parser.add_argument("--author", default=DEFAULT_AUTHOR,
                        help="author поље за override записе")
    args = parser.parse_args()
    source = args.source or (DEFAULT_SOURCE if args.input == DECISIONS
                             else f"AI адјудикација фазе 3, {args.input.name}")

    decisions = json.loads(args.input.read_text(encoding="utf-8"))["items"]
    overrides = json.loads(OVERRIDES.read_text(encoding="utf-8"))
    existing = {
        e["lemma"]: e for e in overrides["entries"] if e.get("lemma")
    }

    today = date.today().isoformat()
    added = 0
    resolved_ambiguous = 0
    skipped_existing = 0
    for d in decisions:
        lemma = d.get("lemma", "")
        classification = d.get("classification", "")
        if classification not in APPLY:
            continue
        note = str(d.get("note", "")).strip()
        reason = DEFAULT_REASON[classification]
        if note:
            reason += f"; помоћни сигнал из review стране: {note}"
        entry = {
            "lemma": lemma,
            "classification": classification,
            "reason": reason,
            "date": today,
            "source": source,
            "author": args.author,
        }
        previous = existing.get(lemma)
        if previous:
            if previous.get("classification") != "AMBIGUOUS_NEEDS_REVIEW":
                skipped_existing += 1
                continue
            previous.update(entry)
            resolved_ambiguous += 1
        else:
            overrides["entries"].append(entry)
            existing[lemma] = entry
            added += 1

    OVERRIDES.write_text(
        json.dumps(overrides, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(f"додато {added} одлука, разрешено {resolved_ambiguous} ранијих "
          f"AMBIGUOUS у {OVERRIDES.relative_to(ROOT)}"
          + (f" (прескочено {skipped_existing} већ одлучених)"
             if skipped_existing else ""))
    if added or resolved_ambiguous:
        print("следеће: python3 scripts/build_lexicon.py && "
              "python3 scripts/build_lookup_index.py && "
              "python3 scripts/classify_lexicon_status.py")


if __name__ == "__main__":
    main()
