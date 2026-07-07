#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Примењује одлуке за четворословне облике у removals-v1.json."""
import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DECISIONS = ROOT / "reports" / "length4-decisions-v1.json"
CLASSIFICATION = ROOT / "reports" / "length4-classification-v1.json"
REMOVALS = ROOT / "data" / "lexicon" / "overrides" / "removals-v1.json"

CATEGORY_LABEL = {
    "already_review_marked": "већ означено за review",
    "playtest_reject": "playtest је показао да реч није прихватљива",
    "unresolved_home_beta_no_frequency": "home_beta хомограф без фреквенцијског сигнала",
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
        cls = classification[word]
        label = CATEGORY_LABEL.get(cls["category"], cls["category"])
        note = d.get("note", "").strip()
        reason = f"строга ревизија четворословних речи: {label}"
        if note:
            prefix = label + "; "
            if note.startswith(prefix):
                note = note[len(prefix):]
            reason += f"; {note}"
        removals["entries"].append({
            "word": word,
            "reason": reason,
            "date": today,
            "source": "строга ревизија четворословних речи, length4-decisions-v1",
            "type": "remove_word_to_review",
            "author": "Codex, одобрио Aleksandar",
        })
        existing_words.add(word)
        added += 1

    REMOVALS.write_text(
        json.dumps(removals, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"додато {added} нових уклањања у {REMOVALS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
