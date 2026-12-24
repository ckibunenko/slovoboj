#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Изградња српског game лексикона из ревидираних сирових извора.

Фаза 3.5 (competition hardening): облици се класификују у четири скупа —

    accepted_competition   једини скуп валидан у competition режиму
    accepted_home_beta     шири скуп за home (beta) режим; НИЈЕ ауторитативан
    review_required        није валидан нигде (без интерног аналитичког флега)
    rejected               није валидан нигде, никад

Правила класификације леме:
  * Titlecase лема (Београд)                     → rejected (властито име)
  * не-ћирилица / симбол / цртица                → rejected
  * вулгарна лема (override)                     → издвојено, опциони флег
  * уклоњена лема / PROPER_NOUN_CONFIRMED        → review_required
  * хомограф без одлуке (Titlecase близанац)     → само home_beta (AMBIGUOUS)
  * хомограф GENERAL_WORD_CONFIRMED              → competition
  * чиста лема малим словом                      → competition

Облик наслеђује НАЈБОЉИ статус од свих лема које га изводе (нпр. РИМА остаје
competition преко леме „рима” иако је и генитив од уклоњеног „рим”).

Детерминистично: исти улази → бајт-идентични излази (sort + gzip mtime=0).

Употреба:
    python3 scripts/build_lexicon.py
