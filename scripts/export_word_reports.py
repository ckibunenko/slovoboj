#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Извоз играчких пријава речи („пријави реч") у ревизиону листу.

Чита word_reports из Turso базе (ако су постављени TURSO_DATABASE_URL и
TURSO_AUTH_TOKEN) или из локалне online sqlite базе, агрегира по (реч, врста),
додаје тренутни статус у свим доступним лексикон базама и фреквенцијски
сигнал и предлог одлуке, па пише reports/word-reports-review-v1.json и
читљиву листу reports/word-reports-review-v1.md (за недељни преглед).

Одлуке се потом примењују кроз постојеће overrides:
  - wrongly_rejected → data/lexicon/overrides/additions-v1.json
  - wrongly_accepted → data/lexicon/overrides/removals-v1.json
па се покреће rebuild (build_lexicon.py → build_lookup_index.py →
classify_lexicon_status.py).

Употреба:
    python3 scripts/export_word_reports.py
"""
import json
import os
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from classify_short_words import freq_lookup, load_frequency  # noqa: E402
from turso_http import TursoConnection, TursoHTTPError  # noqa: E402

REPORTS = ROOT / "reports"
OUT = REPORTS / "word-reports-review-v1.json"
OUT_MD = REPORTS / "word-reports-review-v1.md"
LOCAL_DIR = Path(os.environ.get("RECMEC_LOCAL_DIR", ROOT / ".local"))
ONLINE_DB = Path(os.environ.get(
    "RECMEC_ONLINE_DB", LOCAL_DIR / "online" / "recmec-online.sqlite"))
LEXICON_DBS = {
    "main": ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite",
    "standard": Path(os.environ.get(
        "RECMEC_LOCAL_REFERENCE_LEXICON_DB",
        LOCAL_DIR / "lexicon" / "local-reference-filtered-v1" / "lexicon.sqlite")),
    "pravi": Path(os.environ.get(
        "RECMEC_PRAVI_RECNIK_DB",
        LOCAL_DIR / "lexicon" / "pravi-recnik" / "lexicon.sqlite")),
}


def open_reports_connection():
    turso_url = os.environ.get("TURSO_DATABASE_URL", "").strip()
    turso_token = os.environ.get("TURSO_AUTH_TOKEN", "").strip()
    if turso_url and turso_token:
        return TursoConnection(turso_url, turso_token), f"turso:{turso_url}"
    if not ONLINE_DB.exists():
        sys.exit(f"нема извора пријава: нису постављени TURSO_* env, "
                 f"а не постоји ни {ONLINE_DB}")
    return (sqlite3.connect(f"file:{ONLINE_DB}?mode=ro", uri=True),
            str(ONLINE_DB))


def fetch_reports(con):
    try:
        cursor = con.execute(
            "SELECT word, kind, lexicon_mode, player_name, note, created_at "
            "FROM word_reports ORDER BY created_at")
    except (sqlite3.OperationalError, TursoHTTPError) as err:
        sys.exit(f"нема word_reports табеле у извору: {err}")
    out = []
    while True:
        row = cursor.fetchone()
        if row is None:
            break
        out.append(row)
    return out


def lexicon_statuses(word):
    statuses = {}
    for name, path in LEXICON_DBS.items():
        if not path.exists():
            continue
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            row = con.execute(
                "SELECT status FROM words WHERE word = ?", (word,)).fetchone()
            statuses[name] = row[0] if row else None
        finally:
            con.close()
    return statuses


def suggest(kind, status, reports, freq_count):
    """Предлог одлуке за једну пријављену реч; коначну одлуку доноси човек.

    status је тренутни статус у главном лексикону (ok/review/vulgar/None).
    Враћа (ознака, образложење); ознаке су стабилне да би листа могла да се
    групише: ADD, UNBLOCK, BLOCK, CHECK, DONE, KEEP.
    """
    frequent = bool(freq_count)
    repeated = reports >= 2
    if kind == "wrongly_rejected":
        if status == "ok":
            return "DONE", "реч већ игра"
        if status == "vulgar":
            return "KEEP", "означена као вулгарна; не игра у такмичарском режиму"
        if status == "review":
            if frequent or repeated:
                return "UNBLOCK", "блокирана, а има сигнал да је општа реч"
            return "CHECK", "блокирана; нема сигнала осим ове пријаве"
        if frequent:
            return "ADD", "нема је у речнику, а честа је у корпусу"
        return "CHECK", "нема је у речнику ни у корпусу"
    if status != "ok":
        return "DONE", "реч већ не игра"
    if repeated and not frequent:
        return "BLOCK", "више пријава, а нема је у корпусу"
    return "CHECK", "игра; проверити значење и порекло"


SUGGESTION_TITLES = [
    ("ADD", "Додати"), ("UNBLOCK", "Скинути блокаду"), ("BLOCK", "Блокирати"),
    ("CHECK", "Проверити ручно"), ("KEEP", "Остаје ван речника"),
    ("DONE", "Већ решено"),
]


def render_markdown(items, source, raw_reports):
    lines = ["# Пријаве речи — преглед", "",
             f"Извор: {source} · {raw_reports} пријава · {len(items)} речи", ""]
    for label, title in SUGGESTION_TITLES:
        group = [i for i in items if i["suggestion"] == label]
        if not group:
            continue
        lines += [f"## {title} ({len(group)})", ""]
        for i in group:
            kind = ("одбијена" if i["kind"] == "wrongly_rejected" else "прихваћена")
            freq = (f"{i['freq_count']} пута у корпусу" if i["freq_count"]
                    else "нема је у корпусу")
            lines.append(f"- **{i['word']}** ({kind}, пријава: {i['reports']}, "
                         f"{freq}) — {i['suggestion_reason']}")
        lines.append("")
    return "\n".join(lines)


def main():
    REPORTS.mkdir(parents=True, exist_ok=True)
    con, source = open_reports_connection()
    rows = fetch_reports(con)
    freq = load_frequency()

    grouped = defaultdict(lambda: {"count": 0, "modes": set(), "players": set(),
                                   "notes": [], "last_reported": 0.0})
    for word, kind, lexicon_mode, player_name, note, created_at in rows:
        g = grouped[(word, kind)]
        g["count"] += 1
        if lexicon_mode:
            g["modes"].add(lexicon_mode)
        if player_name:
            g["players"].add(player_name)
        if note:
            g["notes"].append(note)
        g["last_reported"] = max(g["last_reported"], float(created_at or 0))

    items = []
    for (word, kind), g in sorted(grouped.items(),
                                  key=lambda kv: (-kv[1]["count"], kv[0])):
        count, rank = freq_lookup(word, freq)
        statuses = lexicon_statuses(word)
        label, reason = suggest(kind, statuses.get("main"), g["count"], count)
        items.append({
            "word": word,
            "kind": kind,
            "reports": g["count"],
            "modes": sorted(g["modes"]),
            "players": sorted(g["players"]),
            "notes": g["notes"][:10],
            "last_reported": g["last_reported"],
            "lexicon_status": statuses,
            "freq_count": count,
            "freq_rank": rank,
            "suggestion": label,
            "suggestion_reason": reason,
        })

    OUT.write_text(json.dumps({
        "description": "Агрегиране играчке пријаве речи. Одлуке применити кроз "
                       "overrides (additions/removals) па покренути rebuild.",
        "source": source,
        "raw_reports": len(rows),
        "count": len(items),
        "items": items,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_MD.write_text(render_markdown(items, source, len(rows)), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} "
          f"({len(items)} речи из {len(rows)} пријава, извор: {source})")


if __name__ == "__main__":
    main()
