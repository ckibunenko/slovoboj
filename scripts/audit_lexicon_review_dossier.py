#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Обједињени dossier за ручно чишћење речника.

Ово није аутоматско брисање речи. Скрипта спаја постојеће ревизорске сигнале
и контролисану AI симулацију у један приоритетни документ који човек може да
провери пре измена у data/lexicon/overrides/*.json.
"""
import argparse
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from ai_player import MediumAI, normalize_difficulty  # noqa: E402
from game import Game, SqliteWordStatus  # noqa: E402
from game_engine import MoveError  # noqa: E402
from serbian_text import CYR_UPPER  # noqa: E402

DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"
REPORTS = ROOT / "reports"
OUT_JSON = REPORTS / "lexicon-review-dossier-v1.json"
OUT_MD = REPORTS / "lexicon-review-dossier-v1.md"
SEED = 20260707
SIGNAL_LIMIT = 8
ITEM_LIMIT = 2500

RECOMMENDATION_ORDER = {
    "already_review": 0,
    "remove_or_keep_blocked": 1,
    "manual_review_high": 2,
    "manual_review": 3,
    "consider_add_missing": 4,
    "likely_keep_monitor": 5,
}


def is_cyrillic_word(word):
    return bool(word) and set(word) <= CYR_UPPER


def new_record(word):
    return {
        "word": word,
        "length": len(word),
        "status": None,
        "reviewScore": 0,
        "tags": [],
        "signalCounts": {},
        "signals": [],
        "simulation": {
            "playCount": 0,
            "maxScore": 0,
            "totalScore": 0,
            "modes": [],
            "difficulties": [],
        },
    }


def add_signal(records, word, tag, weight, evidence=None):
    if not is_cyrillic_word(word):
        return None
    record = records.setdefault(word, new_record(word))
    record["reviewScore"] += weight
    counts = Counter(record["signalCounts"])
    counts[tag] += 1
    record["signalCounts"] = dict(counts)
    if tag not in record["tags"]:
        record["tags"].append(tag)
    if evidence and len(record["signals"]) < SIGNAL_LIMIT:
        item = {"tag": tag, **evidence}
        record["signals"].append(item)
    return record


def load_statuses(words):
    if not words:
        return {}
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    out = {}
    for word in sorted(words):
        row = con.execute("SELECT status FROM words WHERE word = ?", (word,)).fetchone()
        out[word] = row[0] if row else None
    return out


def load_json(path):
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def add_short_word_signals(records):
    path = REPORTS / "short-word-audit.json"
    doc = load_json(path)
    if not doc:
        return {"loaded": False, "items": 0}
    weights = {
        "already_marked_review": 100,
        "urgent_playtest": 95,
        "home_beta_review": 75,
        "two_letter_review": 65,
        "three_letter_review": 45,
        "likely_keep_seed": 5,
    }
    for item in doc.get("items", []):
        priority = item.get("priority", "short_word")
        add_signal(records, item["word"], priority, weights.get(priority, 35), {
            "source": "short-word-audit",
            "status": item.get("status"),
            "reason": item.get("reason"),
            "lemmas": item.get("source_lemmas", [])[:5],
        })
    return {"loaded": True, "items": len(doc.get("items", []))}


def add_length4_signals(records):
    path = REPORTS / "length4-classification-v1.json"
    doc = load_json(path)
    if not doc:
        return {"loaded": False, "items": 0, "skippedNonCyrillic": 0}
    added = 0
    skipped = 0
    for item in doc.get("items", []):
        word = item.get("word", "")
        if not is_cyrillic_word(word):
            skipped += 1
            continue
        decision = item.get("decision")
        category = item.get("category", "")
        if decision == "remove":
            tag, weight = "length4_remove_candidate", 90
        elif "no_frequency" in category:
            tag, weight = "length4_no_frequency", 55
        elif "unresolved" in category:
            tag, weight = "length4_unresolved", 65
        else:
            continue
        add_signal(records, word, tag, weight, {
            "source": "length4-classification",
            "decision": decision,
            "category": category,
            "gloss": item.get("gloss"),
            "confidence": item.get("confidence"),
        })
        added += 1
    return {"loaded": True, "items": added, "skippedNonCyrillic": skipped}


def add_review_meta_signals(records):
    path = ROOT / "data" / "lexicon" / "processed" / "review-meta-v1.json"
    doc = load_json(path)
    if not doc:
        return {"loaded": False}
    counts = defaultdict(int)
    for item in doc.get("removed_or_proper", []):
        word = item.get("word") or item.get("lemma")
        if not word:
            continue
        add_signal(records, word, "already_removed_or_proper", 100, {
            "source": "review-meta",
            "reason": item.get("reason") or item.get("classification"),
            "detectedBy": item.get("detectedBy"),
        })
        counts["removed_or_proper"] += 1

    for item in doc.get("ambiguous_lemmas", [])[:500]:
        word = item.get("word") or item.get("lemma")
        if not word:
            continue
        add_signal(records, word, "ambiguous_homograph_pending", 70, {
            "source": "review-meta",
            "detectedBy": item.get("detectedBy"),
            "homeAllowed": item.get("homeAllowed"),
        })
        counts["ambiguous_lemmas"] += 1

    for item in doc.get("frequent_missing", [])[:500]:
        word = item.get("word") or item.get("lemma")
        if not word:
            continue
        add_signal(records, word, "frequent_missing", 60, {
            "source": "review-meta",
            "rank": item.get("rank"),
            "count": item.get("count"),
        })
        counts["frequent_missing"] += 1
    return {"loaded": True, **dict(counts)}


def parse_csv(value):
    if value == "all":
        return ["easy", "normal", "hard", "expert"]
    return [v.strip() for v in value.split(",") if v.strip()]


def iter_profiles(modes, difficulties):
    for mode in modes:
        game_mode = "home" if mode in ("home", "beta") else "standard"
        ai_mode = "home" if mode in ("home", "beta") else "standard"
        for difficulty in difficulties:
            yield mode, game_mode, ai_mode, normalize_difficulty(difficulty)


def play_ai_sample(records, game, ai, mode_name, difficulty, max_turns):
    turns = 0
    while not game.over and turns < max_turns:
        turns += 1
        choice = ai.choose(game)
        if choice["action"] == "move":
            result = choice["result"]
            for word, score in result.words:
                record = add_signal(records, word, "ai_played_word", 20, {
                    "source": "ai-simulation",
                    "mode": mode_name,
                    "difficulty": difficulty,
                    "score": score,
                })
                if record:
                    sim = record["simulation"]
                    sim["playCount"] += 1
                    sim["maxScore"] = max(sim["maxScore"], score)
                    sim["totalScore"] += score
                    if mode_name not in sim["modes"]:
                        sim["modes"].append(mode_name)
                    if difficulty not in sim["difficulties"]:
                        sim["difficulties"].append(difficulty)
                    if score >= 35:
                        add_signal(records, word, "ai_high_score_word", 35, {
                            "source": "ai-simulation",
                            "mode": mode_name,
                            "difficulty": difficulty,
                            "score": score,
                        })
            try:
                game.play_move(choice["placements"])
            except MoveError:
                break
        elif choice["action"] == "exchange":
            try:
                game.exchange(choice["tiles"])
            except MoveError:
                game.pass_turn()
        else:
            game.pass_turn()
    return turns


def add_simulation_signals(records, args):
    if args.games <= 0 or args.max_turns <= 0:
        return {"enabled": False, "games": 0, "turns": 0}
    ws = SqliteWordStatus()
    modes = parse_csv(args.mode)
    difficulties = parse_csv(args.difficulty)
    total_turns = 0
    games_played = 0
    for profile_index, (mode_name, game_mode, ai_mode, difficulty) in enumerate(
            iter_profiles(modes, difficulties)):
        for game_index in range(args.games):
            seed = SEED + profile_index * 1000 + game_index
            game = Game(2, seed=seed, mode=game_mode, word_status=ws)
            ai = MediumAI(ws, mode=ai_mode, seed=seed + 17, difficulty=difficulty)
            total_turns += play_ai_sample(records, game, ai, mode_name,
                                          difficulty, args.max_turns)
            games_played += 1
    return {
        "enabled": True,
        "games": games_played,
        "turns": total_turns,
        "modes": modes,
        "difficulties": difficulties,
        "maxTurnsPerGame": args.max_turns,
    }


def recommendation_for(record):
    tags = set(record["tags"])
    status = record.get("status")
    if tags & {"already_marked_review", "already_removed_or_proper"}:
        return "already_review"
    if tags & {"length4_remove_candidate"}:
        return "remove_or_keep_blocked"
    if tags & {"urgent_playtest", "ambiguous_homograph_pending",
               "home_beta_review", "length4_unresolved"}:
        return "manual_review_high"
    if "frequent_missing" in tags:
        return "consider_add_missing"
    if tags & {"two_letter_review", "three_letter_review", "length4_no_frequency",
               "ai_high_score_word"}:
        return "manual_review"
    if status == "home_only":
        return "manual_review"
    return "likely_keep_monitor"


def finalize_records(records):
    statuses = load_statuses(records.keys())
    items = []
    for word, record in records.items():
        sim = record["simulation"]
        if sim["playCount"]:
            sim["avgScore"] = round(sim["totalScore"] / sim["playCount"], 2)
        else:
            sim["avgScore"] = 0
        record["status"] = statuses.get(word)
        record["tags"].sort()
        recommendation = recommendation_for(record)
        record["recommendation"] = recommendation
        items.append(record)
    items.sort(key=lambda item: (
        RECOMMENDATION_ORDER.get(item["recommendation"], 99),
        -item["reviewScore"],
        item["length"],
        item["word"],
    ))
    return items[:ITEM_LIMIT]


def build_report(args):
    records = {}
    sources = {
        "shortWords": add_short_word_signals(records),
        "length4": add_length4_signals(records),
        "reviewMeta": add_review_meta_signals(records),
        "simulation": add_simulation_signals(records, args),
    }
    items = finalize_records(records)
    counts = Counter()
    for item in items:
        counts[f"recommendation:{item['recommendation']}"] += 1
        counts[f"status:{item['status'] or 'missing'}"] += 1
        for tag in item["tags"]:
            counts[f"tag:{tag}"] += 1
    return {
        "version": 1,
        "description": (
            "Prioritetni dossier za ručno čišćenje rečnika. Izveštaj daje "
            "signale i preporuke, ali ne menja rečnik automatski."
        ),
        "policy": (
            "Konačne odluke treba unositi kroz data/lexicon/overrides/*.json "
            "sa razlogom, datumom, izvorom i autorom."
        ),
        "seed": SEED,
        "parameters": {
            "games": args.games,
            "maxTurns": args.max_turns,
            "mode": args.mode,
            "difficulty": args.difficulty,
        },
        "sources": sources,
        "counts": dict(sorted(counts.items())),
        "items": items,
    }


def render_markdown(report):
    lines = [
        "# Lexicon review dossier v1",
        "",
        "Ovo je radna lista za čišćenje rečnika, ne automatska odluka.",
        "AI simulacija je korisna kao signal šta će igra često izbaciti, ali "
        "validnost se potvrđuje ručnom proverom i override zapisom.",
        "",
        "## Parametri",
        "",
        f"- seed: {report['seed']}",
        f"- simulacije: {report['parameters']['games']} partija po profilu",
        f"- max poteza: {report['parameters']['maxTurns']}",
        f"- režimi: {report['parameters']['mode']}",
        f"- težine: {report['parameters']['difficulty']}",
        "",
        "## Brojevi",
        "",
    ]
    for key, value in report["counts"].items():
        if key.startswith("recommendation:"):
            lines.append(f"- {key.removeprefix('recommendation:')}: {value}")
    lines.extend(["", "## Preporučeni tok rada", ""])
    lines.extend([
        "1. Prvo pregledati `manual_review_high` i `remove_or_keep_blocked`.",
        "2. Za svaku potvrđenu odluku dodati override sa izvorom i razlogom.",
        "3. Posle izmene pokrenuti build leksikona i manual quality gate.",
        "4. AI simulaciju povećavati tek kada je statički pregled stabilan.",
        "",
    ])
    grouped = defaultdict(list)
    for item in report["items"]:
        grouped[item["recommendation"]].append(item)

    for recommendation in sorted(grouped, key=lambda k: RECOMMENDATION_ORDER.get(k, 99)):
        group = grouped[recommendation]
        lines.append(f"## {recommendation} ({len(group)})")
        lines.append("")
        for item in group[:120]:
            sim = item["simulation"]
            details = [
                f"status={item['status'] or 'missing'}",
                f"score={item['reviewScore']}",
                f"tags={','.join(item['tags'])}",
            ]
            if sim["playCount"]:
                details.append(
                    f"ai={sim['playCount']}x avg={sim['avgScore']} max={sim['maxScore']}"
                )
            lines.append(f"- {item['word']} · " + " · ".join(details))
        if len(group) > 120:
            lines.append(f"- ... još {len(group) - 120} u JSON izveštaju")
        lines.append("")
    return "\n".join(lines)


def parse_args(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--games", type=int, default=1)
    parser.add_argument("--max-turns", type=int, default=18)
    parser.add_argument("--mode", default="standard,home",
                        help="CSV režima, npr. standard,home")
    parser.add_argument("--difficulty", default="normal,expert",
                        help="CSV težina ili all")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv or sys.argv[1:])
    REPORTS.mkdir(parents=True, exist_ok=True)
    report = build_report(args)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    OUT_MD.write_text(render_markdown(report), encoding="utf-8")
    print(f"wrote {OUT_JSON.relative_to(ROOT)}")
    print(f"wrote {OUT_MD.relative_to(ROOT)}")
    print(json.dumps(report["counts"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
