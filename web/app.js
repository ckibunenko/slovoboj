/* Српска игра речи — hot-seat frontend (vanilla JS, без зависности). */
"use strict";

const AZBUKA = "АБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШ".split("");
const $ = (id) => document.getElementById(id);

let CONFIG = null;          // {letterPoints, premiums, blank}
let STATE = null;           // последње стање са сервера
let temp = [];              // [{row,col,letter,isBlank,rackIndex}]
let selectedRack = null;    // индекс изабране плочице на сталку
let exchangeMode = false;
let exchangePicks = new Set();
let knownPlayerIndex = null; // за детекцију смене играча (handover)
let rackOrder = [];          // локални редослед сталка (промешај)
let pendingBlankCell = null;
let previewValid = false;
let soundEnabled = localStorage.getItem("slovobojSound") !== "off";
let audioCtx = null;
const URL_PARAMS = new URLSearchParams(window.location.search);
const ONLINE_GAME = URL_PARAMS.get("game");
const ONLINE_TOKEN = URL_PARAMS.get("token");
const IS_ONLINE = Boolean(ONLINE_GAME && ONLINE_TOKEN);
let pollTimer = null;
let lastRevision = null;
let lastCanAct = null;

/* ---------------------------------------------------------------- util */
async function api(path, body) {
  let actualPath = path;
  let actualBody = body;
  if (IS_ONLINE) {
    if (path === "/api/state") {
      const q = new URLSearchParams({game: ONLINE_GAME, token: ONLINE_TOKEN});
      const res = await fetch(`/api/online/state?${q}`);
      return res.json();
    }
    const onlineActions = {
      "/api/preview": "/api/online/preview",
      "/api/move": "/api/online/move",
      "/api/exchange": "/api/online/exchange",
      "/api/pass": "/api/online/pass",
    };
    if (onlineActions[path]) {
      actualPath = onlineActions[path];
      actualBody = Object.assign({}, body || {}, {game: ONLINE_GAME, token: ONLINE_TOKEN});
    }
  }
  const res = await fetch(actualPath, actualBody === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify(actualBody),
  });
  return res.json();
}
function toast(msg, isErr = true) {
  const t = $("toast");
  t.textContent = msg;
  t.className = isErr ? "err" : "";
  t.hidden = false;
  clearTimeout(t._timer);
  t._timer = setTimeout(() => { t.hidden = true; }, 3200);
}
function premiumOf(r, c) { return CONFIG.premiums[`${r},${c}`] || null; }

function selectedLexiconMode() {
  const checked = document.querySelector('input[name="lexicon-mode"]:checked');
  return checked ? checked.value : (CONFIG.defaultLexiconMode || "home");
}

function addCellLabel(cell, text) {
  const label = document.createElement("span");
  label.className = "cell-label";
  label.textContent = text;
  cell.appendChild(label);
}

function syncSoundButton() {
  const btn = $("btn-sound");
  btn.setAttribute("aria-pressed", soundEnabled ? "true" : "false");
  btn.textContent = soundEnabled ? "Звук" : "Тишина";
  btn.title = soundEnabled ? "Искључи звук плочица" : "Укључи звук плочица";
}

function syncLexiconBadge() {
  const badge = $("lexicon-badge");
  const lexicon = STATE && STATE.active
    ? {
        badge: STATE.lexiconBadge || `речник: ${STATE.lexicon || STATE.lexiconMode}`,
        description: STATE.lexiconDescription || "",
        beta: STATE.lexiconBeta,
      }
    : CONFIG.lexicons[CONFIG.defaultLexiconMode || "home"];
  badge.textContent = lexicon.badge || `речник: ${lexicon.label}`;
  badge.title = lexicon.description || "";
  badge.className = "badge" + (lexicon.beta ? " beta" : " strict");
}

function toggleSound() {
  soundEnabled = !soundEnabled;
  localStorage.setItem("slovobojSound", soundEnabled ? "on" : "off");
  syncSoundButton();
}

function getAudioContext() {
  const AudioContextCtor = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextCtor) return null;
  if (!audioCtx) audioCtx = new AudioContextCtor();
  if (audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
  return audioCtx;
}

