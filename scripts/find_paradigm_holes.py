#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проналази парадигматске рупе: облике које srLex потврђује за ВЕЋ
ПРИХВАЋЕНЕ леме, а Hunspell афикси их не изводе (класа БОЉИ/СПАСАО).

Издање v1.5 плана оптимизације речника. srLex је САМО СИГНАЛ (преседан:
БОЉИ override, СПАСАО у v1.3) — ниједан облик се не додаје аутоматски;
излаз је ранг-листа кандидата са MSD граматичким описом за AI/ручну
верификацију, после које прихваћени облици улазе кроз additions override.

Опрезност уграђена у кандидатуру:
  * само леме које су у ОБА извора и тренутно прихваћене (лема-парадигма
    производи бар један 'ok' облик; PROPER/removal/vulgar леме прескочене);
  * само srLex уноси са common (не-Np/Y/X) тагом;
  * транслитерација гајица→ћирилица: једнозначни облици директно; за
    двосмислене (lj/nj/dž/dj) бира се кандидат који дели најдужи заједнички
    префикс са ћириличном лемом, а ако ниједан није једнозначно бољи —
    прескаче се (прецизност изнад обухвата);
  * облик не сме већ постојати ни у једном скупу (ok/vulgar/review) —
    review припадност значи да је намерно блокиран и не васкрсава се;
  * дужина 2-15, чиста азбука.

Употреба:
    python3 scripts/find_paradigm_holes.py [--min-freq 3]