"""
import gzip
import hashlib
import io
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from serbian_text import (CYR_LOWER, latin_to_cyrillic_candidates, nfc,  # noqa: E402
                          to_canonical)

LEXICON_VERSION = "serbian-game-lexicon-v1"
POLICY_VERSION = "competition-hardening-v2"
PUBLIC_EDITION = "takmicarski-v1.7"
PUBLIC_EDITION_DATE = "2026-12-25"
RAW = ROOT / "data" / "lexicon" / "raw"
PROCESSED = ROOT / "data" / "lexicon" / "processed"
OVERRIDES = ROOT / "data" / "lexicon" / "overrides"
OUT = ROOT / "data" / "lexicon"
REPORTS = ROOT / "reports"

MIN_LEN = 2
MAX_LEN = 15   # табла је 15×15: дужа реч не може да се одигра
FREQ_RANK_LIMIT = 5000
FREQ_MIN_COUNT = 1000
REJECT_SAMPLE_MAX = 300

# Ктетици (придеви од топонима: српски, дунавски, њујоршки, амерички) пишу се
# малим словом по Правопису и опште су речи без обзира на властиту основу —
# зато придевски облици из review/ambiguous парадигми остају у competition.
KTETIC = re.compile(r"(ск|шк|чк|ћк)(и|а|о|е|у|ог|ога|ом|оме|ој|им|има|их)$")


def ktetic_forms(forms):
    """Облици који заиста припадају придеву на -ски/-шки/-чки/-ћки.

    Сам наставак није довољан: и именице се тако завршавају (ФИЋКО,
    ВЕЉКОВИЋКА), па би облици блокиране леме прошли као ктетици. Придев се
    препознаје по томе што иста парадигма има и облик на -их (српских), који
    именице немају.
    """
    out = set()
    for form in forms:
        m = KTETIC.search(form)
        if m and form[:m.start(2)] + "их" in forms:
            out.add(form)
    return out


# Класа D: латинични конфузабли (визуелно идентични ћирилици) убачени у извор
# (нпр. SFX 448 „цoм" са латиничним o → НЕМЦОМ нестаје). Извор је непроменљив
# (hash у manifest-у), па се исправка ради при ПАРСИРАЊУ: ако токен садржи и
# ћирилицу и латинични конфузабл, латинични се мапира у ћирилични. Чист
# латинични токен (римски бројеви i/ii/l) се НЕ дира — исправно се одбацује.
CONFUSABLES = {
    "a": "а", "c": "с", "e": "е", "j": "ј", "o": "о", "p": "р", "x": "х",
    "y": "у", "A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н", "J": "Ј",
    "K": "К", "M": "М", "O": "О", "P": "Р", "T": "Т", "X": "Х", "Y": "У",
}
_CYR_RANGE = tuple("АаБбВвГгДдЂђЕеЖжЗзИиЈјКкЛлЉљМмНнЊњОоПпРрСсТтЋћУуФфХхЦцЧчЏџШш")


def normalize_confusables(token):
    """Мапира латиничне конфузабле → ћирилицу САМО у мешаном (ћир+лат) токену."""
    if not token:
        return token
    has_cyr = any(ch in _CYR_RANGE for ch in token)
    has_conf = any(ch in CONFUSABLES for ch in token)
    if has_cyr and has_conf:
        return "".join(CONFUSABLES.get(ch, ch) for ch in token)
    return token


def parse_aff(path):
    """Парсира SFX/PFX групе: flag → листа (strip, add) односно листа prefix."""
    sfx = defaultdict(list)
    pfx = defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for line in f:
            p = line.split()
            if len(p) < 4:
                continue
            kind, flag = p[0], p[1]
            if p[2] in ("Y", "N"):      # заглавље групе
                continue
            if kind == "SFX":
                strip = "" if p[2] == "0" else normalize_confusables(p[2])
                add = "" if p[3] == "0" else normalize_confusables(p[3].split("/")[0])
                sfx[flag].append((strip, add))
            elif kind == "PFX":
                add = "" if p[3] == "0" else normalize_confusables(p[3].split("/")[0])
                pfx[flag].append(add)
    return sfx, pfx


def load_overrides():
    def load(name, keys, extra_required=()):
        data = json.loads((OVERRIDES / name).read_text(encoding="utf-8"))
        out = []
        for e in data.get("entries", []):
            required = ("reason", "date", "source", "author") + tuple(extra_required)
            missing = [f for f in required if not e.get(f)]
            if missing or not any(e.get(k) for k in keys):
                raise SystemExit(
                    f"override {name}: непотпун запис {e!r} (недостаје {missing or keys})")
            out.append(e)
        return out
    additions = load("additions-v1.json", ("word",), ("type",))
    removals = load("removals-v1.json", ("word", "lemma"), ("type",))
    vulgar = load("flag-vulgar-v1.json", ("lemma",), ("type",))
    homograph = load("homograph-decisions-v1.json", ("lemma",), ("classification",))
    frequency_gap = load(
        "frequency-gap-decisions-v1.json", ("word",), ("decision",))
    allowed_frequency_decisions = {
        "ADD_WORD", "REJECT_CANDIDATE", "NEEDS_REVIEW"}
    invalid = [e for e in frequency_gap
               if e["decision"] not in allowed_frequency_decisions]
    if invalid:
        raise SystemExit(
            f"frequency-gap-decisions-v1.json: непозната одлука {invalid[0]!r}")
    return additions, removals, vulgar, homograph, frequency_gap


def load_short_word_decisions():
    """Учитава ручно валидиране 2-3 словне речи као allow/deny листу."""
    path = REPORTS / "short-word-decisions-v1.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    keep = set()
    remove = set()
    for item in data.get("items", []):
        word = to_canonical(item.get("word", ""))
        decision = item.get("decision")
        if len(word) not in (2, 3):
            raise SystemExit(f"{path}: кратка реч мора имати 2-3 слова: {item!r}")
        if decision == "keep":
            keep.add(word)
        elif decision == "remove":
            remove.add(word)
        else:
            raise SystemExit(f"{path}: непозната одлука {decision!r} за {word}")
    overlap = keep & remove
    if overlap:
        raise SystemExit(f"{path}: конфликт keep/remove за {sorted(overlap)[:20]}")
    return keep, remove


def load_general_block_ack():
    """Свесно признати general-vs-block сукоби (в. guardrail у main)."""
    path = OVERRIDES / "general-block-ack-v1.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for e in data.get("entries", []):
        if not e.get("word") or not e.get("reason"):
            raise SystemExit(f"{path}: непотпун запис {e!r}")
        out.append(e)
    return out


def titlecase_twins(dic_path):
    """Ћириличне леме малим словом које у извору постоје и као Titlecase.

    Такве леме извор садржи намерно, а међу њима су и основне речи (или, град,
    земља…) јер многа српска места носе таква имена — зато се НЕ одбацују
    аутоматски, већ иду у home_beta док хомограф-одлука не потврди статус.
    """
    lower, title = set(), set()
    with open(dic_path, encoding="utf-8") as f:
        next(f)
        for line in f:
            w = nfc(line.strip().partition("/")[0])
            if not w:
                continue
            if w[0].isupper():
                if not (len(w) > 1 and w == w.upper()):
                    title.add(w.lower())
            elif set(w) <= CYR_LOWER:
                lower.add(w)
    return lower & title


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def write_gz_sorted(words, path: Path) -> dict:
    """Уписује сортиране речи у детерминистички gzip; враћа хешеве и бројеве."""
    text = "\n".join(sorted(words)) + "\n"
    raw_bytes = text.encode("utf-8")
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
        gz.write(raw_bytes)
    path.write_bytes(buf.getvalue())
    try:
        rel = str(path.relative_to(ROOT))
    except ValueError:
        rel = path.name
    return {"path": rel, "entries": len(words),
            "sha256_uncompressed": sha256_bytes(raw_bytes),
            "sha256_gzip": sha256_bytes(buf.getvalue())}


def main():
    PROCESSED.mkdir(parents=True, exist_ok=True)
    sfx, pfx = parse_aff(RAW / "sr.aff")
    additions, removals, vulgar_entries, homograph, frequency_gap = load_overrides()
    short_keep, short_remove = load_short_word_decisions()
    vulgar_lemmas = {nfc(e["lemma"]) for e in vulgar_entries}
    removal_lemmas = {nfc(e["lemma"]) for e in removals if e.get("lemma")}
    removal_words = {to_canonical(e["word"]) for e in removals if e.get("word")}
    general_lemmas = {nfc(e["lemma"]) for e in homograph
                      if e["classification"] == "GENERAL_WORD_CONFIRMED"}
    proper_lemmas = {nfc(e["lemma"]) for e in homograph
                     if e["classification"] == "PROPER_NOUN_CONFIRMED"}
    frequency_decisions = {to_canonical(e["word"]): e for e in frequency_gap}
    ambiguous_lemmas = titlecase_twins(RAW / "sr.dic") - general_lemmas

    rejects = Counter()
    reject_samples = defaultdict(list)
    lemma_count = 0
    forms_clean = set()      # → competition
    forms_amb = set()        # хомографи без одлуке → само home_beta
    vulgar_forms = set()
    review_forms = set()     # уклоњено/потврђено властито → review
    too_long = set()         # дуже од MAX_LEN → ван свих скупова
    general_forms = set()    # облици изведени из GENERAL_WORD_CONFIRMED лема
    amb_lemma_list = []
    amb_lemma_seen = set()

    def reject(reason, value):
        rejects[reason] += 1
        if len(reject_samples[reason]) < REJECT_SAMPLE_MAX:
            reject_samples[reason].append(value)

    with open(RAW / "sr.dic", encoding="utf-8") as f:
        next(f)  # прва линија = број записа
        for line in f:
            line = line.strip()
            if not line:
                continue
            lemma_count += 1
            word, _, flagstr = line.partition("/")
            w = normalize_confusables(nfc(word))  # класа D: корејa/папратиштe
            if not w:
                reject("prazan_zapis", line)
                continue
            if w[0].isupper():
                reject("vlastito_ime_veliko_slovo", w)
                continue
            if not set(w) <= CYR_LOWER:
                if any(ch in "-_'" for ch in w):
                    reject("crtica_ili_simbol", w)
                else:
                    reject("nije_cirilica", w)
                continue

            # експанзија: лема + суфикси + (не-/нај-) префикси, cross-product
            flags = flagstr.split(",") if flagstr else []
            local = {w}
            for fl in flags:
                for strip, add in sfx.get(fl, []):
                    if strip and not w.endswith(strip):
                        continue
                    form = (w[:-len(strip)] if strip else w) + add
                    if form:
                        local.add(form)
            prefixes = [p for fl in flags for p in pfx.get(fl, [])]
            if prefixes:
                local |= {p + f for p in prefixes for f in local}

            if w in vulgar_lemmas:
                target = vulgar_forms
            elif w in removal_lemmas or w in proper_lemmas:
                target = review_forms
            elif w in ambiguous_lemmas:
                target = forms_amb
                if w not in amb_lemma_seen:
                    amb_lemma_seen.add(w)
                    amb_lemma_list.append(w)
            else:
                target = forms_clean
            is_general = w in general_lemmas
            ktetics = (set() if target is forms_clean or target is vulgar_forms
                       else ktetic_forms(local))
            for form in local:
                canon = to_canonical(form)
                if len(canon) < MIN_LEN:
                    reject("krace_od_2_slova", canon)
                    continue
                if len(canon) > MAX_LEN:
                    too_long.add(canon)
                    continue
                if is_general:
                    general_forms.add(canon)
                if form in ktetics:
                    forms_clean.add(canon)  # ктетик: општа реч по Правопису
                else:
                    target.add(canon)

    # изричито додата реч има предност над истим обликом вулгарне леме
    # (нпр. СРАСТЕ од „срасти”, који изводи и вулгарна лема)
    vulgar_forms -= {to_canonical(e["word"]) for e in additions}

    # облик наслеђује најбољи статус: competition > home_beta > review
    forms_clean -= vulgar_forms
    forms_amb -= forms_clean
    forms_amb -= vulgar_forms
    review_forms -= forms_clean
    review_forms -= forms_amb   # облик доступан у home_beta не иде у review
    review_forms -= vulgar_forms

    # override-и над канонским скупом
    for e in additions:
        forms_clean.add(to_canonical(e["word"]))
    for e in frequency_gap:
        if e["decision"] == "ADD_WORD":
            forms_clean.add(to_canonical(e["word"]))
    forms_clean -= removal_words   # уклањање појединачног облика је апсолутно
    forms_amb -= removal_words
    review_forms |= removal_words
    review_forms -= forms_clean
    review_forms -= vulgar_forms   # облик вулгарне леме остаје у vulgar скупу,
    # чак и ако је раније био form-level уклоњен (нпр. УСРА: аорист од усрати
    # + стара length-4 блокада) — скупови морају остати дисјунктни

    # Aleksandrova ручна ревизија свих 2-3 словних речи је ауторитативна.
    # Ово намерно има јачи приоритет од titlecase/homograph heuristike.
    forms_clean |= short_keep
    forms_clean -= short_remove
    forms_amb -= short_keep | short_remove
    review_forms |= short_remove - vulgar_forms   # нпр. ЈЕБ остаје само у vulgar
    review_forms -= short_keep

    # Guardrail (класа A): облик изведен из GENERAL_WORD_CONFIRMED леме, а
    # блокиран преко short_remove/removal, је сукоб две одлуке (узрок ОМ бага —
    # тихо погрешно разрешење). Сваки такав сукоб мора бити СВЕСНО признат у
    # general-block-ack-v1.json; непризнат сукоб гаси билд да не прође нечујно.
    ack_blocked = {to_canonical(e["word"])
                   for e in load_general_block_ack()}
    general_blocked = general_forms & (short_remove | removal_words)
    unacknowledged = general_blocked - ack_blocked
    if unacknowledged:
        raise SystemExit(
            "GENERAL-vs-BLOCK непризнати сукоби (реши у overrides или признај у "
            f"general-block-ack-v1.json): {sorted(unacknowledged)}")

    over = [w for s in (forms_clean, forms_amb, review_forms, vulgar_forms)
            for w in s if len(w) > MAX_LEN]
    if over:
        raise SystemExit(f"облици дужи од {MAX_LEN} слова у overrides: {over[:10]}")

    competition = forms_clean
    home_beta = forms_clean | forms_amb
    forms_amb = home_beta - competition

    # review кандидати: честе речи са фреквенцијске листе које нису нигде
    freq_missing = {}
    with open(RAW / "opensubtitles-sr-50k-2018.txt", encoding="utf-8") as f:
        for rank, line in enumerate(f, 1):
            if rank > FREQ_RANK_LIMIT:
                break
            parts = line.split()
            if len(parts) != 2:
                continue
            token, cnt = parts[0], int(parts[1])
            if cnt < FREQ_MIN_COUNT or len(token) < MIN_LEN:
                continue
            cands = latin_to_cyrillic_candidates(token)
            if not cands:
                continue
            canonical_cands = [to_canonical(c) for c in cands]
            if len(canonical_cands[0]) > MAX_LEN:
                continue
            if any(c in home_beta or c in vulgar_forms or c in review_forms
                   for c in canonical_cands):
                continue
            prior_decision = frequency_decisions.get(canonical_cands[0])
            if prior_decision and prior_decision["decision"] == "REJECT_CANDIDATE":
                continue
            freq_missing[canonical_cands[0]] = {
                "word": canonical_cands[0],
                "all_candidates": canonical_cands,
                "latin_token": token,
                "frequency_rank": rank,
                "frequency_count": cnt,
                "reason": "FREQUENT_WORD_MISSING_FROM_SOURCE",
                "source": "opensubtitles-sr-50k",
                "detectedBy": "frequency-gap-analysis",
                "reviewPriority": "medium",
                "competitionAllowed": False,
                "homeAllowed": False,
            }
            review_forms.add(canonical_cands[0])

    # излази (детерминистички gzip)
    comp_info = write_gz_sorted(competition, PROCESSED / "accepted-competition-v1.txt.gz")
    home_info = write_gz_sorted(home_beta, PROCESSED / "accepted-home-beta-v1.txt.gz")
    vulg_info = write_gz_sorted(vulgar_forms, PROCESSED / "vulgar-flagged-v1.txt.gz")
    review_info = write_gz_sorted(review_forms, PROCESSED / "review-required-forms-v1.txt.gz")
    amb_info = write_gz_sorted(forms_amb, PROCESSED / "home-beta-only-forms-v1.txt.gz")

    total_generated = len(forms_clean | forms_amb | vulgar_forms | review_forms)
    stats = {
        "lexicon_version": LEXICON_VERSION,
        "policy_version": POLICY_VERSION,
        "raw_lemmas": lemma_count,
        "rejected_lemmas_by_reason": dict(rejects),
        "accepted_lemmas": lemma_count - sum(rejects.values()),
        "hunspell_generated_forms_total": total_generated,
        "max_length": MAX_LEN,
        "forms_over_max_length": len(too_long),
        "accepted_competition": len(competition),
        "accepted_home_beta": len(home_beta),
        "home_beta_only": len(forms_amb),
        "vulgar_flagged": len(vulgar_forms),
        "review_required_forms": len(review_forms),
        "review_frequent_missing": len(freq_missing),
        "ambiguous_lemmas_pending": len(amb_lemma_list),
        "homograph_decisions": {
            "GENERAL_WORD_CONFIRMED": len(general_lemmas),
            "PROPER_NOUN_CONFIRMED": len(proper_lemmas),
            "AMBIGUOUS_NEEDS_REVIEW_default": len(amb_lemma_list),
        },
        "overrides": {"additions": len(additions), "removals": len(removals),
                      "frequency_gap_decisions": len(frequency_gap),
                      "frequency_gap_additions": sum(
                          e["decision"] == "ADD_WORD" for e in frequency_gap),
                      "frequency_gap_rejections": sum(
                          e["decision"] == "REJECT_CANDIDATE" for e in frequency_gap),
                      "removal_lemmas": sorted(removal_lemmas),
                      "vulgar_lemmas": sorted(vulgar_lemmas),
                      "short_word_keep": len(short_keep),
                      "short_word_remove": len(short_remove)},
    }
    (PROCESSED / "build-stats-v1.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    # преглед review уноса за classify скрипту (лема-ниво + фреквенцијски)
    review_meta = {
        "removed_or_proper": [
            {"word": to_canonical(l), "scope": "lemma_paradigm",
             "reason": "PROPER_NOUN_CONFIRMED" if l in proper_lemmas else "POSSIBLE_PROPER_NOUN",
             "source": "hunspell",
             "detectedBy": ("homograph-decisions" if l in proper_lemmas
                            else "manual-removals-override"),
             "reviewPriority": "high", "competitionAllowed": False, "homeAllowed": False}
            for l in sorted(removal_lemmas | proper_lemmas)
        ],
        "ambiguous_lemmas": [
            {"word": to_canonical(l), "scope": "lemma_paradigm",
             "reason": "POSSIBLE_PROPER_NOUN", "source": "hunspell",
             "detectedBy": "titlecase-twin-heuristic", "reviewPriority": "medium",
             "competitionAllowed": False, "homeAllowed": True}
            for l in sorted(amb_lemma_list)
        ],
        "frequent_missing": [freq_missing[k] for k in sorted(freq_missing)],
    }
    (PROCESSED / "review-meta-v1.json").write_text(
        json.dumps(review_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (PROCESSED / "reject-samples-v1.json").write_text(
        json.dumps({k: v for k, v in reject_samples.items()},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "lexicon_version": LEXICON_VERSION,
        "policy_version": POLICY_VERSION,
        "public_edition": {
            "name": PUBLIC_EDITION,
            "date": PUBLIC_EDITION_DATE,
            "profile": "strict",
            "label": "Отворени такмичарски речник речи (RečMeč)",
            "note": ("Јавно име/веха за competition (strict) профил на овом "
                     "снапшоту: горња граница од 15 слова, проширена листа "
                     "вулгаризама, пуна промена етнонима и допуњени "
                     "компаративи. Није "
                     "нови технички профил у апликацији — strict/competition "
                     "остаје исти API назив. Историја издања: "
                     "docs/takmicarski-recnik-changelog.md"),
        },
        "built_with": "scripts/build_lexicon.py",
        "sources": [
            {
                "name": "Serbian Hunspell spelling dictionary (Cyrillic)",
                "author": "Milutin Smiljanić",
                "url": ("https://github.com/LibreOffice/dictionaries/tree/"
                        "5fe575dbcfeb789e2ab2d9731b88ac0dacc4f453/sr"),
                "license": ("тролиценца по избору, дословно из README.txt: „GNU LGPL "
                            "version 3 or later / MPL version 2 or later / GNU GPL "
                            "version 3 or later”; овај пројекат бира MPL 2.0"),
                "downloaded": "2026-07-04",
                "files": {
                    "sr.aff": "068bd94a48136ceb577a5a794097024af6ab7fbd82a6f75cad0531cc3bb92e0a",
                    "sr.dic": "48f4590eb63c2337a53c5a3b89b9071a80ee0d13d786c639a66744ce53803c20",
                },
                "raw_records": 251549,
                "role": "једини извор речи (леме + афиксна правила); морфолошка база, НЕ аутоматски competition лексикон",
                "limitations": ("правописни речник: нема ознака врсте речи, регистра, "
                                "архаизама ни вулгарности; властита имена се препознају "
                                "само по великом почетном слову"),
            },
            {
                "name": "FrequencyWords sr_50k (OpenSubtitles 2018)",
                "author": "Hermit Dave",
                "url": ("https://github.com/hermitdave/FrequencyWords/blob/"
                        "0e18d96445b6cb9a8ca34ab2f88b5056785ac378/content/2018/sr/sr_50k.txt"),
                "license": "CC-BY-SA-4.0",
                "downloaded": "2026-07-04",
                "files": {"opensubtitles-sr-50k-2018.txt":
                          "c84eaf5e324fe5deb0aa491935bff5e9338b6cd687f6f7aacc56988594a39859"},
                "raw_records": 50000,
                "role": "САМО мерење покривености и review_required предлози; није извор речи",
                "limitations": "титлови: колоквијално, има буке и не-српских токена",
            },
        ],
        "artifacts": {
            "competition": comp_info,
            "home_beta": home_info,
            "home_beta_only": amb_info,
            "vulgar_flagged": vulg_info,
            "review_required_forms": review_info,
        },
        "stats": stats,
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"леме: {lemma_count} | одбачено: {dict(rejects)}")
    print(f"competition: {len(competition)} | home_beta: {len(home_beta)} "
          f"(+{len(forms_amb)} само-beta) | вулгарно: {len(vulgar_forms)} | "
          f"review: {len(review_forms)}")
    print(f"хомограф одлуке: {len(general_lemmas)} GENERAL, {len(proper_lemmas)} PROPER; "
          f"без одлуке: {len(amb_lemma_list)} лема")
    print("✓ артефакти, manifest и review метаподаци уписани")


if __name__ == "__main__":
    main()