function playTilePlaceSound() {
  if (!soundEnabled) return;
  const ctx = getAudioContext();
  if (!ctx) return;

  const now = ctx.currentTime;
  const duration = 0.085;
  const master = ctx.createGain();
  master.gain.setValueAtTime(0.18, now);
  master.gain.exponentialRampToValueAtTime(0.001, now + duration);
  master.connect(ctx.destination);

  const noiseBuffer = ctx.createBuffer(1, Math.floor(ctx.sampleRate * duration), ctx.sampleRate);
  const data = noiseBuffer.getChannelData(0);
  for (let i = 0; i < data.length; i++) {
    const fade = 1 - i / data.length;
    data[i] = (Math.random() * 2 - 1) * fade * fade;
  }
  const noise = ctx.createBufferSource();
  noise.buffer = noiseBuffer;
  const band = ctx.createBiquadFilter();
  band.type = "bandpass";
  band.frequency.setValueAtTime(1250 + Math.random() * 220, now);
  band.Q.setValueAtTime(7, now);
  noise.connect(band);
  band.connect(master);
  noise.start(now);

  const knock = ctx.createOscillator();
  const knockGain = ctx.createGain();
  knock.type = "triangle";
  knock.frequency.setValueAtTime(185 + Math.random() * 35, now);
  knock.frequency.exponentialRampToValueAtTime(120, now + duration);
  knockGain.gain.setValueAtTime(0.12, now);
  knockGain.gain.exponentialRampToValueAtTime(0.001, now + duration);
  knock.connect(knockGain);
  knockGain.connect(master);
  knock.start(now);
  knock.stop(now + duration);
}

/* ------------------------------------------------------------- render */
function buildBoard() {
  const board = $("board");
  board.innerHTML = "";
  for (let r = 0; r < 15; r++) {
    for (let c = 0; c < 15; c++) {
      const cell = document.createElement("div");
      cell.className = "cell";
      cell.dataset.row = r; cell.dataset.col = c;
      const prem = premiumOf(r, c);
      if (r === 7 && c === 7) { cell.classList.add("star"); addCellLabel(cell, "★"); }
      else if (prem) {
        cell.classList.add(prem.toLowerCase());
        addCellLabel(cell, {TW: "3×Р", DW: "2×Р", TL: "3×С", DL: "2×С"}[prem]);
      }
      cell.addEventListener("click", () => onCellClick(r, c));
      cell.addEventListener("dragover", (e) => { e.preventDefault(); cell.classList.add("droptarget"); });
      cell.addEventListener("dragleave", () => cell.classList.remove("droptarget"));
      cell.addEventListener("drop", (e) => {
        e.preventDefault(); cell.classList.remove("droptarget");
        const idx = Number(e.dataTransfer.getData("text/plain"));
        if (!Number.isNaN(idx)) placeFromRack(idx, r, c);
      });
      board.appendChild(cell);
    }
  }
}

function tileEl(letter, points, extra = "") {
  const div = document.createElement("div");
  div.className = `tile ${extra}`.trim();
  div.textContent = letter === "?" ? "" : letter;
  const pts = document.createElement("span");
  pts.className = "pts";
  pts.textContent = String(points);
  div.appendChild(pts);
  if (letter === "?") div.classList.add("blank");
  return div;
}

function cellAt(r, c) {
  return $("board").children[r * 15 + c];
}

function renderBoard() {
  const last = new Set(
    (STATE.lastMove && STATE.lastMove.cells || []).map((x) => `${x[0]},${x[1]}`));
  for (let r = 0; r < 15; r++) {
    for (let c = 0; c < 15; c++) {
      const cell = cellAt(r, c);
      const old = cell.querySelector(".tile");
      if (old) old.remove();
      cell.classList.remove("occupied");
      const t = STATE.board[r][c];
      if (t) {
        const el = tileEl(t.l, t.p, t.p === 0 ? "blank" : "");
        if (last.has(`${r},${c}`)) el.classList.add("lastmove");
        cell.appendChild(el);
        cell.classList.add("occupied");
      }
    }
  }
  // привремене плочице овог потеза
  for (const p of temp) {
    const el = tileEl(p.letter, p.isBlank ? 0 : CONFIG.letterPoints[p.letter], "temp");
    if (p.isBlank) el.classList.add("blank");
    const cell = cellAt(p.row, p.col);
    cell.appendChild(el);
    cell.classList.add("occupied");
  }
}

