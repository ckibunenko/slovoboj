#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Гради самостални HTML за ручну ревизију ambiguous хомографа.

Улаз: reports/homograph-review-input-v1.json (+ постојеће одлуке из
reports/homograph-review-decisions-v1.json ако су уређиване). Излаз:
reports/homograph-review-v1.html — отвори у browseru, одлучуј дугмадима
(прогрес се чува у localStorage), па „Прикажи JSON за примену" и снимити у
reports/homograph-review-decisions-v1.json.
"""
import html
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
INPUT = REPORTS / "homograph-review-input-v1.json"
DECISIONS = REPORTS / "homograph-review-decisions-v1.json"
OUT = REPORTS / "homograph-review-v1.html"


HTML_TEMPLATE = """<!doctype html>
<html lang="sr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ревизија хомографа</title>
<style>
:root {{
  --bg: #f5efe4;
  --paper: #fffaf0;
  --ink: #28231b;
  --muted: #736b5e;
  --line: #d6cbb9;
  --green: #2f5d3d;
  --green-soft: #e8f1e8;
  --red: #b4473f;
  --red-soft: #fae7e2;
  --blue: #376da8;
  --gold: #8b6936;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  color: var(--ink);
  background: var(--bg);
}}
header {{
  position: sticky;
  top: 0;
  z-index: 5;
  padding: 16px 18px 12px;
  background: rgba(245, 239, 228, .96);
  border-bottom: 1px solid var(--line);
  backdrop-filter: blur(10px);
}}
h1 {{ margin: 0 0 10px; font-size: clamp(1.4rem, 3vw, 2rem); }}
.lede {{ margin: 0 0 12px; color: var(--muted); max-width: 1050px; line-height: 1.45; }}
.toolbar {{
  display: grid;
  grid-template-columns: minmax(220px, 1fr) repeat(3, minmax(150px, 210px));
  gap: 10px;
  align-items: end;
}}
label {{ display: grid; gap: 4px; color: var(--muted); font-size: .78rem; font-weight: 700; }}
input, select, textarea {{
  width: 100%;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #fff;
  color: var(--ink);
  font: inherit;
  padding: 9px 10px;
}}
main {{ padding: 16px 18px 28px; }}
.stats {{
  display: grid;
  grid-template-columns: repeat(5, minmax(120px, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}}
.stat {{
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 10px 12px;
}}
.stat b {{ display: block; font-size: 1.35rem; }}
.stat span {{ color: var(--muted); font-size: .8rem; font-weight: 700; }}
.actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0 0 14px;
}}
button {{
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #fff;
  color: var(--ink);
  font: inherit;
  font-weight: 800;
  padding: 8px 11px;
  cursor: pointer;
}}
button:hover {{ filter: brightness(.97); }}
button.general {{ border-color: #9ab59c; color: var(--green); background: var(--green-soft); }}
button.proper {{ border-color: #d39a90; color: var(--red); background: var(--red-soft); }}
button.skip {{ border-color: var(--line); color: var(--muted); }}
button.primary {{ border-color: var(--green); background: var(--green); color: #fff; }}
.table-wrap {{
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 10px;
  overflow: hidden;
}}
table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
thead {{ background: #efe5d3; color: #5f574b; text-transform: uppercase; font-size: .72rem; letter-spacing: .04em; }}
th, td {{ padding: 8px 9px; border-bottom: 1px solid #eadfce; vertical-align: top; }}
tbody tr:hover {{ background: #fff4de; }}
th.rank, td.rank {{ width: 52px; text-align: right; color: var(--muted); }}
th.lemma, td.lemma {{ width: 120px; }}
th.decision, td.decision {{ width: 210px; }}
th.freq, td.freq {{ width: 130px; }}
th.signals, td.signals {{ width: 110px; }}
td.lemma {{ font-size: 1.15rem; font-weight: 900; }}
.badge {{
  display: inline-flex;
  align-items: center;
  min-height: 24px;
  border-radius: 999px;
  padding: 3px 8px;
  font-size: .76rem;
  font-weight: 900;
}}
.badge.general {{ background: var(--green-soft); color: var(--green); }}
.badge.proper {{ background: var(--red-soft); color: var(--red); }}
.badge.skip {{ background: #eee7da; color: var(--muted); }}
.badge.sig {{ background: #e8eef5; color: var(--blue); margin-right: 4px; }}
.decision-buttons {{ display: flex; gap: 6px; }}
.decision-buttons button {{
  flex: 1;
  padding: 5px 7px;
  font-size: .78rem;
}}
.muted {{ color: var(--muted); }}
.gloss {{ overflow-wrap: anywhere; }}
.forms {{ overflow-wrap: anywhere; color: var(--muted); font-size: .85rem; }}
.hidden {{ display: none !important; }}
#export-panel {{
  margin-top: 14px;
  display: grid;
  gap: 8px;
}}
#export-text {{ min-height: 220px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .82rem; }}
@media (max-width: 980px) {{
  .toolbar {{ grid-template-columns: 1fr 1fr; }}
  .stats {{ grid-template-columns: 1fr 1fr; }}
  table {{ min-width: 980px; }}
  .table-wrap {{ overflow-x: auto; }}
}}
</style>
</head>
<body>
<header>
  <h1>Ревизија хомографа (општа реч или властито име?)</h1>
  <p class="lede">За сваку лему изабери <b>реч</b> ако има бар једно
  стандардно заједничко значење, <b>име</b> ако има само властито читање,
  или <b>остави</b> ако ниси сигуран. Сигнали су само помоћ, не аутоматска
  пресуда. Напредак се чува у овом прегледачу. На крају кликни
  <b>Преузми JSON</b> и пошаљи ми тај фајл.</p>
  <div class="toolbar">
    <label>Претрага
      <input id="search" placeholder="нпр. боја, кипар">
    </label>
    <label>Одлука
      <select id="decision-filter">
        <option value="undecided">без одлуке</option>
        <option value="all">све</option>
        <option value="GENERAL_WORD_CONFIRMED">општа реч</option>
        <option value="PROPER_NOUN_CONFIRMED">властито име</option>
      </select>
    </label>
    <label>Предлог
      <select id="suggestion-filter">
        <option value="all">сви</option>
        <option value="GENERAL_WORD_CONFIRMED">предложено: општа реч</option>
        <option value="AMBIGUOUS_NEEDS_REVIEW">без предлога</option>
      </select>
    </label>
    <label>Ниво
      <select id="tier-filter">
        <option value="all">сви</option>
        <option value="1">1 — има фреквенцију</option>
        <option value="2">2 — само локални сигнали</option>
      </select>
    </label>
  </div>
</header>
<main>
  <section class="stats">
    <div class="stat"><b id="stat-total">0</b><span>приказано</span></div>
    <div class="stat"><b id="stat-general">0</b><span>општа реч</span></div>
    <div class="stat"><b id="stat-proper">0</b><span>властито име</span></div>
    <div class="stat"><b id="stat-skip">0</b><span>без одлуке</span></div>
    <div class="stat"><b id="stat-all">0</b><span>укупно у сету</span></div>
  </section>
  <section class="actions">
    <button id="reset-filters">Очисти филтере</button>
    <button id="reset-decisions">Врати све на „без одлуке”</button>
    <button id="export-json" class="primary">Прикажи JSON за примену</button>
    <button id="download-json" class="primary">Преузми JSON</button>
  </section>
  <section class="table-wrap">
    <table>
      <thead>
        <tr>
          <th class="rank">#</th>
          <th class="lemma">Лема</th>
          <th class="decision">Одлука</th>
          <th>Предлог / облици</th>
          <th class="freq">Фрек. облици</th>
          <th class="signals">Сигнали</th>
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
const STORAGE_KEY = {storage_key};
const DOWNLOAD_NAME = {download_name};
const SKIP = "AMBIGUOUS_NEEDS_REVIEW";
const LABELS = {{
  GENERAL_WORD_CONFIRMED: "општа реч",
  PROPER_NOUN_CONFIRMED: "властито име",
  AMBIGUOUS_NEEDS_REVIEW: "без одлуке",
}};
const BADGE = {{
  GENERAL_WORD_CONFIRMED: "general",
  PROPER_NOUN_CONFIRMED: "proper",
  AMBIGUOUS_NEEDS_REVIEW: "skip",
}};
const data = JSON.parse(document.getElementById("review-data").textContent);
const original = new Map(data.items.map((item) => [item.lemma, item.decision || SKIP]));
let decisions = new Map(original);
try {{
  const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
  if (saved && saved.items) {{
    saved.items.forEach((item) => {{
      if (original.has(item.lemma) && LABELS[item.classification]) {{
        decisions.set(item.lemma, item.classification);
      }}
    }});
  }}
}} catch (err) {{}}

const rowsEl = document.getElementById("rows");
const searchEl = document.getElementById("search");
const decisionFilter = document.getElementById("decision-filter");
const suggestionFilter = document.getElementById("suggestion-filter");
const tierFilter = document.getElementById("tier-filter");

function persist() {{
  localStorage.setItem(STORAGE_KEY, JSON.stringify(exportDoc()));
}}

function exportDoc() {{
  return {{
    description: "Уредиви фајл одлука за хомографе. AMBIGUOUS_NEEDS_REVIEW = још без одлуке (не примењује се).",
    items: data.items.map((item) => ({{
      lemma: item.lemma,
      classification: decisions.get(item.lemma),
      note: decisions.get(item.lemma) === SKIP ? "" : (item.gloss || ""),
    }})),
  }};
}}

function matches(item) {{
  const q = searchEl.value.trim().toLowerCase();
  const current = decisions.get(item.lemma);
  if (decisionFilter.value === "undecided" && current !== SKIP) return false;
  if (decisionFilter.value !== "all" && decisionFilter.value !== "undecided" &&
      current !== decisionFilter.value) return false;
  if (suggestionFilter.value !== "all" && item.suggestion !== suggestionFilter.value) return false;
  if (tierFilter.value !== "all" && String(item.tier) !== tierFilter.value) return false;
  if (!q) return true;
  const hay = [item.lemma, ...(item.sample_forms || [])].join(" ").toLowerCase();
  return hay.includes(q);
}}

function render() {{
  const filtered = data.items.filter(matches);
  rowsEl.innerHTML = "";
  const frag = document.createDocumentFragment();
  filtered.forEach((item) => {{
    const current = decisions.get(item.lemma);
    const tr = document.createElement("tr");
    const freqCell = (item.top_freq_forms || [])
      .map((f) => `${{f.form}}&nbsp;<span class="muted">${{f.count}}</span>`)
      .join("<br>");
    const sigs = [];
    if ((item.signals || {{}}).matica_headword) sigs.push("Матица");
    if ((item.signals || {{}}).reference_token) sigs.push("реф. текст");
    tr.innerHTML = `
      <td class="rank">${{item.priority_rank}}</td>
      <td class="lemma">${{escapeHtml(item.lemma)}}</td>
      <td class="decision">
        <div class="decision-buttons">
          <button class="general" data-decision="GENERAL_WORD_CONFIRMED">реч</button>
          <button class="proper" data-decision="PROPER_NOUN_CONFIRMED">име</button>
          <button class="skip" data-decision="AMBIGUOUS_NEEDS_REVIEW">остави</button>
        </div>
        <span class="badge ${{BADGE[current]}}">${{LABELS[current]}}</span>
      </td>
      <td>
        <div class="gloss">${{item.suggestion !== "AMBIGUOUS_NEEDS_REVIEW"
          ? `<b>предлог: ${{LABELS[item.suggestion]}}</b> · ${{escapeHtml(item.gloss || "")}}`
          : `<span class="muted">${{escapeHtml(item.gloss || "")}}</span>`}}</div>
        <div class="forms">${{escapeHtml((item.sample_forms || []).join(", "))}}</div>
      </td>
      <td class="freq">${{freqCell || '<span class="muted">—</span>'}}</td>
      <td class="signals">${{sigs.map((s) => `<span class="badge sig">${{s}}</span>`).join("") ||
        '<span class="muted">—</span>'}}</td>`;
    if (current !== original.get(item.lemma)) tr.style.outline = "2px solid #d2a84a";
    tr.querySelectorAll("button[data-decision]").forEach((btn) => {{
      btn.addEventListener("click", () => {{
        decisions.set(item.lemma, btn.dataset.decision);
        persist();
        render();
      }});
    }});
    frag.appendChild(tr);
  }});
  rowsEl.appendChild(frag);
  renderStats(filtered);
}}

function renderStats(filtered) {{
  const all = data.items;
  document.getElementById("stat-total").textContent = filtered.length;
  document.getElementById("stat-general").textContent =
    all.filter((item) => decisions.get(item.lemma) === "GENERAL_WORD_CONFIRMED").length;
  document.getElementById("stat-proper").textContent =
    all.filter((item) => decisions.get(item.lemma) === "PROPER_NOUN_CONFIRMED").length;
  document.getElementById("stat-skip").textContent =
    all.filter((item) => decisions.get(item.lemma) === SKIP).length;
  document.getElementById("stat-all").textContent = all.length;
}}

function escapeHtml(value) {{
  return String(value).replace(/[&<>"]/g, (ch) => ({{
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;",
  }}[ch]));
}}

function showExport() {{
  const panel = document.getElementById("export-panel");
  const text = document.getElementById("export-text");
  text.value = JSON.stringify(exportDoc(), null, 2);
  panel.classList.remove("hidden");
  text.focus();
  text.select();
}}

searchEl.addEventListener("input", render);
decisionFilter.addEventListener("change", render);
suggestionFilter.addEventListener("change", render);
tierFilter.addEventListener("change", render);
document.getElementById("reset-filters").addEventListener("click", () => {{
  searchEl.value = "";
  decisionFilter.value = "undecided";
  suggestionFilter.value = "all";
  tierFilter.value = "all";
  render();
}});
document.getElementById("reset-decisions").addEventListener("click", () => {{
  decisions = new Map(original);
  persist();
  render();
}});
document.getElementById("export-json").addEventListener("click", showExport);
document.getElementById("download-json").addEventListener("click", () => {{
  const payload = JSON.stringify(exportDoc(), null, 2) + "\\n";
  const blob = new Blob([payload], {{type: "application/json;charset=utf-8"}});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = DOWNLOAD_NAME;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=INPUT)
    parser.add_argument("--decisions", type=Path, default=DECISIONS)
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--storage-key", default="slovoboj-homograph-decisions-v1")
    parser.add_argument("--download-name", default="homograph-review-decisions-v1.json")
    args = parser.parse_args()
    for attr in ("input", "decisions", "output"):
        value = getattr(args, attr)
        if not value.is_absolute():
            setattr(args, attr, ROOT / value)

    data = json.loads(args.input.read_text(encoding="utf-8"))
    if args.decisions.exists():
        decided = {
            item["lemma"]: item.get("classification", "AMBIGUOUS_NEEDS_REVIEW")
            for item in json.loads(args.decisions.read_text(encoding="utf-8"))["items"]
        }
        for item in data["items"]:
            item["decision"] = decided.get(item["lemma"], "AMBIGUOUS_NEEDS_REVIEW")
    payload = html.escape(json.dumps(data, ensure_ascii=False), quote=False)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(HTML_TEMPLATE.format(
        data=payload,
        storage_key=json.dumps(args.storage_key),
        download_name=json.dumps(args.download_name),
    ), encoding="utf-8")
    print(f"wrote {args.output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
