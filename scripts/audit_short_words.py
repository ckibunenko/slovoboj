#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Припрема ревизије кратких речи (2-3 слова).

Кратке речи најчешће настају као попречне речи у партији, па највише утичу на
осећај квалитета речника. Овај извештај не доноси коначне лексикографске
одлуке; прави радну листу са пореклом облика и приоритетом за ручну проверу.
"""
import csv
import gzip
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_lexicon import RAW, OVERRIDES, parse_aff  # noqa: E402
from serbian_text import CYR_LOWER, nfc, to_canonical  # noqa: E402

DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"
REPORTS = ROOT / "reports"
CSV_OUT = REPORTS / "short-word-audit.csv"
JSON_OUT = REPORTS / "short-word-audit.json"
MD_OUT = REPORTS / "short-word-audit.md"

AUDIT_LEN_MAX = 3
DISPLAY_LEMMA_LIMIT = 8

# Није коначна листа дозвољених речи; ово су само очигледни примери за
# раздвајање хитног review-а од већ познатих честих функционалних речи.
OBVIOUS_KEEP = {
    "ДА", "НЕ", "СЕ", "ЈЕ", "СУ", "СИ", "СМО", "СТЕ", "ЋЕ", "БИ", "БИХ",
    "ДО", "ОД", "ПО", "НА", "ЗА", "ИЗ", "УЗ", "СА", "О", "У",
    "КО", "КИМ", "ШТА", "ШТО", "ЈА", "ТИ", "ОН", "МИ", "ВИ", "ИХ", "ИМ",
    "МУ", "ЈОЈ", "ЊЕ", "ЊУ", "ЊИМ", "ЊОМ", "ЊОЈ", "ЊИХ",
    "АХ", "ОХ", "ЕЈ", "ЈАО", "ЋАО", "ХМ", "ПС",
}

# Playtest налази које желимо да држимо на врху радне листе.
PLAYTEST_FLAGS = {"САШ", "КАМ", "ИНЕ"}


def load_json(name):
    return json.loads((OVERRIDES / name).read_text(encoding="utf-8"))


def expand_short_forms():
    """Враћа мапу canonical_form -> set(source_lemmas)."""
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
                if 2 <= len(canon) <= AUDIT_LEN_MAX:
                    form_to_lemmas[canon].add(lemma)
    return form_to_lemmas


def load_review_marked_words():
    removals = load_json("removals-v1.json")
    marked = {to_canonical(e["word"]) for e in removals.get("entries", [])
              if e.get("word")}
    homographs = load_json("homograph-decisions-v1.json")
    marked |= {to_canonical(e["lemma"]) for e in homographs.get("entries", [])
               if e.get("classification") == "PROPER_NOUN_CONFIRMED"}
    return marked


def load_home_only_words():
    with gzip.open(ROOT / "data" / "lexicon" / "processed" /
                   "home-beta-only-forms-v1.txt.gz", "rt", encoding="utf-8") as f:
        return {line.strip() for line in f if line.strip()}


def priority_for(word, status, review_marked_words, home_only):
    if word in review_marked_words:
        return "already_marked_review", "већ додато у review override"
    if word in PLAYTEST_FLAGS:
        return "urgent_playtest", "нађено у стварној партији као сумњиво"
    if word in OBVIOUS_KEEP:
        return "likely_keep_seed", "очигледна честа функционална реч/узвик"
    if word in home_only or status == "home_only":
        return "home_beta_review", "важи само у home_beta режиму"
    if len(word) == 2:
        return "two_letter_review", "свака двословна реч треба ручну потврду"
    return "three_letter_review", "кратка реч без ручне потврде"


def main():
    REPORTS.mkdir(parents=True, exist_ok=True)
    form_to_lemmas = expand_short_forms()
    review_marked_words = load_review_marked_words()
    home_only = load_home_only_words()

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT word, status FROM words "
        "WHERE length(word) BETWEEN 2 AND ? AND status IN ('ok','home_only') "
        "ORDER BY length(word), word", (AUDIT_LEN_MAX,)
    ).fetchall()

    items = []
    counts = defaultdict(int)
    for word, status in rows:
        priority, reason = priority_for(word, status, review_marked_words, home_only)
        lemmas = sorted(form_to_lemmas.get(word, []))
        item = {
            "word": word,
            "length": len(word),
            "status": status,
            "priority": priority,
            "reason": reason,
            "source_lemmas": lemmas[:DISPLAY_LEMMA_LIMIT],
            "source_lemma_count": len(lemmas),
        }
        items.append(item)
        counts[f"priority:{priority}"] += 1
        counts[f"length:{len(word)}"] += 1
        counts[f"status:{status}"] += 1

    with open(CSV_OUT, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "word", "length", "status", "priority", "reason",
            "source_lemma_count", "source_lemmas",
        ])
        writer.writeheader()
        for item in items:
            row = dict(item)
            row["source_lemmas"] = " ".join(item["source_lemmas"])
            writer.writerow(row)

    JSON_OUT.write_text(json.dumps({
        "description": "Радна листа за ручну ревизију валидних речи од 2-3 слова.",
        "counts": dict(sorted(counts.items())),
        "items": items,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    priority_order = [
        "already_marked_review", "urgent_playtest", "home_beta_review",
        "two_letter_review", "three_letter_review", "likely_keep_seed",
    ]
    lines = [
        "# Ревизија кратких речи (2-3 слова)",
        "",
        "Овај извештај је радна листа, не коначна лексикографска одлука.",
        "Кратке речи су приоритет зато што најчешће настају као попречне речи.",
        "",
        "## Бројеви",
        "",
        f"- укупно валидних 2-3 слова: {len(items)}",
        f"- 2 слова: {counts['length:2']}",
        f"- 3 слова: {counts['length:3']}",
        f"- competition/ok: {counts['status:ok']}",
        f"- home_beta_only: {counts['status:home_only']}",
        "",
        "## Приоритети",
        "",
    ]
    for priority in priority_order:
        group = [item for item in items if item["priority"] == priority]
        if not group:
            continue
        lines.append(f"### {priority} ({len(group)})")
        lines.append("")
        for item in group[:80]:
            lemmas = ", ".join(item["source_lemmas"]) or "?"
            lines.append(
                f"- {item['word']} · {item['status']} · леме: {lemmas} · {item['reason']}"
            )
        if len(group) > 80:
            lines.append(f"- ... још {len(group) - 80} у CSV/JSON извештају")
        lines.append("")

    MD_OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {CSV_OUT.relative_to(ROOT)}")
    print(f"wrote {JSON_OUT.relative_to(ROOT)}")
    print(f"wrote {MD_OUT.relative_to(ROOT)}")
    print(json.dumps(dict(sorted(counts.items())), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
