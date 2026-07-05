#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Емисија статусних JSON фајлова из изграђених артефаката лексикона.

Чита processed/ артефакте (излаз build_lexicon.py) и производи:

    data/lexicon/accepted-competition-v1.json
    data/lexicon/accepted-home-beta-v1.json
    data/lexicon/review-required-v1.json
    data/lexicon/rejected-v1.json
    data/lexicon/status-manifest-v1.json

уз проверу конзистентности скупова (competition ⊆ home_beta; review, vulgar и
rejected дисјунктни са прихваћеним скуповима).

Употреба:
    python3 scripts/classify_lexicon_status.py
"""
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEX = ROOT / "data" / "lexicon"
PROCESSED = LEX / "processed"

SAMPLE = 500


def read_gz(name):
    with gzip.open(PROCESSED / name, "rt", encoding="utf-8") as f:
        return [w for w in (line.strip() for line in f) if w]


def sample_of(words):
    s = sorted(words)
    return s[:: max(1, len(s) // SAMPLE)][:SAMPLE]


def main():
    manifest = json.loads((LEX / "manifest.json").read_text(encoding="utf-8"))
    stats = manifest["stats"]
    review_meta = json.loads((PROCESSED / "review-meta-v1.json").read_text(encoding="utf-8"))
    reject_samples = json.loads((PROCESSED / "reject-samples-v1.json").read_text(encoding="utf-8"))

    competition = set(read_gz("accepted-competition-v1.txt.gz"))
    home_beta = set(read_gz("accepted-home-beta-v1.txt.gz"))
    vulgar = set(read_gz("vulgar-flagged-v1.txt.gz"))
    review = set(read_gz("review-required-forms-v1.txt.gz"))

    # конзистентност
    problems = []
    if not competition <= home_beta:
        problems.append("competition није подскуп home_beta")
    for name, s in (("review", review), ("vulgar", vulgar)):
        if s & home_beta:
            problems.append(f"{name} се преклапа са прихваћеним скуповима")
    if problems:
        sys.exit("✗ " + "; ".join(problems))

    version = manifest["lexicon_version"]
    policy = manifest["policy_version"]

    def snapshot(fname, title, info, words, extra):
        doc = {
            "lexicon_version": version,
            "policy_version": policy,
            "set": title,
            "alphabet": "serbian-cyrillic",
            "entry_count": info["entries"],
            "full_list": info,
            "sample_words": sample_of(words),
            **extra,
        }
        (LEX / fname).write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                                 encoding="utf-8")

    snapshot("accepted-competition-v1.json", "accepted_competition",
             manifest["artifacts"]["competition"], competition, {
                 "authority": ("ЈЕДИНИ скуп који враћа VALID у competition режиму. "
                               "Конзервативан: хомографи без одлуке НИСУ овде."),
             })
    snapshot("accepted-home-beta-v1.json", "accepted_home_beta",
             manifest["artifacts"]["home_beta"], home_beta, {
                 "beta_notice": ("BETA скуп за породичну игру — НИЈЕ ауторитативан "
                                 "речник. Садржи competition скуп + облике хомографа "
                                 "који чекају лексикографску одлуку "
                                 f"({stats['home_beta_only']} облика)."),
             })

    review_doc = {
        "lexicon_version": version,
        "policy_version": policy,
        "set": "review_required",
        "description": ("Уноси који чекају лексикографску одлуку. НИКАД нису валидни у "
                        "competition режиму; 'homeAllowed': true значи да су облици леме "
                        "привремено играбилни САМО у home_beta režimu. Одлука се доноси "
                        "искључиво кроз overrides/homograph-decisions или removals."),
        "form_index_count": stats["review_required_forms"],
        "full_forms": manifest["artifacts"]["review_required_forms"],
        "sections": {
            "removed_or_confirmed_proper": {
                "description": "уклоњени топоними + PROPER_NOUN_CONFIRMED хомографи (цела парадигма ван игре)",
                "entry_count": len(review_meta["removed_or_proper"]),
                "entries": review_meta["removed_or_proper"],
            },
            "ambiguous_homographs_pending": {
                "description": ("хомографи без одлуке — облици играбилни само у home_beta; "
                                "детекција: мала лема + Titlecase близанац у извору"),
                "entry_count": len(review_meta["ambiguous_lemmas"]),
                "entries": review_meta["ambiguous_lemmas"],
            },
            "frequent_missing_words": {
                "description": "честе речи којих нема ни у једном скупу — кандидати за додавање",
                "entry_count": len(review_meta["frequent_missing"]),
                "entries": review_meta["frequent_missing"],
            },
        },
    }
    (LEX / "review-required-v1.json").write_text(
        json.dumps(review_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    rejected_doc = {
        "lexicon_version": version,
        "policy_version": policy,
        "set": "rejected",
        "description": ("Уноси трајно одбачени при изградњи — никад валидни. "
                        "Бројеви су на нивоу лема извора; узорци до 300 по разлогу."),
        "rejected_by_reason": stats["rejected_lemmas_by_reason"],
        "reason_codes": {
            "vlastito_ime_veliko_slovo": "TITLECASE_PROPER_NOUN",
            "nije_cirilica": "NON_CYRILLIC",
            "crtica_ili_simbol": "HYPHEN_OR_SYMBOL",
            "krace_od_2_slova": "TOO_SHORT_FORM",
            "prazan_zapis": "EMPTY_ENTRY",
        },
        "samples": reject_samples,
    }
    (LEX / "rejected-v1.json").write_text(
        json.dumps(rejected_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    status_manifest = {
        "lexicon_version": version,
        "policy_version": policy,
        "generated_by": "scripts/classify_lexicon_status.py",
        "rule_summary": {
            "accepted_competition": "једини скуп валидан у competition режиму",
            "accepted_home_beta": "валидан само у home режиму; експлицитно BETA, неауторитативан",
            "review_required": "није валидан ни у једном режиму (осим интерног аналитичког флега)",
            "rejected": "није валидан никад",
            "vulgar_flagged": "ортогонални флег: валидан само home + allow_vulgar=true",
        },
        "sets": {
            "accepted_competition": manifest["artifacts"]["competition"],
            "accepted_home_beta": manifest["artifacts"]["home_beta"],
            "home_beta_only_delta": manifest["artifacts"]["home_beta_only"],
            "review_required_forms": manifest["artifacts"]["review_required_forms"],
            "vulgar_flagged": manifest["artifacts"]["vulgar_flagged"],
        },
        "counts": {
            "hunspell_generated_forms_total": stats["hunspell_generated_forms_total"],
            "accepted_competition": stats["accepted_competition"],
            "accepted_home_beta": stats["accepted_home_beta"],
            "excluded_only_from_competition": stats["home_beta_only"],
            "review_required_forms": stats["review_required_forms"],
            "rejected_lemmas": sum(stats["rejected_lemmas_by_reason"].values()),
            "vulgar_flagged": stats["vulgar_flagged"],
            "ambiguous_lemmas_pending": stats["ambiguous_lemmas_pending"],
        },
        "homograph_decisions": stats["homograph_decisions"],
        "provenance": ("свака одлука је следљива: overrides/*.json (разлог, датум, извор, "
                       "аутор) + detectedBy поља у review-required-v1.json"),
    }
    (LEX / "status-manifest-v1.json").write_text(
        json.dumps(status_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print("✓ accepted-competition-v1.json, accepted-home-beta-v1.json,")
    print("  review-required-v1.json, rejected-v1.json, status-manifest-v1.json")
    for k, v in status_manifest["counts"].items():
        print(f"  {k}: {v:,}")


if __name__ == "__main__":
    main()
