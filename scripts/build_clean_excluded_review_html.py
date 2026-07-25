#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Гради самостални HTML за ручну ревизију LEAVE лема из v1.4.

Улаз: `reports/clean-excluded-decisions-v1.json` кључ LEAVE — 118 лема које су
тренутно ИГРАБИЛНЕ у strict-у, а адјудикација их није ни потврдила (KEEP) ни
уклонила (REMOVE). То је последња позната класа могућих лажних прихвата у
продукцији.

Сигнали по леми (ниједан није одлука, само улаз за човека):
  * играбилни облици     — Hunspell парадигма ∩ статус `ok` у изграђеном
                           индексу; ово је „домет штете” ако лема оде у review;
  * srLex таг + фрек.    — Np-only је сигнал властитог имена (по томе је лема
                           и ушла у ову листу), заједнички таг сигнал речи;
  * OpenSubtitles фрек.  — стварна употреба у титловима (MPL-чист извор);
  * РСЈ одредница        — приватни Матица оракл (само локално, в. ниже);
  * Titlecase близнак    — извор има и „Лема” и „лема” (нпр. презиме).

ЛИЦЕНЦА: РСЈ сигнал је Матица-дериват, па излазни HTML иде у `.local/review/`
(gitignore-овано) и НЕ СМЕ да се комитује. У git идe само фајл одлука у
`reports/`, без Матица садржаја.

Употреба:
    python3 scripts/build_clean_excluded_review_html.py
