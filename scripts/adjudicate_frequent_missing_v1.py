#!/usr/bin/env python3
"""Upisuje nezavisnu reviziju 231 frequency-gap kandidata iz izdanja v1.2.

Skripta je namerno vezana za tačan hash ulaznog snimka: ne sme da primeni
podrazumevanu odluku na neku buduću, drugačiju listu kandidata.
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REVIEW = ROOT / "data/lexicon/review-required-v1.json"
OUT = ROOT / "data/lexicon/overrides/frequency-gap-decisions-v1.json"
EXPECTED_COUNT = 231
EXPECTED_SHA256 = "c335b6f4ab59c93bbd1356208410efc116e238b46b473248a37e4dd74161168a"

ACCEPT = {
    "АЛ": "стандардни скраћени везник ал(и), потврђен као речничка одредница",
    "ЕН": "назив слова n; заједничка именица, потврђена као речничка одредница",
    "ИН": "одомаћени непроменљиви англицизам у значењу модеран, популаран",
    "ПИТ": "трпни придев глагола пити; независно потврђен srLex ADJ/participle анализом",
    "СПАСАО": "стандардни радни глаголски придев мушког рода од спасти/спасити",
    "ТИНА": "заједничка именица: муљ, талог, речно блато",
    "ХО": "стандардни узвик, између осталог за заустављање коња",
}

PENDING = {}

EXPLICIT_REJECT = {
    "БЕТ": "дијалекатски или страни покерашки облик без потврде у стандардном српском",
    "МОРГАН": "властито име; назив расе није потврђен као лексикализована српска заједничка реч",
    "РЕЈ": "лично име без потврђеног стандардног заједничког читања",
    "РОБИН": "лично име; srLex бележи само присвојни придев од властите основе",
}

ABBREVIATIONS = {
    "ГЂО", "ГДИНЕ", "ГОСП", "ДНК", "ИИ", "ИТ", "МИН", "ММ", "МО",
    "ОК", "ТВ", "ФБИ", "ЦИА",
}

CROATIAN_OR_NONSTANDARD = {
    "ВИЂЕТ", "ВРАТИТ", "МОБИТЕЛ", "МОРАТ", "НЕТКО", "НИТКО", "СВАТКО",
    "СХВАЋАМ", "ТЈЕДНА", "ТКО", "ТОЧНО", "ТРЕБАТ", "УБИТ",
}

WRONGLY_JOINED = {"КВРАГУ", "НЕБИ", "НЕЗНАМ", "САМНОМ", "УСТВАРИ"}

MISSING_DIACRITICS_OR_BAD_TRANSLITERATION = {
    "БИЦЕ", "ВЕЦ", "ВЕЦЕРАС", "ВИДИС", "ЗАСТО", "ЗЕЛИМ", "ЗЕЛИС",
    "ЗИВОТ", "ЗНАС", "ИЈУДИ", "ИМАС", "ИЦИ", "ЈОС", "КАЗЕ", "КАЗЕМ",
    "МИСЛИС", "МИЦХАЕЛ", "МОЗДА", "МОЗЕ", "МОЗЕМО", "МОЗЕС", "МОЗЕТЕ",
    "МОРАС", "НАЦИ", "НАЦИН", "НЕСТО", "НЕЦЕ", "НИСТА", "НИЦК", "НОЦ",
    "ПОМОЦ", "ПОМОЦИ", "ПРИЦА", "РАДИС", "РАЦХЕЛ", "РИЦХАРД", "СЛУСАЈ",
    "СТА", "СЦОТТ", "ХОЦЕС", "ХОЦЕШ", "ЦАО", "ЦЕКАЈ", "ЦЕМО", "ЦЕМУ",
    "ЦЕС", "ЦЕТЕ", "ЦЕШ", "ЦИНИ", "ЦЛАИРЕ", "ЦЛАРК", "ЦОВЕК", "ЦОВЕЦЕ",
    "ЦООЛ", "ЦУ", "ЦУО", "ЦХАРЛЕС", "ЦХАРЛИЕ", "ЦХРИС", "ЦХУЦК", "ЧЕ",
}

NONSTANDARD_SPEECH_OR_FOREIGN_NOISE = {
    "ЈЕБО", "ЈЕЛ", "АНД", "ЕНДИ", "ЈАЦК", "ЛЕЕ", "МИКЕ", "МИСС", "ОФ",
    "ООХ", "ХММ", "ХУХ",
}


def reason_for(word):
    if word in EXPLICIT_REJECT:
        return EXPLICIT_REJECT[word]
    if word in ABBREVIATIONS:
        return "скраћеница или словна ознака; скраћенице не улазе у речник"
    if word in CROATIAN_OR_NONSTANDARD:
        return "хрватски или нестандардни инфинитивни/говорни облик"
    if word in WRONGLY_JOINED:
        return "нестандардно спојено писање више речи"
    if word in MISSING_DIACRITICS_OR_BAD_TRANSLITERATION:
        return "погрешна аутоматска транслитерација или изостављен дијакритик"
    if word in NONSTANDARD_SPEECH_OR_FOREIGN_NOISE:
        return "нестандардни говорни запис или непреведен страни токен"
    return "лично име, топоним или непреведен страни токен без потврђеног заједничког читања"


def main():
    doc = json.loads(REVIEW.read_text(encoding="utf-8"))
    source_items = doc["sections"]["frequent_missing_words"]["entries"]
    words = sorted(item["word"] for item in source_items)
    snapshot = ("\n".join(words) + "\n").encode("utf-8")
    digest = hashlib.sha256(snapshot).hexdigest()
    if len(words) != EXPECTED_COUNT or digest != EXPECTED_SHA256:
        if OUT.exists():
            existing = json.loads(OUT.read_text(encoding="utf-8"))
            existing_words = sorted(e["word"] for e in existing.get("entries", []))
            existing_digest = hashlib.sha256(
                ("\n".join(existing_words) + "\n").encode("utf-8")
            ).hexdigest()
            if (len(existing_words) == EXPECTED_COUNT
                    and existing_digest == EXPECTED_SHA256):
                source_items = existing["entries"]
                words = existing_words
                digest = existing_digest
            else:
                raise SystemExit(
                    f"existing decision snapshot nije validan: "
                    f"count={len(existing_words)}, sha256={existing_digest}")
        else:
            raise SystemExit(
                f"frequency-gap snapshot se promenio: count={len(words)}, sha256={digest}"
            )

    entries = []
    for item in sorted(source_items, key=lambda value: value["word"]):
        word = item["word"]
        if word in ACCEPT:
            decision, reason = "ADD_WORD", ACCEPT[word]
        elif word in PENDING:
            decision, reason = "NEEDS_REVIEW", PENDING[word]
        else:
            decision, reason = "REJECT_CANDIDATE", reason_for(word)
        entries.append({
            "word": word,
            "decision": decision,
            "reason": reason,
            "date": "2026-07-10",
            "source": "независна лекторска ревизија frequency-gap v1.2; РСЈ/стандардна граматика као критеријум",
            "author": "Codex (GPT-5)",
            "latin_token": item["latin_token"],
            "frequency_rank": item["frequency_rank"],
        })

    counts = {decision: sum(e["decision"] == decision for e in entries)
              for decision in ("ADD_WORD", "REJECT_CANDIDATE", "NEEDS_REVIEW")}
    OUT.write_text(json.dumps({
        "description": "Ручне одлуке за frequency-gap кандидате; фреквенцијска листа је само сигнал, не извор речи.",
        "snapshot": {"count": len(words), "sha256": digest},
        "counts": counts,
        "entries": entries,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {counts}")


if __name__ == "__main__":
    main()
