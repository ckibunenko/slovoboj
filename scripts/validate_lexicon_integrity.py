#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Валидација интегритета лексикона: снапшоти ↔ manifest ↔ runtime индекс.

Проверава:
  1. све канонске речи су велика српска ћирилица (сва слова из азбуке);
  2. нема празних речи, дупликата, речи краћих од 2 или дужих од 15 слова;
  3. нема размака, цртица, бројева, симбола ни мешаног писма;
  4. manifest хешеви одговарају стварним фајловима (артефакти + сирови извори);
  5. свака реч у индексу има дефинисан статус; скупови се не преклапају нелогично
     (competition ⊆ home; review/vulgar дисјунктни са главним скупом);
  6. runtime индекс враћа исто што и снапшот (пуно поређење бројева + узорак).

Излазни код 0 = све пролази.
"""
import gzip
import hashlib
import json
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from serbian_text import CYR_UPPER  # noqa: E402

LEX = ROOT / "data" / "lexicon"
errors = []


def err(msg):
    errors.append(msg)
    print(f"  ✗ {msg}")


def ok(msg):
    print(f"  ✓ {msg}")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_gz_words(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [w for w in (line.rstrip("\n") for line in f) if w != ""]


def main():
    manifest = json.loads((LEX / "manifest.json").read_text(encoding="utf-8"))

    print("1) Хешеви сирових извора")
    for src in manifest["sources"]:
        for fname, expected in src["files"].items():
            actual = sha256_file(LEX / "raw" / fname)
            if actual != expected:
                err(f"{fname}: хеш {actual[:16]}… ≠ документован {expected[:16]}…")
            else:
                ok(f"{fname}")

    print("2) Артефакти према manifest-у")
    words_by_artifact = {}
    for name, info in manifest["artifacts"].items():
        path = ROOT / info["path"]
        if not path.exists():
            err(f"{name}: недостаје {info['path']}")
            continue
        if sha256_file(path) != info["sha256_gzip"]:
            err(f"{name}: gzip хеш се не поклапа")
        words = read_gz_words(path)
        if len(words) != info["entries"]:
            err(f"{name}: {len(words)} редова, декларисано {info['entries']}")
        raw = "\n".join(words) + "\n"
        if hashlib.sha256(raw.encode("utf-8")).hexdigest() != info["sha256_uncompressed"]:
            err(f"{name}: хеш садржаја се не поклапа")
        words_by_artifact[name] = words
        ok(f"{name}: {len(words)} уноса, хешеви тачни")

    print("3) Квалитет канонских речи")
    for name, words in words_by_artifact.items():
        seen = set()
        bad_char = bad_len = dup = 0
        for w in words:
            if w in seen:
                dup += 1
            seen.add(w)
            if not w or not set(w) <= CYR_UPPER:
                bad_char += 1  # хвата и размак, цртицу, број, симбол, латиницу
            elif not 2 <= len(w) <= 15:
                bad_len += 1
        if bad_char:
            err(f"{name}: {bad_char} речи са недозвољеним знаковима")
        if bad_len:
            err(f"{name}: {bad_len} речи ван опсега 2–15 слова")
        if dup:
            err(f"{name}: {dup} дупликата")
        if not (bad_char or bad_len or dup):
            ok(f"{name}: чиста ћирилица, без дупликата, дужина 2–15")

    print("4) Логички односи скупова")
    comp = set(words_by_artifact.get("competition", []))
    home = set(words_by_artifact.get("home_beta", []))
    beta_only = set(words_by_artifact.get("home_beta_only", []))
    vulgar = set(words_by_artifact.get("vulgar_flagged", []))
    review = set(words_by_artifact.get("review_required_forms", []))
    if not comp <= home:
        err(f"competition није подскуп home_beta ({len(comp - home)} разлика)")
    else:
        ok("accepted_competition ⊆ accepted_home_beta")
    if beta_only != home - comp:
        err("home_beta_only делта се не поклапа са (home_beta − competition)")
    else:
        ok(f"home_beta_only делта тачна ({len(beta_only)} облика ван competition режима)")
    for nm, s in (("vulgar", vulgar), ("review", review)):
        inter = s & home
        if inter:
            err(f"{nm} се преклапа са прихваћеним скуповима ({len(inter)}: {sorted(inter)[:5]}…)")
        else:
            ok(f"{nm} дисјунктан са прихваћеним скуповима")
    if vulgar & review:
        err(f"vulgar и review се преклапају ({sorted(vulgar & review)[:5]}…)")
    else:
        ok("vulgar и review су дисјунктни")

    print("5) Runtime индекс ↔ снапшот")
    db = LEX / "processed" / "lexicon-v1.sqlite"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    n_ok = con.execute("SELECT COUNT(*) FROM words WHERE status='ok'").fetchone()[0]
    n_all = con.execute("SELECT COUNT(*) FROM words").fetchone()[0]
    n_null = con.execute("SELECT COUNT(*) FROM words WHERE status IS NULL").fetchone()[0]
    if n_ok != len(comp):
        err(f"индекс: {n_ok} 'ok' redova, снапшот {len(comp)}")
    else:
        ok(f"број 'ok' уноса се поклапа ({n_ok})")
    if n_null:
        err(f"{n_null} уноса без статуса")
    else:
        ok("сваки унос има дефинисан статус")
    expected_all = len(home | vulgar | review)
    if n_all != expected_all:
        err(f"индекс има {n_all} уноса, очекивано {expected_all}")
    else:
        ok(f"укупан број уноса се поклапа ({n_all})")
    rng = random.Random(20260704)
    sample = rng.sample(sorted(comp), min(3000, len(comp)))
    mismatch = sum(1 for w in sample if not con.execute(
        "SELECT 1 FROM words WHERE word=? AND status='ok'", (w,)).fetchone())
    sample_rv = rng.sample(sorted(review), min(300, len(review))) if review else []
    mismatch += sum(1 for w in sample_rv if not con.execute(
        "SELECT 1 FROM words WHERE word=? AND status='review'", (w,)).fetchone())
    if mismatch:
        err(f"{mismatch} узорака враћа другачији резултат из индекса него из снапшота")
    else:
        ok(f"узорак од {len(sample) + len(sample_rv)} речи: индекс == снапшот")

    print()
    if errors:
        print(f"✗ ИНТЕГРИТЕТ НАРУШЕН: {len(errors)} грешака")
        sys.exit(1)
    print("✓ Интегритет лексикона потврђен у целости")
    sys.exit(0)


if __name__ == "__main__":
    main()
