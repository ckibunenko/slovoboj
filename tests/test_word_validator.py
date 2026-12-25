# -*- coding: utf-8 -*-
"""Тестови валидатора над СТВАРНИМ лексиконом (SQLite индекс).

Листа од 100+ валидних речи је верификована против изграђеног лексикона;
свака промена извора која их избаци мора да обори ове тестове.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from word_validator import InMemoryLexicon, validate_word

# 100+ валидних речи по категоријама (све потврђене у лексикону v1)
VALID_WORDS = [
    # именице у падежима
    "кућа", "куће", "кући", "кућу", "кућом", "кућама",
    "човек", "човека", "људи", "људима",
    "жена", "жене", "жени", "жену", "женама",
    "дете", "детета", "деца", "град", "града", "граду",
    "књига", "књиге", "књигу", "књигама", "вода", "воде", "води", "воду", "водом",
    # множине
    "градови", "градова", "ножеви", "ножева", "коњи", "коњима", "ђаци", "врата",
    # придеви
    "леп", "лепа", "лепо", "лепи", "лепе", "велики", "велика", "велико",
    "мали", "мала", "мало", "добар", "добра", "добро",
    # компаративи и суперлативи
    "лепши", "лепша", "најлепши", "најлепша", "бољи", "боља", "најбољи",
    "већи", "већа", "највећи", "јачи", "најјачи",
    # глаголски облици
    "радим", "радиш", "ради", "радимо", "радите", "раде",
    "радио", "радила", "радили", "радити",
    "певам", "певаш", "пева", "певамо", "певати", "певао", "певала",
    "играм", "играш", "игра", "играмо", "играти", "играо",
    # кратке функционалне речи
    "је", "не", "да", "се", "ли", "би", "ће", "смо", "сте",
    "он", "она", "оно", "ми", "ви", "они", "њих", "њима",
    "из", "од", "до", "са", "за", "на", "по", "при", "уз", "низ", "кроз", "без",
    # речи са Љ, Њ, Џ, Ђ, Ћ, Ж, Ч, Ш
    "љубав", "љубави", "њива", "њиве", "његов", "његова",
    "џеп", "џепа", "џак", "џака", "ђак", "ђака",
    "живот", "живота", "чекати", "чекам", "шума", "шуме", "шта", "што",
    # слоготворно Р
    "прст", "прста", "смрт", "смрти", "црн", "црна", "брз", "брза",
    "трг", "трга", "срце", "срца", "крв", "крви", "врх", "врха",
    # стандардизоване позајмљенице
    "филм", "филма", "кафа", "кафе", "хотел", "хотела",
    "компјутер", "компјутера", "телефон", "телефона", "музика", "музике", "такси",
    # апстрактне именице
    "радост", "радости", "мржња", "мржње", "пажња", "пажње", "сумња", "сумње",
]


class TestValidWords(unittest.TestCase):
    def test_over_100_valid_words(self):
        self.assertGreaterEqual(len(VALID_WORDS), 100)

    def test_all_valid_in_competition(self):
        for w in VALID_WORDS:
            r = validate_word(w, mode="competition")
            self.assertTrue(r.isValid, f"{w}: {r.reasonCode}")
            self.assertEqual(r.reasonCode, "VALID")

    def test_all_valid_in_home(self):
        for w in VALID_WORDS:
            self.assertTrue(validate_word(w, mode="home").isValid, w)

    def test_result_shape(self):
        r = validate_word("љубав", mode="home")
        d = r.to_dict()
        self.assertEqual(d["canonicalCyrillic"], "ЉУБАВ")
        self.assertEqual(d["canonicalLatin"], "LJUBAV")
        self.assertEqual(d["inputScript"], "cyrillic")
        self.assertEqual(d["mode"], "home")
        self.assertEqual(d["lexiconVersion"], "serbian-game-lexicon-v1")
        for key in ("isValid", "input", "normalizedInput", "reasonCode",
                    "reason", "possibleMatches"):
            self.assertIn(key, d)


class TestObligatoryLanguageCases(unittest.TestCase):
    """Обавезни језички тестови из спецификације са очекиваним канонима."""

    def test_ljubav(self):
        r = validate_word("љубав", mode="competition")
        self.assertTrue(r.isValid)
        self.assertEqual(r.canonicalCyrillic, "ЉУБАВ")

    def test_konj_latin(self):
        r = validate_word("konj", mode="competition")
        self.assertTrue(r.isValid)
        self.assertEqual(r.canonicalCyrillic, "КОЊ")  # не КОНЈ

    def test_dzep_latin(self):
        r = validate_word("džep", mode="competition")
        self.assertTrue(r.isValid)
        self.assertEqual(r.canonicalCyrillic, "ЏЕП")

    def test_injekcija_latin(self):
        r = validate_word("injekcija", mode="competition")
        self.assertTrue(r.isValid)
        self.assertEqual(r.canonicalCyrillic, "ИНЈЕКЦИЈА")  # никако ИЊЕКЦИЈА

    def test_nadziveti_latin(self):
        r = validate_word("nadživeti", mode="competition")
        self.assertTrue(r.isValid)
        self.assertEqual(r.canonicalCyrillic, "НАДЖИВЕТИ")  # никако НАЏИВЕТИ

    def test_wrong_naive_conversions_rejected(self):
        # наивне конверзије не постоје у лексикону и морају пасти
        self.assertFalse(validate_word("ињекција").isValid)
        self.assertFalse(validate_word("наџивети").isValid)


class TestInvalidWords(unittest.TestCase):
    def check(self, word, code, mode="competition", **kw):
        r = validate_word(word, mode=mode, **kw)
        self.assertFalse(r.isValid, word)
        self.assertEqual(r.reasonCode, code, f"{word}: {r.reasonCode}")
        return r

    def test_made_up_words(self):
        for w in ("зузуква", "мрквастик", "плозготина", "quixotic"):
            r = validate_word(w, mode="competition")
            self.assertFalse(r.isValid, w)

    def test_proper_nouns(self):
        r = self.check("Beograd", "PROPER_NOUN_NOT_ALLOWED")
        self.assertEqual(r.canonicalCyrillic, "БЕОГРАД")
        self.check("Марковић", "PROPER_NOUN_NOT_ALLOWED")
        self.check("Srbija", "PROPER_NOUN_NOT_ALLOWED")

    def test_removed_toponyms_review(self):
        self.check("београд", "REVIEW_REQUIRED")
        self.check("њујорк", "REVIEW_REQUIRED")
        self.check("srbija", "REVIEW_REQUIRED")

    def test_playtest_short_word_removals_review(self):
        for w in ("кам", "ине", "саш", "SEKT", "СЕКТ"):
            self.check(w, "REVIEW_REQUIRED", mode="home")

    def test_sekta_forms_remain_valid(self):
        for w in ("секта", "секте"):
            r = validate_word(w, mode="home")
            self.assertTrue(r.isValid, f"{w}: {r.reasonCode}")

    def test_length4_matica_review_removals(self):
        for w in ("џанк", "ноар", "њоња", "аксл", "риџа"):
            self.check(w, "REVIEW_REQUIRED", mode="home")

    def test_length4_review_confirmed_words_return(self):
        # издање v1.8: речи блокиране „до ручне потврде" које су потврду добиле
        for w in ("јеја", "спам", "адет", "хам", "чуњ", "мсје", "ђида", "рејв"):
            r = validate_word(w, mode="home")
            self.assertTrue(r.isValid, f"{w}: {r.reasonCode}")

    def test_length4_matica_review_protected_forms(self):
        for w in ("јоду", "кеча", "ђаку"):
            r = validate_word(w, mode="home")
            self.assertTrue(r.isValid, f"{w}: {r.reasonCode}")

    def test_brand_like(self):
        # брендови се понашају као властита имена (Titlecase унос).
        # Напомена: неке брендове (нокиа, самсунг) извор садржи малим словом
        # као одомаћене позајмљенице — документовано у known-limitations.
        self.check("Adidas", "PROPER_NOUN_NOT_ALLOWED")

    def test_acronym_with_dot(self):
        self.check("нпр.", "ABBREVIATION_NOT_ALLOWED")

    def test_url(self):
        self.check("www.sajt.rs", "NUMBER_OR_SYMBOL_NOT_ALLOWED")

    def test_numbers(self):
        self.check("123", "NUMBER_OR_SYMBOL_NOT_ALLOWED")
        self.check("реч123", "NUMBER_OR_SYMBOL_NOT_ALLOWED")

    def test_hashtag(self):
        self.check("#реч", "NUMBER_OR_SYMBOL_NOT_ALLOWED")

    def test_space(self):
        self.check("добар дан", "MULTIWORD_NOT_ALLOWED")

    def test_hyphen(self):
        self.check("ре-чи", "HYPHENATED_FORM_NOT_ALLOWED")

    def test_mixed_script(self):
        self.check("љubav", "MIXED_SCRIPT")

    def test_foreign_letters(self):
        self.check("qwert", "INVALID_CHARACTER")

    def test_too_short(self):
        self.check("а", "TOO_SHORT")
        self.check("и", "TOO_SHORT")
        self.check("о", "TOO_SHORT")
        self.check("у", "TOO_SHORT")

    def test_empty(self):
        self.check("", "EMPTY_INPUT")
        self.check("   ", "EMPTY_INPUT")


class TestVulgarPolicy(unittest.TestCase):
    def test_vulgar_rejected_by_default(self):
        for mode in ("home", "competition"):
            r = validate_word("јебати", mode=mode)
            self.assertFalse(r.isValid)
            self.assertEqual(r.reasonCode, "VULGAR_NOT_ALLOWED")

    def test_vulgar_allowed_only_in_home_with_flag(self):
        self.assertTrue(validate_word("јебати", mode="home", allow_vulgar=True).isValid)
        self.assertFalse(
            validate_word("јебати", mode="competition", allow_vulgar=True).isValid)


class TestAmbiguousLatin(unittest.TestCase):
    """Двосмислен латинични унос: обе интерпретације постоје у лексикону.

    У стварном лексикону такав пар није пронађен, па се механизам тестира
    убризганим InMemoryLexicon-ом — валидатор НЕ сме насумично да бира.
    """

    def test_ambiguous_returns_explicit_code(self):
        lex = InMemoryLexicon({"КОЊ": "ok", "КОНЈ": "ok"})
        r = validate_word("konj", mode="competition", lexicon=lex)
        self.assertFalse(r.isValid)
        self.assertEqual(r.reasonCode, "AMBIGUOUS_LATIN_INPUT")
        # Python codepoint сортирање: Њ (U+040A) < Н (U+041D)
        self.assertEqual(sorted(r.possibleMatches), ["КОЊ", "КОНЈ"])

    def test_unique_match_accepted(self):
        lex = InMemoryLexicon({"КОЊ": "ok"})
        r = validate_word("konj", mode="competition", lexicon=lex)
        self.assertTrue(r.isValid)
        self.assertEqual(r.canonicalCyrillic, "КОЊ")

    def test_cyrillic_input_never_ambiguous(self):
        lex = InMemoryLexicon({"КОЊ": "ok", "КОНЈ": "ok"})
        r = validate_word("коњ", mode="competition", lexicon=lex)
        self.assertTrue(r.isValid)
        self.assertEqual(r.canonicalCyrillic, "КОЊ")


if __name__ == "__main__":
    unittest.main()
