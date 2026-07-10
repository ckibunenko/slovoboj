#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Примењује одлуке корисника из v1.4 финализације (2026-07-10):

1. ЧЕТ прихваћен као реч (одлука корисника) — keep у short-word регистру,
   уклањање word-removal уноса, чет → KEEP у clean-excluded одлукама.
2. Циљана ре-ревизија 14 најсумњивијих v1.2 GENERAL пресуда (одобрио
   корисник): чисти топоними/имена без потврдивог заједничког читања
   враћају се на PROPER_NOUN_CONFIRMED, уз појединачно образложење.
   Gate must_accept уноси за те леме прелазе у must_reject.

Употреба:
    python3 scripts/apply_v14_user_decisions.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from serbian_text import to_canonical  # noqa: E402

DATE = "2026-07-10"
AUTHOR = "Claude (Fable 5) — циљана ре-ревизија v1.2 пресуда, одобрио Aleksandar (v1.4)"

# лема → образложење зашто нема потврдивог заједничког читања
REVERSALS = {
    "тимор": "острво/држава Тимор; нема потврдивог заједничког читања у РМС",
    "рига": "град Рига; облик РИГА свакако преживљава као 3.л. глагола ригати",
    "краков": "град Краков; нема заједничког читања",
    "кавала": "град Кавала; инструмент је кавал (м.), облик КАВАЛА преживљава као генитив",
    "рзав": "река Рзав; придев 'рзав' није стандардан",
    "таково": "место Таково (и бренд); нема заједничког читања",
    "мастерс": "назив турнира (Masters); није одомаћена заједничка реч",
    "нес": "фрагмент (нес-кафа); није самостална реч",
    "минт": "енгл. mint; српски стандард је нана/метвица",
    "омер": "лично име; библијска мера 'омер' није одомаћена у стандарду",
    "манча": "властито име (Манча/La Mancha); нема потврдивог заједничког читања",
    "медан": "град Медан/име; придев 'медан' није стандардан (меден јесте)",
    "новска": "град Новска; стандардни ктетик би био 'новски' који није потврђен",
    "звиздар": "место Звиздар; 'звиздар' није потврдива заједничка реч",
}


def main():
    # --- 1) ЧЕТ ---
    p = ROOT / "reports" / "short-word-decisions-v1.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    for i in d["items"]:
        if i["word"] == "ЧЕТ":
            i["decision"] = "keep"
            i["note"] = ("чет = ћаскање, одомаћени англицизам (Клајн-Шипка); одлука "
                         "корисника 2026-07-10 (v1.4) — замењује ранију remove одлуку")
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    p2 = ROOT / "data" / "lexicon" / "overrides" / "removals-v1.json"
    r = json.loads(p2.read_text(encoding="utf-8"))
    before = len(r["entries"])
    r["entries"] = [e for e in r["entries"] if e.get("word") != "ЧЕТ"]
    p2.write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"ЧЕТ: keep у short-word регистру; уклоњено {before - len(r['entries'])} "
          f"word-removal уноса")

    p3 = ROOT / "reports" / "clean-excluded-decisions-v1.json"
    c = json.loads(p3.read_text(encoding="utf-8"))
    if "чет" in c["LEAVE"]:
        c["LEAVE"].remove("чет")
        c["KEEP"].append("чет")
    c["NOTES"]["чет"] = "чет = ћаскање (англицизам, Клајн-Шипка); одлука корисника v1.4"
    p3.write_text(json.dumps(c, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("чет → KEEP у clean-excluded одлукама")

    # --- 2) ре-ревизија v1.2 пресуда ---
    p4 = ROOT / "data" / "lexicon" / "overrides" / "homograph-decisions-v1.json"
    ov = json.loads(p4.read_text(encoding="utf-8"))
    changed = 0
    for e in ov["entries"]:
        lemma = e.get("lemma")
        if lemma in REVERSALS and e.get("classification") == "GENERAL_WORD_CONFIRMED":
            e["classification"] = "PROPER_NOUN_CONFIRMED"
            e["reason"] = REVERSALS[lemma]
            e["date"] = DATE
            e["source"] = ("циљана ре-ревизија v1.2 пресуда (spot-check налаз), "
                           "издање v1.4")
            e["author"] = AUTHOR
            changed += 1
    p4.write_text(json.dumps(ov, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"homograph overrides: {changed} лема GENERAL → PROPER")

    # --- 3) gate: must_accept → must_reject за ре-ревидиране леме ---
    p5 = ROOT / "data" / "test-cases" / "manual-lexicon-quality-gate-v1.json"
    gate = json.loads(p5.read_text(encoding="utf-8"))
    flipped = 0
    reversal_canons = {to_canonical(l): l for l in REVERSALS}
    for e in gate["entries"]:
        w = to_canonical(e["word"])
        if w in reversal_canons and e.get("category") == "must_accept":
            lemma = reversal_canons[w]
            e["category"] = "must_reject"
            e["expectedHome"] = False
            e["expectedCompetition"] = False
            e["expectedReasonCode"] = "REVIEW_REQUIRED"
            e["rationale"] = "PROPER_NOUN_CONFIRMED — " + REVERSALS[lemma]
            e["reviewedBy"] = AUTHOR
            flipped += 1
    gate["entry_count"] = len(gate["entries"])
    p5.write_text(json.dumps(gate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"gate: {flipped} очекивања пребачено у must_reject")
    print("следеће: rebuild pipeline + тестови")


if __name__ == "__main__":
    main()
