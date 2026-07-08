#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the local-only "Прави речник" profile from a private Matica PDF.

The generated artifacts intentionally live under .local/ and are not meant for
commit or redistribution. The PDF is used as the authority signal: extracted
dictionary headwords are accepted, and Hunspell-generated forms are accepted
when their source lemma is one of those headwords.
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_lexicon import (MIN_LEN, RAW, load_short_word_decisions, parse_aff,  # noqa: E402
                           to_canonical, write_gz_sorted)

PROFILE_ID = "pravi-recnik"
PROFILE_LABEL = "Прави речник"
OUT_ROOT = ROOT / ".local" / "lexicon" / PROFILE_ID
DEFAULT_PDF = Path(
    "/Users/aleksandar/Downloads/"
    "Мирослав Николић (ed.) - Речник српскога језика "
    "(Rečnik srpskoga jezika)-Матица српска (2011).pdf"
)

SERBIAN_LOWER = set("абвгдђежзијклљмнњопрстћуфхцчџш")
SERBIAN_UPPER = set("АБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШ")
SERBIAN = SERBIAN_LOWER | SERBIAN_UPPER
ENTRY_POS = {
    "м", "ж", "с", "мн", "прил", "предл", "везн", "речца", "узв", "узвик",
    "зам", "бр", "лат", "грч", "тур", "фр", "енгл", "нем", "итал",
    "свр", "несвр", "прел", "непрел", "повр", "безл", "евр", "неевр",
}
CYR_TOKEN_RE = re.compile(r"[А-Яа-яЉЊЏЂЋЈљњџђћјѝЍйЙёЁ]{2,}")
SUFFIX_RE = re.compile(r"^-[А-Яа-яЉЊЏЂЋЈљњџђћјѝЍйЙёЁ]+[,.]?$")
HEAD = r"[А-Яа-яЉЊЏЂЋЈљњџђћјѝЍйЙёЁ][А-Яа-яЉЊЏЂЋЈљњџђћјѝЍйЙёЁ()]{1,}"
POS_ALT = (
    r"(?:м|ж|с|прил\.?|предл\.?|везн\.?|речца|узв\.?|узвик|зам\.?|бр\.?|"
    r"свр\.?|несвр\.?|прел\.?|непрел\.?|повр\.?|безл\.?|евр\.?|неевр\.?)"
)
LAYOUT_ENTRY_RE = re.compile(
    rf"(?<![А-Яа-яЉЊЏЂЋЈљњџђћјѝЍйЙёЁ])"
    rf"(?P<head>{HEAD}(?:(?:\s+и\s+|,\s*){HEAD}){{0,4}})"
    rf",?(?:\s+\([^)]{{1,24}}\))?"
    rf"(?P<suffixes>(?:\s*,?\s*-[^\s,.;:()]+[,.]?){{0,8}})"
    rf"\s+{POS_ALT}\b"
)
PAREN_ENTRY_RE = re.compile(
    rf"\((?P<head>{HEAD})(?P<suffixes>(?:\s*,\s*-[^),.;:]+[,.]?){{0,6}})\)"
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_ocr_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = text.replace("\u00ad", "")
    text = text.replace("ѝ", "и").replace("Ѝ", "И")
    text = text.replace("й", "и").replace("Й", "И")
    text = text.replace("ё", "е").replace("Ё", "Е")
    text = "".join(
        ch for ch in unicodedata.normalize("NFD", text)
        if unicodedata.category(ch) != "Mn"
    )
    return unicodedata.normalize("NFC", text)


def simple_token(text: str) -> str:
    text = normalize_ocr_text(text).strip()
    text = text.strip(".,;:!?\"'„”’“[]{}")
    return text


def pos_marker(text: str) -> bool:
    token = simple_token(text).lower().strip("()")
    return token in ENTRY_POS


def clean_headword_token(text: str) -> list[str]:
    token = simple_token(text)
    if not token or token.startswith("-") or token.endswith("-"):
        return []
    token = token.strip("()")
    if not token:
        return []
    # Scrabble-style game words exclude proper nouns and abbreviations. In the
    # Matica PDF those entries normally start with a capital letter, e.g. Адам.
    if token[0] in SERBIAN_UPPER:
        return []
    expanded = []
    m = re.fullmatch(r"(.+)\(([^)]+)\)", token)
    if m:
        base, optional = m.group(1), m.group(2)
        expanded.extend([base, base + optional])
    else:
        expanded.append(token)
    out = []
    for value in expanded:
        if not CYR_TOKEN_RE.fullmatch(value):
            continue
        if not set(value) <= SERBIAN:
            continue
        out.append(to_canonical(value))
    return out


def clean_suffix_token(text: str) -> Optional[str]:
    token = simple_token(text)
    if not token.startswith("-"):
        return None
    token = token[1:].strip(".,;:!?()[]{}")
    token = normalize_ocr_text(token).lower()
    if not token or not CYR_TOKEN_RE.fullmatch(token):
        return None
    if not set(token) <= SERBIAN_LOWER:
        return None
    return token


def join_suffix_form(headword: str, suffix: str) -> Optional[str]:
    base = headword.lower()
    if len(base) < MIN_LEN or not suffix:
        return None

    best = None
    best_key = None
    max_drop = min(5, len(base) - 1)
    for drop in range(max_drop + 1):
        stem = base[:-drop] if drop else base
        if not stem:
            continue
        overlap = 0
        for n in range(min(len(stem), len(suffix)), 0, -1):
            if stem.endswith(suffix[:n]):
                overlap = n
                break
        value = stem + suffix[overlap:]
        if len(value) < MIN_LEN or not set(value) <= SERBIAN_LOWER:
            continue
        if overlap == 0:
            vowel_fix = int(
                drop == 1 and base[-1:] in "аеёиоуи" and suffix[:1] in "аеёиоуи"
            )
        else:
            vowel_fix = 0
        key = (overlap, vowel_fix, -drop, -len(value))
        if best is None or key > best_key:
            best = value
            best_key = key
    return to_canonical(best) if best else None


def derive_suffix_forms(headwords: set[str], suffixes: set[str]) -> set[str]:
    out = set()
    for headword in headwords:
        for suffix in suffixes:
            form = join_suffix_form(headword, suffix)
            if form:
                out.add(form)
    return out


def word_line_key(word: dict) -> int:
    return int(round(float(word["top"]) / 3.0))


def iter_column_lines(words: list[dict]):
    lines = defaultdict(list)
    for word in words:
        if float(word.get("top", 0)) < 58 or float(word.get("top", 0)) > 790:
            continue
        lines[word_line_key(word)].append(word)
    for key in sorted(lines):
        line = sorted(lines[key], key=lambda w: float(w["x0"]))
        left = [w for w in line if float(w["x0"]) < 290]
        right = [w for w in line if float(w["x0"]) >= 290]
        if left:
            yield left, 48, 145
        if right:
            yield right, 300, 390


def extract_from_segment(segment: list[dict], min_x: float, max_x: float) -> tuple[set[str], set[str], str]:
    if not segment:
        return set(), set(), "empty"
    first = segment[0]
    x0 = float(first["x0"])
    if x0 < min_x or x0 > max_x:
        return set(), set(), "not_column_start"
    first_text = simple_token(first["text"])
    if not first_text or first_text[:1].isdigit() or first_text.startswith("-"):
        return set(), set(), "bad_start"

    nearby = segment[:8]
    trigger = first["text"].endswith(",") or first["text"].endswith("-")
    trigger = trigger or any(pos_marker(w["text"]) or SUFFIX_RE.fullmatch(simple_token(w["text"]))
                             for w in nearby[1:5])
    if not trigger:
        return set(), set(), "no_entry_marker"

    headwords = set()
    suffixes = set()
    for word in nearby:
        token = simple_token(word["text"])
        low = token.lower().strip("()")
        if low == "и":
            continue
        if pos_marker(token) or token[:1].isdigit():
            break
        suffix = clean_suffix_token(token)
        if suffix:
            suffixes.add(suffix)
            continue
        cleaned = clean_headword_token(token)
        if not cleaned and headwords:
            break
        headwords.update(cleaned)
    forms = derive_suffix_forms(headwords, suffixes)
    return headwords, forms, "ok" if headwords else "no_clean_headword"


def extract_headwords_with_pdfplumber(pdf_path: Path, max_pages: Optional[int] = None) -> dict:
    try:
        import pdfplumber
    except ImportError as exc:
        raise SystemExit(
            "build_pravi_recnik.py needs pdfplumber for structured PDF extraction. "
            "Run it with the bundled Codex Python or install pdfplumber."
        ) from exc

    headwords = set()
    explicit_forms = set()
    rejected = Counter()
    examples = defaultdict(list)
    pages_read = 0
    with pdfplumber.open(str(pdf_path)) as pdf:
        total = len(pdf.pages) if max_pages is None else min(max_pages, len(pdf.pages))
        for page in pdf.pages[:total]:
            pages_read += 1
            words = page.extract_words(
                extra_attrs=["fontname", "size"],
                keep_blank_chars=False,
                use_text_flow=False,
            )
            for segment, min_x, max_x in iter_column_lines(words):
                found, forms, reason = extract_from_segment(segment, min_x, max_x)
                if found:
                    headwords.update(found)
                    explicit_forms.update(forms)
                else:
                    rejected[reason] += 1
                    if len(examples[reason]) < 30:
                        examples[reason].append(" ".join(w["text"] for w in segment[:8]))
    return {
        "headwords": sorted(headwords),
        "explicit_forms": sorted(explicit_forms),
        "pages_read": pages_read,
        "rejected": dict(rejected),
        "examples": {k: v for k, v in examples.items()},
    }


def extract_headwords_from_layout_text(pdf_path: Path, max_pages: Optional[int] = None) -> dict:
    text_path = OUT_ROOT / "matica-layout.txt"
    cmd = ["pdftotext", "-layout"]
    if max_pages is not None:
        cmd.extend(["-l", str(max_pages)])
    cmd.extend([str(pdf_path), str(text_path)])
    subprocess.run(cmd, cwd=ROOT, check=True)

    headwords = set()
    explicit_forms = set()
    examples = []
    for line in text_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = normalize_ocr_text(line)
        for match in LAYOUT_ENTRY_RE.finditer(line):
            match_heads = set()
            for part in re.split(r"\s+и\s+", match.group("head")):
                for subpart in part.split(","):
                    cleaned = clean_headword_token(subpart)
                    if cleaned:
                        match_heads.update(cleaned)
            suffixes = {
                suffix for raw in match.group("suffixes").split()
                for suffix in [clean_suffix_token(raw)]
                if suffix
            }
            if match_heads:
                headwords.update(match_heads)
                explicit_forms.update(derive_suffix_forms(match_heads, suffixes))
                if len(examples) < 40:
                    examples.append(match.group(0).strip())
        for match in PAREN_ENTRY_RE.finditer(line):
            suffixes = {
                suffix for raw in match.group("suffixes").split()
                for suffix in [clean_suffix_token(raw)]
                if suffix
            }
            if not suffixes:
                continue
            match_heads = set(clean_headword_token(match.group("head")))
            if match_heads:
                headwords.update(match_heads)
                explicit_forms.update(derive_suffix_forms(match_heads, suffixes))
                if len(examples) < 40:
                    examples.append(match.group(0).strip())
    return {
        "headwords": sorted(headwords),
        "explicit_forms": sorted(explicit_forms),
        "layout_text_path": str(text_path.relative_to(ROOT)),
        "examples": examples,
    }


def expand_hunspell_forms(lemma: str, flags: list[str], sfx, pfx) -> set[str]:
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
    return {to_canonical(form) for form in local if len(to_canonical(form)) >= MIN_LEN}


def expand_fallback_verb_forms(lemma: str, sfx) -> set[str]:
    """Apply Hunspell verb-like SFX rules to Matica-only infinitives.

    This is intentionally limited to longer strips ending in -ти/-ћи so noun
    and adjective endings do not explode into noisy paradigms.
    """
    out = {to_canonical(lemma)}
    for rules in sfx.values():
        for strip, add in rules:
            if len(strip) < 3 or not strip.endswith(("ти", "ћи")):
                continue
            if not lemma.endswith(strip):
                continue
            form = (lemma[:-len(strip)] if strip else lemma) + add
            canon = to_canonical(form)
            if len(canon) >= MIN_LEN and set(canon) <= SERBIAN_UPPER:
                out.add(canon)
    return out


def build_words(headwords: set[str], explicit_forms: set[str]) -> tuple[list[str], dict]:
    sfx, pfx = parse_aff(RAW / "sr.aff")
    short_keep, short_remove = load_short_word_decisions()
    accepted = set(headwords) | set(explicit_forms)
    stats = Counter()
    examples = defaultdict(list)
    hunspell_matched = set()

    with (RAW / "sr.dic").open(encoding="utf-8") as f:
        next(f)
        for line in f:
            line = line.strip()
            if not line:
                continue
            stats["hunspell_records"] += 1
            lemma, _, flagstr = line.partition("/")
            lemma = normalize_ocr_text(lemma)
            if not lemma or not set(lemma) <= SERBIAN:
                stats["hunspell_skipped_non_serbian"] += 1
                continue
            canonical_lemma = to_canonical(lemma)
            if canonical_lemma not in headwords:
                continue
            hunspell_matched.add(canonical_lemma)
            forms = expand_hunspell_forms(
                lemma, flagstr.split(",") if flagstr else [], sfx, pfx)
            accepted |= forms
            stats["hunspell_matched_lemmas"] += 1
            stats["hunspell_generated_forms"] += len(forms)
            if len(examples["hunspell_matched_lemmas"]) < 40:
                examples["hunspell_matched_lemmas"].append(canonical_lemma)

    for headword in sorted(headwords - hunspell_matched):
        lemma = headword.lower()
        if not lemma.endswith(("ти", "ћи")):
            continue
        forms = expand_fallback_verb_forms(lemma, sfx)
        if len(forms) <= 1:
            continue
        accepted |= forms
        stats["fallback_verb_lemmas"] += 1
        stats["fallback_verb_forms"] += len(forms)
        if len(examples["fallback_verb_lemmas"]) < 40:
            examples["fallback_verb_lemmas"].append(headword)

    accepted = {w for w in accepted if len(w) > 3 or w in short_keep}
    accepted |= short_keep
    accepted -= short_remove
    stats["short_word_keep"] = len(short_keep)
    stats["short_word_remove"] = len(short_remove)
    stats["short_words_final"] = len({w for w in accepted if len(w) in (2, 3)})

    words = sorted(w for w in accepted if len(w) >= MIN_LEN and set(w) <= SERBIAN_UPPER)
    stats["matica_explicit_forms"] = len(explicit_forms)
    return words, {"stats": dict(stats), "examples": dict(examples)}


def write_sqlite(words: list[str], manifest: dict, path: Path) -> None:
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")
    con.execute("""CREATE TABLE words (
        word TEXT PRIMARY KEY,
        status TEXT NOT NULL CHECK (status IN ('ok', 'home_only', 'vulgar', 'review'))
    ) WITHOUT ROWID""")
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    con.executemany("INSERT INTO words VALUES (?, 'ok')", [(w,) for w in words])
    meta = {
        "lexicon_version": PROFILE_ID,
        "policy_version": "matica-pdf-local-v1",
        "competition_entries": str(len(words)),
        "home_entries": str(len(words)),
        "distribution": manifest["distribution"],
    }
    con.executemany("INSERT INTO meta VALUES (?, ?)", meta.items())
    con.commit()
    con.close()


def build(pdf_path: Path, max_pages: Optional[int] = None) -> dict:
    if not pdf_path.exists():
        raise SystemExit(f"PDF not found: {pdf_path}")
    OUT_ROOT.mkdir(parents=True, exist_ok=True)

    extracted = extract_headwords_with_pdfplumber(pdf_path, max_pages=max_pages)
    layout_extracted = extract_headwords_from_layout_text(pdf_path, max_pages=max_pages)
    pdfplumber_headwords = set(extracted["headwords"])
    layout_headwords = set(layout_extracted["headwords"])
    explicit_forms = set(extracted["explicit_forms"]) | set(layout_extracted["explicit_forms"])
    headwords = pdfplumber_headwords | layout_headwords
    words, build_info = build_words(headwords, explicit_forms)

    headword_artifact = write_gz_sorted(
        headwords, OUT_ROOT / "matica-headwords-pravi-recnik.txt.gz")
    accepted_artifact = write_gz_sorted(
        words, OUT_ROOT / "accepted-pravi-recnik.txt.gz")
    manifest = {
        "profile_id": PROFILE_ID,
        "label": PROFILE_LABEL,
        "policy_version": "matica-pdf-local-v1",
        "generated_by": "scripts/build_pravi_recnik.py",
        "generated_at": date.today().isoformat(),
        "distribution": "private_local_only_not_for_commit",
        "license_warning": (
            "Generated from a private local PDF. Do not commit, publish, or "
            "redistribute these generated artifacts unless you have the rights."
        ),
        "source": {
            "kind": "local_pdf",
            "path": str(pdf_path),
            "sha256": sha256_file(pdf_path),
        },
        "extraction": {
            "method": "pdfplumber_structured_headword_pass",
            "pages_read": extracted["pages_read"],
            "pdfplumber_headwords": len(pdfplumber_headwords),
            "layout_headwords": len(layout_headwords),
            "combined_headwords": len(headwords),
            "explicit_forms_from_entry_hints": len(explicit_forms),
            "layout_text_path": layout_extracted["layout_text_path"],
            "layout_examples": layout_extracted["examples"],
            "rejected_segments": extracted["rejected"],
            "rejected_examples": extracted["examples"],
        },
        "artifacts": {
            "headwords": headword_artifact,
            "accepted": accepted_artifact,
            "sqlite": {"path": str((OUT_ROOT / "lexicon.sqlite").relative_to(ROOT))},
        },
        "stats": {
            **build_info["stats"],
            "headwords": len(headwords),
            "accepted_entries": len(words),
        },
        "examples": build_info["examples"],
    }
    write_sqlite(words, manifest, OUT_ROOT / "lexicon.sqlite")
    manifest["artifacts"]["sqlite"].update({
        "bytes": (OUT_ROOT / "lexicon.sqlite").stat().st_size,
        "sha256": sha256_file(OUT_ROOT / "lexicon.sqlite"),
    })
    (OUT_ROOT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (OUT_ROOT / "README.md").write_text(
        "\n".join([
            "# Прави речник",
            "",
            "Local-only dictionary generated from the private Matica PDF.",
            "Do not commit or redistribute generated artifacts without rights.",
            "",
            f"- headwords: {len(headwords)}",
            f"- accepted entries: {len(words)}",
            f"- sqlite: `{manifest['artifacts']['sqlite']['path']}`",
            "",
        ]),
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", default=os.environ.get("SLOVOBOJ_PRAVI_RECNIK_PDF", str(DEFAULT_PDF)))
    parser.add_argument("--max-pages", type=int, default=None)
    args = parser.parse_args()
    manifest = build(Path(args.pdf), max_pages=args.max_pages)
    print(f"profile: {manifest['profile_id']}")
    print(f"headwords: {manifest['stats']['headwords']}")
    print(f"accepted entries: {manifest['stats']['accepted_entries']}")
    print(f"output: {OUT_ROOT.relative_to(ROOT)}")
    print("distribution: private local only; do not commit generated artifacts")


if __name__ == "__main__":
    main()
