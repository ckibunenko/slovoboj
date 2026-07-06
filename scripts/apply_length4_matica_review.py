#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Строги 4-letter пролаз уз локални индекс Речника Матице српске.

PDF/текст речника се не комитује. Скрипта очекује OCR/text extract у:
    .local/matica/rsj2011.txt

Ако фајл не постоји, може да га направи из PDF-а када је доступан на
стандардној локалној путањи или преко SLOVOBOJ_MATICA_PDF.
"""
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from serbian_text import to_canonical  # noqa: E402

LOCAL_DIR = ROOT / ".local" / "matica"
TEXT_PATH = LOCAL_DIR / "rsj2011.txt"
TOKEN_CACHE = LOCAL_DIR / "rsj2011-tokens.json"
DEFAULT_PDF = Path(
    "/Users/aleksandar/Downloads/"
    "Мирослав Николић (ed.) - Речник српскога језика "
    "(Rečnik srpskoga jezika)-Матица српска (2011).pdf"
)

CLASSIFICATION = ROOT / "reports" / "length4-classification-v1.json"
DECISIONS = ROOT / "reports" / "length4-decisions-v1.json"
SHORT_DECISIONS = ROOT / "reports" / "short-word-decisions-v1.json"
REPORT_JSON = ROOT / "reports" / "length4-matica-review-v1.json"
REPORT_MD = ROOT / "reports" / "length4-matica-review-v1.md"

RISKY_KEEP_CATEGORIES = {
    "unreviewed_ok_no_frequency",
    "multi_lemma_no_frequency",
}

CYR_TOKEN_RE = re.compile(r"[А-Яа-яЉЊЏЂЋЈљњџђћј]{2,}")


def ensure_text_extract() -> None:
    if TEXT_PATH.exists() and TEXT_PATH.stat().st_size > 0:
        return

    pdf = Path(os.environ.get("SLOVOBOJ_MATICA_PDF", DEFAULT_PDF))
    if not pdf.exists():
        raise SystemExit(
            "Недостаје .local/matica/rsj2011.txt. Постави SLOVOBOJ_MATICA_PDF "
            "на локални PDF Речника Матице српске или прво извези текст."
        )

    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["pdftotext", "-layout", str(pdf), str(TEXT_PATH)],
        cwd=ROOT,
        check=True,
    )


def load_or_build_tokens() -> set[str]:
    ensure_text_extract()
    text_mtime = TEXT_PATH.stat().st_mtime
    if TOKEN_CACHE.exists():
        cached = json.loads(TOKEN_CACHE.read_text(encoding="utf-8"))
        if cached.get("source_mtime") == text_mtime:
            return set(cached["tokens"])

    text = TEXT_PATH.read_text(encoding="utf-8", errors="ignore")
    tokens = sorted({to_canonical(m.group(0)) for m in CYR_TOKEN_RE.finditer(text)})
    TOKEN_CACHE.write_text(
        json.dumps({
            "description": "Локални token индекс из OCR текста Речника Матице српске; не комитовати.",
            "source": str(TEXT_PATH.relative_to(ROOT)),
            "source_mtime": text_mtime,
            "token_count": len(tokens),
            "tokens": tokens,
        }, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return set(tokens)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def has_matica_signal(item: dict, tokens: set[str]) -> bool:
    if item["word"] in tokens:
        return True
    return any(to_canonical(lemma) in tokens for lemma in item["source_lemmas"])


def has_kept_short_lemma(item: dict, short_keep: set[str]) -> bool:
    return any(to_canonical(lemma) in short_keep for lemma in item["source_lemmas"])


def main():
    tokens = load_or_build_tokens()
    classified = {i["word"]: i for i in load_json(CLASSIFICATION)["items"]}
    decisions_doc = load_json(DECISIONS)
    short_keep = {
        d["word"]
        for d in load_json(SHORT_DECISIONS)["items"]
        if d["decision"] == "keep"
    }

    changed = []
    protected = Counter()
    today = date.today().isoformat()

    for decision in decisions_doc["items"]:
        if decision["decision"] != "keep":
            continue
        item = classified[decision["word"]]
        if item["category"] not in RISKY_KEEP_CATEGORIES:
            continue
        if item["freq_count"] > 0:
            protected["frequency"] += 1
            continue
        if has_matica_signal(item, tokens):
            protected["matica_signal"] += 1
            continue
        if has_kept_short_lemma(item, short_keep):
            protected["kept_short_lemma"] += 1
            continue

        decision["decision"] = "remove"
        decision["note"] = (
            "Matica RSJ 2011 OCR: нема погодак за облик ни изворне леме; "
            "нема фреквенцијски сигнал; блокира се до ручне потврде"
        )
        changed.append({
            "word": item["word"],
            "category": item["category"],
            "source_lemmas": item["source_lemmas"],
            "freq_count": item["freq_count"],
        })

    DECISIONS.write_text(
        json.dumps(decisions_doc, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    report = {
        "description": (
            "Аутоматски строги пролаз за 4-словне речи уз локални OCR индекс "
            "Речника српскога језика Матице српске (2011). Одсуство из OCR-а "
            "није само по себи доказ; уклањају се само већ ризични облици без "
            "фреквенције и без заштитног сигнала."
        ),
        "date": today,
        "token_count": len(tokens),
        "new_remove_count": len(changed),
        "protected_counts": dict(protected),
        "items": changed,
    }
    REPORT_JSON.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    by_category = Counter(item["category"] for item in changed)
    examples = ", ".join(item["word"] for item in changed[:80])
    REPORT_MD.write_text(
        "\n".join([
            "# Строга Matica ревизија 4-словних речи",
            "",
            f"Датум: {today}",
            "",
            f"- token индекс из OCR текста: {len(tokens)} јединствених ћириличних token-а",
            f"- ново означено за review/remove: {len(changed)}",
            f"- заштићено Matica сигналом: {protected.get('matica_signal', 0)}",
            f"- заштићено ручно задржаном кратком лемом: {protected.get('kept_short_lemma', 0)}",
            "",
            "## Категорије нових уклањања",
            "",
            *[f"- {category}: {count}" for category, count in by_category.most_common()],
            "",
            "## Примери",
            "",
            examples,
            "",
            "Пуна машински читљива листа је у `reports/length4-matica-review-v1.json`.",
            "",
        ]),
        encoding="utf-8",
    )

    print(f"ново означено remove: {len(changed)}")
    print(f"извештај: {REPORT_MD.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
