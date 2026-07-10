#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Укршта Hunspell леме (лексикографски извор) са srLex 1.3 (POS + фреквенција).

Фаза 1 извршног плана (в. „ДОПУНА: Како направити ваљан такмичарски речник
српског” у плану пројекта): Hunspell лема нема ознаку врсте речи, па „београд”
и „нокиа” изгледају идентично било да су обичне речи или својства/брендови (в.
docs/known-limitations.md т.1-2). srLex 1.3 (CLARIN.SI, CC-BY-SA 4.0) носи
експлицитан MSD/UPOS таг (властита именица / скраћеница / резидуал) независно
од писања у корпусу — та независна информација је сигнал који ова скрипта
користи да лему аутоматски разврста:

    auto_core          — лема је у оба извора И srLex потврђује бар једно
                         заједничко (не-властито/не-скраћеница/не-резидуал)
                         читање → високопоуздано, спремно за competition
    excluded_by_pos    — лема је у оба извора, али srLex каже да су СВА
                         читања властита именица/скраћеница/резидуал →
                         кандидат за искључење (пример: „београд”)
    hunspell_only      — лема постоји само у Hunspell-у (srLex је нема
                         уопште, или само у нетранслитерабилном облику) →
                         review ред без srLex сигнала
    srlex_only_common  — лема постоји само у srLex-у (није у Hunspell-у) и
                         има бар једно заједничко читање → кандидат за
                         ДОДАВАЊЕ, али захтева CC-BY-SA/MPL лиценцну процену
                         пре него што уђе у играбилни лексикон (в. audit)

Ово НИЈЕ коначна лексикографска одлука — сви скупови су улаз за фазу 3
(адјудикација), не аутоматска измена лексикона. Скрипта не мења ниједан
processed/overrides фајл.

Употреба:
    python3 scripts/cross_validate_srlex.py
"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from serbian_text import CYR_LOWER, nfc  # noqa: E402
from parse_srlex import load_srlex_lemma_index  # noqa: E402

RAW = ROOT / "data" / "lexicon" / "raw"
REPORTS = ROOT / "reports"
JSON_OUT = REPORTS / "srlex-cross-validation-v1.json"
MD_OUT = REPORTS / "srlex-cross-validation-v1.md"

SAMPLE_LIMIT = 300

# Познати проблеми из docs/known-limitations.md т.1-2 — провера да ли их
# srLex сигнал аутоматски разрешава (нема тачке-по-тачке гаранције; ово је
# показатељ да ли је приступ уопште делотворан на стварним примерима).
KNOWN_PROBLEM_LEMMAS = {
    "београд": "топоним, known-limitations т.1",
    "дунав": "топоним, known-limitations т.1",
    "долина": "хомограф-пример, known-limitations т.1 (постоји и као заједничка реч)",
    "град": "хомограф-пример, known-limitations т.1 (заједничка реч постоји)",
    "нокиа": "адоптирана позајмљеница-бренд, known-limitations т.2",
    "самсунг": "адоптирана позајмљеница-бренд, known-limitations т.2",
    "тојота": "адоптирана позајмљеница-бренд, known-limitations т.2",
    "фејсбук": "адоптирана позајмљеница-бренд, known-limitations т.2",
    "гугл": "адоптирана позајмљеница-бренд, known-limitations т.2",
    "твитер": "адоптирана позајмљеница-бренд, known-limitations т.2",
}


def load_hunspell_lemmas():
    """Исти основни филтер као build_lexicon.py (нија-цирилица / велико слово /
    цртица / кратко). Враћа ~185.347 лема — в. manifest.json accepted_lemmas."""
    lemmas = set()
    rejected = Counter()
    with open(RAW / "sr.dic", encoding="utf-8") as f:
        next(f)  # прва линија = број записа
        for line in f:
            line = line.strip()
            if not line:
                continue
            word, _, _flagstr = line.partition("/")
            w = nfc(word)
            if not w:
                continue
            if w[0].isupper():
                rejected["vlastito_ime_veliko_slovo"] += 1
                continue
            if not set(w) <= CYR_LOWER:
                if any(ch in "-_'" for ch in w):
                    rejected["crtica_ili_simbol"] += 1
                else:
                    rejected["nije_cirilica"] += 1
                continue
            if len(w) < 2:
                rejected["krace_od_2_slova"] += 1
                continue
            lemmas.add(w)
    return lemmas, dict(rejected)