function renderRack() {
  const rack = $("rack");
  rack.innerHTML = "";
  const usedIdx = new Set(temp.map((p) => p.rackIndex));
  rackOrder.forEach((tileLetter, i) => {
    if (usedIdx.has(i)) {
      const slot = document.createElement("div");
      slot.className = "rack-slot empty";
      rack.appendChild(slot);
      return;
    }
    const el = tileEl(tileLetter, tileLetter === "?" ? 0 : CONFIG.letterPoints[tileLetter]);
    el.draggable = true;
    el.addEventListener("dragstart", (e) => e.dataTransfer.setData("text/plain", String(i)));
    if (exchangeMode) {
      if (exchangePicks.has(i)) el.classList.add("exchange-pick");
      el.addEventListener("click", () => {
        exchangePicks.has(i) ? exchangePicks.delete(i) : exchangePicks.add(i);
        renderRack();
      });
    } else {
      if (selectedRack === i) el.classList.add("selected");
      el.addEventListener("click", () => {
        selectedRack = selectedRack === i ? null : i;
        renderRack();
      });
    }
    rack.appendChild(el);
  });
}

function renderSide() {
  const wrap = $("players");
  wrap.innerHTML = "";
  STATE.players.forEach((p, i) => {
    const div = document.createElement("div");
    div.className = "player" + (i === STATE.currentIndex && !STATE.over ? " current" : "");
    div.innerHTML = `<div><div>${escapeHtml(p.name)}</div>
      ${i === STATE.currentIndex && !STATE.over ? '<div class="turnmark">НА ПОТЕЗУ</div>' : ""}</div>
      <div class="score">${p.score}</div>`;
    wrap.appendChild(div);
  });
  const modeLabel = IS_ONLINE ? "Online" : STATE.mode === "ai" ? "Против AI" : "На истом уређају";
  $("game-info").innerHTML =
    `<h3>Партија</h3><div class="game-preset">${escapeHtml(STATE.presetLabel)}</div>` +
    `<div class="game-mode">${modeLabel}</div>` +
    `<div class="game-lexicon">Речник: <strong>${escapeHtml(STATE.lexicon || "")}</strong></div>`;
  $("bag-info").innerHTML =
    `<h3>Кеса</h3><div class="bag-count"><span class="bag-icon" aria-hidden="true"><span></span></span>` +
    `<div class="bag-copy"><span class="bag-number">${STATE.bagCount}</span>` +
    `<span class="bag-label">број преосталих плочица</span></div></div>` +
    (STATE.scorelessStreak > 0
      ? `<small>${STATE.scorelessStreak}/6 потеза без поена</small>` : "");
  const lm = $("last-move");
  if (STATE.lastMove && STATE.lastMove.words) {
    lm.hidden = false;
    lm.innerHTML = `<h3>Последњи потез</h3>${escapeHtml(STATE.lastMove.player)}: ` +
      STATE.lastMove.words.map((w) => `${w.word} (${w.score})`).join(", ") +
      ` — <b>${STATE.lastMove.score}</b>${STATE.lastMove.bingo ? " · БИНГО +50!" : ""}`;
  } else lm.hidden = true;
  const hist = $("history");
  hist.innerHTML = "";
  [...STATE.history].reverse().forEach((h) => {
    const li = document.createElement("li");
    const playerIndex = STATE.players.findIndex((p) => p.name === h.player);
    if (playerIndex >= 0) li.classList.add(`player-${playerIndex}`);
    const what = h.action === "play" ? h.detail
      : h.action === "exchange" ? `замена (${h.detail})`
      : h.action === "pass" ? "прескочен потез" : h.detail;
    li.innerHTML = `<span class="move-text">${escapeHtml(h.player)}: ${escapeHtml(what)}</span>` +
      (h.action === "play" ? `<span class="pts">+${h.score}</span>` : "<span></span>");
    hist.appendChild(li);
  });
}
function escapeHtml(s) {
  return String(s).replace(/[&<>"]/g, (ch) =>
    ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[ch]));
}

function moveSummary(words, score, bingo) {
  return words.map((w) => `${w.word} (${w.score})`).join(" + ") +
    ` = ${score} поена` + (bingo ? " · БИНГО +50!" : "");
}

