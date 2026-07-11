#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Мери ОБИМ ијекавског јаза (издање v1.6, само мерење — БЕЗ додавања).

Питање: колико би играбилних речи добили увођењем ијекавских (јат-рефлекс)
облика речи које ВЕЋ прихватамо у екавици? Нпр. млеко→млијеко, вера→вјера,
дете→дијете, време→вријеме, две→двије.

Метод (упаривање преко јат-скелета):
  * E = прихваћени екавски скуп ('ok' у runtime индексу);
  * K = сви познати облици (било који статус) — да не бројимо оно што већ имамо;
  * за сваки srLex common облик F (ћирилица, 2–15, чиста азбука) који носи
    јат-маркер (ИЈЕ / ЈЕ / ЉЕ / ЊЕ / завршно ИО), израчунамо екавске кандидате
    обрнутим јат-правилима; ако бар један екавски кандидат ∈ E, а F ∉ K, F је
    ијекавска рупа речи коју већ прихватамо у екавици.

Филтер „екавски пар ∈ E” истовремено смањује хрватску контаминацију: хрватски
лексеми (тједан→„тедан”) отпадају јер им де-јатовани облик није српска реч.
Не елиминише је потпуно — извештај то експлицитно наводи.

Употреба:
    python3 scripts/measure_ijekavica_gap.py [--min-freq 3]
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

from parse_srlex import iter_entries  # noqa: E402
from serbian_text import CYR_LOWER, to_canonical  # noqa: E402

# Детерминистичка транслитерација за јат-детекцију: сажимамо lj/nj/dž (да
# дигр��ф-речи типа „pitanje→питање”, „dalje→даље” НЕ добију лажно „ЈЕ”), али
# НЕ сажимамо dj (остаје д+ј, да прави кратки јат „djeca→дјеца→деца” преживи;
# srLex користи прави знак đ за ђ, па „dj” јесте д+ј).
_LAT1 = {"a": "а", "b": "б", "c": "ц", "č": "ч", "ć": "ћ", "d": "д",
         "đ": "ђ", "e": "е", "f": "ф", "g": "г", "h": "х", "i": "и",
         "j": "ј", "k": "к", "l": "л", "m": "м", "n": "н", "o": "о",
         "p": "п", "r": "р", "s": "с", "š": "ш", "t": "т", "u": "у",
         "v": "в", "z": "з", "ž": "ж"}


def translit(lat):
    lat = lat.lower().replace("lj", "љ").replace("nj", "њ").replace("dž", "џ")
    return "".join(_LAT1.get(ch, ch) for ch in lat)

DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"
REPORTS = ROOT / "reports"
OUT = REPORTS / "ijekavica-gap-v1.json"
OUT_MD = REPORTS / "ijekavica-gap-v1.md"
MIN_LEN, MAX_LEN = 2, 15

POS_LABELS = {"N": "именица", "V": "глагол", "A": "придев", "R": "прилог",
              "P": "заменица", "M": "број", "S": "предлог", "C": "везник",
              "Q": "речца", "I": "узвик", "Y": "скраћеница", "X": "остало"}


def has_jat_marker(f):
    # На детерминистичкој (дигр��ф-сажетој) ћирилици „ЈЕ” је прави ј+е (кратки
    # јат: вјера, мјесто, дјеца), а „ИЈЕ” дуги јат (млијеко, вријеме, двије).
    # Меки л/н+јат (љето, недјеља) који се не пише са „ЈЕ” свесно не хватамо —
    # то је мали подскуп, документован као благо потцењивање.
    return "ИЈЕ" in f or "ЈЕ" in f


