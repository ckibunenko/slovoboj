#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Припрема улаза за масовну адјудикацију хомографа (фаза 3 плана).

Скупља ВИШЕСЛОЈНЕ доказе по нерешеној хомограф-леми и партиционише их по
одлучивости, по правилима из docs/pravila-prihvatanja-reci-v1.md („Како се
доносе одлуке”):

    rule_general      — доказ је одлучив за GENERAL_WORD_CONFIRMED:
                        ктетик (Правопис), ИЛИ srLex потврђује заједничко
                        читање са стварном корпусном фреквенцијом, ИЛИ је
                        лема одредница у Матици (Матица не садржи властита
                        имена). Ове одлуке се примењују правилом, уз
                        насумични spot-check пре примене.
    proper_candidate  — srLex каже да су СВА читања властита именица/
                        скраћеница/резидуал, нема Матица одреднице →
                        предлог PROPER_NOUN_CONFIRMED, али обавезан ручни/AI
                        преглед (пример замке: „господ” је обична именица
                        коју религијска капитализација у корпусу маскира).
    no_signal         — нема одлучивог сигнала → чиста AI адјудикација.

Поред хомографа, скрипта извештава и „чисте” леме (без Titlecase близанца,
тренутно у competition) за које srLex каже proper-only — кандидате за
removals преглед (случај „европа” ако нема близанца).

Излази:
    reports/srlex-adjudication-input-v1.json      пуни докази по леми
    reports/srlex-adjudication-rule-decisions-v1.json  rule-based одлуке
    reports/adjudication-batches/proper-candidates.txt  компактно за преглед
    reports/adjudication-batches/no-signal-NN.txt       компактно за преглед
    reports/adjudication-batches/clean-excluded-review.txt

Употреба:
    python3 scripts/prepare_srlex_adjudication.py
