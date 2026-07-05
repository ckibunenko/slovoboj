#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Покреће ручни quality gate над валидатором и стварним лексиконом.

Свака реч из data/test-cases/manual-lexicon-quality-gate-v1.json се валидира
у ОБА режима; пореде се isValid исходи са ручно дефинисаним очекивањима, а
reasonCode се проверава у competition режиму (односно у home режиму када је
очекивање специфично за beta понашање).

Излазни код 0 = све пролази. Неуспех значи рупу у лексикону (решава се
override-ом) или грешку у очекивању (решава се изменом уз евиденцију).

Употреба:
    python3 scripts/run_manual_quality_gate.py [-v]
"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from word_validator import validate_word  # noqa: E402

GATE = ROOT / "data" / "test-cases" / "manual-lexicon-quality-gate-v1.json"


def run(verbose=False):
    doc = json.loads(GATE.read_text(encoding="utf-8"))
    failures = []
    by_cat = Counter()
    for e in doc["entries"]:
        w = e["word"]
        r_home = validate_word(w, mode="home")
        r_comp = validate_word(w, mode="competition")
        problems = []
        if r_home.isValid != e["expectedHome"]:
            problems.append(f"home: очекивано {e['expectedHome']}, добијено "
                            f"{r_home.isValid} ({r_home.reasonCode})")
        if r_comp.isValid != e["expectedCompetition"]:
            problems.append(f"competition: очекивано {e['expectedCompetition']}, "
                            f"добијено {r_comp.isValid} ({r_comp.reasonCode})")
        # reasonCode се проверава у competition режиму; код VALID очекивања
        # прихвата се и VALID_HOME_BETA_ONLY само ако је expectedCompetition False
        expected_code = e["expectedReasonCode"]
        if r_comp.reasonCode != expected_code and not problems:
            problems.append(f"reasonCode: очекивано {expected_code}, "
                            f"добијено {r_comp.reasonCode}")
        if problems:
            failures.append((e, problems))
            by_cat[e["category"]] += 1
        elif verbose:
            print(f"  ✓ {w!r}")
    return doc, failures, by_cat


def main():
    verbose = "-v" in sys.argv
    doc, failures, by_cat = run(verbose)
    total = doc["entry_count"]
    print(f"Quality gate: {total} уноса, {total - len(failures)} пролази, "
          f"{len(failures)} пада")
    if failures:
        print("\nНеуспеси по категорији:", dict(by_cat))
        for e, problems in failures[:40]:
            print(f"  ✗ {e['word']!r} [{e['category']}] — {e['rationale']}")
            for p in problems:
                print(f"      {p}")
        if len(failures) > 40:
            print(f"  … и још {len(failures) - 40}")
        sys.exit(1)
    print("✓ Сви уноси quality gate-а пролазе")
    sys.exit(0)


if __name__ == "__main__":
    main()
