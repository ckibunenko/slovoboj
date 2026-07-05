#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Преузимање или увоз сирових извора лексикона у data/lexicon/raw/.

Извори су пиновани на тачан commit ради репродуктибилности. После преузимања
проверава се SHA-256 сваког фајла према очекиваним вредностима — ако се хеш
не поклапа, скрипта пада са грешком (извор се променио и мора се ре-ревидирати).

Употреба:
    python3 scripts/fetch_or_import_lexicon_sources.py [--check-only]
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

# LibreOffice dictionaries, sr, пиновани commit од 2019-04-20
PINNED_COMMIT = "5fe575dbcfeb789e2ab2d9731b88ac0dacc4f453"
BASE = f"https://raw.githubusercontent.com/LibreOffice/dictionaries/{PINNED_COMMIT}/sr"

SOURCES = {
    "sr.aff": {
        "url": f"{BASE}/sr.aff",
        "sha256": "068bd94a48136ceb577a5a794097024af6ab7fbd82a6f75cad0531cc3bb92e0a",
    },
    "sr.dic": {
        "url": f"{BASE}/sr.dic",
        "sha256": "48f4590eb63c2337a53c5a3b89b9071a80ee0d13d786c639a66744ce53803c20",
    },
    "README.txt": {
        "url": f"{BASE}/README.txt",
        "sha256": "2a38abe899cefc84dcf40f7f242d36560542bceab062d4bed2da18f1db19c8b1",
    },
    "description.xml": {
        "url": f"{BASE}/description.xml",
        "sha256": "5bb1e87e23259d91db0efc59a9c3d19b58d7984a51d5771e7879ff949a6280b6",
    },
    # референтна фреквенцијска листа — САМО за мерење покривености, није извор речи
    "opensubtitles-sr-50k-2018.txt": {
        "url": ("https://raw.githubusercontent.com/hermitdave/FrequencyWords/"
                "0e18d96445b6cb9a8ca34ab2f88b5056785ac378/content/2018/sr/sr_50k.txt"),
        "sha256": "c84eaf5e324fe5deb0aa491935bff5e9338b6cd687f6f7aacc56988594a39859",
    },
}


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    check_only = "--check-only" in sys.argv
    raw = Path(__file__).resolve().parent.parent / "data" / "lexicon" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    failed = False
    for name, spec in SOURCES.items():
        dest = raw / name
        if not dest.exists():
            if check_only:
                print(f"✗ {name}: недостаје")
                failed = True
                continue
            print(f"↓ преузимам {name} …")
            urllib.request.urlretrieve(spec["url"], dest)
        actual = sha256_of(dest)
        if actual != spec["sha256"]:
            print(f"✗ {name}: SHA-256 се не поклапа!\n    очекивано {spec['sha256']}\n    добијено  {actual}")
            failed = True
        else:
            print(f"✓ {name}: SHA-256 потврђен")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