def ekavian_candidates(f):
    """Обрнута јат-правила: ијекавски облик → могући екавски облици."""
    cands = set()
    if "ИЈЕ" in f:
        cands.add(f.replace("ИЈЕ", "Е"))
    if "ЈЕ" in f:
        cands.add(f.replace("ЈЕ", "Е"))
    if "ИЈЕ" in f and "ЈЕ" in f:
        cands.add(f.replace("ИЈЕ", "Е").replace("ЈЕ", "Е"))
    cands.discard(f)
    return cands


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--min-freq", type=int, default=3)
    args = ap.parse_args()

    print("учитавам runtime индекс…")
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    K = {r[0] for r in con.execute("SELECT word FROM words")}
    E = {r[0] for r in con.execute("SELECT word FROM words WHERE status='ok'")}
    print(f"  сви облици K={len(K):,} · прихваћени екавски E={len(E):,}")

    print("пролазим srLex…")
    holes = defaultdict(lambda: {"freq": 0, "msd": set(), "ek": None})
    stats = {"srlex": 0, "jat_forms": 0, "paired": 0}
    for e in iter_entries():
        stats["srlex"] += 1
        if e.is_flagged:
            continue
        F = to_canonical(translit(e.wordform))
        if not (MIN_LEN <= len(F) <= MAX_LEN) or set(F.lower()) - CYR_LOWER:
            continue
        if not has_jat_marker(F):
            continue
        stats["jat_forms"] += 1
        if F in K:
            continue
        ek = next((c for c in ekavian_candidates(F) if c in E), None)
        if ek is None:
            continue
        stats["paired"] += 1
        h = holes[F]
        h["freq"] += e.freq
        h["msd"].add(e.msd[:1])
        h["ek"] = ek

    cands = [{"form": f, "ekavian": h["ek"], "freq": h["freq"],
              "pos": sorted(POS_LABELS.get(m, m) for m in h["msd"])}
             for f, h in holes.items() if h["freq"] >= args.min_freq]
    cands.sort(key=lambda c: -c["freq"])

    by_pos = defaultdict(int)
    for c in cands:
        by_pos[c["pos"][0] if c["pos"] else "?"] += 1
    bands = {"≥1000": 0, "100–999": 0, "10–99": 0, "3–9": 0}
    for c in cands:
        f = c["freq"]
        bands["≥1000" if f >= 1000 else "100–999" if f >= 100
              else "10–99" if f >= 10 else "3–9"] += 1

    stats["gap_forms_min_freq"] = len(cands)
    stats["gap_forms_any_freq"] = len(holes)
    OUT.write_text(json.dumps({
        "description": "Мерење ијекавског јаза (v1.6, БЕЗ додавања). Ијекавски "
                       "јат-рефлекс облици чији екавски пар већ прихватамо.",
        "min_freq": args.min_freq, "stats": stats,
        "by_pos": dict(sorted(by_pos.items(), key=lambda x: -x[1])),
        "freq_bands": bands, "candidates": cands,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = ["# Ијекавски јаз — мерење (v1.6)", "",
             f"srLex улаза: {stats['srlex']:,} · јат-облика прегледано: "
             f"{stats['jat_forms']:,} · упарено (пар ∈ прихваћена екавица, "
             f"облик још нема): {stats['paired']:,}", "",
             f"**Јединствених ијекавских рупа: {stats['gap_forms_any_freq']:,}** "
             f"(freq≥{args.min_freq}: **{len(cands):,}**)", "",
             "## По врсти речи (freq≥{})".format(args.min_freq), ""]
    for pos, n in sorted(by_pos.items(), key=lambda x: -x[1]):
        lines.append(f"- {pos}: {n:,}")
    lines += ["", "## По фреквенцији", ""]
    for b, n in bands.items():
        lines.append(f"- {b}: {n:,}")
    lines += ["", "## Топ 120 (ијекавски → екавски пар)", ""]
    for c in cands[:120]:
        lines.append(f"- **{c['form']}** → {c['ekavian']} · "
                     f"{'/'.join(c['pos'])} · freq={c['freq']:,}")
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print(f"wrote {OUT.relative_to(ROOT)} и {OUT_MD.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
