#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Валидација распореда табле (data/board-layout.json).

Проверава:
  1. димензија табле је 15×15, центар [7,7];
  2. број премијум поља: 8 TW, 17 DW (укључујући центар), 12 TL, 24 DL;
  3. све координате су у границама и целобројне;
  4. нема преклапања између типова премијум поља;
  5. распоред је симетричан на огледање преко обе осе (класична 4-страна симетрија);
  6. центар је DW.
Излазни код 0 ако све пролази, 1 ако има грешака.
"""
import json
import sys
from pathlib import Path

EXPECTED = {"TW": 8, "DW": 17, "TL": 12, "DL": 24}


def validate(path):
    errors = []
    with open(path, encoding="utf-8") as f:
        spec = json.load(f)

    n = spec.get("board_size")
    if n != 15:
        errors.append(f"board_size je {n}, очекивано 15")
    if spec.get("center") != [7, 7]:
        errors.append(f"center je {spec.get('center')}, очекивано [7, 7]")

    prem = spec.get("premium_squares", {})
    seen = {}
    for typ, expected_count in EXPECTED.items():
        cells = prem.get(typ, [])
        if len(cells) != expected_count:
            errors.append(f"{typ}: {len(cells)} поља, очекивано {expected_count}")
        for cell in cells:
            if (not isinstance(cell, list) or len(cell) != 2
                    or not all(isinstance(x, int) for x in cell)):
                errors.append(f"{typ}: неисправна координата {cell!r}")
                continue
            r, c = cell
            if not (0 <= r < 15 and 0 <= c < 15):
                errors.append(f"{typ}: координата ван табле {cell}")
            key = (r, c)
            if key in seen:
                errors.append(f"преклапање на {cell}: {seen[key]} и {typ}")
            seen[key] = typ

    # симетрија: огледање преко хоризонталне и вертикалне осе чува тип поља
    for (r, c), typ in seen.items():
        for rr, cc in ((r, 14 - c), (14 - r, c), (14 - r, 14 - c)):
            if seen.get((rr, cc)) != typ:
                errors.append(f"нарушена симетрија: [{r},{c}]={typ}, "
                              f"[{rr},{cc}]={seen.get((rr, cc))}")

    if seen.get((7, 7)) != "DW":
        errors.append(f"центар [7,7] је {seen.get((7, 7))!r}, очекивано 'DW'")

    return errors


def main():
    root = Path(__file__).resolve().parent.parent
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "data" / "board-layout.json"
    errs = validate(path)
    if errs:
        print(f"✗ {path.name}")
        for e in sorted(set(errs)):
            print(f"    - {e}")
        sys.exit(1)
    print(f"✓ {path.name}: све провере пролазе")
    sys.exit(0)


if __name__ == "__main__":
    main()
