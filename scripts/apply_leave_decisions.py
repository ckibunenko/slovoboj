#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Примењује одлуке из reports/clean-excluded-leave-decisions-v1.json.

Две фазе, јер quality gate мора да се верификује против ИЗГРАЂЕНОГ индекса:

    --phase overrides   уписује removals (леме + појединачни облици) и
                        поништава старе short-word одлуке; после ове фазе
                        обавезан је rebuild ланац;
    --phase gate        уписује must_accept уносе за keep леме, уз проверу да
                        облик стварно има статус `ok` у новом индексу.

Употреба:
    python3 scripts/apply_leave_decisions.py --phase overrides
    # → build_lexicon.py → build_lookup_index.py → classify_lexicon_status.py
    python3 scripts/apply_leave_decisions.py --phase gate
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from serbian_text import to_canonical  # noqa: E402

DECISIONS = ROOT / "reports" / "clean-excluded-leave-decisions-v1.json"
REMOVALS = ROOT / "data" / "lexicon" / "overrides" / "removals-v1.json"
SHORT_WORDS = ROOT / "reports" / "short-word-decisions-v1.json"
GATE = ROOT / "data" / "test-cases" / "manual-lexicon-quality-gate-v1.json"
DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"

DATE = "2026-07-25"
SOURCE = "LEAVE ревизија (clean-excluded v1.4 остатак), clean-excluded-leave-decisions-v1"


def load():
    return json.loads(DECISIONS.read_text(encoding="utf-8"))


def phase_overrides():
    d = load()
    removals = json.loads(REMOVALS.read_text(encoding="utf-8"))
    entries = removals["entries"]
    have_lemma = {e.get("lemma") for e in entries if e.get("lemma")}
    have_word = {e.get("word") for e in entries if e.get("word")}

    added_lemmas = 0
    for item in d["items"]:
        if item["decision"] != "remove" or item["lemma"] in have_lemma:
            continue
        entries.append({
            "lemma": item["lemma"],
            "reason": item["reason"],
            "date": DATE,
            "source": SOURCE,
            "type": "remove_lemma_to_review",
            "author": item["author"],
        })
        have_lemma.add(item["lemma"])
        added_lemmas += 1

    added_forms = 0
    for word, reason in d.get("form_removals", {}).items():
        w = to_canonical(word)
        if w in have_word:
            continue
        entries.append({
            "word": w,
            "reason": reason,
            "date": DATE,
            "source": SOURCE,
            "type": "remove_word_to_review",
            "author": "Александар (изричита одлука 2026-07-25)",
        })
        have_word.add(w)
        added_forms += 1

    # поништавање старих short-word remove одлука (нпр. ФУК, ГУЋ)
    reversals = {to_canonical(w): r for w, r in d.get("short_word_reversals", {}).items()}
    before = len(entries)
    removals["entries"] = [e for e in entries
                           if to_canonical(e.get("word", "")) not in reversals]
    dropped = before - len(removals["entries"])
    REMOVALS.write_text(json.dumps(removals, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    print(f"removals: +{added_lemmas} лема, +{added_forms} облика, "
          f"-{dropped} поништених уноса")

    if reversals:
        sw = json.loads(SHORT_WORDS.read_text(encoding="utf-8"))
        flipped = 0
        for item in sw["items"]:
            w = to_canonical(item.get("word", ""))
            if w in reversals and item.get("decision") != "keep":
                item["decision"] = "keep"
                item["note"] = reversals[w]
                flipped += 1
        SHORT_WORDS.write_text(json.dumps(sw, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
        print(f"short-word: {flipped} одлука враћено на keep "
              f"({', '.join(sorted(reversals))})")
    print("\nСЛЕДЕЋЕ: build_lexicon.py → build_lookup_index.py → "
          "classify_lexicon_status.py, па --phase gate")


def phase_gate():
    d = load()
    gate = json.loads(GATE.read_text(encoding="utf-8"))
    known = {to_canonical(e["word"]) for e in gate["entries"]}
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)

    added, skipped = 0, []
    for item in d["items"]:
        if item["decision"] != "keep":
            continue
        lemma = item["lemma"]
        w = to_canonical(lemma)
        if w in known:
            continue
        row = con.execute("SELECT status FROM words WHERE word = ?", (w,)).fetchone()
        if not row or row[0] != "ok":
            # облик прегажен формском одлуком (нпр. цепак/фук нијанса) или
            # уопште није облик леме — не кодирати нетачно очекивање
            skipped.append((lemma, row[0] if row else "нема"))
            continue
        gate["entries"].append({
            "word": lemma,
            "category": "must_accept",
            "expectedHome": True,
            "expectedCompetition": True,
            "expectedReasonCode": "VALID",
            "rationale": "LEAVE ревизија 2026-07-25 — " + item["reason"],
            "reviewedBy": item["author"],
        })
        known.add(w)
        added += 1

    gate["entry_count"] = len(gate["entries"])
    GATE.write_text(json.dumps(gate, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    print(f"gate: +{added} must_accept, укупно {gate['entry_count']}")
    if skipped:
        print(f"прескочено {len(skipped)} (статус није ok): " +
              ", ".join(f"{w}={s}" for w, s in skipped))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", required=True, choices=("overrides", "gate"))
    args = ap.parse_args()
    (phase_overrides if args.phase == "overrides" else phase_gate)()


if __name__ == "__main__":
    main()