function renderControls() {
  const canAct = STATE.canAct !== false;
  $("btn-submit").disabled = temp.length === 0 || STATE.over || !previewValid || !canAct;
  $("btn-recall").disabled = temp.length === 0 || !canAct;
  $("btn-exchange").disabled = !STATE.canExchange || temp.length > 0 || !canAct;
  $("btn-pass").disabled = STATE.over || !canAct;
  $("exchange-bar").hidden = !exchangeMode;
  $("controls").style.display = exchangeMode ? "none" : "flex";
}

function renderAll() {
  renderBoard(); renderRack(); renderSide(); renderControls();
  syncLexiconBadge();
  renderTurnNotice();
}

function renderTurnNotice() {
  if (!IS_ONLINE || !STATE.active || STATE.over || STATE.canAct !== false || temp.length) return;
  const current = STATE.players[STATE.currentIndex].name;
  const box = $("preview");
  box.hidden = false;
  box.className = "preview wait";
  box.textContent = `Чека се потез: ${current}`;
}

/* --------------------------------------------------------- interakcije */
function placeFromRack(rackIndex, r, c) {
  if (STATE.over || exchangeMode) return;
  if (STATE.canAct === false) {
    toast("Сачекај свој потез.");
    return;
  }
  if (STATE.board[r][c] || temp.some((p) => p.row === r && p.col === c)) {
    toast("Поље је заузето."); return;
  }
  const letter = rackOrder[rackIndex];
  if (letter === undefined || temp.some((p) => p.rackIndex === rackIndex)) return;
  if (letter === "?") {
    pendingBlankCell = {row: r, col: c, rackIndex};
    openBlankPicker();
    return;
  }
  temp.push({row: r, col: c, letter, isBlank: false, rackIndex});
  previewValid = false;
  selectedRack = null;
  playTilePlaceSound();
  renderAll(); refreshPreview();
}

function onCellClick(r, c) {
  const tempHere = temp.findIndex((p) => p.row === r && p.col === c);
  if (tempHere >= 0) {           // врати привремену плочицу на сталак
    temp.splice(tempHere, 1);
    renderAll(); refreshPreview();
    return;
  }
  if (selectedRack !== null) placeFromRack(selectedRack, r, c);
}

function openBlankPicker() {
  const grid = $("blank-grid");
  grid.innerHTML = "";
  AZBUKA.forEach((ch) => {
    const b = document.createElement("button");
    b.className = "blank-choice";
    b.type = "button";
    b.setAttribute("aria-label", `Бланко као ${ch}`);
    b.innerHTML = `${ch}<span class="pts">0</span>`;
    b.addEventListener("click", () => {
      const {row, col, rackIndex} = pendingBlankCell;
      temp.push({row, col, letter: ch, isBlank: true, rackIndex});
      previewValid = false;
      pendingBlankCell = null;
      selectedRack = null;
      $("dlg-blank").hidden = true;
      playTilePlaceSound();
      renderAll(); refreshPreview();
    });
    grid.appendChild(b);
  });
  $("dlg-blank").hidden = false;
}

let previewTimer = null;
function refreshPreview() {
  const box = $("preview");
  clearTimeout(previewTimer);
  if (temp.length === 0) {
    previewValid = false;
    box.hidden = true;
    renderControls();
    return;
  }
  previewTimer = setTimeout(async () => {
    const res = await api("/api/preview", {placements: temp});
    box.hidden = false;
    if (res.ok) {
      previewValid = true;
      box.className = "preview ok";
      box.textContent = `Добар потез: ${moveSummary(res.words, res.score, res.bingo)}`;
    } else {
      previewValid = false;
      box.className = "preview err";
      box.textContent = `Није дозвољено: ${res.message}`;
    }
    renderControls();
  }, 220);
}

async function submitMove() {
  const res = await api("/api/move", {placements: temp});
  if (!res.ok) { toast(`Потез није одигран: ${res.message}`); return; }   // casual: без казне, исправи потез
  temp = [];
  $("preview").hidden = true;
  toast(`Одиграно: ${res.words.map((w) => w.word).join(", ")} — ${res.score} поена` +
        (res.bingo ? " · БИНГО!" : ""), false);
  await refreshState();
}

