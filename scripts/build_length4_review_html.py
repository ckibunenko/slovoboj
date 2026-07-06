#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Гради самостални HTML за ручну ревизију четворословних речи."""
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
CLASSIFICATION = REPORTS / "length4-classification-v1.json"
DECISIONS = REPORTS / "length4-decisions-v1.json"
OUT = REPORTS / "length4-review-v1.html"


HTML_TEMPLATE = """<!doctype html>
<html lang="sr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ревизија речи од 4 слова</title>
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
button.keep {{ border-color: #9ab59c; color: var(--green); background: var(--green-soft); }}
button.remove {{ border-color: #d39a90; color: var(--red); background: var(--red-soft); }}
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
th.word, td.word {{ width: 86px; }}
th.decision, td.decision {{ width: 146px; }}
th.status, td.status {{ width: 92px; }}
th.freq, td.freq {{ width: 92px; text-align: right; }}
th.conf, td.conf {{ width: 82px; text-align: right; }}
th.lemmas, td.lemmas {{ width: 220px; }}
td.word {{ font-size: 1.15rem; font-weight: 900; }}
.badge {{
  display: inline-flex;
  align-items: center;
  min-height: 24px;
  border-radius: 999px;
  padding: 3px 8px;
  font-size: .76rem;
  font-weight: 900;
}}
.badge.keep {{ background: var(--green-soft); color: var(--green); }}
.badge.remove {{ background: var(--red-soft); color: var(--red); }}
.badge.ok {{ background: #e8eef5; color: var(--blue); }}
.badge.home {{ background: #fbefd2; color: var(--gold); }}
.decision-buttons {{ display: flex; gap: 6px; }}
.decision-buttons button {{
  flex: 1;
  padding: 5px 7px;
  font-size: .78rem;
}}
.muted {{ color: var(--muted); }}
.gloss {{ overflow-wrap: anywhere; }}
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
  <h1>Ревизија речи од 4 слова</h1>
  <div class="toolbar">
    <label>Претрага
      <input id="search" placeholder="нпр. СЕКТ, сект, home_beta">
    </label>
    <label>Одлука
      <select id="decision-filter">
        <option value="all">све</option>
        <option value="remove">избаци</option>
        <option value="keep">остави</option>
        <option value="changed">ручно промењено</option>
      </select>
    </label>
    <label>Категорија
      <select id="category-filter"></select>
    </label>
    <label>Статус
      <select id="status-filter">
        <option value="all">сви</option>
        <option value="ok">ok</option>
        <option value="home_only">home_only</option>
      </select>
    </label>
  </div>
</header>
<main>
  <section class="stats">
    <div class="stat"><b id="stat-total">0</b><span>приказано</span></div>
    <div class="stat"><b id="stat-keep">0</b><span>остави</span></div>
    <div class="stat"><b id="stat-remove">0</b><span>избаци</span></div>
    <div class="stat"><b id="stat-changed">0</b><span>ручно промењено</span></div>
    <div class="stat"><b id="stat-all">0</b><span>укупно у сету</span></div>
  </section>
  <section class="actions">
    <button id="show-sekt">Нађи СЕКТ</button>
    <button id="filter-risk">Само ризичне без фреквенције</button>
    <button id="reset-filters">Очисти филтере</button>
    <button id="reset-decisions">Врати почетне одлуке</button>
    <button id="export-json" class="primary">Прикажи JSON за примену</button>
  </section>
  <section class="table-wrap">
    <table>
      <thead>
        <tr>
          <th class="word">Реч</th>
          <th class="decision">Одлука</th>
          <th class="status">Статус</th>
          <th>Категорија / објашњење</th>
          <th class="freq">Фрек.</th>
          <th class="conf">Поузд.</th>
          <th class="lemmas">Леме</th>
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
const STORAGE_KEY = "slovoboj-length4-decisions-v1";
const data = JSON.parse(document.getElementById("review-data").textContent);
const original = new Map(data.items.map((item) => [item.word, item.decision]));
let decisions = new Map(original);
try {{
  const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
  if (saved && saved.items) {{
    saved.items.forEach((item) => {{
      if (original.has(item.word) && (item.decision === "keep" || item.decision === "remove")) {{
        decisions.set(item.word, item.decision);
      }}
    }});
  }}
}} catch (err) {{}}

const rowsEl = document.getElementById("rows");
const searchEl = document.getElementById("search");
const decisionFilter = document.getElementById("decision-filter");
const categoryFilter = document.getElementById("category-filter");
const statusFilter = document.getElementById("status-filter");

function persist() {{
  localStorage.setItem(STORAGE_KEY, JSON.stringify(exportDoc()));
}}

function exportDoc() {{
  return {{
    description: "Уредиви фајл финалних одлука за четворословне облике.",
    items: data.items.map((item) => ({{
      word: item.word,
      decision: decisions.get(item.word),
      note: decisionNote(item),
    }})),
  }};
}}

function decisionNote(item) {{
  const current = decisions.get(item.word);
  if (current !== original.get(item.word)) return "корисник променио у визуелном review HTML-у";
  return current === "remove" ? item.gloss : "";
}}

function setupCategories() {{
  const cats = Array.from(new Set(data.items.map((item) => item.category))).sort();
  categoryFilter.innerHTML = '<option value="all">све</option>' +
    cats.map((cat) => `<option value="${{cat}}">${{cat}}</option>`).join("");
}}

function matches(item) {{
  const q = searchEl.value.trim().toLowerCase();
  const current = decisions.get(item.word);
  const changed = current !== original.get(item.word);
  if (decisionFilter.value === "changed" && !changed) return false;
  if (decisionFilter.value !== "all" && decisionFilter.value !== "changed" &&
      current !== decisionFilter.value) return false;
  if (categoryFilter.value !== "all" && item.category !== categoryFilter.value) return false;
  if (statusFilter.value !== "all" && item.status !== statusFilter.value) return false;
  if (!q) return true;
  const hay = [
    item.word,
    item.status,
    item.category,
    item.gloss,
    ...(item.source_lemmas || []),
  ].join(" ").toLowerCase();
  return hay.includes(q);
}}

function render() {{
  const filtered = data.items.filter(matches);
  rowsEl.innerHTML = "";
  const frag = document.createDocumentFragment();
  filtered.forEach((item) => {{
    const current = decisions.get(item.word);
    const tr = document.createElement("tr");
    tr.dataset.word = item.word;
    tr.innerHTML = `
      <td class="word">${{item.word}}</td>
      <td class="decision">
        <div class="decision-buttons">
          <button class="keep" data-decision="keep">Остави</button>
          <button class="remove" data-decision="remove">Избаци</button>
        </div>
        <span class="badge ${{current}}">${{current === "keep" ? "остави" : "избаци"}}</span>
      </td>
      <td class="status"><span class="badge ${{item.status === "ok" ? "ok" : "home"}}">${{item.status}}</span></td>
      <td><b>${{item.category}}</b><div class="gloss">${{escapeHtml(item.gloss || "")}}</div></td>
      <td class="freq">${{item.freq_count || 0}}<div class="muted">${{item.freq_rank ? "#" + item.freq_rank : ""}}</div></td>
      <td class="conf">${{Math.round((item.confidence || 0) * 100)}}%</td>
      <td class="lemmas">${{escapeHtml((item.source_lemmas || []).join(", "))}}</td>`;
    if (current !== original.get(item.word)) tr.style.outline = "2px solid #d2a84a";
    tr.querySelectorAll("button[data-decision]").forEach((btn) => {{
      btn.addEventListener("click", () => {{
        decisions.set(item.word, btn.dataset.decision);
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
  const changed = all.filter((item) => decisions.get(item.word) !== original.get(item.word)).length;
  document.getElementById("stat-total").textContent = filtered.length;
  document.getElementById("stat-keep").textContent =
    all.filter((item) => decisions.get(item.word) === "keep").length;
  document.getElementById("stat-remove").textContent =
    all.filter((item) => decisions.get(item.word) === "remove").length;
  document.getElementById("stat-changed").textContent = changed;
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
categoryFilter.addEventListener("change", render);
statusFilter.addEventListener("change", render);
document.getElementById("show-sekt").addEventListener("click", () => {{
  searchEl.value = "СЕКТ";
  decisionFilter.value = "all";
  categoryFilter.value = "all";
  statusFilter.value = "all";
  render();
}});
document.getElementById("filter-risk").addEventListener("click", () => {{
  searchEl.value = "";
  decisionFilter.value = "all";
  statusFilter.value = "all";
  categoryFilter.value = "unreviewed_ok_no_frequency";
  render();
}});
document.getElementById("reset-filters").addEventListener("click", () => {{
  searchEl.value = "";
  decisionFilter.value = "all";
  categoryFilter.value = "all";
  statusFilter.value = "all";
  render();
}});
document.getElementById("reset-decisions").addEventListener("click", () => {{
  decisions = new Map(original);
  persist();
  render();
}});
document.getElementById("export-json").addEventListener("click", showExport);
document.getElementById("copy-json").addEventListener("click", async () => {{
  const text = document.getElementById("export-text").value || JSON.stringify(exportDoc(), null, 2);
  await navigator.clipboard.writeText(text);
}});

setupCategories();
render();
</script>
</body>
</html>
"""


def main():
    data = json.loads(CLASSIFICATION.read_text(encoding="utf-8"))
    decisions = {
        item["word"]: item
        for item in json.loads(DECISIONS.read_text(encoding="utf-8"))["items"]
    }
    for item in data["items"]:
        decision = decisions.get(item["word"], {})
        item["decision"] = decision.get("decision", item["decision"])
        item["note"] = decision.get("note", "")
    payload = html.escape(json.dumps(data, ensure_ascii=False), quote=False)
    OUT.write_text(HTML_TEMPLATE.format(data=payload), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
