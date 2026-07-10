#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проширује manual quality gate очекивањима из фазе 3 адјудикације.

Из reports/phase3-adjudication-decisions-v1.json детерминистички узоркује
GENERAL (must_accept у competition) и PROPER (must_reject свуда) одлуке и
додаје их у data/test-cases/manual-lexicon-quality-gate-v1.json као трајну
регресиону заштиту: очекивања преживљавају сваки будући rebuild, па случајна
промена pipeline-а која поништи ове одлуке одмах пада на гејту (исти образац
као постојећи уноси из ревизија 221-1000 и кратких речи).

Свако кандидат-очекивање се ПРЕ уписа верификује против стварног runtime
индекса: облик чији статус не одговара лема-одлуци (нпр. облик уклоњен
ранијом формском ревизијом 2-3/4-словних речи) се прескаче — гејт не сме
кодирати нетачна очекивања.

Употреба:
    python3 scripts/expand_quality_gate_phase3.py
"""
import argparse
import json
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from serbian_text import to_canonical  # noqa: E402

DECISIONS = ROOT / "reports" / "phase3-adjudication-decisions-v1.json"
GATE = ROOT / "data" / "test-cases" / "manual-lexicon-quality-gate-v1.json"
DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"

SAMPLE_GENERAL = 550
SAMPLE_PROPER = 550
SEED = 20260709
REVIEWED_BY = "Claude (Fable 5) — AI адјудикација по одлуци корисника, фаза 3, 2026-07-09"


def status_of(con, word):
    row = con.execute("SELECT status FROM words WHERE word = ?", (word,)).fetchone()
    return row[0] if row else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path, default=DECISIONS)
    parser.add_argument("--all", action="store_true",
                        help="додај све одлуке уместо детерминистичког узорка")
    parser.add_argument("--reviewed-by", default=REVIEWED_BY)
    parser.add_argument("--rationale-label", default="фаза 3 AI адјудикације")
    args = parser.parse_args()
    decisions_path = args.decisions if args.decisions.is_absolute() \
        else ROOT / args.decisions
    decisions = json.loads(decisions_path.read_text(encoding="utf-8"))["items"]
    gate = json.loads(GATE.read_text(encoding="utf-8"))
    existing_words = {to_canonical(e["word"]) for e in gate["entries"]}
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rng = random.Random(SEED)

    general = sorted(d["lemma"] for d in decisions
                     if d["classification"] == "GENERAL_WORD_CONFIRMED")
    proper = sorted(d["lemma"] for d in decisions
                    if d["classification"] == "PROPER_NOUN_CONFIRMED")
    notes = {d["lemma"]: d["note"] for d in decisions}
    rng.shuffle(general)
    rng.shuffle(proper)

    added_general = added_proper = 0
    skipped_mismatch = 0
    new_entries = []

    general_limit = len(general) if args.all else SAMPLE_GENERAL
    proper_limit = len(proper) if args.all else SAMPLE_PROPER

    for lemma in general:
        if added_general >= general_limit:
            break
        word = to_canonical(lemma)
        if word in existing_words:
            continue
        if status_of(con, word) != "ok":
            skipped_mismatch += 1  # облик прегажен формском ревизијом — прескочи
            continue
        new_entries.append({
            "word": lemma,
            "category": "must_accept",
            "expectedHome": True,
            "expectedCompetition": True,
            "expectedReasonCode": "VALID",
            "rationale": f"GENERAL_WORD_CONFIRMED — {args.rationale_label}: "
                         + notes[lemma][:160],
            "reviewedBy": args.reviewed_by,
        })
        existing_words.add(word)
        added_general += 1

    for lemma in proper:
        if added_proper >= proper_limit:
            break
        word = to_canonical(lemma)
        if word in existing_words:
            continue
        if status_of(con, word) != "review":
            skipped_mismatch += 1  # облик преживљава преко друге чисте леме
            continue
        new_entries.append({
            "word": lemma,
            "category": "must_reject",
            "expectedHome": False,
            "expectedCompetition": False,
            "expectedReasonCode": "REVIEW_REQUIRED",
            "rationale": f"PROPER_NOUN_CONFIRMED — {args.rationale_label}: "
                         + notes[lemma][:160],
            "reviewedBy": args.reviewed_by,
        })
        existing_words.add(word)
        added_proper += 1

    gate["entries"].extend(new_entries)
    gate["entry_count"] = len(gate["entries"])
    GATE.write_text(json.dumps(gate, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    print(f"додато: {added_general} must_accept + {added_proper} must_reject "
          f"(прескочено због формских ревизија: {skipped_mismatch})")
    print(f"гејт сада има {gate['entry_count']} уноса")


if __name__ == "__main__":
    main()