function recall() {
  temp = []; selectedRack = null; previewValid = false;
  $("preview").hidden = true;
  renderAll();
}

function shuffleRack() {
  if (temp.length) return;
  for (let i = rackOrder.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [rackOrder[i], rackOrder[j]] = [rackOrder[j], rackOrder[i]];
  }
  renderRack();
}

async function doExchange() {
  const tiles = [...exchangePicks].map((i) => rackOrder[i]);
  if (!tiles.length) { toast("Изабери бар једну плочицу."); return; }
  const res = await api("/api/exchange", {tiles});
  if (!res.ok) { toast(res.message); return; }
  exchangeMode = false; exchangePicks.clear();
  await refreshState();
}

async function doPass() {
  if (!confirm("Сигурно желиш да прескочиш потез?")) return;
  const res = await api("/api/pass", {});
  if (!res.ok) { toast(res.message); return; }
  await refreshState();
}

async function deleteOnlineGame() {
  if (!confirm("Сигурно желиш да обришеш партију? Ово се не може вратити — "
              + "ни ти ни супарник нећете моћи да наставите.")) return;
  const res = await fetch("/api/online/delete", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({game: ONLINE_GAME, token: ONLINE_TOKEN}),
  }).then((r) => r.json());
  if (!res.ok) { toast(res.message); return; }
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  document.querySelectorAll(".overlay").forEach((el) => { el.hidden = true; });
  $("main").hidden = true;
  $("dlg-deleted").hidden = false;
}

/* ------------------------------------------------------ stanje/handover */
async function refreshState() {
  const oldRevision = lastRevision;
  const oldCanAct = lastCanAct;
  STATE = await api("/api/state");
  if (!STATE.active) { $("dlg-new").hidden = false; return; }
  $("main").hidden = false;
  rackOrder = [...STATE.rack];
  temp = []; selectedRack = null; previewValid = false;
  $("preview").hidden = true;
  if (IS_ONLINE) {
    if (oldRevision !== null && STATE.revision !== oldRevision &&
        STATE.canAct && oldCanAct === false) {
      toast("Противник је одиграо. Ти си на потезу.", false);
      playTilePlaceSound();
    }
    lastRevision = STATE.revision;
    lastCanAct = STATE.canAct;
  }
  if (STATE.over) {
    renderAll(); showEnd();
    return;
  }
  if (!IS_ONLINE && STATE.mode !== "ai" &&
      knownPlayerIndex !== null && knownPlayerIndex !== STATE.currentIndex) {
    showHandover();
  }
  knownPlayerIndex = STATE.currentIndex;
  renderAll();
}

function startOnlinePolling() {
  if (!IS_ONLINE || pollTimer) return;
  pollTimer = setInterval(() => {
    if (!$("dlg-blank").hidden) return;
    if (temp.length) return;
    refreshState().catch(() => {});
  }, 4000);
}

function showHandover() {
  const next = STATE.players[STATE.currentIndex].name;
  $("handover-title").textContent = `Предај уређај: ${next}`;
  $("handover-sub").textContent =
    "Плочице су сакривене док следећи играч не потврди да је спреман.";
  $("main").style.visibility = "hidden";
  $("dlg-handover").hidden = false;
}

function showEnd() {
  const s = STATE.standings;
  const tie = s[0][1] === s[1][1];
  $("end-title").textContent = tie ? "Нерешено" : "Крај партије";
  const reason = STATE.finisher
    ? `${escapeHtml(STATE.finisher)} је изашао/ла и покупио/ла туђе преостале поене.`
    : "Партија је завршена после 6 потеза без поена.";
  $("end-details").innerHTML =
    `<div class="end-winner"><span>${tie ? "Нерешено" : "Победник"}</span>` +
    `<strong>${escapeHtml(tie ? "без победника" : s[0][0])}</strong></div>` +
    `<div class="end-standings">` + s.map(([n, sc], i) =>
      `<div class="end-row ${i === 0 && !tie ? "winner" : ""}">` +
      `<span class="rank">${i + 1}</span><span class="name">${escapeHtml(n)}</span>` +
      `<span class="score">${sc}</span></div>`).join("") + `</div>` +
    `<p class="hint">${reason}</p>`;
  $("dlg-end").hidden = false;
}

