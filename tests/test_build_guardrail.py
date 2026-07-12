# -*- coding: utf-8 -*-
"""Регресија за класу A (general-vs-block guardrail).

Спречава ОМ-класу: облик изведен из GENERAL_WORD_CONFIRMED леме који је
истовремено блокиран (short_remove/removal) мора бити СВЕСНО признат у
general-block-ack-v1.json. Иначе билд пада — овај тест то огледа.
"""
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_lexicon import (RAW, load_general_block_ack, load_overrides,  # noqa: E402
                           load_short_word_decisions, parse_aff)
from serbian_text import CYR_LOWER, nfc, to_canonical  # noqa: E402

DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"


def expand_general_forms():
    """Сви канонски облици изведени из GENERAL_WORD_CONFIRMED лема."""
    _, _, _, homograph, _ = load_overrides()
    general_lemmas = {nfc(e["lemma"]) for e in homograph
                      if e["classification"] == "GENERAL_WORD_CONFIRMED"}
    sfx, pfx = parse_aff(RAW / "sr.aff")
    forms = set()
    with open(RAW / "sr.dic", encoding="utf-8") as f:
        next(f)
        for line in f:
            word, _, flagstr = line.strip().partition("/")
            lemma = nfc(word)
            if lemma not in general_lemmas or not set(lemma) <= CYR_LOWER:
                continue
            local = {lemma}
            for fl in (flagstr.split(",") if flagstr else []):
                for strip, add in sfx.get(fl, []):
                    if strip and not lemma.endswith(strip):
                        continue
                    form = (lemma[:-len(strip)] if strip else lemma) + add
                    if form:
                        local.add(form)
            prefixes = [p for fl in (flagstr.split(",") if flagstr else [])
                        for p in pfx.get(fl, [])]
            if prefixes:
                local |= {p + f for p in prefixes for f in local}
            forms |= {to_canonical(x) for x in local}
    return forms


class TestBuildGuardrail(unittest.TestCase):
    def test_general_block_conflicts_all_acknowledged(self):
        general_forms = expand_general_forms()
        _, removals, _, _, _ = load_overrides()
        removal_words = {to_canonical(e["word"]) for e in removals if e.get("word")}
        _, short_remove = load_short_word_decisions()
        conflicts = general_forms & (short_remove | removal_words)
        ack = {to_canonical(e["word"]) for e in load_general_block_ack()}
        unacknowledged = conflicts - ack
        self.assertEqual(
            unacknowledged, set(),
            f"непризнати general-vs-block сукоби (реши или признај): "
            f"{sorted(unacknowledged)}")

    def test_confusable_normalization(self):
        # класа D: латинични конфузабл у мешаном ћир+лат токену → ћирилица;
        # чист латинични токен (римски број) остаје нетакнут
        from build_lexicon import normalize_confusables
        self.assertEqual(normalize_confusables("папратиштe"), "папратиште")  # lat e
        self.assertEqual(normalize_confusables("цoм"), "цом")                # lat o
        self.assertEqual(normalize_confusables("корејa"), "кореја")          # lat a
        self.assertEqual(normalize_confusables("iii"), "iii")               # римски
        self.assertEqual(normalize_confusables("VII"), "VII")

    def test_om_class_victims_are_ok(self):
        # речи које су биле тихо блокиране ОМ-класом морају остати играбилне
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        for w in ("ОМ", "ДАЉ", "ЛИПЕ", "ЛИВ", "ИВЕ", "ОМЕ"):
            row = con.execute("SELECT status FROM words WHERE word=?", (w,)).fetchone()
            self.assertEqual(row, ("ok",), f"{w} мора бити ok")
        con.close()


if __name__ == "__main__":
    unittest.main()
