#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Примењује одлуке из reports/clean-excluded-decisions-v1.json (издање v1.4).

REMOVE леме → removals-v1.json override (цела парадигма у review).
KEEP леме → must_accept уноси у manual quality gate (закључавање), уз
верификацију тренутног 'ok' статуса пре уписа (не кодирати нетачна
очекивања — облик може бити прегажен ранијом формском ревизијом).
LEAVE леме → без акције (следљивост у самом фајлу одлука).

После примене: rebuild pipeline па поновни run gate-а.

Употреба:
    python3 scripts/apply_clean_excluded_decisions.py
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from serbian_text import to_canonical  # noqa: E402

DECISIONS = ROOT / "reports" / "clean-excluded-decisions-v1.json"
REMOVALS = ROOT / "data" / "lexicon" / "overrides" / "removals-v1.json"
GATE = ROOT / "data" / "test-cases" / "manual-lexicon-quality-gate-v1.json"
DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"

DATE = "2026-07-10"
AUTHOR = "Claude (Fable 5) — AI адјудикација по одлуци корисника (v1.4)"
SOURCE = "clean-excluded ревизија (srLex Np-only чисте леме), clean-excluded-decisions-v1"


def main():
    d = json.loads(DECISIONS.read_text(encoding="utf-8"))

    # 1) removals
    removals = json.loads(REMOVALS.read_text(encoding="utf-8"))
    existing = {e.get("lemma") for e in removals["entries"]}
    added_rm = 0
    for lemma, reason in d["REMOVE"].items():
        if lemma in existing:
            continue
        removals["entries"].append({
            "lemma": lemma,
            "reason": f"{reason}; srLex Np-only таг, без Матица одреднице",
            "date": DATE,
            "source": SOURCE,
            "type": "remove_lemma_to_review",
            "author": AUTHOR,
        })
        added_rm += 1
    REMOVALS.write_text(json.dumps(removals, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    print(f"removals: додато {added_rm} лема")

    # 2) gate must_accept за KEEP (верификовано против runtime индекса)
    gate = json.loads(GATE.read_text(encoding="utf-8"))
    gate_words = {to_canonical(e["word"]) for e in gate["entries"]}
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    notes = d.get("NOTES", {})
    added_gate = skipped = 0
    for lemma in d["KEEP"]:
        w = to_canonical(lemma)
        if w in gate_words:
            continue
        row = con.execute("SELECT status FROM words WHERE word = ?", (w,)).fetchone()
        if not row or row[0] != "ok":
            skipped += 1  # облик прегажен формском ревизијом — не закључавати
            continue
        gate["entries"].append({
            "word": lemma,
            "category": "must_accept",
            "expectedHome": True,
            "expectedCompetition": True,
            "expectedReasonCode": "VALID",
            "rationale": "потврђена заједничка реч — " + notes.get(
                lemma, "clean-excluded ревизија v1.4 (srLex Np шум од презимена/имена)"),
            "reviewedBy": AUTHOR,
        })
        gate_words.add(w)
        added_gate += 1
    gate["entry_count"] = len(gate["entries"])
    GATE.write_text(json.dumps(gate, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    print(f"gate: додато {added_gate} must_accept (прескочено {skipped}); "
          f"укупно {gate['entry_count']}")
    print(f"LEAVE (без акције): {len(d['LEAVE'])} лема — следљивост у фајлу одлука")


if __name__ == "__main__":
    main()
