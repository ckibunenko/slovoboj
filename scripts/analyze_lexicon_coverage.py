#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Анализа покривености и квалитета лексикона.

Излаз: reports/lexicon-coverage-and-quality.md и .json
Покривеност се мери lexicon-aware транслитерацијом референтне фреквенцијске
листе (OpenSubtitles sr_50k): токен је „покривен” ако бар један његов
ћирилични кандидат постоји у лексикону.
"""
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from serbian_text import (AZBUKA, is_cyrillic_word, latin_to_cyrillic_candidates,  # noqa: E402
                          to_canonical)

LEX = ROOT / "data" / "lexicon"
REPORTS = ROOT / "reports"
FOCUS_LETTERS = ["Љ", "Њ", "Џ", "Ђ", "Ћ", "Ж", "Ч", "Ш"]


def main():
    REPORTS.mkdir(exist_ok=True)
    stats = json.loads((LEX / "processed" / "build-stats-v1.json").read_text(encoding="utf-8"))
    manifest = json.loads((LEX / "manifest.json").read_text(encoding="utf-8"))

    with gzip.open(LEX / "processed" / "accepted-competition-v1.txt.gz",
                   "rt", encoding="utf-8") as f:
        lexicon = set(w for w in (l.strip() for l in f) if w)
    with gzip.open(LEX / "processed" / "vulgar-flagged-v1.txt.gz", "rt", encoding="utf-8") as f:
        vulgar = set(w for w in (l.strip() for l in f) if w)
    with gzip.open(LEX / "processed" / "review-required-forms-v1.txt.gz", "rt", encoding="utf-8") as f:
        review = set(w for w in (l.strip() for l in f) if w)

    # 7) дужине 2..15+
    lengths = Counter()
    letter_counts = Counter()
    for w in lexicon:
        lengths[min(len(w), 15)] += 1
        for L in set(w):
            letter_counts[L] += 1

    # 9) покривеност фреквентне листе + 10) топ изостављени
    tiers = {1000: [0, 0], 5000: [0, 0], 20000: [0, 0], 50000: [0, 0]}  # [покривено, укупно]
    weighted = [0, 0]  # [покривена маса, укупна маса]
    missing = []
    with open(LEX / "raw" / "opensubtitles-sr-50k-2018.txt", encoding="utf-8") as f:
        for rank, line in enumerate(f, 1):
            parts = line.split()
            if len(parts) != 2:
                continue
            token, cnt = parts[0], int(parts[1])
            if is_cyrillic_word(token):
                cands = [to_canonical(token)]  # листа местимично садржи и ћирилицу
            else:
                cands = [to_canonical(c) for c in latin_to_cyrillic_candidates(token)]
            covered = any(c in lexicon for c in cands)
            if len(token) >= 2 and cands:
                weighted[1] += cnt
                if covered:
                    weighted[0] += cnt
            for t in tiers:
                if rank <= t and len(token) >= 2 and cands:
                    tiers[t][1] += 1
                    if covered:
                        tiers[t][0] += 1
            if not covered and len(token) >= 2 and len(missing) < 200:
                if not cands:
                    reason = "садржи не-српске знакове (страно име/шум у титловима)"
                elif any(c in review for c in cands):
                    reason = "означено за ревизију (топоним или недостаје у извору)"
                elif any(c in vulgar for c in cands):
                    reason = "вулгаризам (подразумевано искључен)"
                else:
                    reason = "нема у извору (жаргон, крњи облик или страна реч)"
                missing.append({"rank": rank, "token": token, "reason": reason})

    # 11) потенцијално проблематичне укључене речи
    two_letter = sorted(w for w in lexicon if len(w) == 2)
    rev_doc = json.loads((LEX / "review-required-v1.json").read_text(encoding="utf-8"))
    amb = rev_doc["sections"]["ambiguous_homographs_pending"]["entries"]
    toponym_included = [e["word"] for e in amb if e["word"] in lexicon][:60]
    brandlike = [w for w in ("НОКИА", "САМСУНГ", "ТОЈОТА", "ФЕЈСБУК", "ГУГЛ", "ТВИТЕР")
                 if w in lexicon]

    report = {
        "lexicon_version": stats["lexicon_version"],
        "1_raw_entries": stats["raw_lemmas"],
        "2_normalized_accepted_lemmas": stats["accepted_lemmas"],
        "3_rejected_by_reason": stats["rejected_lemmas_by_reason"],
        "4_home_beta_only_entries": stats["home_beta_only"],
        "5_competition_entries": stats["accepted_competition"],
        "6_review_required": {
            "forms_in_index": stats["review_required_forms"],
            "frequent_missing_candidates": stats["review_frequent_missing"],
            "ambiguous_homograph_lemmas_pending": stats["ambiguous_lemmas_pending"],
        },
        "7_words_by_length": {("15+" if k == 15 else str(k)): lengths[k]
                              for k in sorted(lengths)},
        "8_words_containing_letter": {L: letter_counts[L] for L in FOCUS_LETTERS},
        "9_frequency_coverage": {
            **{f"top_{t}": {"covered": c, "total": n, "pct": round(100 * c / n, 2)}
               for t, (c, n) in tiers.items() if n},
            "token_weighted_pct": round(100 * weighted[0] / weighted[1], 2),
        },
        "10_top_missing_frequent_words": missing,
        "11_potentially_problematic_included": {
            "two_letter_words_count": len(two_letter),
            "two_letter_words": two_letter,
            "note": ("нерешени хомографи су у фази 3.5 искључени из competition; "
                     "узорак испод су они чији су ктетик/дељени облици ипак у competition"),
            "ambiguous_forms_still_in_competition_sample": toponym_included,
            "brand_like_loanwords_from_source": brandlike,
        },
        "vulgar_flagged": stats["vulgar_flagged"],
        "sources": [{"name": s["name"], "license": s["license"]} for s in manifest["sources"]],
    }
    (REPORTS / "lexicon-coverage-and-quality.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    md = ["# Извештај: покривеност и квалитет лексикона",
          "",
          f"Верзија: `{stats['lexicon_version']}` · датум изградње: 2026-07-04",
          "",
          "## Обим",
          f"- сирових лема у извору: **{stats['raw_lemmas']:,}**",
          f"- прихваћених лема после нормализације: **{stats['accepted_lemmas']:,}**",
          f"- одбачене леме по разлогу: " + ", ".join(
              f"{k}: {v:,}" for k, v in stats["rejected_lemmas_by_reason"].items()),
          f"- **accepted_competition: {stats['accepted_competition']:,} облика**",
          f"- accepted_home_beta: {stats['accepted_home_beta']:,} "
          f"(само-beta, нерешени хомографи: {stats['home_beta_only']:,})",
          f"- вулгарних облика (искључено, опциони флег): {stats['vulgar_flagged']}",
          f"- review_required облика у индексу: {stats['review_required_forms']}",
          f"- хомограф-лема без одлуке (парадигма само у home_beta): "
          f"{stats['ambiguous_lemmas_pending']:,}",
          "",
          "## Дужине речи",
          "| дужина | број речи |", "|---|---:|"]
    md += [f"| {'15+' if k == 15 else k} | {lengths[k]:,} |" for k in sorted(lengths)]
    md += ["", "## Речи које садрже специфична слова",
           "| слово | број речи |", "|---|---:|"]
    md += [f"| {L} | {letter_counts[L]:,} |" for L in FOCUS_LETTERS]
    md += ["", "## Покривеност референтне фреквенцијске листе (OpenSubtitles sr_50k)",
           "",
           "Токен је покривен ако бар један ћирилични кандидат постоји у лексикону.",
           "", "| ранг | покривено | укупно | % |", "|---|---:|---:|---:|"]
    md += [f"| топ {t:,} | {c:,} | {n:,} | {100 * c / n:.2f}% |"
           for t, (c, n) in tiers.items() if n]
    md += [f"", f"Пондерисано учесталошћу употребе: **{100 * weighted[0] / weighted[1]:.2f}%** "
           f"токенске масе је покривено.", "",
           "## Топ 200 изостављених честих речи (узорак са разлозима)",
           "", "| ранг | токен | разлог |", "|---|---|---|"]
    md += [f"| {m['rank']} | {m['token']} | {m['reason']} |" for m in missing[:60]]
    md += [f"", f"(комплетних 200 у JSON извештају)", "",
           "## Потенцијално проблематични укључени уноси (за ручни преглед)",
           "",
           f"- **двословне речи ({len(two_letter)})**: " + " ".join(two_letter),
           "",
           f"- **топоними малим словом који остају у v1** (узорак): " +
           ", ".join(toponym_included[:30]) + " …",
           f"- **брендови из извора третирани као позајмљенице**: " +
           ", ".join(brandlike),
           "",
           "## Ограничење методе",
           "",
           "Покривеност се мери према титловима (колоквијални регистар са шумом:",
           "страна имена, крњи облици, ијекавица) — 100% покривеност нити је могућа",
           "нити пожељна. Бројеви служе за поређење верзија лексикона, не као",
           "апсолутна оцена."]
    (REPORTS / "lexicon-coverage-and-quality.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"✓ reports/lexicon-coverage-and-quality.md + .json")
    print(f"  competition: {stats['accepted_competition']:,} | "
          f"покривеност топ 5.000: {100 * tiers[5000][0] / tiers[5000][1]:.2f}% | "
          f"пондерисано: {100 * weighted[0] / weighted[1]:.2f}%")


if __name__ == "__main__":
    main()
