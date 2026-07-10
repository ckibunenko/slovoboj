#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Парсер за srLex 1.3 (CLARIN.SI, CC-BY-SA 4.0) — в. Извор 3 у
docs/source-and-license-audit.md.

Формат (без заглавља, TAB-раздвојено, 8 поља по реду, verifikovano на стварном
фајлу 2026-07-09):
    wordform  lemma  MSD  MSD_features  UPOS  UD_features  freq  freq_per_million

ВАЖНО: wordform/lemma су у СРПСКОЈ ЛАТИНИЦИ (гајица: š č ć ž đ), НЕ у ћирилици
— цео HBS (hrLex/slLex/srLex) NLP ланац ЈСИ/ReLDI ради на латиници. Ова скрипта
транслитерира у ћирилицу преко постојећег `serbian_text.latin_to_cyrillic_candidates`
(исти механизам који build_lexicon.py користи за OpenSubtitles фреквенцијску
листу). Двоznaci lj/nj/dž/dj су генерички двосмислени (в. serbian_text.py); кад
је познат Hunspell скуп лема, бира се кандидат који се поклапа с њим, иначе
се узима „стандардно читање” (candidates[0]).

`freq`/`freq_per_million` су рачунати на srWaC v1.2 корпусу. MSD прати
MULTEXT-East V6 тагсет за srp/hrv/bos macro-language
(http://nl.ijs.si/ME/V6/msd/html/msd-hbs.html): прво слово = категорија
(N=именица, V=глагол, A=придев, R=прилог, P=заменица, M=број, S=предлог,
C=везник, Q=речца, I=узвик, Y=скраћеница, X=резидуал/страна реч, Z=интерпункција);
за именице друго слово разликује c=заједничка / p=властита (`Np*`). UPOS прати
UD v2 (PROPN=властита именица, X=резидуал, SYM=симбол). Оба сигнала (MSD и
UPOS) су независна од стварног писања великим/малим словом у корпусу — за
разлику од Hunspell извора, овде је категорија експлицитно означена.

Ово НИЈЕ (још) извор речи — у фази 0/1 користи се искључиво као независан
сигнал за scripts/cross_validate_srlex.py. Свака одлука да облик из srLex уђе
у играбилни лексикон захтева накнадну CC-BY-SA/MPL лиценцну процену (в. audit,
„правна процена”), нерешено намерно у овој фази.

Лема се третира као у осталим скриптама пројекта (нпр.
classify_ambiguous_homographs.py): мала слова, БЕЗ to_canonical (uppercase)
конверзије — та конверзија је резервисана за коначне играбилне облике.

Употреба (самостално, за брзу проверу формата и бројева):
    python3 scripts/parse_srlex.py --sample 20
"""
import argparse
import gzip
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from serbian_text import latin_to_cyrillic_candidates  # noqa: E402

RAW = ROOT / "data" / "lexicon" / "raw" / "srLex_v1.3.gz"
EXPECTED_FIELDS = 8

# MULTEXT-East: прво слово = категорија; за именице друго слово c=заједничка/p=властита
PROPER_NOUN_MSD_PREFIX = "Np"
ABBREVIATION_MSD_PREFIX = "Y"
RESIDUAL_MSD_PREFIX = "X"
PROPER_NOUN_UPOS = "PROPN"
RESIDUAL_UPOS = {"X", "SYM"}


class SrLexEntry:
    __slots__ = ("wordform", "lemma", "msd", "upos", "freq")

    def __init__(self, wordform, lemma, msd, upos, freq):
        self.wordform = wordform
        self.lemma = lemma
        self.msd = msd
        self.upos = upos
        self.freq = freq

    @property
    def is_proper_noun(self):
        return self.msd.startswith(PROPER_NOUN_MSD_PREFIX) or self.upos == PROPER_NOUN_UPOS

    @property
    def is_abbreviation(self):
        return self.msd.startswith(ABBREVIATION_MSD_PREFIX)

    @property
    def is_residual(self):
        return self.msd.startswith(RESIDUAL_MSD_PREFIX) or self.upos in RESIDUAL_UPOS

    @property
    def is_flagged(self):
        """Скупни сигнал за искључивање: властита именица / скраћеница / резидуал."""
        return self.is_proper_noun or self.is_abbreviation or self.is_residual


def iter_raw_lines(path=RAW):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if line:
                yield line


def parse_line(line, line_no):
    fields = line.split("\t")
    if len(fields) != EXPECTED_FIELDS:
        raise SystemExit(
            f"srLex ред {line_no}: очекивано {EXPECTED_FIELDS} TAB-поља, "
            f"добијено {len(fields)}: {line!r}"
        )
    wordform, lemma, msd, _msd_features, upos, _ud_features, freq, _freq_pm = fields
    try:
        freq_i = int(freq)
    except ValueError:
        freq_i = 0
    return SrLexEntry(wordform, lemma, msd, upos, freq_i)


def iter_entries(path=RAW):
    for line_no, line in enumerate(iter_raw_lines(path), start=1):
        yield parse_line(line, line_no)


_translit_memo = {}


def cyrillic_key_for(latin_lower, hunspell_lemmas=None):
    """Ћирилична лема-кључ за латиничну лему из srLex-а.

    Ако `hunspell_lemmas` садржи неки од кандидата транслитерације, тај се
    користи (разрешава lj/nj/dž/dj двосмисленост поређењем са познатим
    Hunspell лемама). Иначе се узима „стандардно читање” (candidates[0]).
    Враћа None ако лема садржи знак који није ни ћирилица ни гајица (страна
    реч, симбол, број — латинична транслитерација тада није могућа).
    """
    if latin_lower in _translit_memo:
        cands = _translit_memo[latin_lower]
    else:
        cands = latin_to_cyrillic_candidates(latin_lower)
        _translit_memo[latin_lower] = cands
    if not cands:
        return None
    if hunspell_lemmas:
        for c in cands:
            if c in hunspell_lemmas:
                return c
    return cands[0]


def load_srlex_lemma_index(path=RAW, hunspell_lemmas=None):
    """Групише srLex по ћириличној леми (транслитерованој из гајице).

    Лема из Hunspell-а нема разлику великог/малог слова за облике попут
    „београд” (в. known-limitations.md т.1-2), па Hunspell не може сам да
    разликује топоним/бренд од обичне речи. srLex носи ту разлику ЕКСПЛИЦИТНО
    кроз MSD/UPOS таг (Np*/PROPN), независно од писања у корпусу — зато је ово
    прворазредан сигнал за аутоматско решавање управо тог проблема.

    Враћа dict:
        "lemmas": lemma(ћирилица, мала слова) -> {
            "paradigm_size": број различитих облика (wordform) виђених за лему,
            "upos": set(свих UPOS вредности),
            "msd_prefixes": set(прва два слова MSD свих облика),
            "freq_sum": укупна фреквенција свих облика леме (сви тагови),
            "common_freq_sum": фреквенција само НЕ-flagged (заједничких) облика,
            "proper_tag_count": број улаза тагованих proper/abbrev/residual,
            "common_tag_count": број улаза БЕЗ тог тага,
            "is_proper_only": True ако лема НЕМА ниједан common-tagged улаз,
            "has_common_reading": True ако лема ИМА бар један common-tagged улаз,
        }
        "stats": бројеви за извештај (укупно улаза, прескочено, итд.)
    """
    lemmas = defaultdict(lambda: {
        "paradigm_size": 0, "upos": set(), "msd_prefixes": set(),
        "freq_sum": 0, "common_freq_sum": 0,
        "proper_tag_count": 0, "common_tag_count": 0,
    })
    skipped_untranslatable_lemma = 0
    total = 0
    for entry in iter_entries(path):
        total += 1
        lemma_key = cyrillic_key_for(entry.lemma.lower(), hunspell_lemmas)
        if lemma_key is None:
            skipped_untranslatable_lemma += 1
            continue

        bucket = lemmas[lemma_key]
        bucket["paradigm_size"] += 1
        bucket["upos"].add(entry.upos)
        bucket["msd_prefixes"].add(entry.msd[:2] if len(entry.msd) >= 2 else entry.msd)
        bucket["freq_sum"] += entry.freq
        if entry.is_flagged:
            bucket["proper_tag_count"] += 1
        else:
            bucket["common_tag_count"] += 1
            bucket["common_freq_sum"] += entry.freq

    for bucket in lemmas.values():
        bucket["is_proper_only"] = bucket["common_tag_count"] == 0
        bucket["has_common_reading"] = bucket["common_tag_count"] > 0

    return {
        "lemmas": dict(lemmas),
        "stats": {
            "total_entries": total,
            "distinct_lemmas": len(lemmas),
            "skipped_untranslatable_lemma": skipped_untranslatable_lemma,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=int, default=10,
                        help="колико сирових редова исписати ради провере формата")
    args = parser.parse_args()

    print(f"извор: {RAW.relative_to(ROOT)}")
    if not RAW.exists():
        raise SystemExit(f"недостаје {RAW} — прво преузети srLex_v1.3.gz")

    print(f"\nпрвих {args.sample} сирових редова:")
    for i, entry in enumerate(iter_entries()):
        if i >= args.sample:
            break
        print(f"  {entry.wordform} | {entry.lemma} | {entry.msd} | "
              f"{entry.upos} | freq={entry.freq}")

    print("\nучитавам пуни индекс по леми (транслитерација целог фајла, "
          "може потрајати)…")
    index = load_srlex_lemma_index()
    stats = index["stats"]
    print(f"  укупно улаза: {stats['total_entries']:,}")
    print(f"  различитих ћириличних лема: {stats['distinct_lemmas']:,}")
    print(f"  прескочено (лема није транслитерабилна — страна реч/симбол/број): "
          f"{stats['skipped_untranslatable_lemma']:,}")

    proper_only = sum(1 for b in index["lemmas"].values() if b["is_proper_only"])
    print(f"  леме БЕЗ иједног заједничког (common) тага: {proper_only:,}")


if __name__ == "__main__":
    main()
