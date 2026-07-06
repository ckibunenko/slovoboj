#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Припрема улазних сигнала за строгу ревизију кратких речи (2-3 слова).

Гради на scripts/audit_short_words.py (исте функције за леме и приоритет) и
додаје сигнал фреквенције из OpenSubtitles корпуса (data/lexicon/raw/
opensubtitles-sr-50k-2018.txt, мешана ћирилица/латиница). Излаз је улазни
материјал за LLM класификацију — овде се НЕ доноси одлука keep/remove.

Употреба:
    python3 scripts/classify_short_words.py
"""
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from audit_short_words import (  # noqa: E402
    AUDIT_LEN_MAX, DB, expand_short_forms, load_home_only_words,
    load_review_marked_words, priority_for,
)
from serbian_text import cyrillic_to_latin  # noqa: E402

REPORTS = ROOT / "reports"
OUT = REPORTS / "short-word-classification-input-v1.json"
FREQ_RAW = ROOT / "data" / "lexicon" / "raw" / "opensubtitles-sr-50k-2018.txt"


def load_frequency():
    """Мапа token(мала слова, изворно писмо) -> број појављивања."""
    freq = {}
    with open(FREQ_RAW, encoding="utf-8") as f:
        for rank, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            token, _, count = line.rpartition(" ")
            if not token:
                continue
            freq.setdefault(token, (int(count), rank))
    return freq


def freq_lookup(word, freq):
    """Тражи canonical ћирилични облик у фреквенцијској мапи (оба писма)."""
    cyr_lower = word.lower()
    lat_lower = cyrillic_to_latin(word).lower()
    for key in (cyr_lower, lat_lower):
        if key in freq:
            count, rank = freq[key]
            return count, rank
    return 0, None


def main():
    REPORTS.mkdir(parents=True, exist_ok=True)
    form_to_lemmas = expand_short_forms()
    review_marked_words = load_review_marked_words()
    home_only = load_home_only_words()
    freq = load_frequency()

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT word, status FROM words "
        "WHERE length(word) BETWEEN 2 AND ? AND status IN ('ok','home_only') "
        "ORDER BY length(word), word", (AUDIT_LEN_MAX,)
    ).fetchall()

    items = []
    for word, status in rows:
        priority, reason = priority_for(word, status, review_marked_words, home_only)
        lemmas = sorted(form_to_lemmas.get(word, []))
        count, rank = freq_lookup(word, freq)
        items.append({
            "word": word,
            "length": len(word),
            "status": status,
            "priority": priority,
            "priority_reason": reason,
            "source_lemmas": lemmas,
            "freq_count": count,
            "freq_rank": rank,
        })

    OUT.write_text(json.dumps({
        "description": "Улазни сигнали за LLM класификацију кратких речи (2-3 слова). "
                        "Ово НИЈЕ коначна одлука.",
        "count": len(items),
        "items": items,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(items)} ставки)")
    with_freq = sum(1 for it in items if it["freq_count"] > 0)
    print(f"са фреквенцијским поготком: {with_freq}/{len(items)}")


if __name__ == "__main__":
    main()
