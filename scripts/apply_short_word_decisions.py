#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Примењује коначне одлуке за кратке речи (2-3 слова) у removals-v1.json.

Чита reports/short-word-decisions-v1.json (уредио Aleksandar) и за сваку
ставку са decision == "remove" додаје remove_word_to_review запис у
data/lexicon/overrides/removals-v1.json (ако већ није ту). Категорија из
classification фајла улази у reason текст.

Употреба:
    python3 scripts/apply_short_word_decisions.py
    python3 scripts/build_lexicon.py   # rebuild после овога
"""
import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DECISIONS = ROOT / "reports" / "short-word-decisions-v1.json"
CLASSIFICATION = ROOT / "reports" / "short-word-classification-v1.json"
REMOVALS = ROOT / "data" / "lexicon" / "overrides" / "removals-v1.json"

CATEGORY_LABEL = {
    "junk": "није препознатљива савремена реч",
    "inflected_fragment": "изведени фрагментарни облик без самосталне вредности",
    "proper_name": "властито име / скраћеница имена",
    "foreign": "страна реч без адаптације у српском",
    "abbreviation": "скраћеница",
    "interjection": "узвик ниске поузданости",
    "loanword": "позајмљеница ниске поузданости",
}


def main():
    decisions = json.loads(DECISIONS.read_text(encoding="utf-8"))["items"]
    classification = {
        c["word"]: c
        for c in json.loads(CLASSIFICATION.read_text(encoding="utf-8"))["items"]
    }
    removals = json.loads(REMOVALS.read_text(encoding="utf-8"))
    existing_words = {e["word"] for e in removals["entries"] if "word" in e}

    today = date.today().isoformat()
    added = 0
    for d in decisions:
        if d["decision"] != "remove":
            continue
        word = d["word"]
        if word in existing_words:
            continue
        cat = classification[word]["category"]
        label = CATEGORY_LABEL.get(cat, cat)
        note = d.get("note", "").strip()
        reason = f"ручна ревизија кратких речи (2-3 слова): {label}"
        if note:
            reason += f"; {note}"
        removals["entries"].append({
            "word": word,
            "reason": reason,
            "date": today,
            "source": "ручна ревизија кратких речи (2-3 слова), short-word-decisions-v1",
            "type": "remove_word_to_review",
            "author": "Claude (Sonnet 5), одобрио Aleksandar",
        })
        existing_words.add(word)
        added += 1

    REMOVALS.write_text(
        json.dumps(removals, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"додато {added} нових уклањања у {REMOVALS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
