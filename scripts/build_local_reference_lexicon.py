#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a private, local-only reference-filtered game lexicon.

This script intentionally writes only under .local/. The local OCR/text source
and generated word lists are not distributable project artifacts.

Profile name: local-reference-filtered-v1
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
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_lexicon import (CYR_LOWER, MIN_LEN, RAW, load_overrides,  # noqa: E402
                           nfc, parse_aff, titlecase_twins, to_canonical,
                           write_gz_sorted)

PROFILE_ID = "local-reference-filtered-v1"
PROFILE_LABEL = "Local reference-filtered lexicon"
LOCAL_REFERENCE = ROOT / ".local" / "reference-lexicon"
TEXT_PATH = LOCAL_REFERENCE / "reference.txt"
TOKEN_CACHE = LOCAL_REFERENCE / "reference-tokens.json"
OUT_ROOT = ROOT / ".local" / "lexicon" / PROFILE_ID

CYR_TOKEN_RE = re.compile(r"[А-Яа-яЉЊЏЂЋЈљњџђћј]{2,}")


def read_gz_words(path: Path) -> set[str]:
    if not path.exists():
        return set()
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return {line.strip() for line in f if line.strip()}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_reference_text() -> None:
    if TEXT_PATH.exists() and TEXT_PATH.stat().st_size > 0:
        return

    pdf_env = os.environ.get("SLOVOBOJ_REFERENCE_LEXICON_PDF", "")
    if not pdf_env:
        raise SystemExit(
            "Missing .local/reference-lexicon/reference.txt. Export the local "
            "reference text there, or set SLOVOBOJ_REFERENCE_LEXICON_PDF to a "
            "local PDF."
        )
    pdf = Path(pdf_env)
    if not pdf.exists():
        raise SystemExit(
            "Missing .local/reference-lexicon/reference.txt. Export the local "
            "reference text there, or set SLOVOBOJ_REFERENCE_LEXICON_PDF to a "
            "local PDF."
        )

    LOCAL_REFERENCE.mkdir(parents=True, exist_ok=True)
    subprocess.run(["pdftotext", "-layout", str(pdf), str(TEXT_PATH)],
                   cwd=ROOT, check=True)


