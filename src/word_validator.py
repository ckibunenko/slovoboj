#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Локални валидатор речи за српску игру речи. Ради потпуно офлајн.

    from word_validator import validate_word
    r = validate_word("ljubav", mode="strict")

Правила укратко:
  * ауторитативни облик је велика ћирилица (NFC); Љ/Њ/Џ су једно слово;
  * латинични унос се решава lexicon-aware транслитерацијом: генеришу се
    сви могући ћирилични кандидати, а прихвата се САМО ако тачно један
    постоји у активном лексикону; два постојећа → AMBIGUOUS_LATIN_INPUT;
  * валидатор никад не „погађа”: непостојање у лексикону = одбијање.

CLI:
    python3 src/word_validator.py љубав
    python3 src/word_validator.py Beograd --mode strict
"""
import json
import os
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from serbian_text import (cyrillic_to_latin, detect_script, has_foreign_letters,  # noqa: E402
                          is_cyrillic_word, latin_to_cyrillic_candidates, nfc,
                          to_canonical, word_length)

LEXICON_VERSION = "serbian-game-lexicon-v1"
POLICY_VERSION = "competition-hardening-v2"
DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"
PRAVI_RECNIK_DB = Path(os.environ.get(
    "SLOVOBOJ_PRAVI_RECNIK_DB",
    Path(__file__).resolve().parent.parent / ".local" / "lexicon" / "pravi-recnik" / "lexicon.sqlite"))
MIN_LEN = 2
MODES = ("home", "competition", "standard", "strict", "beta", "pravi")

REASONS = {
    "VALID": "Реч постоји у активном лексикону.",
    "VALID_HOME_BETA_ONLY": ("Реч је прихваћена у home (beta) режиму; чека "
                             "лексикографску одлуку и НИЈЕ валидна у competition режиму."),
    "REVIEW_INTERNAL_ONLY": ("Реч је у review скупу — приказано само зато што је "
                             "укључен интерни аналитички флег; у игри НИЈЕ валидна."),
    "EMPTY_INPUT": "Унос је празан.",
    "TOO_SHORT": "Реч мора имати најмање 2 слова.",
    "INVALID_CHARACTER": "Унос садржи знак који не постоји у српској азбуци ни гајици.",
    "MIXED_SCRIPT": "Унос меша ћирилицу и латиницу.",
    "MULTIWORD_NOT_ALLOWED": "Вишечлани изрази и размаци нису дозвољени.",
    "HYPHENATED_FORM_NOT_ALLOWED": "Облици са цртицом нису дозвољени.",
    "NUMBER_OR_SYMBOL_NOT_ALLOWED": "Бројеви, симболи и интерпункција нису дозвољени.",
    "PROPER_NOUN_NOT_ALLOWED": "Лична и географска имена нису дозвољена.",
    "ABBREVIATION_NOT_ALLOWED": "Скраћенице и акроними нису дозвољени.",
    "AMBIGUOUS_LATIN_INPUT": ("Латинични унос има више могућих ћириличних облика "
                              "који постоје у лексикону — унесите реч ћирилицом."),
    "NOT_IN_LEXICON": "Реч не постоји у активном лексикону.",
    "REVIEW_REQUIRED": ("Облик је означен за лексикографску ревизију "
                        "(могуће властито име) и не признаје се."),
    "VULGAR_NOT_ALLOWED": ("Реч је означена као вулгаризам и признаје се само у "
                           "home режиму уз укључен allow_vulgar."),
}


@dataclass
class ValidationResult:
    isValid: bool
    input: str
    normalizedInput: str
    inputScript: str
    canonicalCyrillic: str = None
    canonicalLatin: str = None
    mode: str = "competition"
    lexiconVersion: str = LEXICON_VERSION
    policyVersion: str = POLICY_VERSION
    reasonCode: str = ""
    reason: str = ""
    possibleMatches: list = field(default_factory=list)

    def to_dict(self):
        return {
            "isValid": self.isValid, "input": self.input,
            "normalizedInput": self.normalizedInput, "inputScript": self.inputScript,
            "canonicalCyrillic": self.canonicalCyrillic,
            "canonicalLatin": self.canonicalLatin, "mode": self.mode,
            "lexiconVersion": self.lexiconVersion,
            "policyVersion": self.policyVersion, "reasonCode": self.reasonCode,
            "reason": self.reason, "possibleMatches": self.possibleMatches,
        }


class SqliteLexicon:
    """Runtime lookup над SQLite индексом. Отвара базу read-only."""

    def __init__(self, db_path=DEFAULT_DB):
        if not Path(db_path).exists():
            raise FileNotFoundError(
                f"нема индекса {db_path}; покрени scripts/build_lookup_index.py")
        self._con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        row = self._con.execute(
            "SELECT value FROM meta WHERE key='lexicon_version'").fetchone()
        self.version = row[0] if row else LEXICON_VERSION

    def status(self, canonical_word):
        """'ok' | 'home_only' | 'vulgar' | 'review' | None."""
        row = self._con.execute(
            "SELECT status FROM words WHERE word = ?", (canonical_word,)).fetchone()
        return row[0] if row else None


class InMemoryLexicon:
    """Мали лексикон за тестове: {реч: статус}."""

    def __init__(self, mapping, version=LEXICON_VERSION):
        self._map = dict(mapping)
        self.version = version

    def status(self, canonical_word):
        return self._map.get(canonical_word)


_default_lexicon = None
_pravi_lexicon = None


def _get_default_lexicon():
    global _default_lexicon
    if _default_lexicon is None:
        _default_lexicon = SqliteLexicon()
    return _default_lexicon


def _get_pravi_lexicon():
    global _pravi_lexicon
    if _pravi_lexicon is None:
        _pravi_lexicon = SqliteLexicon(PRAVI_RECNIK_DB)
    return _pravi_lexicon


def _accepts(status, mode, allow_vulgar):
    beta_mode = mode in ("home", "beta")
    if status == "ok":
        return True
    if status == "home_only":
        return beta_mode
    if status == "vulgar":
        return beta_mode and allow_vulgar
    return False


def validate_word(word: str, mode: str = "competition", input_script: str = "auto",
                  allow_vulgar: bool = False, internal_review_access: bool = False,
                  lexicon=None) -> ValidationResult:
    """Валидира једну реч. Никад не погађа: одлука је правило или лексикон.

    internal_review_access је ИСКЉУЧИВО за интерну анализу (извештаји,
    ревизија): третира review скуп као видљив, али са посебним reasonCode-ом;
    никад се не сме укључити у стварној партији.
    """
    if mode not in MODES:
        raise ValueError(f"mode мора бити један од {MODES}")
    lex = lexicon or (_get_pravi_lexicon() if mode == "pravi" else _get_default_lexicon())

    raw = word if isinstance(word, str) else ""
    normalized = nfc(raw).strip()

    def fail(code, script="unknown", canonical=None, matches=None):
        return ValidationResult(
            isValid=False, input=raw, normalizedInput=normalized,
            inputScript=script, canonicalCyrillic=canonical,
            canonicalLatin=cyrillic_to_latin(canonical) if canonical else None,
            mode=mode, lexiconVersion=lex.version,
            reasonCode=code, reason=REASONS[code],
            possibleMatches=matches or [])

    # 1. структурне провере (пре писма и лексикона)
    if not normalized:
        return fail("EMPTY_INPUT")
    if any(ch.isspace() for ch in normalized):
        return fail("MULTIWORD_NOT_ALLOWED", detect_script(normalized))
    script = detect_script(normalized)
    if any(ch in "-‐‑–—" for ch in normalized):
        return fail("HYPHENATED_FORM_NOT_ALLOWED", script)
    if len(normalized) > 1 and normalized.endswith(".") and normalized[:-1].isalpha():
        return fail("ABBREVIATION_NOT_ALLOWED", script)
    if any(ch.isdigit() for ch in normalized) or \
            any(not ch.isalpha() for ch in normalized):
        return fail("NUMBER_OR_SYMBOL_NOT_ALLOWED", script)
    if script == "mixed":
        return fail("MIXED_SCRIPT", "mixed")
    if has_foreign_letters(normalized):
        return fail("INVALID_CHARACTER", script)
    if input_script != "auto" and script not in (input_script, "unknown"):
        # експлицитно тражено писмо се не поклапа са стварним
        return fail("MIXED_SCRIPT", script)

    looks_proper = normalized[0].isupper() and normalized[1:] == normalized[1:].lower()

    # 2. ћирилични пут
    if script == "cyrillic":
        if not is_cyrillic_word(normalized):
            return fail("INVALID_CHARACTER", script)
        canonical = to_canonical(normalized)
        if word_length(canonical) < MIN_LEN:
            return fail("TOO_SHORT", script, canonical)
        return _lookup(lex, canonical, raw, normalized, script, mode,
                       allow_vulgar, looks_proper, internal_review_access)

    # 3. латинични пут: lexicon-aware транслитерација
    if script == "latin":
        candidates = latin_to_cyrillic_candidates(normalized)
        if not candidates:
            return fail("INVALID_CHARACTER", script)
        canonical_cands = []
        for c in candidates:
            cc = to_canonical(c)
            if cc not in canonical_cands:
                canonical_cands.append(cc)
        display = canonical_cands[0]  # стандардно читање, само за приказ
        if word_length(display) < MIN_LEN:
            return fail("TOO_SHORT", script, display)
        accepted = [c for c in canonical_cands
                    if _accepts(lex.status(c), mode, allow_vulgar)]
        if len(accepted) == 1:
            st = lex.status(accepted[0])
            code = "VALID_HOME_BETA_ONLY" if st == "home_only" else "VALID"
            return _valid(lex, accepted[0], raw, normalized, script, mode, code)
        if len(accepted) > 1:
            return fail("AMBIGUOUS_LATIN_INPUT", script, None, accepted)
        # ниједан прихваћен: погледај статусе кандидата ради тачног разлога
        statuses = {c: lex.status(c) for c in canonical_cands}
        review_hit = next((c for c, s in statuses.items()
                           if s in ("review", "home_only")), None)
        vulgar_hit = next((c for c, s in statuses.items() if s == "vulgar"), None)
        if review_hit and not looks_proper:
            return fail("REVIEW_REQUIRED", script, review_hit)
        if vulgar_hit:
            return fail("VULGAR_NOT_ALLOWED", script, vulgar_hit)
        if looks_proper:
            return fail("PROPER_NOUN_NOT_ALLOWED", script, display)
        return fail("NOT_IN_LEXICON", script, display)

    return fail("INVALID_CHARACTER", script)


def _lookup(lex, canonical, raw, normalized, script, mode, allow_vulgar,
            looks_proper, internal_review_access=False):
    status = lex.status(canonical)
    if _accepts(status, mode, allow_vulgar):
        code = "VALID_HOME_BETA_ONLY" if status == "home_only" else "VALID"
        return _valid(lex, canonical, raw, normalized, script, mode, code)
    if status == "review" and internal_review_access:
        return _valid(lex, canonical, raw, normalized, script, mode,
                      "REVIEW_INTERNAL_ONLY")
    result = ValidationResult(
        isValid=False, input=raw, normalizedInput=normalized, inputScript=script,
        canonicalCyrillic=canonical, canonicalLatin=cyrillic_to_latin(canonical),
        mode=mode, lexiconVersion=lex.version)
    if status == "review":
        code = "PROPER_NOUN_NOT_ALLOWED" if looks_proper else "REVIEW_REQUIRED"
    elif status == "home_only":
        code = "REVIEW_REQUIRED"  # хомограф без одлуке: у competition је нерешен
    elif status == "vulgar":
        code = "VULGAR_NOT_ALLOWED"
    elif looks_proper:
        code = "PROPER_NOUN_NOT_ALLOWED"
    else:
        code = "NOT_IN_LEXICON"
    result.reasonCode = code
    result.reason = REASONS[code]
    return result


def _valid(lex, canonical, raw, normalized, script, mode, code="VALID"):
    return ValidationResult(
        isValid=True, input=raw, normalizedInput=normalized, inputScript=script,
        canonicalCyrillic=canonical, canonicalLatin=cyrillic_to_latin(canonical),
        mode=mode, lexiconVersion=lex.version,
        reasonCode=code, reason=REASONS[code])


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    mode = "competition"
    allow_vulgar = "--allow-vulgar" in sys.argv
    for i, a in enumerate(sys.argv):
        if a == "--mode" and i + 1 < len(sys.argv):
            mode = sys.argv[i + 1]
    if not args or args[0] == mode:
        print("употреба: python3 src/word_validator.py <реч> "
              "[--mode pravi|standard|strict|beta] [--allow-vulgar]")
        sys.exit(2)
    r = validate_word(args[0], mode=mode, allow_vulgar=allow_vulgar)
    print(json.dumps(r.to_dict(), ensure_ascii=False, indent=2))
    sys.exit(0 if r.isValid else 1)


if __name__ == "__main__":
    main()
