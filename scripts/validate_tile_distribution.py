#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Валидација JSON спецификација расподеле плочица.

Употреба:
    python3 scripts/validate_tile_distribution.py [putanja/do/model.json ...]

Без аргумената проверава све data/tile-distribution-*.json и
data/final-serbian-tile-distribution.json. Проверава:
  1. свих 30 слова српске ћирилице постоји тачно једном;
  2. Љ, Њ и Џ су засебна слова — један Unicode знак, никад Л+Ј / Н+Ј / Д+Ж;
  3. збир количина одговара декларисаном tile_count_excluding_blanks;
  4. свака количина је позитиван цео број;
  5. категорија vowel/consonant је исправна;
  6. збирови vowel_count/consonant_count (ако постоје) се слажу.
Излазни код 0 ако све пролази, 1 ако има грешака.
"""
import json
import sys
from pathlib import Path

AZBUKA = ["А", "Б", "В", "Г", "Д", "Ђ", "Е", "Ж", "З", "И", "Ј", "К", "Л", "Љ",
          "М", "Н", "Њ", "О", "П", "Р", "С", "Т", "Ћ", "У", "Ф", "Х", "Ц", "Ч",
          "Џ", "Ш"]
VOWELS = {"А", "Е", "И", "О", "У"}
SINGLE_GLYPH = {"Љ": "Љ", "Њ": "Њ", "Џ": "Џ"}


def validate(path):
    errors = []
    try:
        with open(path, encoding="utf-8") as f:
            spec = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        return [f"не може да се учита: {e}"]

    tiles = spec.get("tiles", [])
    letters = [t.get("letter") for t in tiles]

    # 1. свих 30 слова тачно једном
    for ch in AZBUKA:
        n = letters.count(ch)
        if n != 1:
            errors.append(f"слово {ch} се појављује {n} пута (очекивано 1)")
    for ch in letters:
        if ch not in AZBUKA:
            errors.append(f"непознато слово у спецификацији: {ch!r}")

    # 2. Љ, Њ, Џ као један знак (не диграф)
    for name, glyph in SINGLE_GLYPH.items():
        entry = next((t for t in tiles if t.get("letter") == name), None)
        if entry is None:
            continue
        if len(entry["letter"]) != 1 or entry["letter"] != glyph:
            errors.append(f"{name} мора бити један Unicode знак ({glyph!r}), "
                          f"нађено {entry['letter']!r}")
    for t in tiles:
        lt = t.get("letter", "")
        if len(lt) != 1:
            errors.append(f"плочица {lt!r} није један знак — диграфи нису дозвољени")

    # 3 + 4. количине: позитивни цели бројеви, збир = декларисани укупан број
    total = 0
    for t in tiles:
        c = t.get("count")
        if not isinstance(c, int) or isinstance(c, bool) or c <= 0:
            errors.append(f"слово {t.get('letter')}: количина {c!r} није позитиван цео број")
        else:
            total += c
    declared = spec.get("tile_count_excluding_blanks")
    if declared != total:
        errors.append(f"збир количина je {total}, а декларисано {declared}")

    # 5. категорије
    for t in tiles:
        expected = "vowel" if t.get("letter") in VOWELS else "consonant"
        if t.get("category") != expected:
            errors.append(f"слово {t.get('letter')}: категорија {t.get('category')!r}, "
                          f"очекивано {expected!r}")

    # 6. декларисани збирови самогласника/сугласника
    v = sum(t["count"] for t in tiles
            if t.get("letter") in VOWELS and isinstance(t.get("count"), int))
    if "vowel_count" in spec and spec["vowel_count"] != v:
        errors.append(f"vowel_count je {spec['vowel_count']}, стварно {v}")
    if "consonant_count" in spec and spec["consonant_count"] != total - v:
        errors.append(f"consonant_count je {spec['consonant_count']}, стварно {total - v}")

    return errors


def main():
    root = Path(__file__).resolve().parent.parent
    if len(sys.argv) > 1:
        paths = [Path(p) for p in sys.argv[1:]]
    else:
        paths = sorted((root / "data").glob("tile-distribution-model-*.json"))
        final = root / "data" / "final-serbian-tile-distribution.json"
        if final.exists():
            paths.append(final)

    if not paths:
        print("нема фајлова за проверу")
        sys.exit(1)

    failed = False
    for p in paths:
        errs = validate(p)
        if errs:
            failed = True
            print(f"✗ {p.name}")
            for e in errs:
                print(f"    - {e}")
        else:
            print(f"✓ {p.name}: све провере пролазе")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
