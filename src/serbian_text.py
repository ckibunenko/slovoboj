#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Основне текстуалне операције за српски језик (ћирилица + латиница).

Канонски облик речи у лексикону: велика српска ћирилица, Unicode NFC.
Љ, Њ, Џ су увек један знак (U+0409, U+040A, U+040F) — никад Л+Ј, Н+Ј, Д+Ж.

Латинични унос се НЕ преводи наивно: генеришу се СВИ могући ћирилични
кандидати (lj → Љ или Л+Ј, nj → Њ или Н+Ј, dž → Џ или Д+Ж, dj → Ђ или Д+Ј),
а одлуку доноси лексикон (lexicon-aware transliteration).
"""
import unicodedata

# српска азбука, великим словима, азбучни ред
AZBUKA = ["А", "Б", "В", "Г", "Д", "Ђ", "Е", "Ж", "З", "И", "Ј", "К", "Л", "Љ",
          "М", "Н", "Њ", "О", "П", "Р", "С", "Т", "Ћ", "У", "Ф", "Х", "Ц", "Ч",
          "Џ", "Ш"]
CYR_UPPER = set(AZBUKA)
CYR_LOWER = set(ch.lower() for ch in AZBUKA)
CYR_ALL = CYR_UPPER | CYR_LOWER

# српска латиница (гајица), мала слова
LAT_LOWER = set("abcčćdđefghijklmnoprsštuvzž")

# латиница → ћирилица, једнозначни знакови (мала слова)
_LAT2CYR = {"a": "а", "b": "б", "c": "ц", "č": "ч", "ć": "ћ", "d": "д",
            "đ": "ђ", "e": "е", "f": "ф", "g": "г", "h": "х", "i": "и",
            "j": "ј", "k": "к", "l": "л", "m": "м", "n": "н", "o": "о",
            "p": "п", "r": "р", "s": "с", "š": "ш", "t": "т", "u": "у",
            "v": "в", "z": "з", "ž": "ж"}

# двознаци: гранају на (једно ћирилично слово) и (два слова)
_DIGRAPHS = {"lj": "љ", "nj": "њ", "dž": "џ", "dj": "ђ"}

# Unicode једнознаковни диграфи (нормализују се пре обраде)
_UNICODE_DIGRAPHS = {"ǆ": "dž", "ǅ": "dž", "Ǆ": "dž",
                     "ǉ": "lj", "ǈ": "lj", "Ǉ": "lj",
                     "ǌ": "nj", "ǋ": "nj", "Ǌ": "nj"}

# ћирилица → стандардна латиница (за canonicalLatin приказ)
CYR2LAT_UPPER = {"А": "A", "Б": "B", "В": "V", "Г": "G", "Д": "D", "Ђ": "Đ",
                 "Е": "E", "Ж": "Ž", "З": "Z", "И": "I", "Ј": "J", "К": "K",
                 "Л": "L", "Љ": "LJ", "М": "M", "Н": "N", "Њ": "NJ", "О": "O",
                 "П": "P", "Р": "R", "С": "S", "Т": "T", "Ћ": "Ć", "У": "U",
                 "Ф": "F", "Х": "H", "Ц": "C", "Ч": "Č", "Џ": "DŽ", "Ш": "Š"}

MAX_CANDIDATES = 64


def nfc(s: str) -> str:
    """Unicode NFC нормализација."""
    return unicodedata.normalize("NFC", s)


def to_canonical(cyrillic_word: str) -> str:
    """Канонски облик: NFC + велика ћирилична слова."""
    return nfc(cyrillic_word).upper()


def is_cyrillic_word(s: str) -> bool:
    """Да ли се реч састоји искључиво од слова српске азбуке."""
    return bool(s) and all(ch in CYR_ALL for ch in nfc(s))


def word_length(canonical: str) -> int:
    """Дужина по словима српске азбуке (Љ/Њ/Џ су по 1 слово).

    Реч мора бити канонска ћирилица; тада је дужина број знакова.
    """
    return len(canonical)


def detect_script(s: str) -> str:
    """Детекција писма по словима: 'cyrillic' | 'latin' | 'mixed' | 'unknown'.

    Гледају се само знакови-слова; бројеви и симболи не одређују писмо.
    """
    s = nfc(s)
    has_cyr = has_lat = has_other = False
    for ch in s:
        if ch in _UNICODE_DIGRAPHS:
            has_lat = True
            continue
        if not ch.isalpha():
            continue
        low = ch.lower()
        if low in CYR_LOWER:
            has_cyr = True
        elif low in LAT_LOWER:
            has_lat = True
        else:
            has_other = True
    if has_cyr and has_lat:
        return "mixed"
    if has_cyr:
        return "cyrillic"
    if has_lat:
        return "latin"
    return "unknown"


def has_foreign_letters(s: str) -> bool:
    """Слова која не постоје ни у азбуци ни у гајици (нпр. q, w, x, y, ы)."""
    for ch in nfc(s):
        if ch in _UNICODE_DIGRAPHS or not ch.isalpha():
            continue
        low = ch.lower()
        if low not in CYR_LOWER and low not in LAT_LOWER:
            return True
    return False


def latin_to_cyrillic_candidates(word: str) -> list:
    """Сви могући ћирилични облици латиничног уноса (мала ћирилична слова).

    Двознаци lj/nj/dž/dj гранају на (једно слово) и (два слова); одлуку о
    исправном облику доноси лексикон, никад слепа замена. Први кандидат у
    листи је „стандардно читање” (двознак = једно слово) и служи само за
    приказ када у лексикону нема ниједног облика.

    Враћа [] ако унос садржи знак који није српска латиница.
    """
    w = nfc(word).lower()
    for uni, plain in _UNICODE_DIGRAPHS.items():
        w = w.replace(uni.lower(), plain)

    memo = {}

    def rec(i):
        if i == len(w):
            return [""]
        if i in memo:
            return memo[i]
        out = []
        pair = w[i:i + 2]
        if pair in _DIGRAPHS:
            for tail in rec(i + 2):
                out.append(_DIGRAPHS[pair] + tail)
        ch = w[i]
        if ch in _LAT2CYR:
            for tail in rec(i + 1):
                out.append(_LAT2CYR[ch] + tail)
        elif not out:
            memo[i] = []
            return []
        memo[i] = out[:MAX_CANDIDATES]
        return memo[i]

    return rec(0)


def cyrillic_to_latin(canonical: str) -> str:
    """Канонска ћирилица → стандардна велика латиница (Љ→LJ, Џ→DŽ)."""
    return "".join(CYR2LAT_UPPER.get(ch, ch) for ch in canonical)