"""
import gzip
import html
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from serbian_text import latin_to_cyrillic_candidates, nfc, to_canonical  # noqa: E402
from build_lexicon import load_overrides, normalize_confusables, parse_aff  # noqa: E402
from parse_srlex import iter_entries, cyrillic_key_for  # noqa: E402

RAW = ROOT / "data" / "lexicon" / "raw"
DECISIONS_IN = ROOT / "reports" / "clean-excluded-decisions-v1.json"
DECISIONS_OUT = ROOT / "reports" / "clean-excluded-leave-decisions-v1.json"
DB = ROOT / "data" / "lexicon" / "processed" / "lexicon-v1.sqlite"
RSJ_DB = ROOT / ".local" / "lexicon" / "pravi-recnik" / "lexicon.sqlite"
OUT_DIR = ROOT / ".local" / "review"
OUT = OUT_DIR / "clean-excluded-leave-review-v1.html"


def load_leave():
    d = json.loads(DECISIONS_IN.read_text(encoding="utf-8"))
    return [nfc(l) for l in d["LEAVE"]], d.get("NOTES", {})


def expand_paradigms(lemmas):
    """Hunspell парадигма за задате леме (иста експанзија као build_lexicon)."""
    sfx, pfx = parse_aff(RAW / "sr.aff")
    wanted = set(lemmas)
    out = {l: set() for l in lemmas}
    twins = set()
    with open(RAW / "sr.dic", encoding="utf-8") as f:
        next(f)
        for line in f:
            line = line.strip()
            if not line:
                continue
            word, _, flagstr = line.partition("/")
            w = normalize_confusables(nfc(word))
            if not w:
                continue
            if w[0].isupper():
                if w.lower() in wanted:
                    twins.add(w.lower())
                continue
            if w not in wanted:
                continue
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
            out[w] |= {to_canonical(f) for f in local}
    return out, twins


def playable_forms(paradigms):
    """Облици парадигме који су тренутно `ok` (валидни у strict-у)."""
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    result = {}
    for lemma, forms in paradigms.items():
        ok = []
        for form in sorted(forms):
            row = con.execute("SELECT status FROM words WHERE word = ?",
                              (form,)).fetchone()
            if row and row[0] == "ok":
                ok.append(form)
        result[lemma] = ok
    con.close()
    return result


def other_sources_for(target_forms):
    """За задате облике: које ДРУГЕ прихваћене леме их такође изводе.

    Кључно за процену штете: облик наслеђује најбољи статус свих лема које га
    изводе (в. build_lexicon.py), па блокада леме „белеш” НЕ обара БЕЛЕШКЕ ако
    их изводи прихваћена лема „белешка”. Без овога број играбилних облика је
    надуван и води на погрешну одлуку (Налаз 1 из no-signal ревизије).

    Враћа dict: облик -> set(лема које га изводе, међу прихваћеним лемама).
    """
    sfx, pfx = parse_aff(RAW / "sr.aff")
    additions, removals, vulgar_entries, homograph, _freq = load_overrides()
    blocked = {nfc(e["lemma"]) for e in removals if e.get("lemma")}
    blocked |= {nfc(e["lemma"]) for e in vulgar_entries}
    blocked |= {nfc(e["lemma"]) for e in homograph
                if e["classification"] == "PROPER_NOUN_CONFIRMED"}
    sources = {form: set() for form in target_forms}
    with open(RAW / "sr.dic", encoding="utf-8") as f:
        next(f)
        for line in f:
            line = line.strip()
            if not line:
                continue
            word, _, flagstr = line.partition("/")
            w = normalize_confusables(nfc(word))
            if not w or w[0].isupper() or w in blocked:
                continue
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
            for form in local:
                canon = to_canonical(form)
                if canon in sources:
                    sources[canon].add(w)
    return sources


def srlex_signals(lemmas):
    """Фреквенција и тагови из srLex-а за задате леме (један пролаз кроз извор)."""
    wanted = set(lemmas)
    agg = {l: {"freq_sum": 0, "common_freq_sum": 0, "proper_freq_sum": 0,
               "msd_prefixes": set(), "forms": 0} for l in lemmas}
    for e in iter_entries(RAW / "srLex_v1.3.gz"):
        key = cyrillic_key_for(e.lemma.lower(), wanted)
        if key not in wanted:
            continue
        a = agg[key]
        a["freq_sum"] += e.freq
        a["forms"] += 1
        a["msd_prefixes"].add(e.msd[:2])
        if e.is_flagged:
            a["proper_freq_sum"] += e.freq
        else:
            a["common_freq_sum"] += e.freq
    for a in agg.values():
        a["msd_prefixes"] = sorted(a["msd_prefixes"])
    return agg


def opensubtitles_signals(paradigms):
    """Фреквенција у OpenSubtitles 50k листи, збирно по целој парадигми.

    Листа носи ОБЛИКЕ, не леме, па лема попут „сењак” може да не постоји а
    „сењаци” да постоји — гледање само леме гута сигнал. Зато се броји сваки
    облик парадигме; `top_form` је најчешћи виђени облик.
    """
    form_to_lemmas = {}
    for lemma, forms in paradigms.items():
        for form in forms:
            form_to_lemmas.setdefault(form, set()).add(lemma)
    hits = {l: {"count": 0, "rank": None, "top_form": "", "forms_seen": 0}
            for l in paradigms}
    path = RAW / "opensubtitles-sr-50k-2018.txt"
    with open(path, encoding="utf-8") as f:
        for rank, line in enumerate(f, start=1):
            parts = line.split()
            if len(parts) != 2:
                continue
            token, count = parts[0].lower(), int(parts[1])
            for cand in latin_to_cyrillic_candidates(token) or []:
                canon = to_canonical(cand)
                if canon not in form_to_lemmas:
                    continue
                for lemma in form_to_lemmas[canon]:
                    h = hits[lemma]
                    h["count"] += count
                    h["forms_seen"] += 1
                    if h["rank"] is None or rank < h["rank"]:
                        h["rank"] = rank
                        h["top_form"] = canon
                break
    return hits


def rsj_signals(lemmas, paradigms):
    """Присуство у приватном РСЈ ораклу (Матица), лема + облици парадигме.

    OCR извор има рупе, па се гледа и парадигма: ако РСЈ има било који облик,
    то је сигнал у корист заједничког читања. Недоступан оракл → None.
    """
    if not RSJ_DB.exists():
        return {l: {"lemma": None, "forms": 0} for l in lemmas}
    con = sqlite3.connect(f"file:{RSJ_DB}?mode=ro", uri=True)
    out = {}
    for l in lemmas:
        lemma_hit = bool(con.execute("SELECT 1 FROM words WHERE word = ?",
                                     (to_canonical(l),)).fetchone())
        form_hits = 0
        for form in paradigms.get(l, ()):
            if con.execute("SELECT 1 FROM words WHERE word = ?", (form,)).fetchone():
                form_hits += 1
        out[l] = {"lemma": lemma_hit, "forms": form_hits}
    con.close()
    return out


def load_existing_decisions():
    if not DECISIONS_OUT.exists():
        return {}
    d = json.loads(DECISIONS_OUT.read_text(encoding="utf-8"))
    return {i["lemma"]: i for i in d.get("items", [])}


def build_items():
    lemmas, notes = load_leave()
    paradigms, twins = expand_paradigms(lemmas)
    playable = playable_forms(paradigms)
    all_playable = {f for forms in playable.values() for f in forms}
    sources = other_sources_for(all_playable)
    # облици који зависе ИСКЉУЧИВО од ове леме = прави домет штете
    exclusive = {
        lemma: [f for f in forms if sources.get(f, set()) <= {lemma}]
        for lemma, forms in playable.items()
    }
    srlex = srlex_signals(lemmas)
    subs = opensubtitles_signals({l: set(f) for l, f in exclusive.items()})
    rsj = rsj_signals(lemmas, {l: set(f) for l, f in exclusive.items()})
    previous = load_existing_decisions()

    items = []
    for lemma in lemmas:
        sl = srlex[lemma]
        prev = previous.get(lemma, {})
        shared = [f for f in playable[lemma] if f not in set(exclusive[lemma])]
        items.append({
            "lemma": lemma,
            "decision": prev.get("decision", "undecided"),
            "note": prev.get("note", ""),
            "playable_forms": exclusive[lemma],
            "playable_count": len(exclusive[lemma]),
            "shared_forms": shared[:8],
            "shared_count": len(shared),
            "paradigm_size": len(paradigms[lemma]),
            "srlex_freq": sl["freq_sum"],
            "srlex_common_freq": sl["common_freq_sum"],
            "srlex_proper_freq": sl["proper_freq_sum"],
            "srlex_msd": sl["msd_prefixes"],
            "subs_count": subs[lemma]["count"],
            "subs_rank": subs[lemma]["rank"],
            "subs_top_form": subs[lemma]["top_form"],
            "subs_forms_seen": subs[lemma]["forms_seen"],
            "rsj": rsj[lemma]["lemma"],
            "rsj_forms": rsj[lemma]["forms"],
            "titlecase_twin": lemma in twins,
            "length": len(lemma),
            "hint": notes.get(lemma, ""),
        })
    # ризик = колико је реч видљива у игри и корпусу; највидљивије прво
    items.sort(key=lambda i: (-(i["subs_count"] or 0), -i["srlex_common_freq"],
                              -i["playable_count"], i["lemma"]))
    return items


HTML_TEMPLATE = """<!doctype html>
<html lang="sr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ревизија LEAVE лема — иде / не иде у речник</title>
<style>
:root {{
  --bg: #f5efe4; --paper: #fffaf0; --ink: #28231b; --muted: #736b5e;
  --line: #d6cbb9; --green: #2f5d3d; --green-soft: #e8f1e8;
  --red: #b4473f; --red-soft: #fae7e2; --blue: #376da8; --gold: #8b6936;
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  color: var(--ink); background: var(--bg); }}
header {{ position: sticky; top: 0; z-index: 5; padding: 14px 18px 12px;
  background: rgba(245,239,228,.96); border-bottom: 1px solid var(--line);
  backdrop-filter: blur(10px); }}
