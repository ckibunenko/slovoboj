#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Припрема улазних сигнала за ручну ревизију ambiguous хомографа.

Хомографи су ћириличне леме малим словом које у Hunspell извору постоје и као
Titlecase (или/Или, град/Град…). Без одлуке у overrides/homograph-decisions-
v1.json цела парадигма остаје само у home_beta — то је главни разлог што
strict одбија неке нормалне речи. Ова скрипта рангира нерешене леме по
фреквенцији целе парадигме (OpenSubtitles 50k) и локалним сигналима, па пише
улаз за HTML ревизију (build_homograph_review_html.py) и уредиви фајл одлука.

Локални сигнали из .local/ (Матица) користе се САМО за приоритизацију и
предлог — не комитују се; комитују се једино донете одлуке у overrides.

Употреба:
    python3 scripts/classify_ambiguous_homographs.py [--limit 1000]
"""
import argparse
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_lexicon import KTETIC, RAW, parse_aff, titlecase_twins  # noqa: E402
from classify_short_words import freq_lookup, load_frequency  # noqa: E402
from serbian_text import CYR_LOWER, nfc, to_canonical  # noqa: E402

REPORTS = ROOT / "reports"
OVERRIDES = ROOT / "data" / "lexicon" / "overrides" / "homograph-decisions-v1.json"
OUT = REPORTS / "homograph-review-input-v1.json"
DECISIONS_OUT = REPORTS / "homograph-review-decisions-v1.json"
LOCAL = ROOT / ".local"
MATICA_HEADWORDS = LOCAL / "lexicon" / "pravi-recnik" / "matica-headwords-pravi-recnik.txt.gz"
REFERENCE_TOKENS = LOCAL / "reference-lexicon" / "reference-tokens.json"

CLASSIFICATIONS = ("GENERAL_WORD_CONFIRMED", "PROPER_NOUN_CONFIRMED",
                   "AMBIGUOUS_NEEDS_REVIEW")


def load_decided_lemmas():
    data = json.loads(OVERRIDES.read_text(encoding="utf-8"))
    return {e["lemma"] for e in data.get("entries", []) if e.get("lemma")}


def load_matica_headwords():
    if not MATICA_HEADWORDS.exists():
        return None
    with gzip.open(MATICA_HEADWORDS, "rt", encoding="utf-8") as f:
        return {line.strip() for line in f if line.strip()}


def load_reference_tokens():
    if not REFERENCE_TOKENS.exists():
        return None
    data = json.loads(REFERENCE_TOKENS.read_text(encoding="utf-8"))
    return set(data.get("tokens", []))


def expand_paradigms(lemmas):
    """Мапа lemma -> set(canonical облика) за задате леме из sr.dic."""
    sfx, pfx = parse_aff(RAW / "sr.aff")
    paradigms = defaultdict(set)
    with open(RAW / "sr.dic", encoding="utf-8") as f:
        next(f)
        for line in f:
            line = line.strip()
            if not line:
                continue
            word, _, flagstr = line.partition("/")
            lemma = nfc(word)
            if lemma not in lemmas:
                continue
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
            paradigms[lemma] |= {to_canonical(form) for form in local}
    return paradigms


def suggestion_for(lemma, signals):
    if KTETIC.search(lemma):
        return ("GENERAL_WORD_CONFIRMED", 0.9,
                "ктетик (придев од имена места) — по политици општа реч")
    if signals.get("matica_headword"):
        return ("GENERAL_WORD_CONFIRMED", 0.55,
                "OCR сигнал одреднице у Матици — проверити ручно; листа има шум")
    if signals.get("reference_token"):
        return ("GENERAL_WORD_CONFIRMED", 0.6,
                "токен постоји у референтном тексту Матице (слабији сигнал)")
    return ("AMBIGUOUS_NEEDS_REVIEW", 0.0,
            "нема локалног сигнала — одлучити ручно")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=1000,
                        help="колико најприоритетнијих лема извести (default 1000)")
    parser.add_argument("--input-out", type=Path, default=OUT,
                        help="излазни JSON са сигналима")
    parser.add_argument("--decisions-out", type=Path, default=DECISIONS_OUT,
                        help="излазни JSON за ручне одлуке")
    parser.add_argument(
        "--include-explicit-ambiguous", action="store_true",
        help=("укључи и постојеће AMBIGUOUS_NEEDS_REVIEW override леме; "
              "ово одговара стварном home_beta-only скупу из build-а"))
    args = parser.parse_args()
    if not args.input_out.is_absolute():
        args.input_out = ROOT / args.input_out
    if not args.decisions_out.is_absolute():
        args.decisions_out = ROOT / args.decisions_out

    REPORTS.mkdir(parents=True, exist_ok=True)
    decided = load_decided_lemmas()
    twins = titlecase_twins(RAW / "sr.dic")
    if args.include_explicit_ambiguous:
        override_doc = json.loads(OVERRIDES.read_text(encoding="utf-8"))
        resolved = {
            e["lemma"] for e in override_doc.get("entries", [])
            if e.get("classification") in (
                "GENERAL_WORD_CONFIRMED", "PROPER_NOUN_CONFIRMED")
        }
        pending = sorted(twins - resolved)
    else:
        pending = sorted(twins - decided)
    print(f"хомографи: {len(twins)} укупно, {len(decided)} одлучено, "
          f"{len(pending)} чека одлуку")

    paradigms = expand_paradigms(set(pending))
    freq = load_frequency()
    matica = load_matica_headwords()
    reference = load_reference_tokens()
    if matica is None:
        print("напомена: нема .local Матица headwords — сигнал прескочен")
    if reference is None:
        print("напомена: нема .local reference токена — сигнал прескочен")

    items = []
    for lemma in pending:
        forms = paradigms.get(lemma, {to_canonical(lemma)})
        per_form = []
        for form in forms:
            count, rank = freq_lookup(form, freq)
            if count:
                per_form.append((count, rank, form))
        per_form.sort(key=lambda t: (-t[0], t[2]))
        lemma_canon = to_canonical(lemma)
        signals = {}
        if matica is not None:
            signals["matica_headword"] = lemma_canon in matica
        if reference is not None:
            signals["reference_token"] = lemma_canon in reference
        classification, confidence, gloss = suggestion_for(lemma, signals)
        items.append({
            "lemma": lemma,
            "paradigm_size": len(forms),
            "min_form_len": min((len(f) for f in forms), default=0),
            "sample_forms": sorted(forms, key=len)[:8],
            "top_freq_forms": [{"form": f, "count": c, "rank": r}
                               for c, r, f in per_form[:5]],
            "max_form_freq": per_form[0][0] if per_form else 0,
            "sum_form_freq": sum(c for c, _, _ in per_form),
            "forms_in_50k": len(per_form),
            "signals": signals,
            "suggestion": classification,
            "confidence": confidence,
            "gloss": gloss,
        })

    # tier 1: фреквенцијски потврђене; tier 2: локални сигнали + игривост
    tier1 = [it for it in items if it["max_form_freq"] > 0]
    tier2 = [it for it in items if it["max_form_freq"] == 0]
    tier1.sort(key=lambda it: (-it["max_form_freq"], -it["sum_form_freq"], it["lemma"]))
    tier2.sort(key=lambda it: (
        not it["signals"].get("matica_headword", False),
        not it["signals"].get("reference_token", False),
        -it["paradigm_size"], it["min_form_len"], it["lemma"]))
    ranked = (tier1 + tier2)[:args.limit]
    for pos, item in enumerate(ranked, start=1):
        item["priority_rank"] = pos
        item["tier"] = 1 if item["max_form_freq"] > 0 else 2

    args.input_out.parent.mkdir(parents=True, exist_ok=True)
    args.decisions_out.parent.mkdir(parents=True, exist_ok=True)
    args.input_out.write_text(json.dumps({
        "description": "Улазни сигнали за ручну ревизију ambiguous хомографа. "
                       "Ово НИЈЕ коначна одлука; одлуке иду у "
                       "homograph-review-decisions-v1.json па кроз "
                       "apply_homograph_decisions.py у overrides.",
        "pending_total": len(pending),
        "count": len(ranked),
        "tier1_count": sum(1 for it in ranked if it["tier"] == 1),
        "items": ranked,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    args.decisions_out.write_text(json.dumps({
        "description": "Уредиви фајл одлука за хомографе. classification мора "
                       "бити једна од: " + ", ".join(CLASSIFICATIONS) + ". "
                       "AMBIGUOUS_NEEDS_REVIEW = још без одлуке (не примењује се).",
        "items": [{"lemma": it["lemma"],
                   "classification": "AMBIGUOUS_NEEDS_REVIEW",
                   "note": ""} for it in ranked],
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"wrote {args.input_out.relative_to(ROOT)} ({len(ranked)} лема, "
          f"tier1={sum(1 for it in ranked if it['tier'] == 1)})")
    print(f"wrote {args.decisions_out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