/* --------------------------------------------------------------- start */
async function newGame() {
  const preset = document.querySelector('input[name="preset"]:checked').value;
  const lexiconMode = selectedLexiconMode();
  const names = [$("name1").value, $("name2").value];
  const res = await api("/api/new-game", {preset, playerNames: names, lexiconMode});
  if (!res.ok) { toast(res.message); return; }
  $("dlg-new").hidden = true;
  $("dlg-end").hidden = true;
  knownPlayerIndex = null;
  await refreshState();
}

async function newAiGame() {
  const preset = document.querySelector('input[name="preset"]:checked').value;
  const lexiconMode = selectedLexiconMode();
  const names = [$("name1").value || "Играч", "AI"];
  const res = await api("/api/new-game", {preset, playerNames: names, vsAi: true, lexiconMode});
  if (!res.ok) { toast(res.message); return; }
  $("dlg-new").hidden = true;
  $("dlg-end").hidden = true;
  knownPlayerIndex = null;
  await refreshState();
}

async function newOnlineGame() {
  const preset = document.querySelector('input[name="preset"]:checked').value;
  const lexiconMode = selectedLexiconMode();
  const names = [$("name1").value, $("name2").value];
  const createKey = $("online-key") ? $("online-key").value : "";
  const res = await fetch("/api/online/new-game", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({preset, playerNames: names, createKey, lexiconMode}),
  }).then((r) => r.json());
  if (!res.ok) {
    toast(res.message);
    if (res.code === "CREATE_FORBIDDEN" && $("online-key")) $("online-key").focus();
    return;
  }
  const box = $("online-links");
  box.hidden = false;
  box.innerHTML = `<b>Пошаљи линкове играчима:</b>` +
    res.playerLinks.map((item, i) =>
      `<div class="share-row"><span>Играч ${i + 1}</span>` +
      `<a href="${escapeHtml(item.url)}">${escapeHtml(item.url)}</a>` +
      `<button type="button" data-copy="${escapeHtml(item.url)}">Копирај линк</button></div>`).join("");
  box.querySelectorAll("button[data-copy]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(btn.dataset.copy);
        toast("Линк је копиран.", false);
      } catch {
        toast("Копирање није успело; линк можеш ручно да копираш.");
      }
    });
  });
}

async function init() {
  CONFIG = await api("/api/config");
  buildBoard();
  syncLexiconBadge();
  $("online-key-wrap").hidden = !CONFIG.onlineCreateProtected;
  syncSoundButton();
  $("btn-sound").addEventListener("click", toggleSound);
  $("btn-start").addEventListener("click", newGame);
  $("btn-ai-start").addEventListener("click", newAiGame);
  $("btn-online-start").addEventListener("click", newOnlineGame);
  $("btn-again").addEventListener("click", () => {
    $("dlg-end").hidden = true; $("dlg-new").hidden = false;
  });
  $("btn-new").addEventListener("click", () => { $("dlg-new").hidden = false; });
  if (IS_ONLINE) {
    $("btn-new").hidden = true;
    $("btn-delete-game").hidden = false;
    $("btn-delete-game").addEventListener("click", deleteOnlineGame);
  }
  $("btn-submit").addEventListener("click", submitMove);
  $("btn-recall").addEventListener("click", recall);
  $("btn-shuffle").addEventListener("click", shuffleRack);
  $("btn-pass").addEventListener("click", doPass);
  $("btn-exchange").addEventListener("click", () => {
    exchangeMode = true; exchangePicks.clear(); recall(); renderAll();
  });
  $("btn-exchange-ok").addEventListener("click", doExchange);
  $("btn-exchange-cancel").addEventListener("click", () => {
    exchangeMode = false; exchangePicks.clear(); renderAll();
  });
  $("btn-ready").addEventListener("click", () => {
    $("dlg-handover").hidden = true;
    $("main").style.visibility = "visible";
  });
  STATE = await api("/api/state");
  if (STATE.active) {
    knownPlayerIndex = STATE.currentIndex;
    $("main").hidden = false;
    $("dlg-new").hidden = true;
    rackOrder = [...STATE.rack];
    renderAll();
    if (STATE.over) showEnd();
    startOnlinePolling();
  } else {
    $("dlg-new").hidden = false;
  }
}
init();