"""
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_lexicon import KTETIC, RAW, titlecase_twins  # noqa: E402
from classify_ambiguous_homographs import (  # noqa: E402
    load_decided_lemmas, load_matica_headwords, load_reference_tokens,
)
from cross_validate_srlex import load_hunspell_lemmas  # noqa: E402
from parse_srlex import load_srlex_lemma_index  # noqa: E402
from serbian_text import to_canonical  # noqa: E402

REPORTS = ROOT / "reports"
BATCH_DIR = REPORTS / "adjudication-batches"
INPUT_OUT = REPORTS / "srlex-adjudication-input-v1.json"
RULE_OUT = REPORTS / "srlex-adjudication-rule-decisions-v1.json"

# srLex common читање сматрамо корпусно потврђеним тек од овог прага;
# испод прага (укључујући freq=0, тј. облик генерисан а невиђен) лема иде у
# слабију категорију да таговачки шум не би сам произвео одлуку.
SRLEX_COMMON_FREQ_DECISIVE = 50
# …и удео common читања у укупној фреквенцији леме мора бити бар оволики —
# калибрисано на стварном случају: „србија” има cf=18.385 али ratio=0,014
# (таговачки шум на малим словима), док стварне заједничке речи имају
# ratio≈1,0. Испод прага → преглед, не аутоматика.
SRLEX_COMMON_RATIO_DECISIVE = 0.10
BATCH_SIZE = 500


def srlex_evidence(bucket):
    if bucket is None:
        return {"in_srlex": False}
    return {
        "in_srlex": True,
        "has_common_reading": bucket["has_common_reading"],
        "is_proper_only": bucket["is_proper_only"],
        "common_freq_sum": bucket["common_freq_sum"],
        "freq_sum": bucket["freq_sum"],
        "msd_prefixes": sorted(bucket["msd_prefixes"]),
        "upos": sorted(bucket["upos"]),
    }


def partition_for(lemma, ev, matica_headword, reference_token):
    """Враћа (partition, rule_reason|None) по правилима из Фазе 2.

    Провером на стварним подацима (2026-07-09) утврђено:
      * Матица headwords листа САДРЖИ властита имена (РИМ, ДУНАВ, ТИМОР,
        ЛАПОНАЦ — вероватно OCR/extraction шум) → НЕ сме бити самостално
        одлучива; остаје приказани сигнал за преглед.
      * srLex common таг хвата и таговачки шум на малим словима („србија”,
        ratio 0,014) и етнониме које корпусни tagset третира као Nc
        („афроамериканац”) а Правопис их пише великим словом → зато ratio
        праг + обавезан AI veto-преглед целе rule_general листе пре примене.
    """
    if KTETIC.search(lemma):
        return "rule_general", "ктетик (придев од имена места) — општа реч по Правопису"
    if ev.get("in_srlex") and ev["has_common_reading"] \
            and ev["common_freq_sum"] >= SRLEX_COMMON_FREQ_DECISIVE \
            and ev["common_freq_sum"] / max(ev["freq_sum"], 1) >= SRLEX_COMMON_RATIO_DECISIVE:
        return "rule_general", (f"srLex потврђује заједничко (не-властито) читање: "
                                f"фреквенција {ev['common_freq_sum']}, удео "
                                f"{ev['common_freq_sum'] / max(ev['freq_sum'], 1):.2f}")
    if ev.get("in_srlex") and ev["is_proper_only"]:
        return "proper_candidate", None
    return "no_signal", None


def compact_line(item):
    ev = item["srlex"]
    if ev["in_srlex"]:
        s = (f"srlex={'common' if ev['has_common_reading'] else 'PROPER-only'}"
             f"/{','.join(ev['msd_prefixes'])}"
             f" cf={ev['common_freq_sum']} f={ev['freq_sum']}")
    else:
        s = "srlex=нема"
    flags = []
    if item["matica_headword"]:
        flags.append("MATICA")
    if item["reference_token"]:
        flags.append("ref")
    return f"{item['lemma']} · {s}" + (f" · {'+'.join(flags)}" if flags else "")


def main():
    REPORTS.mkdir(parents=True, exist_ok=True)
    BATCH_DIR.mkdir(parents=True, exist_ok=True)

    print("учитавам изворе…")
    hunspell_lemmas, _ = load_hunspell_lemmas()
    decided = load_decided_lemmas()
    twins = titlecase_twins(RAW / "sr.dic")
    pending = sorted(twins - decided)
    print(f"  хомографи: {len(twins)} укупно, {len(decided)} одлучено, "
          f"{len(pending)} чека одлуку")

    srlex = load_srlex_lemma_index(hunspell_lemmas=hunspell_lemmas)["lemmas"]
    matica = load_matica_headwords() or set()
    reference = load_reference_tokens() or set()
    print(f"  srLex лема: {len(srlex):,} · Матица одредница: {len(matica):,} · "
          f"референтних токена: {len(reference):,}")

    items = []
    counts = {"rule_general": 0, "proper_candidate": 0, "no_signal": 0}
    rule_entries = []
    for lemma in pending:
        canon = to_canonical(lemma)
        ev = srlex_evidence(srlex.get(lemma))
        matica_hw = canon in matica
        ref_tok = canon in reference
        partition, rule_reason = partition_for(lemma, ev, matica_hw, ref_tok)
        counts[partition] += 1
        items.append({
            "lemma": lemma,
            "partition": partition,
            "srlex": ev,
            "matica_headword": matica_hw,
            "reference_token": ref_tok,
        })
        if partition == "rule_general":
            rule_entries.append({
                "lemma": lemma,
                "classification": "GENERAL_WORD_CONFIRMED",
                "note": rule_reason,
            })

    INPUT_OUT.write_text(json.dumps({
        "description": "Докази по нерешеној хомограф-леми за фазу 3 адјудикације. "
                       "Партиције: rule_general (одлучиво по правилима из "
                       "docs/pravila-prihvatanja-reci-v1.md), proper_candidate "
                       "(предлог PROPER, обавезан преглед), no_signal (чиста "
                       "AI пресуда).",
        "counts": counts,
        "srlex_common_freq_decisive": SRLEX_COMMON_FREQ_DECISIVE,
        "items": items,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    RULE_OUT.write_text(json.dumps({
        "description": "Rule-based одлуке (GENERAL_WORD_CONFIRMED) по правилима из "
                       "docs/pravila-prihvatanja-reci-v1.md. Примењује се тек после "
                       "spot-check прегледа насумичног узорка.",
        "items": rule_entries,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # компактни фајлови за AI/ручни преглед
    proper = [it for it in items if it["partition"] == "proper_candidate"]
    proper.sort(key=lambda it: -it["srlex"]["freq_sum"])
    (BATCH_DIR / "proper-candidates.txt").write_text(
        "\n".join(compact_line(it) for it in proper) + "\n", encoding="utf-8")

    nosig = [it for it in items if it["partition"] == "no_signal"]
    # рангирање: прво оне са слабим srLex сигналом (common испод прага), па
    # оне са референтним токеном, па остало азбучно — да преглед иде од
    # „вероватно обичних речи” ка непознатом
    nosig.sort(key=lambda it: (
        not (it["srlex"]["in_srlex"] and it["srlex"].get("has_common_reading")),
        not it["reference_token"], it["lemma"]))
    for i in range(0, len(nosig), BATCH_SIZE):
        chunk = nosig[i:i + BATCH_SIZE]
        (BATCH_DIR / f"no-signal-{i // BATCH_SIZE + 1:02d}.txt").write_text(
            "\n".join(compact_line(it) for it in chunk) + "\n", encoding="utf-8")

    # чисте леме (нису хомографи, тренутно competition) са proper-only тагом
    clean_excluded = []
    for lemma, bucket in srlex.items():
        if lemma in hunspell_lemmas and lemma not in twins \
                and bucket["is_proper_only"] and to_canonical(lemma) not in matica:
            clean_excluded.append((lemma, bucket))
    clean_excluded.sort(key=lambda t: -t[1]["freq_sum"])
    (BATCH_DIR / "clean-excluded-review.txt").write_text(
        "\n".join(f"{l} · srlex=PROPER-only/{','.join(sorted(b['msd_prefixes']))}"
                  f" f={b['freq_sum']}" for l, b in clean_excluded) + "\n",
        encoding="utf-8")

    print(json.dumps(counts, ensure_ascii=False, indent=2))
    print(f"  proper_candidate за преглед: {len(proper)}")
    print(f"  no_signal батчева: {(len(nosig) + BATCH_SIZE - 1) // BATCH_SIZE} "
          f"по {BATCH_SIZE}")
    print(f"  чисте competition леме са proper-only тагом: {len(clean_excluded)}")
    print(f"wrote {INPUT_OUT.relative_to(ROOT)}")
    print(f"wrote {RULE_OUT.relative_to(ROOT)}")
    print(f"wrote {BATCH_DIR.relative_to(ROOT)}/*")


if __name__ == "__main__":
    main()