def load_or_build_reference_tokens() -> set[str]:
    ensure_reference_text()
    text_mtime = TEXT_PATH.stat().st_mtime
    if TOKEN_CACHE.exists():
        cached = json.loads(TOKEN_CACHE.read_text(encoding="utf-8"))
        if cached.get("source_mtime") == text_mtime:
            return set(cached["tokens"])

    text = TEXT_PATH.read_text(encoding="utf-8", errors="ignore")
    tokens = sorted({to_canonical(m.group(0)) for m in CYR_TOKEN_RE.finditer(text)})
    TOKEN_CACHE.write_text(
        json.dumps({
            "description": (
                "Local token index from a private reference OCR/text extract. "
                "Do not commit or redistribute."
            ),
            "source": str(TEXT_PATH.relative_to(ROOT)),
            "source_mtime": text_mtime,
            "token_count": len(tokens),
            "tokens": tokens,
        }, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return set(tokens)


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
        "lexicon_version": manifest["profile_id"],
        "policy_version": manifest["policy_version"],
        "competition_entries": str(len(words)),
        "home_entries": str(len(words)),
        "vulgar_entries": "0",
        "review_entries": "0",
        "competition_sha256_uncompressed":
            manifest["artifacts"]["accepted"]["sha256_uncompressed"],
        "distribution": manifest["distribution"],
    }
    con.executemany("INSERT INTO meta VALUES (?, ?)", meta.items())
    con.commit()
    con.close()


def build_profile(match_mode: str) -> dict:
    reference_tokens = load_or_build_reference_tokens()
    sfx, pfx = parse_aff(RAW / "sr.aff")
    additions, removals, vulgar_entries, homograph, frequency_gap = load_overrides()

    vulgar_lemmas = {nfc(e["lemma"]) for e in vulgar_entries}
    removal_lemmas = {nfc(e["lemma"]) for e in removals if e.get("lemma")}
    removal_words = {to_canonical(e["word"]) for e in removals if e.get("word")}
    general_lemmas = {nfc(e["lemma"]) for e in homograph
                      if e["classification"] == "GENERAL_WORD_CONFIRMED"}
    proper_lemmas = {nfc(e["lemma"]) for e in homograph
                     if e["classification"] == "PROPER_NOUN_CONFIRMED"}
    ambiguous_lemmas = titlecase_twins(RAW / "sr.dic") - general_lemmas
    addition_words = {to_canonical(e["word"]) for e in additions}
    addition_words |= {
        to_canonical(e["word"]) for e in frequency_gap
        if e["decision"] == "ADD_WORD"
    }
    vulgar_forms = read_gz_words(
        ROOT / "data" / "lexicon" / "processed" / "vulgar-flagged-v1.txt.gz")

    accepted = set()
    lemma_signal_words = set()
    exact_signal_words = set()
    stats = Counter()
    examples = {
        "lemma_signal": [],
        "exact_form_signal": [],
        "skipped_no_reference_signal": [],
        "skipped_policy": [],
    }

    def remember(bucket: str, value: str) -> None:
        if len(examples[bucket]) < 40:
            examples[bucket].append(value)

    with (RAW / "sr.dic").open(encoding="utf-8") as f:
        next(f)
        for line in f:
            line = line.strip()
            if not line:
                continue
            stats["raw_records"] += 1
            lemma, _, flagstr = line.partition("/")
            lemma = nfc(lemma)
            if not lemma:
                continue
            if lemma[0].isupper():
                stats["skipped_titlecase"] += 1
                continue
            if not set(lemma) <= CYR_LOWER:
                stats["skipped_non_cyrillic_or_symbol"] += 1
                continue
            if lemma in vulgar_lemmas:
                stats["skipped_vulgar"] += 1
                remember("skipped_policy", to_canonical(lemma))
                continue
            if lemma in removal_lemmas or lemma in proper_lemmas or lemma in ambiguous_lemmas:
                stats["skipped_review_or_ambiguous"] += 1
                remember("skipped_policy", to_canonical(lemma))
                continue

            forms = expand_hunspell_forms(
                lemma, flagstr.split(",") if flagstr else [], sfx, pfx)
            forms -= removal_words
            if not forms:
                continue

            canonical_lemma = to_canonical(lemma)
            lemma_has_signal = canonical_lemma in reference_tokens
            matching_forms = forms & reference_tokens

            if lemma_has_signal:
                accepted |= forms
                lemma_signal_words |= forms
                stats["lemmas_with_reference_signal"] += 1
                remember("lemma_signal", canonical_lemma)
            elif match_mode == "lemma-or-form" and matching_forms:
                accepted |= matching_forms
                exact_signal_words |= matching_forms
                stats["lemmas_with_exact_form_signal_only"] += 1
                remember("exact_form_signal", sorted(matching_forms)[0])
            else:
                stats["skipped_no_reference_signal"] += 1
                remember("skipped_no_reference_signal", canonical_lemma)

    # Additions are kept only when the added form itself appears in the local reference.
    accepted |= (addition_words & reference_tokens)
    accepted -= removal_words
    accepted -= vulgar_forms
    accepted = {w for w in accepted if len(w) >= MIN_LEN}

    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    artifact = write_gz_sorted(accepted, OUT_ROOT / "accepted-reference-filtered-v1.txt.gz")
    words = []
    with gzip.open(OUT_ROOT / "accepted-reference-filtered-v1.txt.gz", "rt",
                   encoding="utf-8") as f:
        words = [line.strip() for line in f if line.strip()]

    manifest = {
        "profile_id": PROFILE_ID,
        "label": PROFILE_LABEL,
        "policy_version": "local-reference-filtered-v1",
        "generated_by": "scripts/build_local_reference_lexicon.py",
        "generated_at": date.today().isoformat(),
        "distribution": "private_local_only_not_for_commit",
        "license_warning": (
            "Generated artifacts are derived from a private local reference text "
            "signal. Do not commit, publish, or redistribute them. Naming this "
            "profile differently does not grant rights in the reference source."
        ),
        "reference_source": {
            "kind": "local_ocr_text_signal",
            "local_text_path": str(TEXT_PATH.relative_to(ROOT)),
            "local_text_sha256": sha256_file(TEXT_PATH),
            "token_count": len(reference_tokens),
            "role": (
                "Filter/signal only. Public project sources remain the committed "
                "open Hunspell pipeline and overrides."
            ),
        },
        "matching_policy": {
            "mode": match_mode,
            "meaning": (
                "A Hunspell-generated game form is kept if its source lemma appears "
                "in the local reference token index. In lemma-or-form mode, exact "
                "generated forms that appear in the token index are also kept."
            ),
            "excluded": [
                "Titlecase source lemmas",
                "existing removals/proper-noun overrides",
                "unresolved homographs",
                "vulgar lemmas",
            ],
        },
        "artifacts": {
            "accepted": artifact,
            "sqlite": {
                "path": str((OUT_ROOT / "lexicon.sqlite").relative_to(ROOT)),
            },
        },
        "stats": {
            **dict(stats),
            "accepted_entries": len(words),
            "accepted_from_lemma_signal": len(lemma_signal_words),
            "accepted_from_exact_form_signal_only": len(exact_signal_words),
        },
        "examples": examples,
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
            f"# {PROFILE_ID}",
            "",
            "Local-only generated lexicon profile. Do not commit or redistribute.",
            "",
            f"- accepted entries: {len(words)}",
            f"- reference token count: {len(reference_tokens)}",
            f"- match mode: `{match_mode}`",
            f"- accepted list: `{artifact['path']}`",
            f"- sqlite index: `{manifest['artifacts']['sqlite']['path']}`",
            "",
            "The generated list is a private validation/playtest artifact, not a "
            "licensed public dictionary source.",
            "",
        ]),
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--match",
        choices=("lemma", "lemma-or-form"),
        default="lemma-or-form",
        help="How to keep forms after local reference filtering.",
    )
    args = parser.parse_args()
    manifest = build_profile(args.match)
    print(f"profile: {manifest['profile_id']}")
    print(f"accepted entries: {manifest['stats']['accepted_entries']}")
    print(f"output: {OUT_ROOT.relative_to(ROOT)}")
    print("distribution: private local only; do not commit generated artifacts")


if __name__ == "__main__":
    main()