def pos_distribution(lemma_set, srlex_lemmas):
    """Расподела по првом слову MSD категорије (N, V, A, R…) за скуп лема."""
    dist = Counter()
    for lemma in lemma_set:
        for prefix in srlex_lemmas[lemma]["msd_prefixes"]:
            dist[prefix[:1]] += 1
    return dict(dist.most_common())


def verdict_for(lemma, in_hunspell, in_srlex, in_auto_core, in_excluded):
    if not in_hunspell:
        return "нема у Hunspell-у (само srLex или ниједан извор)"
    if not in_srlex:
        return "нема srLex улаза — и даље нерешено"
    if in_excluded:
        return "аутоматски решено (искључено — srLex потврђује само властито/бренд/резидуал)"
    if in_auto_core:
        return "аутоматски потврђено као заједничка реч"
    return "нераспоређено (неочекивано)"


def main():
    REPORTS.mkdir(parents=True, exist_ok=True)

    print("учитавам Hunspell леме из sr.dic…")
    hunspell_lemmas, hunspell_rejected = load_hunspell_lemmas()
    print(f"  Hunspell леме (кандидат за competition): {len(hunspell_lemmas):,}")

    print("учитавам и транслитерирам srLex 1.3 (може потрајати ~15s за 6.9M редова)…")
    srlex_index = load_srlex_lemma_index(hunspell_lemmas=hunspell_lemmas)
    srlex_lemmas = srlex_index["lemmas"]
    print(f"  различитих ћириличних лема у srLex: {len(srlex_lemmas):,}")

    srlex_keys = set(srlex_lemmas.keys())
    intersection = hunspell_lemmas & srlex_keys
    auto_core = {l for l in intersection if srlex_lemmas[l]["has_common_reading"]}
    excluded_by_pos = intersection - auto_core
    hunspell_only = hunspell_lemmas - srlex_keys
    srlex_only_common = {l for l in srlex_keys - hunspell_lemmas
                          if srlex_lemmas[l]["has_common_reading"]}

    core_pos = pos_distribution(auto_core, srlex_lemmas)
    excluded_pos = pos_distribution(excluded_by_pos, srlex_lemmas)

    hunspell_only_ranked = sorted(hunspell_only)
    srlex_only_ranked = sorted(srlex_only_common,
                               key=lambda l: -srlex_lemmas[l]["common_freq_sum"])
    excluded_ranked = sorted(excluded_by_pos,
                             key=lambda l: -srlex_lemmas[l]["freq_sum"])

    known_problems_report = []
    for lemma, note in sorted(KNOWN_PROBLEM_LEMMAS.items()):
        in_hunspell = lemma in hunspell_lemmas
        in_srlex = lemma in srlex_lemmas
        in_core = lemma in auto_core
        in_excl = lemma in excluded_by_pos
        known_problems_report.append({
            "lemma": lemma,
            "note": note,
            "in_hunspell": in_hunspell,
            "in_srlex": in_srlex,
            "srlex_msd_prefixes": sorted(srlex_lemmas[lemma]["msd_prefixes"]) if in_srlex else [],
            "srlex_upos": sorted(srlex_lemmas[lemma]["upos"]) if in_srlex else [],
            "verdict": verdict_for(lemma, in_hunspell, in_srlex, in_core, in_excl),
        })
    known_excluded = sum(1 for r in known_problems_report
                         if r["verdict"].startswith("аутоматски решено"))
    known_confirmed_common = sum(1 for r in known_problems_report
                                 if r["verdict"] == "аутоматски потврђено као заједничка реч")
    known_unresolved = len(known_problems_report) - known_excluded - known_confirmed_common

    stats = {
        "note_hunspell_count": "163.558 = ЈЕДИНСТВЕНИ низови лема после филтера "
                              "(build_lexicon.py пријављује 185.347 — то је број "
                              "ПРИХВАЋЕНИХ ЛИНИЈА у sr.dic, а не јединствених "
                              "лема; иста лема се понавља за различите afiks-класе).",
        "hunspell_lemmas_total": len(hunspell_lemmas),
        "hunspell_rejected_by_reason": hunspell_rejected,
        "srlex_distinct_lemmas": len(srlex_lemmas),
        "srlex_parse_stats": srlex_index["stats"],
        "intersection_total": len(intersection),
        "auto_core_size": len(auto_core),
        "excluded_by_pos_size": len(excluded_by_pos),
        "hunspell_only_size": len(hunspell_only),
        "srlex_only_common_size": len(srlex_only_common),
        "core_pos_distribution_first_letter": core_pos,
        "excluded_pos_distribution_first_letter": excluded_pos,
        "known_problems_excluded": known_excluded,
        "known_problems_confirmed_common": known_confirmed_common,
        "known_problems_unresolved": known_unresolved,
        "known_problems_total": len(known_problems_report),
    }

    JSON_OUT.write_text(json.dumps({
        "description": "Укрштање Hunspell лема × srLex 1.3 (фаза 1 плана). "
                       "auto_core/excluded_by_pos/hunspell_only/srlex_only_common "
                       "НИСУ коначна лексикографска одлука — улаз су за фазу 3 "
                       "(адјудикација). Пуне листе (без узорковања) у "
                       "reports/srlex-cross-validation-full-lists-v1.json.",
        "stats": stats,
        "known_problems": known_problems_report,
        "auto_core_sample": sorted(auto_core)[:SAMPLE_LIMIT],
        "excluded_by_pos_sample": [
            {"lemma": l, "msd_prefixes": sorted(srlex_lemmas[l]["msd_prefixes"]),
             "upos": sorted(srlex_lemmas[l]["upos"]),
             "freq_sum": srlex_lemmas[l]["freq_sum"]}
            for l in excluded_ranked[:SAMPLE_LIMIT]
        ],
        "hunspell_only_review_sample": hunspell_only_ranked[:SAMPLE_LIMIT],
        "srlex_only_review_sample": [
            {"lemma": l, "msd_prefixes": sorted(srlex_lemmas[l]["msd_prefixes"]),
             "upos": sorted(srlex_lemmas[l]["upos"]),
             "common_freq_sum": srlex_lemmas[l]["common_freq_sum"]}
            for l in srlex_only_ranked[:SAMPLE_LIMIT]
        ],
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    FULL_OUT = REPORTS / "srlex-cross-validation-full-lists-v1.json"
    FULL_OUT.write_text(json.dumps({
        "description": "Пуне (неузорковане) листе из cross_validate_srlex.py. "
                       "Улаз за ручну/AI адјудикацију фазе 3, не коначна одлука.",
        "auto_core": sorted(auto_core),
        "excluded_by_pos": excluded_ranked,
        "hunspell_only": hunspell_only_ranked,
        "srlex_only_common": srlex_only_ranked,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Укрштање Hunspell × srLex 1.3 (фаза 1)",
        "",
        "Овај извештај НИЈЕ коначна лексикографска одлука. `auto_core` и "
        "review листе су приоритизован улаз за фазу 3 (масовна адјудикација) — "
        "в. извршни план у `~/.claude/plans/`.",
        "",
        "## Бројеви",
        "",
        f"- Hunspell леме (мала ћирилица, ≥2 слова, без cртице/симбола): "
        f"**{stats['hunspell_lemmas_total']:,}**",
        f"- различитих ћириличних лема добијених транслитерацијом srLex-а: "
        f"**{stats['srlex_distinct_lemmas']:,}** "
        f"(укупно srLex улаза: {stats['srlex_parse_stats']['total_entries']:,}, "
        f"нетранслитерабилно прескочено: "
        f"{stats['srlex_parse_stats']['skipped_untranslatable_lemma']:,})",
        f"- пресек Hunspell ∩ srLex: **{stats['intersection_total']:,}**",
        f"  - **auto_core** (srLex потврђује заједничко читање): "
        f"**{stats['auto_core_size']:,}** "
        f"({stats['auto_core_size'] / stats['hunspell_lemmas_total'] * 100:.1f}% "
        f"свих Hunspell лема)",
        f"  - **excluded_by_pos** (srLex каже само властито/скраћеница/резидуал): "
        f"**{stats['excluded_by_pos_size']:,}**",
        f"- **hunspell_only** (нема srLex сигнала): "
        f"**{stats['hunspell_only_size']:,}**",
        f"- **srlex_only_common** (кандидат за додавање, лиценца нерешена): "
        f"**{stats['srlex_only_common_size']:,}**",
        "",
        "## POS расподела (прво слово MSD категорије)",
        "",
        "N=именица, V=глагол, A=придев, R=прилог, P=заменица, M=број, "
        "S=предлог, C=везник, Q=речца, I=узвик, Y=скраћеница, X=резидуал, "
        "Z=интерпункција.",
        "",
        f"- auto_core: {json.dumps(core_pos, ensure_ascii=False)}",
        f"- excluded_by_pos: {json.dumps(excluded_pos, ensure_ascii=False)}",
        "",
        "## Познати проблеми из known-limitations.md — да ли се решавају аутоматски",
        "",
        f"Искључено (потврђено само властито/бренд): "
        f"**{known_excluded}/{len(known_problems_report)}** · "
        f"Потврђено као заједничка реч: "
        f"**{known_confirmed_common}/{len(known_problems_report)}** · "
        f"Нерешено (нема srLex улаза, нпр. извор из 2019. нема довољно "
        f"новијих позајмљеница): **{known_unresolved}/{len(known_problems_report)}**",
        "",
        "| лема | напомена | у Hunspell-у | у srLex-у | MSD | UPOS | пресуда |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in known_problems_report:
        lines.append(
            f"| {r['lemma']} | {r['note']} | {'да' if r['in_hunspell'] else 'не'} | "
            f"{'да' if r['in_srlex'] else 'не'} | "
            f"{', '.join(r['srlex_msd_prefixes']) or '—'} | "
            f"{', '.join(r['srlex_upos']) or '—'} | {r['verdict']} |"
        )
    lines += [
        "",
        f"## Узорак auto_core (првих {min(SAMPLE_LIMIT, len(auto_core))})",
        "",
        ", ".join(sorted(auto_core)[:SAMPLE_LIMIT]),
        "",
        f"## Узорак excluded_by_pos, рангирано по укупној фреквенцији "
        f"(првих {min(60, len(excluded_ranked))})",
        "",
    ]
    for l in excluded_ranked[:60]:
        b = srlex_lemmas[l]
        lines.append(f"- {l} — MSD: {', '.join(sorted(b['msd_prefixes']))}, "
                     f"UPOS: {', '.join(sorted(b['upos']))}, freq={b['freq_sum']:,}")
    lines += [
        "",
        f"## Узорак srlex_only_common, рангирано по заједничкој фреквенцији "
        f"(првих {min(60, len(srlex_only_ranked))})",
        "",
        "Кандидати за евентуално додавање — свака одлука захтева CC-BY-SA/MPL "
        "лиценцну процену пре уласка у играбилни лексикон (в. audit).",
        "",
    ]
    for l in srlex_only_ranked[:60]:
        b = srlex_lemmas[l]
        lines.append(f"- {l} — MSD: {', '.join(sorted(b['msd_prefixes']))}, "
                     f"UPOS: {', '.join(sorted(b['upos']))}, "
                     f"common_freq={b['common_freq_sum']:,}")
    lines += [
        "",
        f"## Узорак hunspell_only ({min(60, len(hunspell_only_ranked))} од "
        f"{len(hunspell_only_ranked):,}, азбучно)",
        "",
        ", ".join(hunspell_only_ranked[:60]),
        "",
        "## Ограничења овог пролаза",
        "",
        "- Транслитерација гајица→ћирилица за двосмислене двознаке (lj/nj/dž/dj) "
        "бира облик који постоји у Hunspell скупу ако постоји, иначе стандардно "
        "читање (в. `serbian_text.latin_to_cyrillic_candidates`); преостала "
        "двосмисленост није ручно проверена у овом пролазу.",
        "- `excluded_by_pos` није аутоматска пресуда за уклањање из лексикона — "
        "то је приоритизован улаз за фазу 3 адјудикације.",
        "- Пуне листе (без узорка) су у "
        "`reports/srlex-cross-validation-full-lists-v1.json`.",
        "",
    ]
    MD_OUT.write_text("\n".join(lines), encoding="utf-8")

    print(f"\nwrote {JSON_OUT.relative_to(ROOT)}")
    print(f"wrote {FULL_OUT.relative_to(ROOT)}")
    print(f"wrote {MD_OUT.relative_to(ROOT)}")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