"""
import argparse
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_lexicon import RAW, parse_aff, load_overrides  # noqa: E402
from parse_srlex import iter_entries  # noqa: E402
from serbian_text import (CYR_LOWER, latin_to_cyrillic_candidates, nfc,  # noqa: E402
                          to_canonical)

DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"
REPORTS = ROOT / "reports"
OUT = REPORTS / "paradigm-holes-candidates-v1.json"
OUT_MD = REPORTS / "paradigm-holes-candidates-v1.md"

MIN_LEN, MAX_LEN = 2, 15

# људски читљив опис из MSD за образложење (прва 3-4 знака су довољна)
MSD_LABELS = [
    ("Vma", "аорист"), ("Vme", "имперфекат"), ("Vmm", "императив"),
    ("Vmr", "презент"), ("Vmf", "футур I (синтетички)"), ("Vmp", "глаголски придев"),
    ("Vmn", "инфинитив"), ("Rr", "глаголски прилог"), ("Agc", "компаратив"),
    ("Ags", "суперлатив"), ("Agp", "позитив придева"), ("Nc", "именички облик"),
    ("Rg", "прилог"),
]


def msd_label(msd):
    for prefix, label in MSD_LABELS:
        if msd.startswith(prefix):
            return label
    return f"MSD {msd[:4]}"


def expand_hunspell_paradigms():
    """lemma(мала ћирилица) -> set(canonical облика) за све чисте леме."""
    sfx, pfx = parse_aff(RAW / "sr.aff")
    paradigms = {}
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
                local |= {p + f for p in prefixes for f in local}
            canon = {to_canonical(x) for x in local}
            if lemma in paradigms:
                paradigms[lemma] |= canon
            else:
                paradigms[lemma] = canon
    return paradigms


def resolve_hole_candidate(latin_lower, paradigm, known_words):
    """Врати (ћирилични облик рупе | None, разлог прескакања | None).

    Правило научено на стварном податку: prefix-heuristika према леми је
    СИСТЕМАТСКИ погрешна за јотоване облике (namenjen → наменјен уместо
    намењен, jer се стем-финално н леме поклапа са погрешним сплитом).
    Зато: ако БИЛО КОЈИ кандидат транслитерације већ постоји у парадигми
    или у лексикону — облик је већ представљен исправним писањем и НИЈЕ
    рупа. Рупа постоји само кад ниједан кандидат није познат, а прихвата
    се само ако је транслитерација једнозначна (1 кандидат).
    """
    cands = latin_to_cyrillic_candidates(latin_lower)
    if not cands:
        return None, "untransliterable"
    canons = [to_canonical(c) for c in cands]
    if any(c in paradigm or c in known_words for c in canons):
        return None, "already_known_under_other_split"
    if len(cands) > 1:
        return None, "ambiguous_unknown"
    return cands[0], None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--min-freq", type=int, default=3,
                        help="минимална srWaC фреквенција облика (default 3)")
    args = parser.parse_args()

    print("учитавам Hunspell парадигме…")
    paradigms = expand_hunspell_paradigms()
    print(f"  {len(paradigms):,} чистих лема")

    print("учитавам статусе облика из runtime индекса…")
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    known_words = {r[0] for r in con.execute("SELECT word FROM words")}
    print(f"  {len(known_words):,} познатих облика (сви статуси)")

    # леме искључене одлукама (PROPER/removal/vulgar): парадигма им није циљ
    _, removals, vulgar_entries, homograph, _ = load_overrides()
    excluded_lemmas = {nfc(e["lemma"]) for e in removals if e.get("lemma")}
    excluded_lemmas |= {nfc(e["lemma"]) for e in vulgar_entries}
    excluded_lemmas |= {nfc(e["lemma"]) for e in homograph
                        if e["classification"] == "PROPER_NOUN_CONFIRMED"}

    print("пролазим srLex (common улази за заједничке леме)…")
    holes = defaultdict(lambda: {"freq": 0, "msd": set(), "lemma": None})
    stats = {"srlex_entries": 0, "matched_lemma_entries": 0,
             "skipped_ambiguous_unknown": 0, "skipped_known_other_split": 0,
             "candidate_forms": 0}
    lemma_translit_cache = {}
    for entry in iter_entries():
        stats["srlex_entries"] += 1
        if entry.is_flagged:
            continue
        lat_lemma = entry.lemma.lower()
        if lat_lemma not in lemma_translit_cache:
            cands = latin_to_cyrillic_candidates(lat_lemma)
            hit = next((c for c in cands if c in paradigms), None)
            lemma_translit_cache[lat_lemma] = hit
        lemma_cyr = lemma_translit_cache[lat_lemma]
        if lemma_cyr is None or lemma_cyr in excluded_lemmas:
            continue
        stats["matched_lemma_entries"] += 1
        form_cyr, skip_reason = resolve_hole_candidate(
            entry.wordform.lower(), paradigms[lemma_cyr], known_words)
        if form_cyr is None:
            if skip_reason == "ambiguous_unknown":
                stats["skipped_ambiguous_unknown"] += 1
            elif skip_reason == "already_known_under_other_split":
                stats["skipped_known_other_split"] += 1
            continue
        canon = to_canonical(form_cyr)
        if not (MIN_LEN <= len(canon) <= MAX_LEN):
            continue
        h = holes[canon]
        h["freq"] += entry.freq
        h["msd"].add(entry.msd[:4])
        h["lemma"] = lemma_cyr

    candidates = [
        {"form": form, "lemma": h["lemma"], "freq": h["freq"],
         "msd": sorted(h["msd"]), "gram": msd_label(sorted(h["msd"])[0])}
        for form, h in holes.items() if h["freq"] >= args.min_freq
    ]
    candidates.sort(key=lambda c: -c["freq"])
    stats["candidate_forms"] = len(candidates)
    stats["all_holes_any_freq"] = len(holes)

    OUT.write_text(json.dumps({
        "description": "Кандидати за попуну парадигматских рупа (v1.5). НИЈЕ "
                       "коначна одлука — сваки облик захтева граматичку "
                       "верификацију пре additions override уноса.",
        "min_freq": args.min_freq,
        "stats": stats,
        "candidates": candidates,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Парадигматске рупе — кандидати (v1.5)", "",
        f"srLex улаза: {stats['srlex_entries']:,} · поклопљено са прихваћеним "
        f"лемама: {stats['matched_lemma_entries']:,} · прескочено: "
        f"{stats['skipped_known_other_split']:,} већ познато под другим сплитом, "
        f"{stats['skipped_ambiguous_unknown']:,} двосмислено непознато", "",
        f"Рупа укупно (freq>0 било која): {stats['all_holes_any_freq']:,} · "
        f"кандидата са freq≥{args.min_freq}: **{len(candidates):,}**", "",
        f"## Топ 200 по srWaC фреквенцији", "",
    ]
    for c in candidates[:200]:
        lines.append(f"- **{c['form']}** ← {c['lemma']} · {c['gram']} "
                     f"({','.join(c['msd'])}) · freq={c['freq']:,}")
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print(f"wrote {OUT.relative_to(ROOT)}")
    print(f"wrote {OUT_MD.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