h1 {{ margin: 0 0 4px; font-size: clamp(1.25rem, 2.6vw, 1.8rem); }}
.sub {{ color: var(--muted); font-size: .85rem; margin: 0 0 10px; }}
.toolbar {{ display: grid; grid-template-columns: minmax(200px,1fr) repeat(3, minmax(130px,190px));
  gap: 10px; align-items: end; }}
label {{ display: grid; gap: 4px; color: var(--muted); font-size: .76rem; font-weight: 700; }}
input, select, textarea {{ width: 100%; border: 1px solid var(--line); border-radius: 8px;
  background: #fff; color: var(--ink); font: inherit; padding: 8px 10px; }}
main {{ padding: 14px 18px 28px; }}
.stats {{ display: grid; grid-template-columns: repeat(5, minmax(110px,1fr)); gap: 10px;
  margin-bottom: 12px; }}
.stat {{ background: var(--paper); border: 1px solid var(--line); border-radius: 8px;
  padding: 9px 12px; }}
.stat b {{ display: block; font-size: 1.3rem; }}
.stat span {{ color: var(--muted); font-size: .78rem; font-weight: 700; }}
.progress {{ height: 6px; background: #e6dac6; border-radius: 999px; overflow: hidden;
  margin-bottom: 14px; }}
.progress i {{ display: block; height: 100%; background: var(--green); width: 0; }}
.actions {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 14px; }}
button {{ border: 1px solid var(--line); border-radius: 8px; background: #fff;
  color: var(--ink); font: inherit; font-weight: 800; padding: 8px 11px; cursor: pointer; }}
button:hover {{ filter: brightness(.97); }}
button.keep {{ border-color: #9ab59c; color: var(--green); background: var(--green-soft); }}
button.remove {{ border-color: #d39a90; color: var(--red); background: var(--red-soft); }}
button.keep.active {{ background: var(--green); color: #fff; border-color: var(--green); }}
button.remove.active {{ background: var(--red); color: #fff; border-color: var(--red); }}
button.primary {{ border-color: var(--green); background: var(--green); color: #fff; }}
.table-wrap {{ background: var(--paper); border: 1px solid var(--line);
  border-radius: 10px; overflow: hidden; }}
table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
thead {{ background: #efe5d3; color: #5f574b; text-transform: uppercase;
  font-size: .7rem; letter-spacing: .04em; }}
th, td {{ padding: 8px 9px; border-bottom: 1px solid #eadfce; vertical-align: top; }}
tbody tr:hover {{ background: #fff4de; }}
tr.undecided td {{ background: #fffdf5; }}
tr.decided-keep {{ box-shadow: inset 3px 0 0 var(--green); }}
tr.decided-remove {{ box-shadow: inset 3px 0 0 var(--red); }}
th.lemma, td.lemma {{ width: 120px; }}
th.decision, td.decision {{ width: 176px; }}
th.num, td.num {{ width: 88px; text-align: right; }}
th.sig, td.sig {{ width: 120px; }}
td.lemma {{ font-size: 1.1rem; font-weight: 900; }}
td.lemma small {{ display: block; font-size: .7rem; font-weight: 700; color: var(--muted); }}
.badge {{ display: inline-flex; align-items: center; min-height: 22px; border-radius: 999px;
  padding: 2px 8px; font-size: .74rem; font-weight: 900; }}
.badge.yes {{ background: var(--green-soft); color: var(--green); }}
.badge.no {{ background: var(--red-soft); color: var(--red); }}
.badge.neutral {{ background: #e8eef5; color: var(--blue); }}
.badge.warn {{ background: #fbefd2; color: var(--gold); }}
.decision-buttons {{ display: flex; gap: 6px; }}
.decision-buttons button {{ flex: 1; padding: 6px 4px; font-size: .74rem; }}
.forms {{ font-size: .8rem; color: var(--muted); overflow-wrap: anywhere; }}
.forms b {{ color: var(--ink); }}
details summary {{ cursor: pointer; font-size: .78rem; font-weight: 700; color: var(--blue); }}
.hidden {{ display: none !important; }}
#export-panel {{ margin-top: 14px; display: grid; gap: 8px; }}
#export-text {{ min-height: 240px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: .8rem; }}
.legend {{ background: var(--paper); border: 1px solid var(--line); border-radius: 10px;
  padding: 12px 14px; margin-bottom: 14px; font-size: .84rem; color: var(--muted); }}
.legend b {{ color: var(--ink); }}
.legend ul {{ margin: 6px 0 0; padding-left: 20px; }}
@media (max-width: 1100px) {{
  .toolbar {{ grid-template-columns: 1fr 1fr; }}
  .stats {{ grid-template-columns: 1fr 1fr; }}
  table {{ min-width: 1080px; }}
  .table-wrap {{ overflow-x: auto; }}
}}
</style>
</head>
<body>
<header>
  <h1>Ревизија LEAVE лема — иде / не иде у речник</h1>
  <p class="sub">{count} лема које су <b>тренутно играбилне</b> у strict-у, без потврде.
     Одлуке се чувају у прегледачу; на крају „Прикажи JSON“ → пошаљи Клоду.</p>
  <div class="toolbar">
    <label>Претрага
      <input id="search" placeholder="нпр. сењак, медина">
    </label>
    <label>Одлука
      <select id="decision-filter">
        <option value="undecided">без одлуке</option>
        <option value="all">све</option>
        <option value="keep">иде у речник</option>
        <option value="remove">не иде</option>
      </select>
    </label>
    <label>РСЈ одредница
      <select id="rsj-filter">
        <option value="all">све</option>
        <option value="yes">има у РСЈ</option>
        <option value="no">нема у РСЈ</option>
      </select>
    </label>
    <label>Видљивост у игри
      <select id="vis-filter">
        <option value="all">све</option>
        <option value="subs">има у титловима</option>
        <option value="short">кратке (2–4 слова)</option>
      </select>
    </label>
  </div>
</header>
<main>
  <section class="legend">
    <b>Како одлучити.</b> Питање је само: <b>да ли је ово обична српска реч</b>
    (па сме да се одигра), или је искључиво име/топоним/презиме?
    <ul>
      <li><b>Играбилно</b> — колико речи зависи <i>искључиво</i> од ове леме;
          само те престају да важе ако кажеш „не иде“. „Дељени“ облици имају
          другу прихваћену лему и остају важећи (нпр. БЕЛЕШКЕ преко „белешка“),
          па не смеју да утичу на одлуку.</li>
      <li><b>РСЈ</b> — има ли леме у Матичином речнику (најјачи сигнал да је реч);
          одсуство није доказ (OCR даје лажне негативе).</li>
      <li><b>Титлови</b> — стварна употреба у говору; висока фреквенција уз
          „нема у РСЈ“ обично значи име из филмова.</li>
      <li><b>srLex Np</b> — све леме овде имају таг властитог имена; колона
          показује и има ли <i>заједнички</i> таг (сигнал у корист речи).</li>
      <li><b>Близнак</b> — извор има и „Лема“ великим словом (презиме/место).</li>
    </ul>
  </section>
  <section class="stats">
    <div class="stat"><b id="stat-shown">0</b><span>приказано</span></div>
    <div class="stat"><b id="stat-keep">0</b><span>иде у речник</span></div>
    <div class="stat"><b id="stat-remove">0</b><span>не иде</span></div>
    <div class="stat"><b id="stat-undecided">0</b><span>без одлуке</span></div>
    <div class="stat"><b id="stat-all">0</b><span>укупно</span></div>
  </section>
  <div class="progress"><i id="progress-bar"></i></div>
  <section class="actions">
    <button id="reset-filters">Очисти филтере</button>
    <button id="reset-decisions">Врати све на „без одлуке“</button>
    <button id="export-json" class="primary">Прикажи JSON за примену</button>
  </section>
  <section class="table-wrap">
    <table>
      <thead>
        <tr>
          <th class="lemma">Лема</th>
          <th class="decision">Одлука</th>
          <th class="num">Играбилно</th>
          <th class="sig">РСЈ</th>
          <th class="num">Титлови</th>
          <th class="sig">srLex</th>
          <th>Облици у игри / напомена</th>
        </tr>
      </thead>
      <tbody id="rows"></tbody>
    </table>
  </section>
  <section id="export-panel" class="hidden">
    <button id="copy-json" class="primary">Копирај JSON</button>
    <textarea id="export-text" readonly></textarea>
  </section>
</main>
<script id="review-data" type="application/json">{data}</script>
<script>
const STORAGE_KEY = "recmec-clean-excluded-leave-v1";
const data = JSON.parse(document.getElementById("review-data").textContent);
const decisions = new Map(data.items.map((i) => [i.lemma, i.decision || "undecided"]));
const notes = new Map(data.items.map((i) => [i.lemma, i.note || ""]));
try {{
  const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
  if (saved && saved.items) {{
    saved.items.forEach((i) => {{
      if (decisions.has(i.lemma)) {{
        if (["keep", "remove", "undecided"].includes(i.decision)) decisions.set(i.lemma, i.decision);
        if (typeof i.note === "string") notes.set(i.lemma, i.note);
      }}
    }});
  }}
}} catch (err) {{}}

const rowsEl = document.getElementById("rows");
const searchEl = document.getElementById("search");
const decisionFilter = document.getElementById("decision-filter");
const rsjFilter = document.getElementById("rsj-filter");
const visFilter = document.getElementById("vis-filter");

function exportDoc() {{
  return {{
    description: "Ручне одлуке за LEAVE леме из v1.4 (clean-excluded). " +
      "keep = потврђена заједничка реч (gate must_accept); " +
      "remove = властито име (removals override, цела парадигма у review); " +
      "undecided = још без одлуке, остаје играбилно.",
    source: "clean-excluded-decisions-v1.json кључ LEAVE",
    reviewer: "Александар (ручна ревизија)",
    items: data.items.map((i) => ({{
      lemma: i.lemma,
      decision: decisions.get(i.lemma),
      note: notes.get(i.lemma) || "",
    }})),
  }};
}}

function persist() {{
  localStorage.setItem(STORAGE_KEY, JSON.stringify(exportDoc()));
}}

function matches(item) {{
  const q = searchEl.value.trim().toLowerCase();
  const current = decisions.get(item.lemma);
  if (decisionFilter.value !== "all" && current !== decisionFilter.value) return false;
  if (rsjFilter.value === "yes" && item.rsj !== true) return false;
  if (rsjFilter.value === "no" && item.rsj === true) return false;
  if (visFilter.value === "subs" && !(item.subs_count > 0)) return false;
  if (visFilter.value === "short" && item.length > 4) return false;
  if (!q) return true;
  return [item.lemma, item.hint, ...(item.playable_forms || [])]
    .join(" ").toLowerCase().includes(q);
}}

function rsjBadge(item) {{
  const forms = item.rsj_forms || 0;
  const extra = forms ? `<div class="forms">${{forms}} облика</div>` : "";
  if (item.rsj === true) return '<span class="badge yes">лема</span>' + extra;
  if (item.rsj === false) {{
    if (forms) return '<span class="badge warn">само облици</span>' + extra;
    return '<span class="badge no">нема</span>';
  }}
  return '<span class="badge neutral">н/д</span>';
}}

function srlexBadge(item) {{
  const common = item.srlex_common_freq || 0;
  const label = item.srlex_msd.join(",") || "—";
  const cls = common > 0 ? "warn" : "neutral";
  return `<span class="badge ${{cls}}">${{label}}</span>` +
    (common > 0 ? `<div class="forms">зајед. ${{common}}</div>` : "");
}}

function render() {{
  const filtered = data.items.filter(matches);
  rowsEl.innerHTML = "";
  const frag = document.createDocumentFragment();
  filtered.forEach((item) => {{
    const current = decisions.get(item.lemma);
    const tr = document.createElement("tr");
    tr.className = current === "undecided" ? "undecided" : "decided-" + current;
    const shown = (item.playable_forms || []).slice(0, 8).join(", ");
    const rest = Math.max(0, (item.playable_forms || []).length - 8);
    tr.innerHTML = `
      <td class="lemma">${{item.lemma}}<small>${{item.length}} слова${{
        item.titlecase_twin ? " · близнак" : ""}}</small></td>
      <td class="decision">
        <div class="decision-buttons">
          <button class="keep${{current === "keep" ? " active" : ""}}" data-decision="keep">Иде</button>
          <button class="remove${{current === "remove" ? " active" : ""}}" data-decision="remove">Не иде</button>
        </div>
        <input class="note" placeholder="разлог (опционо)" value="${{escapeHtml(notes.get(item.lemma) || "")}}">
      </td>
      <td class="num"><b>${{item.playable_count}}</b><div class="forms">${{
        item.shared_count ? "+" + item.shared_count + " дељених" : "од " + item.paradigm_size}}</div></td>
      <td class="sig">${{rsjBadge(item)}}</td>
      <td class="num">${{item.subs_count || 0}}<div class="forms">${{
        item.subs_top_form ? escapeHtml(item.subs_top_form) : ""}}${{
        item.subs_rank ? " #" + item.subs_rank : ""}}</div></td>
      <td class="sig">${{srlexBadge(item)}}</td>
      <td>
        <div class="forms"><b>${{escapeHtml(shown) || "—"}}</b>${{rest ? ` … +${{rest}}` : ""}}</div>
        ${{item.shared_count ? `<details><summary>${{item.shared_count}} дељених облика — остају важећи</summary>
          <div class="forms">${{escapeHtml((item.shared_forms || []).join(", "))}}${{
            item.shared_count > 8 ? " …" : ""}}</div></details>` : ""}}
        ${{item.hint ? `<div class="forms">${{escapeHtml(item.hint)}}</div>` : ""}}
      </td>`;
    tr.querySelectorAll("button[data-decision]").forEach((btn) => {{
      btn.addEventListener("click", () => {{
        const next = btn.dataset.decision;
        decisions.set(item.lemma, decisions.get(item.lemma) === next ? "undecided" : next);
        persist();
        render();
      }});
    }});
    const noteEl = tr.querySelector("input.note");
    noteEl.addEventListener("change", () => {{
      notes.set(item.lemma, noteEl.value);
      persist();
    }});
    frag.appendChild(tr);
  }});
  rowsEl.appendChild(frag);
  renderStats(filtered);
}}

function renderStats(filtered) {{
  const all = data.items;
  const count = (value) => all.filter((i) => decisions.get(i.lemma) === value).length;
  const keep = count("keep");
  const remove = count("remove");
  const undecided = count("undecided");
  document.getElementById("stat-shown").textContent = filtered.length;
  document.getElementById("stat-keep").textContent = keep;
  document.getElementById("stat-remove").textContent = remove;
  document.getElementById("stat-undecided").textContent = undecided;
  document.getElementById("stat-all").textContent = all.length;
  const done = all.length ? Math.round(((keep + remove) / all.length) * 100) : 0;
  document.getElementById("progress-bar").style.width = done + "%";
}}

function escapeHtml(value) {{
  return String(value).replace(/[&<>"]/g, (ch) => ({{
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;",
  }}[ch]));
}}

searchEl.addEventListener("input", render);
decisionFilter.addEventListener("change", render);
rsjFilter.addEventListener("change", render);
visFilter.addEventListener("change", render);
document.getElementById("reset-filters").addEventListener("click", () => {{
  searchEl.value = "";
  decisionFilter.value = "all";
  rsjFilter.value = "all";
  visFilter.value = "all";
  render();
}});
document.getElementById("reset-decisions").addEventListener("click", () => {{
  data.items.forEach((i) => decisions.set(i.lemma, "undecided"));
  persist();
  render();
}});
document.getElementById("export-json").addEventListener("click", () => {{
  const panel = document.getElementById("export-panel");
  const text = document.getElementById("export-text");
  text.value = JSON.stringify(exportDoc(), null, 2);
  panel.classList.remove("hidden");
  text.focus();
  text.select();
}});
document.getElementById("copy-json").addEventListener("click", async () => {{
  const text = document.getElementById("export-text").value || JSON.stringify(exportDoc(), null, 2);
  await navigator.clipboard.writeText(text);
}});

render();
</script>
</body>
</html>
"""


def main():
    items = build_items()
    payload = {"description": "LEAVE леме из v1.4 (clean-excluded) за ручну ревизију",
               "count": len(items), "items": items}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    data = html.escape(json.dumps(payload, ensure_ascii=False), quote=False)
    OUT.write_text(HTML_TEMPLATE.format(data=data, count=len(items)), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(items)} лема)")
    playable = sum(i["playable_count"] for i in items)
    with_rsj = sum(1 for i in items if i["rsj"] is True)
    rsj_forms_only = sum(1 for i in items if i["rsj"] is not True and i["rsj_forms"])
    in_subs = sum(1 for i in items if i["subs_count"])
    print(f"играбилних облика укупно: {playable}; РСЈ лема: {with_rsj}; "
          f"РСЈ само облици: {rsj_forms_only}; у титловима: {in_subs}")


if __name__ == "__main__":
    main()
