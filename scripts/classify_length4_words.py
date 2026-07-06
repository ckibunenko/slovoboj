#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Припрема улазних сигнала за ревизију четворословних облика (тачно 4 слова).

Исти принцип као scripts/classify_short_words.py (2-3 слова), генерализован
на дужину 4: облик из sr.dic + sr.aff афиксне експанзије, изворне леме,
фреквенција из OpenSubtitles корпуса. Овде се НЕ доноси одлука keep/remove.

Употреба:
    python3 scripts/classify_length4_words.py
"""
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_lexicon import RAW, parse_aff  # noqa: E402
from serbian_text import CYR_LOWER, nfc, to_canonical  # noqa: E402
from classify_short_words import freq_lookup, load_frequency  # noqa: E402
from audit_short_words import load_home_only_words, load_review_marked_words  # noqa: E402

TARGET_LEN = 4
DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"
REPORTS = ROOT / "reports"
OUT = REPORTS / "length4-classification-input-v1.json"
CLASSIFICATION_OUT = REPORTS / "length4-classification-v1.json"
DECISIONS_OUT = REPORTS / "length4-decisions-v1.json"

PLAYTEST_REMOVE = {
    "СЕКТ": ("playtest_reject",
             "playtest: SEKT/СЕКТ није препознат као савремена општа српска реч; "
             "нема фреквенцијски сигнал и долази из нејасне Hunspell леме сект"),
}


def classify_item(item):
    word = item["word"]
    lemmas = item["source_lemmas"]
    freq = item["freq_count"]
    if item["already_review_marked"]:
        return {
            "decision": "remove",
            "category": "already_review_marked",
            "gloss": "већ означено за review override",
            "confidence": 1.0,
        }
    if word in PLAYTEST_REMOVE:
        category, gloss = PLAYTEST_REMOVE[word]
        return {"decision": "remove", "category": category,
                "gloss": gloss, "confidence": 1.0}
    if item["status"] == "home_only" and freq == 0:
        return {
            "decision": "remove",
            "category": "unresolved_home_beta_no_frequency",
            "gloss": "home_beta хомограф без фреквенцијског сигнала; блокира се до ручне потврде",
            "confidence": 0.75,
        }
    if item["status"] == "home_only":
        return {
            "decision": "keep",
            "category": "home_beta_needs_manual_review",
            "gloss": "home_beta облик има фреквенцијски сигнал; привремено остаје до ручне провере",
            "confidence": 0.55,
        }
    if freq >= 500:
        return {
            "decision": "keep",
            "category": "frequency_attested",
            "gloss": "облик има јак фреквенцијски сигнал у корпусу",
            "confidence": 0.8,
        }
    if freq > 0:
        return {
            "decision": "keep",
            "category": "weak_frequency_attested",
            "gloss": "облик има слаб фреквенцијски сигнал; остављен за ручни пролаз",
            "confidence": 0.6,
        }
    if len(lemmas) > 1:
        return {
            "decision": "keep",
            "category": "multi_lemma_no_frequency",
            "gloss": "облик долази из више лема; остављен за ручни пролаз",
            "confidence": 0.5,
        }
    return {
        "decision": "keep",
        "category": "unreviewed_ok_no_frequency",
        "gloss": "competition облик без фреквенцијског сигнала; није аутоматски уклоњен без ручне потврде",
        "confidence": 0.45,
    }


def expand_forms(target_len):
    """Враћа мапу canonical_form -> set(source_lemmas) за задату дужину."""
    sfx, pfx = parse_aff(RAW / "sr.aff")
    form_to_lemmas = defaultdict(set)
    with open(RAW / "sr.dic", encoding="utf-8") as f:
        next(f)
        for line in f:
            line = line.strip()
            if not line:
                continue
            word, _, flagstr = line.partition("/")
            lemma = nfc(word)
            if not lemma or lemma[0].isupper() or not set(lemma) <= CYR_LOWER:
                continue
            flags = flagstr.split(",") if flagstr else []
            local = {lemma}
            for fl in flags:
                for strip, add in sfx.get(fl, []):
                    if strip and not lemma.endswith(strip):
                        continue
                    form = (lemma[:-len(strip)] if strip else lemma) + add
                    if form:
                        local.add(form)
            prefixes = [p for fl in flags for p in pfx.get(fl, [])]
            if prefixes:
                local |= {p + form for p in prefixes for form in local}

            for form in local:
                canon = to_canonical(form)
                if len(canon) == target_len:
                    form_to_lemmas[canon].add(lemma)
    return form_to_lemmas


def main():
    REPORTS.mkdir(parents=True, exist_ok=True)
    form_to_lemmas = expand_forms(TARGET_LEN)
    review_marked_words = load_review_marked_words()
    home_only = load_home_only_words()
    freq = load_frequency()

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT word, status FROM words "
        "WHERE length(word) = ? AND status IN ('ok','home_only') "
        "ORDER BY word", (TARGET_LEN,)
    ).fetchall()

    items = []
    for word, status in rows:
        lemmas = sorted(form_to_lemmas.get(word, []))
        count, rank = freq_lookup(word, freq)
        already_marked = word in review_marked_words
        items.append({
            "word": word,
            "length": TARGET_LEN,
            "status": status,
            "already_review_marked": already_marked,
            "source_lemmas": lemmas,
            "freq_count": count,
            "freq_rank": rank,
        })

    input_doc = {
        "description": "Улазни сигнали за LLM класификацију четворословних облика. "
                        "Ово НИЈЕ коначна одлука.",
        "count": len(items),
        "items": items,
    }
    OUT.write_text(json.dumps(input_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    classified = []
    decisions = []
    for item in items:
        cls = classify_item(item)
        classified.append({**item, **cls})
        decisions.append({
            "word": item["word"],
            "decision": cls["decision"],
            "note": "" if cls["decision"] == "keep" else cls["gloss"],
        })

    CLASSIFICATION_OUT.write_text(json.dumps({
        "description": ("Предлог класификације за четворословне облике. "
                        "Ово је радни фајл; коначна примена иде преко "
                        "length4-decisions-v1.json."),
        "count": len(classified),
        "remove_count": sum(1 for item in classified if item["decision"] == "remove"),
        "keep_count": sum(1 for item in classified if item["decision"] == "keep"),
        "items": classified,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    DECISIONS_OUT.write_text(json.dumps({
        "description": ("Уредиви фајл финалних одлука за четворословне облике. "
                        "Промени decision у keep/remove пре примене ако треба."),
        "items": decisions,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"wrote {OUT.relative_to(ROOT)} ({len(items)} ставки)")
    print(f"wrote {CLASSIFICATION_OUT.relative_to(ROOT)}")
    print(f"wrote {DECISIONS_OUT.relative_to(ROOT)}")
    with_freq = sum(1 for it in items if it["freq_count"] > 0)
    print(f"са фреквенцијским поготком: {with_freq}/{len(items)}")


if __name__ == "__main__":
    main()
