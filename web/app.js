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
let pendingAction = null;
let rackDrag = null;
let suppressRackClick = false;
let soundEnabled = localStorage.getItem("slovobojSound") !== "off";
let audioCtx = null;
const URL_PARAMS = new URLSearchParams(window.location.search);
const ONLINE_GAME = URL_PARAMS.get("game");
const ONLINE_TOKEN = URL_PARAMS.get("token");
const IS_ONLINE = Boolean(ONLINE_GAME && ONLINE_TOKEN);
const PLAYER_ID_KEY = "slovobojPlayerId";
const PLAYER_NAME_KEY = "slovobojPlayerName";
const KNOWN_GAMES_KEY = "slovobojKnownOnlineGames";
let pollTimer = null;
let lastRevision = null;
let lastCanAct = null;
let turnAlertTimer = null;
let turnAlertSessionKey = null;
const DESKTOP_FULLSCREEN_QUERY = "(min-width: 901px) and (hover: hover) and (pointer: fine)";
let profileTab = "active";
let APP_VIEW = "boot";
let SETUP_MODE = "ai";
let SETUP_TRIGGER = null;
let SETUP_STEP = 1;

const ACTION_INFO = {
  submit: {
    title: "Потврди потез",
    kicker: "Главна акција",
    iconKey: "submit",
    tone: "success",
    body: "Одиграва привремено постављене плочице ако је потез дозвољен.",
    points: ["Уписује освојене поене.", "Допуњава сталак новим плочицама из кесе.", "Потез прелази следећем играчу."],
  },
  recall: {
    title: "Врати плочице",
    kicker: "Без последица",
    iconKey: "recall",
    tone: "neutral",
    body: "Враћа на сталак само плочице које си тренутно поставио/ла на таблу.",
    points: ["Не троши потез.", "Не мења поене, кесу или таблу.", "Корисно је док још слажеш потез."],
  },
  exchange: {
    title: "Замени плочице",
    kicker: "Троши потез после потврде",
    iconKey: "exchange",
    tone: "warn",
    body: "Улази у режим избора плочица које желиш да замениш новим плочицама из кесе.",
    points: ["Коначна замена даје 0 поена.", "Коначна замена троши потез и ред прелази противнику.", "Могућа је само док у кеси има бар 7 плочица."],
  },
  pass: {
    title: "Прескочи потез",
    kicker: "Ризична акција",
    iconKey: "pass",
    tone: "danger",
    body: "Одустајеш од овог потеза без одигравања плочица.",
    points: ["Добијаш 0 поена.", "Потез прелази противнику.", "Повећава низ потеза без поена; 6 таквих заредом завршава партију."],
  },
};

const ACTION_ICON_SVG = {
  submit: '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.2 4.2L19 7"/></svg>',
  recall: '<svg viewBox="0 0 24 24"><path d="M9 7l-5 5 5 5"/><path d="M4 12h10a5 5 0 1 1 0 10h-2"/></svg>',
  exchange: '<svg viewBox="0 0 24 24"><path d="M17 2l4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15"/><path d="M7 22l-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/></svg>',
  pass: '<svg viewBox="0 0 24 24"><path d="M5 6v4a4 4 0 0 0 4 4h10"/><path d="M15 10l4 4-4 4"/></svg>',
};

const LEXICON_GUIDE = {
  pravi: {
    use: "Најшири локални фонд",
    choice: "Речнички фонд из РМС на овом уређају; за широку кућну игру.",
  },
  standard: {
    use: "За свакодневну игру",
    choice: "Уравнотежен и конзервативан избор без имена и топонима.",
  },
  strict: {
    use: "Препоручено за такмичење",
    choice: "Само очишћене и потврђене речи; без beta и review облика.",
  },
  beta: {
    use: "За тестирање речника",
    choice: "Шири тестни фонд са нерешеним облицима; није за озбиљан меч.",
  },
};

const PUBLIC_ROUTES = new Set(["/", "/igraj", "/botovi", "/pravila", "/recnici", "/partije", "/igra"]);
const BOT_ASSETS = {
  easy: {slug: "baka-mara", playName: "Баке Маре", tagline: "Топла и стрпљива", style: "Кратке, познате речи", alt: "Бака Мара, опуштени AI противник"},
  normal: {slug: "luka", playName: "Луке", tagline: "Радознао и уравнотежен", style: "Прилагодљива игра", alt: "Лука, уравнотежени AI противник"},
  hard: {slug: "vuk", playName: "Вука", tagline: "Оштар тактичар", style: "Лови премијум поља", alt: "Вук, тактички AI противник"},
  expert: {slug: "sofija", playName: "Софије", tagline: "Мирна стратегиња", style: "Планира неколико потеза", alt: "Софија, експертски AI противник"},
};

function botPortrait(key, info, size = "main") {
  const asset = BOT_ASSETS[key];
  if (!asset) return `<span class="bot-fallback">${info.avatar || "AI"}</span>`;
  return `<picture class="bot-portrait bot-portrait-${size}"><source srcset="/assets/bots/${asset.slug}.webp" type="image/webp"><img src="/assets/bots/${asset.slug}.png" alt="${asset.alt}" loading="lazy" width="320" height="320" onerror="this.closest('picture').classList.add('asset-missing')"><span class="bot-fallback" aria-hidden="true">${info.avatar || "AI"}</span></picture>`;
}

function renderBotCards(target, detailed = false) {
  if (!target || !CONFIG?.aiDifficulties) return;
  target.innerHTML = Object.entries(CONFIG.aiDifficulties).map(([key, info]) => {
    const asset = BOT_ASSETS[key];
    return `<article class="bot-card bot-${key}">${botPortrait(key, info)}<div><span class="bot-level">${info.label}</span><h3>${info.name}</h3><p>${asset.tagline}</p>${detailed ? `<small>${info.description}</small><strong>${asset.style}</strong>` : ""}<button type="button" data-bot-choice="${key}">Играј против ${asset.playName || info.name} →</button></div></article>`;
  }).join("");
  target.querySelectorAll("[data-bot-choice]").forEach((button) => button.addEventListener("click", () => {
    navigateRoute(`/igraj?rezim=ai&bot=${button.dataset.botChoice}`);
  }));
}

function contentMarkup(route) {
  const masthead = (eyebrow, title, lead, meta = "") => `<header class="page-masthead"><span class="page-eyebrow">${eyebrow}</span><h1>${title}</h1><p>${lead}</p>${meta ? `<div class="page-meta">${meta}</div>` : ""}</header>`;
  if (route === "/pravila") return `<div class="product-page rules-page">${masthead("КАКО СЕ ИГРА", "Од слова до победе.", "Све што ти треба за прву партију — без ситних слова и дугог правилника.", "<span>2–4 играча</span><span>7 плочица</span><span>15 × 15 поља</span>")}<section class="rules-section"><div class="page-section-heading"><span>БРЗИ ПОЧЕТАК</span><h2>Три корака до прве речи</h2></div><div class="rules-steps"><article><b>01</b><div><h3>Постави реч</h3><p>Прва реч мора прећи преко звездице. Наредне речи се укрштају или настављају постојеће.</p></div></article><article><b>02</b><div><h3>Сабери поене</h3><p>Сабери вредности слова, па примени премије поља. Премија важи само када је први пут покријеш.</p></div></article><article><b>03</b><div><h3>Допуни сталак</h3><p>После потеза узимаш плочице до укупно седам. Игра се наставља у смеру казаљке на сату.</p></div></article></div></section><section class="score-guide"><div class="score-copy"><span class="page-section-label">ПРЕМИЈУМ ПОЉА</span><h2>Боја мења резултат.</h2><p>Премије за слово примени пре премије за целу реч. Ако једним потезом направиш више речи, бодује се свака.</p><strong>Свих 7 плочица у једном потезу: +50 поена.</strong></div><div class="score-tiles" aria-label="Врсте премијум поља"><span class="score-tile letter-two">2×<small>слово</small></span><span class="score-tile letter-three">3×<small>слово</small></span><span class="score-tile word-two">2×<small>реч</small></span><span class="score-tile word-three">3×<small>реч</small></span><span class="score-tile start-star">★<small>старт</small></span></div></section><section class="move-guide"><div class="page-section-heading"><span>НА СВОМ ПОТЕЗУ</span><h2>Изабери једну акцију</h2></div><div class="move-grid"><article><i>→</i><h3>Одиграј реч</h3><p>Постави једну или више плочица у истом реду или колони.</p></article><article><i>↻</i><h3>Замени плочице</h3><p>Врати изабране плочице у кесу и узми нове. Потез се завршава.</p></article><article><i>—</i><h3>Прескочи</h3><p>Предај потез без поена. Шест узастопних потеза без поена завршава партију.</p></article></div></section><section class="rules-details"><div class="page-section-heading"><span>ВАЖНИ ДЕТАЉИ</span><h2>Када ти затреба прецизно правило</h2></div><div class="rules-accordion"><details open><summary>Која реч је важећа?</summary><p>Важи реч коју прихвата речник изабран пре партије. Имена, топоними, скраћенице и облици ван тог фонда се одбијају.</p></details><details><summary>Како ради бланко плочица?</summary><p>Бланко може представљати било које слово, али сама плочица вреди 0 поена. Изабрано слово остаје исто до краја партије.</p></details><details><summary>Када се партија завршава?</summary><p>Партија се завршава када се кеса испразни и играч потроши све плочице, или после шест узастопних потеза без поена.</p></details><details><summary>Како се рачуна завршни резултат?</summary><p>Неодигране плочице се одузимају од резултата играча. Ако је неко испразнио сталак, добија и збир вредности преосталих плочица противника.</p></details></div></section><section class="page-cta"><div><span>СПРЕМАН ЗА ТАБЛУ?</span><h2>Најбрже се учи играјући.</h2></div><button class="content-primary" type="button" data-route="/igraj">Изабери начин игре →</button></section></div>`;
  if (route === "/botovi") return `<div class="product-page bots-page">${masthead("AI ПРОТИВНИЦИ", "Четири стила. Твој темпо.", "Изабери личност и начин размишљања, не само ниво тежине.", "<span>4 противника</span><span>Од почетника до експерта</span>")}<div class="bot-principles"><span><b>ЛАКО</b> за прву партију</span><span><b>СРЕДЊЕ</b> за уравнотежен меч</span><span><b>ТЕШКО+</b> за тактички изазов</span></div><div id="content-bot-grid" class="bot-grid bot-grid-detailed"></div><section class="page-cta"><div><span>НЕ МОЖЕШ ДА ОДЛУЧИШ?</span><h2>Лука је најбољи почетак.</h2></div><button class="content-primary" type="button" data-route="/igraj?rezim=ai&bot=normal">Играј против Луке →</button></section></div>`;
  if (route === "/recnici") return `<div class="product-page lexicons-page">${masthead("РЕЧНИЦИ СЛОВОБОЈА", "Знај по којим речима играш.", "Пре сваке партије бираш фонд речи. Избор је видљив свим играчима и остаје исти до краја меча.", "<span>4 режима</span><span>Ћирилица</span><span>Без скривених правила</span>")}<section class="lexicon-explainer"><span class="page-section-label">КАКО ДА ИЗАБЕРЕШ</span><div><article><b>За кућу</b><p>Шири фонд прихвата више облика и доноси опуштенију игру.</p></article><article><b>За сваки дан</b><p>Standard даје добар баланс познатих речи и чистих правила.</p></article><article><b>За такмичење</b><p>Strict користи најужи, очишћен и проверен фонд.</p></article></div></section><div id="content-lexicons" class="lexicon-page-grid"></div><section class="lexicon-callout"><div><span>НАША ПРЕПОРУКА</span><h2>Strict за меч без расправе.</h2><p>Најчистији избор када су резултат и доследност важнији од ширине фонда.</p></div><button class="content-primary" type="button" data-route="/igraj">Покрени партију →</button></section></div>`;
  if (route === "/partije") return `<div class="product-page games-page">${masthead("МОЈЕ ПАРТИЈЕ", "Твој простор за игру.", "Настави активан меч, прегледај историју или упореди личне рекорде — без налога и пријаве.", "<span>Локални профил</span><span>Подаци остају на уређају</span>")}<section class="embedded-profile"><div class="embedded-profile-head"><label><span>МОЈ НАДИМАК</span><input id="content-profile-name" maxlength="20"></label><button class="content-primary" type="button" data-route="/igraj">Нова партија →</button></div><div class="profile-tabs embedded-profile-tabs" role="tablist" aria-label="Моје партије"><button type="button" role="tab" aria-selected="true" class="active" data-profile-page-tab="active">Активне</button><button type="button" role="tab" aria-selected="false" data-profile-page-tab="history">Историја</button><button type="button" role="tab" aria-selected="false" data-profile-page-tab="records">Рекорди</button></div><div id="content-profile-content" class="profile-content embedded-profile-content" aria-live="polite"></div></section></div>`;
  return `<div class="product-page not-found-page">${masthead("ГРЕШКА 404", "Овде нема плочица.", "Страница коју тражиш не постоји или је премештена.")}<section class="page-cta"><div><span>НАЗАД У ИГРУ</span><h2>Почетна је један потез далеко.</h2></div><button class="content-primary" type="button" data-route="/">На почетну →</button></section></div>`;
}

function showContentPage(route) {
  APP_VIEW = "content";
  document.body.dataset.view = "content";
  $("start-screen").hidden = true;
  $("main").hidden = true;
  $("dlg-new").hidden = true;
  $("content-screen").hidden = false;
  $("content-page").innerHTML = contentMarkup(route);
  if (route === "/botovi") renderBotCards($("content-bot-grid"), true);
  if (route === "/recnici") {
    const target = $("content-lexicons");
    target.innerHTML = Object.entries(CONFIG.lexicons).map(([key, info]) => `<article class="lexicon-page-card ${key === "strict" ? "recommended" : ""}"><span>${key === "beta" ? "β" : key.slice(0, 1).toUpperCase()}</span><div><small>${LEXICON_GUIDE[key]?.use || "Режим речника"}</small><h2>${info.label || key}</h2><p>${info.description || LEXICON_GUIDE[key]?.choice || ""}</p></div></article>`).join("");
  }
  if (route === "/partije") {
    $("content-profile-name").value = getPlayerName();
    $("content-profile-name").addEventListener("change", (event) => setPlayerName(event.target.value));
    document.querySelectorAll("[data-profile-page-tab]").forEach((button) => {
      button.addEventListener("click", () => loadEmbeddedProfileTab(button.dataset.profilePageTab));
    });
    loadEmbeddedProfileTab("active");
  }
  bindRouteLinks($("content-page"));
  syncViewChrome();
  window.scrollTo(0, 0);
}

function bindRouteLinks(root = document) {
  root.querySelectorAll("[data-route]").forEach((button) => {
    if (button.dataset.routeBound) return;
    button.dataset.routeBound = "true";
    button.addEventListener("click", (event) => {
      event.preventDefault();
      closeMobileMenu();
      navigateRoute(button.dataset.route);
    });
  });
}

function closeMobileMenu() {
  document.body.classList.remove("menu-open");
  $("btn-mobile-menu")?.setAttribute("aria-expanded", "false");
}

function applyRoute() {
  const path = window.location.pathname;
  const route = PUBLIC_ROUTES.has(path) ? path : "404";
  if (IS_ONLINE || path === "/igra") {
    if (STATE?.active) showGameView(); else showStartScreen();
    return;
  }
  if (route === "/") showStartScreen();
  else if (route === "/igraj") {
    $("content-screen").hidden = true;
    showStartScreen();
    requestAnimationFrame(() => $("mode-title")?.scrollIntoView({behavior: "smooth", block: "start"}));
    const params = new URLSearchParams(window.location.search);
    if (params.get("rezim") === "ai") {
      openNewDialog("ai");
      const bot = params.get("bot");
      document.querySelector(`input[name="ai-difficulty"][value="${bot}"]`)?.click();
    }
  } else showContentPage(route);
}

function navigateRoute(url, replace = false) {
  closeMobileMenu();
  const method = replace ? "replaceState" : "pushState";
  history[method]({}, "", url);
  applyRoute();
}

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

function getPlayerId() {
  let id = localStorage.getItem(PLAYER_ID_KEY);
  if (!id) {
    const rand = crypto && crypto.getRandomValues
      ? Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("")
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
    id = `p_${rand}`;
    localStorage.setItem(PLAYER_ID_KEY, id);
  }
  return id;
}

function getPlayerName() {
  return (localStorage.getItem(PLAYER_NAME_KEY) || $("name1")?.value || "Играч 1").trim().slice(0, 20) || "Играч 1";
}

function setPlayerName(value) {
  const name = String(value || "").trim().slice(0, 20) || "Играч 1";
  localStorage.setItem(PLAYER_NAME_KEY, name);
  ["profile-name", "profile-name-main", "name1"].forEach((id) => {
    const input = $(id);
    if (input && input.value !== name) input.value = name;
  });
  return name;
}

function knownOnlineGames() {
  try {
    const games = JSON.parse(localStorage.getItem(KNOWN_GAMES_KEY) || "[]");
    return Array.isArray(games) ? games.filter((g) => g && g.gameId && g.token) : [];
  } catch {
    return [];
  }
}

function saveKnownOnlineGames(games) {
  localStorage.setItem(KNOWN_GAMES_KEY, JSON.stringify(games.slice(0, 80)));
}

function rememberOnlineGame({gameId, token, playerIndex = 0, playerName = ""}) {
  if (!gameId || !token) return;
  const games = knownOnlineGames().filter((g) => !(g.gameId === gameId && g.token === token));
  games.unshift({
    gameId, token, playerIndex,
    playerName: playerName || getPlayerName(),
    savedAt: Date.now(),
  });
  saveKnownOnlineGames(games);
}

function currentOnlineUrl(gameId, token) {
  const q = new URLSearchParams({game: gameId, token});
  return `${window.location.origin}${window.location.pathname}?${q}`;
}

function toast(msg, isErr = true) {
  const t = $("toast");
  t.textContent = msg;
  t.className = isErr ? "err" : "";
  t.hidden = false;
  clearTimeout(t._timer);
  t._timer = setTimeout(() => { t.hidden = true; }, 3200);
}

/* ------------------------------------------------- пријава речи */
function wordFromNotValidDetail(detail) {
  const word = String(detail || "").split(" ")[0].trim();
  return /^[А-ЯЂЈЉЊЋЏ]{2,15}$/.test(word) ? word : "";
}

async function reportWord(word, kind) {
  if (!word) return;
  try {
    const res = await api("/api/report-word", {
      word, kind,
      lexiconMode: (STATE && STATE.lexiconMode) || "",
      gameId: IS_ONLINE ? ONLINE_GAME : "",
      playerName: getPlayerName(),
    });
    if (res.ok) toast(`Пријава за реч „${word}” је забележена. Хвала!`, false);
    else toast("Пријава није успела.");
  } catch {
    toast("Пријава није успела.");
  }
}

function makeReportButton(word, kind, label) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "report-word";
  btn.textContent = label;
  btn.title = kind === "wrongly_rejected"
    ? `Пријави да реч „${word}” треба да буде у речнику`
    : `Пријави да реч „${word}” не треба да буде у речнику`;
  btn.addEventListener("click", () => {
    btn.disabled = true;
    reportWord(word, kind);
  });
  return btn;
}

function offerWordReport(box, res) {
  if (!res || res.code !== "WORD_NOT_VALID") return;
  const word = wordFromNotValidDetail(res.detail);
  if (!word) return;
  box.appendChild(makeReportButton(word, "wrongly_rejected", "Пријави реч"));
}

function leaveOnlineUrlForLocalGame() {
  if (!IS_ONLINE) return false;
  const cleanPath = window.location.pathname || "/";
  window.location.replace(cleanPath + (window.location.hash || ""));
  return true;
}

function setActionIcon(el, iconKey, fallback = "?") {
  const svg = ACTION_ICON_SVG[iconKey];
  if (svg) {
    el.innerHTML = svg;
    return;
  }
  el.textContent = fallback;
}

function sameTileMultiset(a, b) {
  if (!a || !b || a.length !== b.length) return false;
  const counts = new Map();
  a.forEach((tile) => counts.set(tile, (counts.get(tile) || 0) + 1));
  for (const tile of b) {
    const count = counts.get(tile);
    if (!count) return false;
    if (count === 1) counts.delete(tile);
    else counts.set(tile, count - 1);
  }
  return counts.size === 0;
}

function openActionDialog({
  title,
  kicker = "",
  icon = "?",
  iconKey = "",
  tone = "neutral",
  body,
  points = [],
  confirmText = "У реду",
  cancelText = "Одустани",
  confirmClass = "primary",
  showCancel = true,
  showConfirm = true,
  options = [],
} = {}) {
  return new Promise((resolve) => {
    const dlg = $("dlg-action");
    const card = dlg.querySelector(".action-card");
    const iconEl = $("action-icon");
    const kickerEl = $("action-kicker");
    const titleEl = $("action-title");
    const bodyEl = $("action-body");
    const pointsEl = $("action-points");
    const optionsEl = $("action-options");
    const actionsEl = dlg.querySelector(".modal-actions");
    const cancelBtn = $("action-cancel");
    const confirmBtn = $("action-confirm");
    const closeBtn = $("action-close");

    card.className = `card action-card tone-${tone}` +
      (options.length ? " has-options" : "") +
      (!showCancel && showConfirm ? " info-only" : "");
    setActionIcon(iconEl, iconKey, icon);
    kickerEl.textContent = kicker;
    kickerEl.hidden = !kicker;
    titleEl.textContent = title || "";
    bodyEl.textContent = body || "";

    pointsEl.innerHTML = "";
    pointsEl.hidden = points.length === 0;
    points.forEach((point) => {
      const li = document.createElement("li");
      li.textContent = point;
      pointsEl.appendChild(li);
    });

    optionsEl.innerHTML = "";
    optionsEl.hidden = options.length === 0;
    options.forEach((option) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `option-btn ${option.className || ""}`.trim();
      const label = document.createElement("span");
      label.className = "option-label";
      label.textContent = option.label;
      btn.appendChild(label);
      if (option.description) {
        const desc = document.createElement("span");
        desc.className = "option-desc";
        desc.textContent = option.description;
        btn.appendChild(desc);
      }
      btn.addEventListener("click", () => {
        dlg.hidden = true;
        resolve(option.value);
      });
      optionsEl.appendChild(btn);
    });

    cancelBtn.textContent = cancelText;
    cancelBtn.hidden = !showCancel;
    confirmBtn.textContent = confirmText;
    confirmBtn.hidden = !showConfirm;
    confirmBtn.className = confirmClass;
    actionsEl.classList.toggle("single-action", !showCancel || !showConfirm);

    cancelBtn.onclick = () => { dlg.hidden = true; resolve(false); };
    closeBtn.onclick = () => { dlg.hidden = true; resolve(false); };
    confirmBtn.onclick = () => { dlg.hidden = true; resolve(true); };
    dlg.onclick = (e) => {
      if (e.target === dlg) { dlg.hidden = true; resolve(false); }
    };
    dlg.hidden = false;
    (showConfirm ? confirmBtn : optionsEl.querySelector("button") || cancelBtn).focus();
  });
}

function showActionInfo(kind) {
  return openActionDialog({
    ...ACTION_INFO[kind],
    confirmText: "Разумем",
    showCancel: false,
  });
}

function openRules() {
  const dialog = $("dlg-rules");
  const card = dialog.querySelector(".rules-card");
  dialog.hidden = false;
  if (card) card.scrollTop = 0;
  $("rules-close").focus({preventScroll: true});
}

function closeRules() {
  $("dlg-rules").hidden = true;
}

function ensureActionTooltip() {
  let tooltip = $("action-tooltip");
  if (tooltip) return tooltip;
  tooltip = document.createElement("div");
  tooltip.id = "action-tooltip";
  tooltip.className = "action-tooltip";
  tooltip.hidden = true;
  tooltip.innerHTML = '<div class="tip-head"><span class="tip-icon"></span><div><span class="tip-kicker"></span><strong></strong></div></div><p></p><ul></ul>';
  document.body.appendChild(tooltip);
  return tooltip;
}

function showActionTooltip(kind, anchor) {
  const info = ACTION_INFO[kind];
  if (!info) return;
  const tooltip = ensureActionTooltip();
  tooltip.className = `action-tooltip tone-${info.tone || "neutral"}`;
  setActionIcon(tooltip.querySelector(".tip-icon"), info.iconKey, "?");
  tooltip.querySelector(".tip-kicker").textContent = info.kicker || "";
  tooltip.querySelector("strong").textContent = info.title || "";
  tooltip.querySelector("p").textContent = info.body || "";
  const list = tooltip.querySelector("ul");
  list.innerHTML = "";
  (info.points || []).forEach((point) => {
    const li = document.createElement("li");
    li.textContent = point;
    list.appendChild(li);
  });
  tooltip.hidden = false;

  const anchorRect = anchor.getBoundingClientRect();
  const tipRect = tooltip.getBoundingClientRect();
  const gap = 10;
  const left = Math.max(10, Math.min(
    window.innerWidth - tipRect.width - 10,
    anchorRect.left + anchorRect.width / 2 - tipRect.width / 2,
  ));
  let top = anchorRect.top - tipRect.height - gap;
  if (top < 10) top = anchorRect.bottom + gap;
  tooltip.style.left = `${Math.round(left)}px`;
  tooltip.style.top = `${Math.round(top)}px`;
}

function hideActionTooltip() {
  const tooltip = $("action-tooltip");
  if (tooltip) tooltip.hidden = true;
}

function premiumOf(r, c) { return CONFIG.premiums[`${r},${c}`] || null; }

function selectedLexiconMode() {
  const checked = document.querySelector('input[name="lexicon-mode"]:checked');
  return checked ? checked.value : (CONFIG.defaultLexiconMode || "strict");
}

function selectedAiDifficulty() {
  const checked = document.querySelector('input[name="ai-difficulty"]:checked');
  return checked ? checked.value : (CONFIG.defaultAiDifficulty || "normal");
}

function formatWordCount(count) {
  return Number.isInteger(count) ? `${count.toLocaleString("sr-RS")} речи` : "";
}

function lexiconDescriptionText(info) {
  if (!info) return "";
  const base = info.short || info.description || "";
  const count = info.wordCountLabel || formatWordCount(info.wordCount);
  return count ? `${base} · ${count}` : base;
}

function lexiconChoiceText(mode, info) {
  const guide = LEXICON_GUIDE[mode];
  const base = guide ? guide.choice : (info.short || info.description || "");
  const count = info.wordCountLabel || formatWordCount(info.wordCount);
  return count ? `${base} · ${count}` : base;
}

function renderLexiconOverview() {
  const list = $("lexicon-overview-list");
  if (!list || !CONFIG.lexicons) return;
  list.innerHTML = "";
  Object.entries(CONFIG.lexicons).forEach(([mode, info]) => {
    const article = document.createElement("article");
    const head = document.createElement("div");
    const name = document.createElement("b");
    const use = document.createElement("span");
    const description = document.createElement("p");
    const meta = document.createElement("small");
    const unavailable = info.available === false;
    article.className = `lexicon-overview-item lexicon-${mode}` + (unavailable ? " unavailable" : "");
    article.dataset.lexiconMode = mode;
    name.textContent = info.label || mode;
    use.textContent = unavailable ? "Није доступан на овом уређају" : (LEXICON_GUIDE[mode]?.use || info.short || "");
    description.textContent = info.description || LEXICON_GUIDE[mode]?.choice || "";
    meta.textContent = info.wordCountLabel || formatWordCount(info.wordCount) || "Број речи није доступан";
    head.append(name, use);
    article.append(head, description, meta);
    list.appendChild(article);
  });
}

function setLexiconPopover(open) {
  const popover = $("lexicon-popover");
  const trigger = $("lexicon-badge");
  popover.hidden = !open;
  trigger.setAttribute("aria-expanded", open ? "true" : "false");
  if (open) requestAnimationFrame(() => $("lexicon-popover-close").focus({preventScroll: true}));
}

function renderLexiconChoices() {
  const fieldset = $("lexicon-choice");
  if (!fieldset || !CONFIG.lexicons) return;
  const legend = fieldset.querySelector("legend");
  fieldset.innerHTML = "";
  if (legend) fieldset.appendChild(legend);
  Object.entries(CONFIG.lexicons).forEach(([mode, info]) => {
    const label = document.createElement("label");
    const input = document.createElement("input");
    const text = document.createElement("span");
    const title = document.createElement("b");
    const description = document.createElement("small");
    input.type = "radio";
    input.name = "lexicon-mode";
    input.value = mode;
    title.textContent = info.label || mode;
    description.textContent = lexiconChoiceText(mode, info);
    text.append(title, description);
    label.append(input, text);
    fieldset.appendChild(label);
  });
}

function syncLexiconChoices() {
  renderLexiconChoices();
  const defaultMode = CONFIG.defaultLexiconMode || "strict";
  let defaultInput = null;
  document.querySelectorAll('input[name="lexicon-mode"]').forEach((input) => {
    const info = CONFIG.lexicons && CONFIG.lexicons[input.value];
    const label = input.closest("label");
    const unavailable = Boolean(info && info.available === false);
    input.disabled = unavailable;
    if (label) {
      label.classList.toggle("disabled", unavailable);
      label.title = unavailable ? "Локални речник није генерисан на овом уређају." : "";
      const small = label.querySelector("small");
      if (small) {
        small.textContent = lexiconChoiceText(input.value, info);
      }
    }
    if (input.value === defaultMode && !unavailable) defaultInput = input;
  });
  if (defaultInput) defaultInput.checked = true;
}

function beginAction(name) {
  if (pendingAction) return false;
  pendingAction = name;
  renderControls();
  return true;
}

function endAction(name) {
  if (pendingAction === name) pendingAction = null;
  renderControls();
}

const START_BUTTON_IDS = ["btn-start", "btn-ai-start", "btn-online-start"];
let startBusy = false;

function beginStartBusy() {
  if (startBusy) return false;
  startBusy = true;
  START_BUTTON_IDS.forEach((id) => {
    const btn = $(id);
    if (!btn) return;
    btn.disabled = true;
    btn.classList.add("is-busy");
    btn.setAttribute("aria-busy", "true");
  });
  return true;
}

function endStartBusy() {
  startBusy = false;
  START_BUTTON_IDS.forEach((id) => {
    const btn = $(id);
    if (!btn) return;
    btn.disabled = false;
    btn.classList.remove("is-busy");
    btn.setAttribute("aria-busy", "false");
  });
}

function renderAiDifficultyChoices() {
  const fieldset = $("ai-difficulty-wrap");
  if (!fieldset || !CONFIG.aiDifficulties) return;
  const legend = fieldset.querySelector("legend");
  fieldset.innerHTML = "";
  if (legend) fieldset.appendChild(legend);
  Object.entries(CONFIG.aiDifficulties).forEach(([key, info]) => {
    const label = document.createElement("label");
    const input = document.createElement("input");
    const text = document.createElement("span");
    const avatar = document.createElement("span");
    const title = document.createElement("b");
    const description = document.createElement("small");
    input.type = "radio";
    input.name = "ai-difficulty";
    input.value = key;
    avatar.className = "bot-avatar";
    avatar.innerHTML = botPortrait(key, info, "small");
    avatar.setAttribute("aria-hidden", "true");
    title.textContent = info.name || info.label || key;
    description.textContent = info.description
      ? `${info.label} · ${info.description}` : (info.label || "");
    text.append(title, description);
    label.append(input, avatar, text);
    fieldset.appendChild(label);
  });
}

function syncAiDifficultyChoices() {
  renderAiDifficultyChoices();
  const defaultDifficulty = CONFIG.defaultAiDifficulty || "normal";
  const defaultInput = document.querySelector(
    `input[name="ai-difficulty"][value="${defaultDifficulty}"]`,
  );
  if (defaultInput) defaultInput.checked = true;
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
  btn.title = soundEnabled ? "Искључи звук плочица и звона" : "Укључи звук плочица и звона";
}

function canUseDesktopFullscreen() {
  return Boolean(document.fullscreenEnabled &&
    window.matchMedia(DESKTOP_FULLSCREEN_QUERY).matches);
}

function syncFullscreenButton() {
  const btn = $("btn-fullscreen");
  if (!btn) return;
  const available = APP_VIEW === "game" && canUseDesktopFullscreen();
  document.body.classList.toggle("fullscreen-capable", available);
  btn.hidden = !available;
  const active = document.fullscreenElement === document.documentElement;
  document.body.classList.toggle("is-fullscreen", active);
  btn.setAttribute("aria-pressed", active ? "true" : "false");
  btn.textContent = active ? "Изађи" : "Пун екран";
  btn.title = active ? "Изађи из приказа преко целог екрана" : "Прикажи таблу преко целог екрана";
}

async function toggleFullscreen() {
  if (!canUseDesktopFullscreen()) return;
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch {
    toast("Прегледач није дозволио приказ преко целог екрана.");
  } finally {
    syncFullscreenButton();
  }
}

function syncLexiconBadge() {
  const badge = $("lexicon-badge");
  const badgeText = $("lexicon-badge-text");
  const inGame = APP_VIEW === "game" && STATE && STATE.active;
  const lexicon = STATE && STATE.active
    ? {
        badge: STATE.lexiconBadge || `речник: ${STATE.lexicon || STATE.lexiconMode}`,
        description: STATE.lexiconDescription || "",
        beta: STATE.lexiconBeta,
      }
    : (CONFIG.lexicons[CONFIG.defaultLexiconMode || "strict"] || CONFIG.lexicons.strict);
  badgeText.textContent = inGame ? (lexicon.badge || `речник: ${lexicon.label}`) : "Речници";
  badge.title = lexicon.description || "";
  badge.className = "badge lexicon-trigger" + (inGame ? (lexicon.beta ? " beta" : " strict") : " overview");
  const activeMode = inGame ? STATE.lexiconMode : null;
  document.querySelectorAll("[data-lexicon-mode]").forEach((item) => {
    item.classList.toggle("active", item.dataset.lexiconMode === activeMode);
  });
}

function canCloseNewDialog() {
  return true;
}

function syncNewDialogCloseControls() {
  const closeBtn = $("btn-new-close");
  const backBtn = $("btn-new-back");
  if (closeBtn) closeBtn.hidden = false;
  if (backBtn) backBtn.hidden = false;
}

function syncViewChrome() {
  const inGame = APP_VIEW === "game";
  $("lexicon-badge").hidden = false;
  $("btn-new").hidden = IS_ONLINE;
  $("btn-delete-game").hidden = !(inGame && IS_ONLINE);
  syncLexiconBadge();
  syncFullscreenButton();
}

function renderHubContinue() {
  const panel = $("hub-continue");
  if (!panel) return;
  const canContinue = Boolean(STATE && STATE.active && !STATE.over);
  panel.hidden = !canContinue;
  if (!canContinue) return;
  const names = (STATE.players || []).map((player) => player.name).filter(Boolean);
  $("hub-continue-title").textContent = IS_ONLINE
    ? "Настави online партију"
    : (STATE.mode === "ai" ? "Настави партију против AI" : "Настави локалну партију");
  $("hub-continue-detail").textContent = names.length ? names.join(" · ") : "Партија је сачувана";
}

function showStartScreen() {
  APP_VIEW = "hub";
  document.body.dataset.view = "hub";
  $("dlg-new").hidden = true;
  $("main").hidden = true;
  $("content-screen").hidden = true;
  $("start-screen").hidden = false;
  renderHubContinue();
  syncViewChrome();
}

function hideStartScreen() {
  $("start-screen").hidden = true;
}

function showGameView() {
  APP_VIEW = "game";
  document.body.dataset.view = "game";
  hideStartScreen();
  $("content-screen").hidden = true;
  $("dlg-new").hidden = true;
  $("main").hidden = false;
  syncViewChrome();
}

const SETUP_COPY = {
  ai: {
    symbol: "AI",
    kicker: "ИГРА ЗА ЈЕДНОГ ИГРАЧА",
    title: "Партија против AI",
    subtitle: "Подеси противника и започни партију одмах.",
    profileLabel: "Мој надимак",
    hint: "AI игра легалне потезе према изабраној тежини. Нелегалан потез се одбија без казне.",
    benefits: ["Почни без чекања", "Четири нивоа тежине", "Без налога и пријаве"],
  },
  online: {
    symbol: "↗",
    kicker: "ONLINE ПАРТИЈА",
    title: "Позови пријатеља",
    subtitle: "Направи приватну партију и пошаљи линк супарнику.",
    profileLabel: "Мој надимак",
    player2Label: "Име пријатеља",
    hint: "После креирања добићеш два приватна линка — по један за сваког играча.",
    benefits: ["Два приватна линка", "Партија се аутоматски чува", "Наставите када вам одговара"],
  },
  local: {
    symbol: "2",
    kicker: "HOT-SEAT ПАРТИЈА",
    title: "Двоје на истом уређају",
    subtitle: "Унесите имена и предајте уређај после сваког потеза.",
    profileLabel: "Име првог играча",
    player2Label: "Име другог играча",
    hint: "Екран за предају уређаја сакрива плочице између потеза. За меч играјте паран број партија.",
    benefits: ["Скривен сталак између потеза", "Нема налога ни интернета", "Игра за истим столом"],
  },
};

function configureSetupMode(mode) {
  SETUP_MODE = SETUP_COPY[mode] ? mode : "ai";
  const copy = SETUP_COPY[SETUP_MODE];
  $("setup-identity").className = `setup-identity setup-mode-${SETUP_MODE}`;
  $("setup-mode-symbol").textContent = copy.symbol;
  $("setup-kicker").textContent = copy.kicker;
  $("setup-title").textContent = copy.title;
  $("setup-subtitle").textContent = copy.subtitle;
  $("profile-name-label").textContent = copy.profileLabel;
  $("setup-player2-wrap").hidden = SETUP_MODE === "ai";
  $("player2-label").textContent = copy.player2Label || "Име другог играча";
  $("ai-difficulty-wrap").hidden = SETUP_MODE !== "ai";
  $("online-key-wrap").hidden = !(SETUP_MODE === "online" && CONFIG.onlineCreateProtected);
  $("btn-online-admin").hidden = !(SETUP_MODE === "online" && CONFIG.onlineCreateProtected);
  $("btn-start").hidden = SETUP_MODE !== "local";
  $("btn-ai-start").hidden = SETUP_MODE !== "ai";
  $("btn-online-start").hidden = SETUP_MODE !== "online";
  $("setup-hint").textContent = copy.hint;
  copy.benefits.forEach((benefit, index) => {
    $(`setup-benefit-${index + 1}`).textContent = benefit;
  });
  $("online-links").hidden = true;
}

function setupSelectionSummary() {
  const preset = document.querySelector('input[name="preset"]:checked')?.closest("label")?.querySelector("b")?.textContent || "Класик";
  const lexicon = document.querySelector('input[name="lexicon-mode"]:checked')?.value || "standard";
  const opponent = SETUP_MODE === "ai"
    ? document.querySelector('input[name="ai-difficulty"]:checked')?.closest("label")?.querySelector("b")?.textContent || "AI противник"
    : (SETUP_MODE === "online" ? "Online са пријатељем" : "Двоје на истом уређају");
  return `${opponent} · ${preset} · речник ${lexicon}`;
}

function syncSetupStep(step = SETUP_STEP) {
  SETUP_STEP = Math.max(1, Math.min(3, step));
  const dialog = $("dlg-new");
  dialog.dataset.setupStep = String(SETUP_STEP);
  document.querySelectorAll(".setup-progress li").forEach((item, index) => {
    item.classList.toggle("done", index + 1 < SETUP_STEP);
    item.classList.toggle("current", index + 1 === SETUP_STEP);
  });
  $("btn-setup-prev").disabled = SETUP_STEP === 1;
  $("btn-setup-next").hidden = SETUP_STEP === 3;
  $("setup-review-copy").textContent = setupSelectionSummary();
  $("setup-form-scroll").scrollTo({top: 0, behavior: "smooth"});
}

function openNewDialog(mode = null) {
  if (!mode) {
    showStartScreen();
    return;
  }
  SETUP_TRIGGER = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  APP_VIEW = "setup";
  document.body.dataset.view = "setup";
  configureSetupMode(mode);
  syncSetupStep(window.matchMedia("(max-width: 900px)").matches ? 1 : 2);
  hideStartScreen();
  $("main").hidden = true;
  syncNewDialogCloseControls();
  $("dlg-new").hidden = false;
  syncViewChrome();
  requestAnimationFrame(() => $("profile-name").focus());
}

function closeNewDialog(force = false) {
  if (!force && !canCloseNewDialog()) return false;
  $("dlg-new").hidden = true;
  if (!force) {
    const returnFocus = SETUP_TRIGGER;
    showStartScreen();
    if (returnFocus && returnFocus.isConnected) {
      requestAnimationFrame(() => returnFocus.focus());
    }
  } else {
    SETUP_TRIGGER = null;
  }
  return true;
}

function continueCurrentGame() {
  if (!STATE || !STATE.active) {
    showStartScreen();
    return;
  }
  showGameView();
  renderAll();
  if (STATE.over) showEnd();
}

function toggleSound() {
  soundEnabled = !soundEnabled;
  localStorage.setItem("slovobojSound", soundEnabled ? "on" : "off");
  if (!soundEnabled) stopTurnAlertLoop();
  syncSoundButton();
  unlockAudio();
  if (soundEnabled && IS_ONLINE && STATE && STATE.active && STATE.canAct && !STATE.over) {
    startTurnAlertLoop();
  }
}

function getAudioContext() {
  const AudioContextCtor = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextCtor) return null;
  if (!audioCtx) audioCtx = new AudioContextCtor();
  if (audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
  return audioCtx;
}

function unlockAudio() {
  if (!soundEnabled) return;
  getAudioContext();
}

let activeBellGains = [];

function silenceTurnBell() {
  if (!activeBellGains.length) return;
  activeBellGains.forEach(({ctx, master}) => {
    try {
      const now = ctx.currentTime;
      master.gain.cancelScheduledValues(now);
      master.gain.setValueAtTime(Math.max(master.gain.value, 0.0001), now);
      master.gain.exponentialRampToValueAtTime(0.0001, now + 0.06);
      setTimeout(() => { try { master.disconnect(); } catch { /* već ugašeno */ } }, 120);
    } catch { /* контекст може бити угашен */ }
  });
  activeBellGains = [];
}

function playTurnBellSound() {
  if (!soundEnabled) return;
  const ctx = getAudioContext();
  if (!ctx) return;

  const now = ctx.currentTime;
  const master = ctx.createGain();
  master.gain.setValueAtTime(0.0001, now);
  master.gain.exponentialRampToValueAtTime(0.95, now + 0.025);
  master.gain.exponentialRampToValueAtTime(0.001, now + 1.9);
  master.connect(ctx.destination);
  const bellRef = {ctx, master};
  activeBellGains.push(bellRef);
  setTimeout(() => {
    activeBellGains = activeBellGains.filter((b) => b !== bellRef);
  }, 2000);

  [0, 0.2, 0.4].forEach((offset) => {
    [
      {freq: 740, gain: 0.42, type: "triangle"},
      {freq: 1110, gain: 0.32, type: "sine"},
      {freq: 1665, gain: 0.2, type: "square"},
    ].forEach(({freq, gain, type}) => {
      const osc = ctx.createOscillator();
      const toneGain = ctx.createGain();
      osc.type = type || "sine";
      osc.frequency.setValueAtTime(freq, now + offset);
      toneGain.gain.setValueAtTime(0.0001, now + offset);
      toneGain.gain.exponentialRampToValueAtTime(gain, now + offset + 0.018);
      toneGain.gain.exponentialRampToValueAtTime(0.001, now + offset + 0.72);
      osc.connect(toneGain);
      toneGain.connect(master);
      osc.start(now + offset);
      osc.stop(now + offset + 0.8);
    });
  });
}

function getTurnAlertSessionKey() {
  if (!STATE) return "";
  return `${STATE.revision || ""}:${STATE.currentIndex || 0}`;
}

function syncTurnAlertSession() {
  const sessionKey = getTurnAlertSessionKey();
  if (turnAlertSessionKey === sessionKey) return;
  turnAlertSessionKey = sessionKey;
}

function isGameTabActive() {
  return document.visibilityState === "visible" && document.hasFocus();
}

function shouldRepeatTurnAlert() {
  syncTurnAlertSession();
  return Boolean(IS_ONLINE && soundEnabled && STATE && STATE.active &&
    STATE.canAct && !STATE.over && !isGameTabActive());
}

function stopTurnAlertLoop() {
  silenceTurnBell();
  if (!turnAlertTimer) return;
  clearInterval(turnAlertTimer);
  turnAlertTimer = null;
}

function ringTurnAlert() {
  if (isGameTabActive()) return;
  playTurnBellSound();
}

function startTurnAlertLoop() {
  if (!shouldRepeatTurnAlert()) {
    stopTurnAlertLoop();
    return;
  }
  if (turnAlertTimer) return;
  ringTurnAlert();
  if (!shouldRepeatTurnAlert()) return;
  turnAlertTimer = setInterval(() => {
    if (!shouldRepeatTurnAlert()) {
      stopTurnAlertLoop();
      return;
    }
    ringTurnAlert();
  }, 8000);
}

function syncTurnAlertLoop() {
  if (shouldRepeatTurnAlert()) startTurnAlertLoop();
  else stopTurnAlertLoop();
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

function canReorderRack() {
  return Boolean(STATE && !STATE.over && !pendingAction && !exchangeMode &&
    temp.length === 0 && STATE.canAct !== false);
}

function reorderRack(fromIndex, toIndex) {
  if (!canReorderRack() || fromIndex === toIndex) return;
  if (fromIndex < 0 || toIndex < 0 || fromIndex >= rackOrder.length || toIndex >= rackOrder.length) return;
  const [tile] = rackOrder.splice(fromIndex, 1);
  rackOrder.splice(toIndex, 0, tile);
  selectedRack = null;
  clearRackDropTarget();
  renderRack();
}

function clearRackDropTarget() {
  document.querySelectorAll("#rack .rack-drop-target, #rack .rack-dragging-source").forEach((el) => {
    el.classList.remove("rack-drop-target", "rack-dragging-source");
  });
}

function markRackDropTarget(index) {
  document.querySelectorAll("#rack [data-rack-index]").forEach((el) => {
    el.classList.toggle("rack-drop-target", Number(el.dataset.rackIndex) === index);
  });
}

function rackIndexFromPoint(x, y) {
  const hit = document.elementFromPoint(x, y);
  const rackTile = hit && hit.closest && hit.closest("#rack [data-rack-index]");
  if (!rackTile) return null;
  return Number(rackTile.dataset.rackIndex);
}

function onRackDragOver(e) {
  if (!canReorderRack()) return;
  e.preventDefault();
  e.stopPropagation();
  const toIndex = Number(e.currentTarget.dataset.rackIndex);
  if (!Number.isNaN(toIndex)) markRackDropTarget(toIndex);
}

function onRackDrop(e) {
  if (!canReorderRack()) return;
  e.preventDefault();
  e.stopPropagation();
  const fromIndex = Number(e.dataTransfer.getData("text/plain"));
  const toIndex = Number(e.currentTarget.dataset.rackIndex);
  reorderRack(fromIndex, toIndex);
}

function startRackPointerDrag(e, index, tile) {
  if (e.pointerType === "mouse") return;
  if (!canReorderRack() || e.button > 0) return;
  rackDrag = {
    fromIndex: index,
    toIndex: index,
    startX: e.clientX,
    startY: e.clientY,
    active: false,
    tile,
    ghost: null,
  };
  tile.addEventListener("pointermove", moveRackPointerDrag);
  tile.addEventListener("pointerup", endRackPointerDrag);
  tile.addEventListener("pointercancel", cancelRackPointerDrag);
  tile.setPointerCapture(e.pointerId);
}

function moveRackPointerDrag(e) {
  if (!rackDrag) return;
  const dx = e.clientX - rackDrag.startX;
  const dy = e.clientY - rackDrag.startY;
  if (!rackDrag.active && Math.hypot(dx, dy) < 8) return;
  if (!rackDrag.active) {
    rackDrag.active = true;
    suppressRackClick = true;
    const rect = rackDrag.tile.getBoundingClientRect();
    const ghost = rackDrag.tile.cloneNode(true);
    ghost.classList.add("rack-drag-ghost");
    ghost.style.width = `${rect.width}px`;
    ghost.style.height = `${rect.height}px`;
    document.body.appendChild(ghost);
    rackDrag.ghost = ghost;
    rackDrag.tile.classList.add("rack-dragging-source");
    $("rack").classList.add("reorder-active");
  }
  e.preventDefault();
  rackDrag.ghost.style.left = `${e.clientX}px`;
  rackDrag.ghost.style.top = `${e.clientY}px`;
  const toIndex = rackIndexFromPoint(e.clientX, e.clientY);
  if (toIndex !== null && !Number.isNaN(toIndex)) {
    rackDrag.toIndex = toIndex;
    markRackDropTarget(toIndex);
  }
}

function finishRackPointerDrag(commit) {
  if (!rackDrag) return;
  const {fromIndex, toIndex, active, ghost, tile} = rackDrag;
  tile.removeEventListener("pointermove", moveRackPointerDrag);
  tile.removeEventListener("pointerup", endRackPointerDrag);
  tile.removeEventListener("pointercancel", cancelRackPointerDrag);
  tile.classList.remove("rack-dragging-source");
  $("rack").classList.remove("reorder-active");
  if (ghost) ghost.remove();
  rackDrag = null;
  clearRackDropTarget();
  if (commit && active) reorderRack(fromIndex, toIndex);
}

function endRackPointerDrag(e) {
  if (rackDrag && rackDrag.tile.hasPointerCapture(e.pointerId)) {
    rackDrag.tile.releasePointerCapture(e.pointerId);
  }
  finishRackPointerDrag(true);
}

function cancelRackPointerDrag(e) {
  if (rackDrag && rackDrag.tile.hasPointerCapture(e.pointerId)) {
    rackDrag.tile.releasePointerCapture(e.pointerId);
  }
  finishRackPointerDrag(false);
}

function renderRack() {
  const rack = $("rack");
  rack.innerHTML = "";
  rack.classList.toggle("can-reorder", canReorderRack());
  const usedIdx = new Set(temp.map((p) => p.rackIndex));
  rackOrder.forEach((tileLetter, i) => {
    if (usedIdx.has(i)) {
      const slot = document.createElement("div");
      slot.className = "rack-slot empty";
      slot.dataset.rackIndex = i;
      rack.appendChild(slot);
      return;
    }
    const el = tileEl(tileLetter, tileLetter === "?" ? 0 : CONFIG.letterPoints[tileLetter]);
    el.dataset.rackIndex = i;
    el.draggable = true;
    el.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData("text/plain", String(i));
      e.dataTransfer.effectAllowed = "move";
    });
    el.addEventListener("dragover", onRackDragOver);
    el.addEventListener("drop", onRackDrop);
    el.addEventListener("dragend", clearRackDropTarget);
    el.addEventListener("pointerdown", (e) => startRackPointerDrag(e, i, el));
    if (exchangeMode) {
      if (exchangePicks.has(i)) el.classList.add("exchange-pick");
      el.addEventListener("click", () => {
        if (suppressRackClick) { suppressRackClick = false; return; }
        exchangePicks.has(i) ? exchangePicks.delete(i) : exchangePicks.add(i);
        renderRack();
      });
    } else {
      if (selectedRack === i) el.classList.add("selected");
      el.addEventListener("click", () => {
        if (suppressRackClick) { suppressRackClick = false; return; }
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
  const aiLabel = STATE.aiBotName
    ? `${STATE.aiBotAvatar ? STATE.aiBotAvatar + " " : ""}${STATE.aiBotName}`
    : (STATE.aiDifficultyLabel || "Нормалан");
  const modeLabel = IS_ONLINE ? "Online" : STATE.mode === "ai"
    ? `Против AI · ${escapeHtml(aiLabel)}`
    : "На истом уређају";
  const lexiconInfo = CONFIG && CONFIG.lexicons && CONFIG.lexicons[STATE.lexiconMode];
  const lexiconDesc = lexiconDescriptionText(lexiconInfo);
  $("game-info").innerHTML =
    `<h3>Партија</h3><div class="game-preset">${escapeHtml(STATE.presetLabel)}</div>` +
    `<div class="game-mode">${modeLabel}</div>` +
    `<div class="game-lexicon">Речник: <strong>${escapeHtml(STATE.lexicon || "")}</strong>` +
    (lexiconDesc ? `<small>${escapeHtml(lexiconDesc)}</small>` : "") + `</div>`;
  $("bag-info").innerHTML =
    `<h3>Кеса</h3><div class="bag-count"><span class="bag-icon" aria-hidden="true"><span></span></span>` +
    `<div class="bag-copy"><span class="bag-number">${STATE.bagCount}</span>` +
    `<span class="bag-label">број преосталих плочица</span></div></div>` +
    (STATE.scorelessStreak > 0
      ? `<small>${STATE.scorelessStreak}/6 потеза без поена</small>` : "");
  const best = $("best-word");
  if (STATE.bestWord) {
    best.hidden = false;
    best.innerHTML = `<h3>Најјача реч</h3><div class="best-word">` +
      `<strong>${escapeHtml(STATE.bestWord.word)}</strong>` +
      `<span>${STATE.bestWord.score} поена</span></div>` +
      `<small>${escapeHtml(STATE.bestWord.player)}</small>`;
  } else best.hidden = true;
  const lm = $("last-move");
  if (STATE.lastMove && STATE.lastMove.words) {
    lm.hidden = false;
    lm.innerHTML = `<h3>Последњи потез</h3>${escapeHtml(STATE.lastMove.player)}: ` +
      STATE.lastMove.words.map((w) => `${w.word} (${w.score})`).join(", ") +
      ` — <b>${STATE.lastMove.score}</b>${STATE.lastMove.bingo ? " · БИНГО +50!" : ""}`;
    const flags = document.createElement("div");
    flags.className = "report-flags";
    STATE.lastMove.words.forEach((w) => {
      flags.appendChild(makeReportButton(w.word, "wrongly_accepted", `⚑ ${w.word}`));
    });
    lm.appendChild(flags);
  } else lm.hidden = true;
  const hist = $("history");
  hist.innerHTML = "";
  [...STATE.history].reverse().forEach((h) => {
    const li = document.createElement("li");
    const playerIndex = STATE.players.findIndex((p) => p.name === h.player);
    if (playerIndex >= 0) li.classList.add(`player-${playerIndex}`);
    if (h.action === "play") {
      const words = Array.isArray(h.words) && h.words.length
        ? h.words
        : String(h.detail || "").split(",").map((w) => w.trim()).filter(Boolean);
      li.innerHTML = `<span class="move-text">${escapeHtml(h.player)}: ${escapeHtml(words.join(", "))}</span>` +
        `<span class="pts">+${h.score}</span>`;
    } else {
      const what = h.action === "exchange" ? `замена (${h.detail})`
        : h.action === "pass" ? "прескочен потез" : h.detail;
      li.innerHTML = `<span class="move-text">${escapeHtml(h.player)}: ${escapeHtml(what)}</span><span></span>`;
    }
    hist.appendChild(li);
  });
}
function escapeHtml(s) {
  return String(s).replace(/[&<>"]/g, (ch) =>
    ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[ch]));
}

async function copyText(value, successMessage = "Линк је копиран.") {
  try {
    await navigator.clipboard.writeText(value);
    toast(successMessage, false);
  } catch {
    toast("Копирање није успело; текст можеш ручно да копираш.");
  }
}

function moveSummary(words, score, bingo) {
  return words.map((w) => `${w.word} (${w.score})`).join(" + ") +
    ` = ${score} поена` + (bingo ? " · БИНГО +50!" : "");
}

function renderControls() {
  const canAct = STATE.canAct !== false;
  const busy = Boolean(pendingAction);
  $("btn-submit").disabled = busy || temp.length === 0 || STATE.over || !previewValid || !canAct;
  $("btn-recall").disabled = busy || temp.length === 0 || !canAct;
  $("btn-exchange").disabled = busy || !STATE.canExchange || temp.length > 0 || !canAct;
  $("btn-pass").disabled = busy || STATE.over || !canAct;
  ["submit", "exchange", "pass"].forEach((name) => {
    const btn = $({submit: "btn-submit", exchange: "btn-exchange", pass: "btn-pass"}[name]);
    btn.classList.toggle("is-busy", pendingAction === name);
    btn.setAttribute("aria-busy", pendingAction === name ? "true" : "false");
  });
  $("btn-exchange-ok").disabled = busy;
  $("btn-exchange-cancel").disabled = busy;
  $("btn-exchange-ok").classList.toggle("is-busy", pendingAction === "exchange");
  $("btn-exchange-ok").setAttribute("aria-busy", pendingAction === "exchange" ? "true" : "false");
  $("exchange-bar").hidden = !exchangeMode;
  $("controls").style.display = exchangeMode ? "none" : "";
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
  setPreviewMessage(box, "wait", "Чека се потез", current, "·");
}

function hasLocalTurnInteraction() {
  return Boolean(pendingAction || temp.length || selectedRack !== null || exchangeMode ||
    exchangePicks.size || pendingBlankCell || rackDrag);
}

function shouldDeferOnlineRefresh() {
  if (!IS_ONLINE || !STATE || STATE.canAct === false) return false;
  const blankOpen = $("dlg-blank") && !$("dlg-blank").hidden;
  return Boolean(blankOpen || hasLocalTurnInteraction());
}

/* --------------------------------------------------------- interakcije */
function placeFromRack(rackIndex, r, c) {
  if (pendingAction || STATE.over || exchangeMode) return;
  if (STATE.canAct === false) {
    toast("Сачекај свој потез.");
    return;
  }
  stopTurnAlertLoop();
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
  if (pendingAction) return;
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
  requestAnimationFrame(() => grid.querySelector("button")?.focus());
}

let previewTimer = null;
let previewSeq = 0;
function setPreviewMessage(box, tone, title, message, icon) {
  box.className = `preview ${tone}`;
  box.innerHTML = "";
  const iconEl = document.createElement("span");
  iconEl.className = "preview-icon";
  iconEl.setAttribute("aria-hidden", "true");
  iconEl.textContent = icon;
  const copy = document.createElement("span");
  copy.className = "preview-copy";
  const titleEl = document.createElement("strong");
  titleEl.textContent = title;
  const messageEl = document.createElement("span");
  messageEl.textContent = message;
  copy.append(titleEl, messageEl);
  box.append(iconEl, copy);
}

function refreshPreview() {
  const box = $("preview");
  clearTimeout(previewTimer);
  previewSeq += 1;
  const seq = previewSeq;
  if (temp.length === 0) {
    previewValid = false;
    box.hidden = true;
    renderControls();
    return;
  }
  previewTimer = setTimeout(async () => {
    const placements = temp.map((p) => Object.assign({}, p));
    const res = await api("/api/preview", {placements});
    if (seq !== previewSeq || pendingAction ||
        JSON.stringify(placements) !== JSON.stringify(temp)) return;
    box.hidden = false;
    if (res.ok) {
      previewValid = true;
      setPreviewMessage(box, "ok", "Добар потез", moveSummary(res.words, res.score, res.bingo), "✓");
    } else {
      previewValid = false;
      setPreviewMessage(box, "err", "Није дозвољено", res.message, "!");
      offerWordReport(box, res);
    }
    renderControls();
  }, 220);
}

async function submitMove() {
  if (!beginAction("submit")) return;
  stopTurnAlertLoop();
  clearTimeout(previewTimer);
  previewSeq += 1;
  const placements = temp.map((p) => Object.assign({}, p));
  try {
    const res = await api("/api/move", {placements});
    if (!res.ok) { toast(`Потез није одигран: ${res.message}`); return; }   // casual: без казне, исправи потез
    temp = [];
    $("preview").hidden = true;
    toast(`Одиграно: ${res.words.map((w) => w.word).join(", ")} — ${res.score} поена` +
          (res.bingo ? " · БИНГО!" : ""), false);
    await refreshState();
  } finally {
    endAction("submit");
  }
}

function recall() {
  temp = []; selectedRack = null; previewValid = false;
  $("preview").hidden = true;
  renderAll();
}

async function doExchange() {
  const tiles = [...exchangePicks].map((i) => rackOrder[i]);
  if (!tiles.length) { toast("Изабери бар једну плочицу."); return; }
  const ok = await openActionDialog({
    title: "Заменити изабране плочице?",
    kicker: "Потврда замене",
    iconKey: "exchange",
    tone: "warn",
    body: `Заменићеш ${tiles.length} ${tiles.length === 1 ? "плочицу" : "плочице"} новим плочицама из кесе.`,
    points: [
      "Добијаш 0 поена.",
      "Потез прелази противнику.",
      "Ово повећава низ потеза без поена; 6 таквих заредом завршава партију.",
    ],
    confirmText: "Замени",
    confirmClass: "primary warn-action",
  });
  if (!ok) return;
  if (!beginAction("exchange")) return;
  stopTurnAlertLoop();
  try {
    const res = await api("/api/exchange", {tiles});
    if (!res.ok) { toast(res.message); return; }
    exchangeMode = false; exchangePicks.clear();
    await refreshState();
  } finally {
    endAction("exchange");
  }
}

async function doPass() {
  const ok = await openActionDialog({
    title: "Прескочити потез?",
    kicker: "Потврда прескакања",
    iconKey: "pass",
    tone: "danger",
    body: "Одустајеш од овог потеза без постављања плочица.",
    points: [
      "Добијаш 0 поена.",
      "Потез прелази противнику.",
      "Ово повећава низ потеза без поена; 6 таквих заредом завршава партију.",
    ],
    confirmText: "Прескочи",
    confirmClass: "danger",
  });
  if (!ok) return;
  if (!beginAction("pass")) return;
  stopTurnAlertLoop();
  try {
    const res = await api("/api/pass", {});
    if (!res.ok) { toast(res.message); return; }
    await refreshState();
  } finally {
    endAction("pass");
  }
}

async function deleteOnlineGame() {
  if (!confirm("Сигурно желиш да обришеш партију? Ово се не може вратити — "
              + "ни ти ни супарник нећете моћи да наставите.")) return;
  const res = await fetch("/api/online/delete", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({game: ONLINE_GAME, token: ONLINE_TOKEN}),
  }).then((r) => r.json());
  if (!res.ok) { toast(res.message); return; }
  stopTurnAlertLoop();
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  document.querySelectorAll(".overlay").forEach((el) => { el.hidden = true; });
  STATE = null;
  APP_VIEW = "system";
  document.body.dataset.view = "system";
  $("main").hidden = true;
  $("dlg-deleted").hidden = false;
  requestAnimationFrame(() => $("btn-deleted-home").focus());
}

/* ------------------------------------------------------ stanje/handover */
async function refreshState() {
  const oldRevision = lastRevision;
  const oldCanAct = lastCanAct;
  STATE = await api("/api/state");
  if (!STATE.active) {
    stopTurnAlertLoop();
    showStartScreen();
    return;
  }
  if (IS_ONLINE) {
    if (oldRevision !== null && STATE.revision !== oldRevision &&
        STATE.canAct && oldCanAct === false) {
      toast("Противник је одиграо. Ти си на потезу.", false);
      startTurnAlertLoop();
    } else if (!STATE.canAct) {
      stopTurnAlertLoop();
    }
    lastRevision = STATE.revision;
    lastCanAct = STATE.canAct;
  }
  if (APP_VIEW === "boot") APP_VIEW = "game";
  if (APP_VIEW !== "game") {
    $("main").hidden = true;
    renderHubContinue();
    syncViewChrome();
    return;
  }
  showGameView();
  if (!sameTileMultiset(rackOrder, STATE.rack)) rackOrder = [...STATE.rack];
  temp = []; selectedRack = null; previewValid = false;
  $("preview").hidden = true;
  if (STATE.over) {
    stopTurnAlertLoop();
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
    if (shouldDeferOnlineRefresh()) return;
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
  requestAnimationFrame(() => $("btn-ready").focus());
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
  requestAnimationFrame(() => $("btn-again").focus());
}

/* --------------------------------------------------------------- start */
async function newGame() {
  if (!beginStartBusy()) return;
  try {
    const preset = document.querySelector('input[name="preset"]:checked').value;
    const lexiconMode = selectedLexiconMode();
    const names = [setPlayerName($("profile-name").value || $("name1").value), $("name2").value];
    const res = await api("/api/new-game", {preset, playerNames: names, lexiconMode});
    if (!res.ok) { toast(res.message); return; }
    APP_VIEW = "game";
    closeNewDialog(true);
    hideStartScreen();
    $("dlg-end").hidden = true;
    knownPlayerIndex = null;
    if (leaveOnlineUrlForLocalGame()) return;
    await refreshState();
  } finally {
    endStartBusy();
  }
}

async function newAiGame() {
  if (!beginStartBusy()) return;
  try {
    const preset = document.querySelector('input[name="preset"]:checked').value;
    const lexiconMode = selectedLexiconMode();
    const aiDifficulty = selectedAiDifficulty();
    const botName = CONFIG.aiDifficulties?.[aiDifficulty]?.name || "AI";
    const names = [setPlayerName($("profile-name").value || $("name1").value), botName];
    const res = await api("/api/new-game", {
      preset, playerNames: names, vsAi: true, lexiconMode, aiDifficulty,
    });
    if (!res.ok) { toast(res.message); return; }
    APP_VIEW = "game";
    closeNewDialog(true);
    hideStartScreen();
    $("dlg-end").hidden = true;
    knownPlayerIndex = null;
    if (leaveOnlineUrlForLocalGame()) return;
    await refreshState();
  } finally {
    endStartBusy();
  }
}

async function newOnlineGame() {
  if (!beginStartBusy()) return;
  try {
    const preset = document.querySelector('input[name="preset"]:checked').value;
    const lexiconMode = selectedLexiconMode();
    const myName = setPlayerName($("profile-name").value || $("name1").value);
    const names = [myName, $("name2").value];
    const createKey = $("online-key") ? $("online-key").value : "";
    const res = await fetch("/api/online/new-game", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        preset, playerNames: names, createKey, lexiconMode,
        playerIds: [getPlayerId(), ""],
        displayNames: [myName, names[1]],
      }),
    }).then((r) => r.json());
    if (!res.ok) {
      toast(res.message);
      if (res.code === "CREATE_FORBIDDEN" && $("online-key")) $("online-key").focus();
      return;
    }
    const box = $("online-links");
    if (res.playerLinks && res.playerLinks[0]) {
      const playerUrl = new URL(res.playerLinks[0].url, window.location.origin);
      rememberOnlineGame({
        gameId: res.gameId,
        token: playerUrl.searchParams.get("token"),
        playerIndex: 0,
        playerName: myName,
      });
    }
    box.hidden = false;
    box.classList.remove("admin-games-panel");
    box.innerHTML = `<div class="share-success"><span aria-hidden="true">✓</span><div><b>Партија је спремна</b><small>Пошаљи сваком играчу његов приватни линк.</small></div></div>` +
      res.playerLinks.map((item, i) =>
        `<div class="share-row"><span>Играч ${i + 1}</span>` +
        `<a href="${escapeHtml(item.url)}">${escapeHtml(item.url)}</a>` +
        `<button type="button" data-copy="${escapeHtml(item.url)}">Копирај линк</button></div>`).join("");
    box.querySelectorAll("button[data-copy]").forEach((btn) => {
      btn.addEventListener("click", () => copyText(btn.dataset.copy));
    });
  } finally {
    endStartBusy();
  }
}

function formatAdminTime(value) {
  const timestamp = Number(value);
  if (!Number.isFinite(timestamp)) return "";
  return new Date(timestamp * 1000).toLocaleString("sr-RS", {
    dateStyle: "short",
    timeStyle: "short",
  });
}

function renderAdminGames(games) {
  const box = $("online-links");
  box.hidden = false;
  box.classList.add("admin-games-panel");
  if (!games.length) {
    box.innerHTML = "<b>Активне online партије</b><p>Нема активних online партија.</p>";
    return;
  }
  box.innerHTML = `<b>Активне online партије</b>` + games.map((game) => {
    const current = game.players.find((player) => player.index === game.currentIndex);
    const score = game.players
      .map((player) => `${escapeHtml(player.name)} ${player.score}`)
      .join(" · ");
    const updated = formatAdminTime(game.updatedAt);
    const links = game.links.map((link) => {
      const player = game.players.find((item) => item.index === link.player);
      const name = player ? player.name : `Играч ${link.player + 1}`;
      return `<div class="admin-link-row">` +
        `<span>${escapeHtml(name)}</span>` +
        `<code>${escapeHtml(link.token)}</code>` +
        `<a href="${escapeHtml(link.url)}">${escapeHtml(link.url)}</a>` +
        `<button type="button" data-copy="${escapeHtml(link.url)}">Копирај линк</button>` +
        `</div>`;
    }).join("");
    return `<section class="admin-game">` +
      `<div class="admin-game-head">` +
      `<strong>${escapeHtml(game.players.map((player) => player.name).join(" vs "))}</strong>` +
      `<span>${escapeHtml(game.presetLabel || game.preset)}</span>` +
      `</div>` +
      `<p>${score}</p>` +
      `<p>На потезу: <b>${escapeHtml(current ? current.name : "непознато")}</b>` +
      (updated ? ` · Ажурирано: ${escapeHtml(updated)}` : "") + `</p>` +
      links +
      `</section>`;
  }).join("");
  box.querySelectorAll("button[data-copy]").forEach((btn) => {
    btn.addEventListener("click", () => copyText(btn.dataset.copy));
  });
}

async function showOnlineAdminGames() {
  const createKey = $("online-key") ? $("online-key").value : "";
  const box = $("online-links");
  box.hidden = false;
  box.classList.add("admin-games-panel");
  box.innerHTML = "<b>Активне online партије</b><p>Учитавање...</p>";
  const res = await fetch("/api/online/admin/games", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({createKey}),
  }).then((r) => r.json());
  if (!res.ok) {
    toast(res.message);
    if (res.code === "CREATE_FORBIDDEN" && $("online-key")) $("online-key").focus();
    box.innerHTML = "<b>Активне online партије</b><p>Унеси исправан beta код.</p>";
    return;
  }
  renderAdminGames(res.games || []);
}

function formatProfileTime(value) {
  const timestamp = Number(value);
  if (!Number.isFinite(timestamp)) return "";
  return new Date(timestamp * 1000).toLocaleString("sr-RS", {
    dateStyle: "short",
    timeStyle: "short",
  });
}

function profileEmpty(title, body) {
  return `<div class="profile-empty"><strong>${escapeHtml(title)}</strong><p>${escapeHtml(body)}</p></div>`;
}

function renderActiveGames(games) {
  if (!games.length) {
    return profileEmpty("Нема активних партија", "Када направиш или отвориш online партију, појавиће се овде.");
  }
  const known = new Map(knownOnlineGames().map((g) => [g.gameId, g]));
  return games.map((game) => {
    const local = known.get(game.gameId) || {};
    const me = game.players[game.playerIndex] || {};
    const opponent = game.players.find((_, i) => i !== game.playerIndex) || {};
    const status = game.canAct ? "Ти си на потезу" : "Чека се противник";
    const statusClass = game.canAct ? "ready" : "waiting";
    const score = game.players.map((p) => `${escapeHtml(p.name)} ${p.score}`).join(" · ");
    const last = game.lastMove && game.lastMove.words
      ? `${game.lastMove.player}: ${game.lastMove.words.map((w) => w.word).join(", ")}`
      : game.lastMove && game.lastMove.pass ? `${game.lastMove.player}: прескочен потез`
        : game.lastMove && game.lastMove.exchange ? `${game.lastMove.player}: замена`
          : "Још нема потеза";
    return `<article class="profile-game ${statusClass}">` +
      `<div><span class="profile-pill">${status}</span><h3>${escapeHtml(me.name || "Ти")} vs ${escapeHtml(opponent.name || "Противник")}</h3>` +
      `<p>${score}</p><small>${escapeHtml(last)}${game.updatedAt ? " · " + escapeHtml(formatProfileTime(game.updatedAt)) : ""}</small></div>` +
      `<a class="profile-continue" href="${escapeHtml(currentOnlineUrl(game.gameId, local.token || ""))}">Настави</a>` +
      `</article>`;
  }).join("");
}

function renderHistoryGames(games) {
  if (!games.length) {
    return profileEmpty("Историја је празна", "Завршене online партије ће овде добити свој мали recap.");
  }
  return games.map((game) => {
    const resultLabel = game.result === "win" ? "Победа" : game.result === "loss" ? "Пораз" : "Нерешено";
    const score = game.standings.map(([name, sc]) => `${escapeHtml(name)} ${sc}`).join(" · ");
    const best = game.bestWord
      ? `<span class="profile-badge">Најјача реч: ${escapeHtml(game.bestWord.word)} +${game.bestWord.score}</span>`
      : "";
    const bingo = game.bingoCount ? `<span class="profile-badge">БИНГО x${game.bingoCount}</span>` : "";
    return `<article class="profile-game history-${game.result}">` +
      `<div><span class="profile-pill">${resultLabel}</span><h3>${score}</h3>` +
      `<p>${escapeHtml(game.presetLabel)} · ${game.moveCount} потеза · разлика ${game.scoreMargin}</p>` +
      `<div class="profile-badges">${best}${bingo}</div>` +
      `<small>${escapeHtml(formatProfileTime(game.completedAt))}</small></div>` +
      `</article>`;
  }).join("");
}

function recordList(title, items, formatter) {
  items = (items || []).filter((item) => {
    if (Object.prototype.hasOwnProperty.call(item, "score")) return Number(item.score) > 0;
    if (Object.prototype.hasOwnProperty.call(item, "wins")) return Number(item.wins) > 0;
    if (Object.prototype.hasOwnProperty.call(item, "winRate")) return Number(item.winRate) > 0;
    if (Object.prototype.hasOwnProperty.call(item, "bingos")) return Number(item.bingos) > 0;
    if (Object.prototype.hasOwnProperty.call(item, "margin")) return Number(item.margin) > 0;
    return true;
  });
  const body = items.length
    ? items.map((item, i) => `<li><span>${i + 1}</span>${formatter(item)}</li>`).join("")
    : "<li class=\"record-empty\"><span>–</span><em>Још нема података</em></li>";
  return `<section class="record-card"><h3>${escapeHtml(title)}</h3><ol>${body}</ol></section>`;
}

function renderLeaderboard(records) {
  records = records || {};
  return `<div class="records-grid">` +
    recordList("Највише поена", records.highestScore || [],
      (r) => `<strong>${escapeHtml(r.name)}</strong><b>${r.score}</b>`) +
    recordList("Најјача реч", records.bestWord || [],
      (r) => `<strong>${escapeHtml(r.word || "")}</strong><small>${escapeHtml(r.name)} · +${r.score}</small>`) +
    recordList("Највише победа", records.mostWins || [],
      (r) => `<strong>${escapeHtml(r.name)}</strong><b>${r.wins}</b>`) +
    recordList("Win rate", records.bestWinRate || [],
      (r) => `<strong>${escapeHtml(r.name)}</strong><b>${Math.round((r.winRate || 0) * 100)}%</b>`) +
    recordList("БИНГО мајстори", records.mostBingos || [],
      (r) => `<strong>${escapeHtml(r.name)}</strong><b>${r.bingos}</b>`) +
    recordList("Највећа разлика", records.biggestMargin || [],
      (r) => `<strong>${escapeHtml(r.winner || "Нерешено")}</strong><b>+${r.margin}</b>`) +
    `</div>`;
}

async function loadProfileTab(tab = profileTab) {
  profileTab = tab;
  document.querySelectorAll("[data-profile-tab]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.profileTab === profileTab);
    btn.setAttribute("aria-selected", btn.dataset.profileTab === profileTab ? "true" : "false");
  });
  const content = $("profile-content");
  content.innerHTML = "<p class=\"profile-loading\">Учитавање...</p>";
  const playerId = getPlayerId();
  const displayName = getPlayerName();
  if (profileTab === "active") {
    const res = await api("/api/player/active-games", {
      playerId, displayName,
      games: knownOnlineGames().map((g) => ({gameId: g.gameId, token: g.token})),
    });
    content.innerHTML = renderActiveGames(res.activeGames || []);
  } else if (profileTab === "history") {
    const res = await api("/api/player/history", {playerId});
    content.innerHTML = renderHistoryGames(res.games || []);
  } else {
    const res = await fetch("/api/leaderboard").then((r) => r.json());
    content.innerHTML = renderLeaderboard(res.records || {});
  }
}

async function profileMarkupForTab(tab) {
  const playerId = getPlayerId();
  const displayName = getPlayerName();
  if (tab === "active") {
    const res = await api("/api/player/active-games", {
      playerId, displayName,
      games: knownOnlineGames().map((game) => ({gameId: game.gameId, token: game.token})),
    });
    return renderActiveGames(res.activeGames || []);
  }
  if (tab === "history") {
    const res = await api("/api/player/history", {playerId});
    return renderHistoryGames(res.games || []);
  }
  const res = await fetch("/api/leaderboard").then((response) => response.json());
  return renderLeaderboard(res.records || {});
}

async function loadEmbeddedProfileTab(tab = "active") {
  const content = $("content-profile-content");
  if (!content) return;
  document.querySelectorAll("[data-profile-page-tab]").forEach((button) => {
    const active = button.dataset.profilePageTab === tab;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", active ? "true" : "false");
  });
  content.innerHTML = "<p class=\"profile-loading\">Учитавање...</p>";
  try {
    content.innerHTML = await profileMarkupForTab(tab);
  } catch {
    content.innerHTML = profileEmpty("Није успело учитавање", "Пробај поново за који тренутак.");
  }
}

function openProfileDialog(tab = "active") {
  $("profile-name-main").value = getPlayerName();
  $("profile-id-note").textContent = "Локални профил без налога";
  $("dlg-profile").hidden = false;
  const card = $("dlg-profile").querySelector(".profile-card");
  if (card) card.scrollTop = 0;
  $("profile-close").focus({preventScroll: true});
  loadProfileTab(tab).catch(() => {
    $("profile-content").innerHTML = profileEmpty("Није успело учитавање", "Пробај поново за који тренутак.");
  });
}

function closeProfileDialog() {
  $("dlg-profile").hidden = true;
}

async function init() {
  CONFIG = await api("/api/config");
  const initialName = getPlayerName();
  setPlayerName(initialName);
  syncLexiconChoices();
  renderLexiconOverview();
  syncAiDifficultyChoices();
  buildBoard();
  syncLexiconBadge();
  $("online-key-wrap").hidden = true;
  $("btn-online-admin").hidden = true;
  syncSoundButton();
  ["pointerdown", "keydown"].forEach((eventName) => {
    window.addEventListener(eventName, unlockAudio, {once: true, passive: true});
  });
  $("btn-sound").addEventListener("click", toggleSound);
  $("btn-fullscreen").addEventListener("click", toggleFullscreen);
  document.addEventListener("fullscreenchange", syncFullscreenButton);
  const fullscreenQuery = window.matchMedia(DESKTOP_FULLSCREEN_QUERY);
  if (fullscreenQuery.addEventListener) fullscreenQuery.addEventListener("change", syncFullscreenButton);
  else if (fullscreenQuery.addListener) fullscreenQuery.addListener(syncFullscreenButton);
  syncFullscreenButton();
  document.addEventListener("visibilitychange", syncTurnAlertLoop);
  window.addEventListener("focus", syncTurnAlertLoop);
  window.addEventListener("blur", syncTurnAlertLoop);
  $("btn-brand-home").addEventListener("click", () => navigateRoute("/"));
  $("btn-deleted-home").addEventListener("click", () => {
    $("dlg-deleted").hidden = true;
    showStartScreen();
  });
  $("lexicon-badge").addEventListener("click", () => {
    setLexiconPopover($("lexicon-popover").hidden);
  });
  $("lexicon-popover-close").addEventListener("click", () => {
    setLexiconPopover(false);
    $("lexicon-badge").focus();
  });
  document.addEventListener("click", (event) => {
    if (!$("lexicon-popover").hidden && !event.target.closest(".lexicon-menu")) {
      setLexiconPopover(false);
    }
  });
  $("btn-rules").addEventListener("click", () => APP_VIEW === "game" ? openRules() : navigateRoute("/pravila"));
  $("btn-profile").addEventListener("click", () => APP_VIEW === "game" ? openProfileDialog("active") : navigateRoute("/partije"));
  $("btn-hub-rules").addEventListener("click", openRules);
  $("btn-hub-profile").addEventListener("click", () => openProfileDialog("active"));
  $("btn-hub-continue").addEventListener("click", continueCurrentGame);
  document.querySelectorAll("[data-game-mode]").forEach((button) => {
    button.addEventListener("click", () => openNewDialog(button.dataset.gameMode));
  });
  $("profile-close").addEventListener("click", closeProfileDialog);
  $("dlg-profile").addEventListener("click", (e) => {
    if (e.target === $("dlg-profile")) closeProfileDialog();
  });
  document.querySelectorAll("[data-profile-tab]").forEach((btn) => {
    btn.addEventListener("click", () => loadProfileTab(btn.dataset.profileTab));
  });
  ["profile-name", "profile-name-main"].forEach((id) => {
    $(id).addEventListener("change", (e) => setPlayerName(e.target.value));
  });
  $("name1").addEventListener("change", (e) => setPlayerName(e.target.value));
  $("btn-rules-from-new").addEventListener("click", openRules);
  $("rules-close").addEventListener("click", closeRules);
  $("rules-ok").addEventListener("click", closeRules);
  $("dlg-rules").addEventListener("click", (e) => {
    if (e.target === $("dlg-rules")) closeRules();
  });
  $("dlg-rules").addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeRules();
  });
  $("btn-start").addEventListener("click", newGame);
  $("btn-ai-start").addEventListener("click", newAiGame);
  $("btn-online-start").addEventListener("click", newOnlineGame);
  $("btn-online-admin").addEventListener("click", showOnlineAdminGames);
  $("btn-new-close").addEventListener("click", () => closeNewDialog());
  $("btn-new-back").addEventListener("click", () => closeNewDialog());
  $("dlg-new").addEventListener("click", (e) => {
    if (e.target === $("dlg-new")) closeNewDialog();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!$("lexicon-popover").hidden) {
      setLexiconPopover(false);
      $("lexicon-badge").focus();
    } else if (!$("dlg-new").hidden) {
      closeNewDialog();
    }
  });
  $("btn-again").addEventListener("click", () => {
    $("dlg-end").hidden = true; showStartScreen();
  });
  $("btn-new").addEventListener("click", () => navigateRoute("/igraj"));
  $("btn-mobile-menu").addEventListener("click", () => {
    const open = document.body.classList.toggle("menu-open");
    $("btn-mobile-menu").setAttribute("aria-expanded", open ? "true" : "false");
  });
  $("btn-setup-prev").addEventListener("click", () => syncSetupStep(SETUP_STEP - 1));
  $("btn-setup-next").addEventListener("click", () => syncSetupStep(SETUP_STEP + 1));
  document.querySelectorAll('#dlg-new input[type="radio"]').forEach((input) => {
    input.addEventListener("change", () => {
      if (SETUP_STEP === 3) $("setup-review-copy").textContent = setupSelectionSummary();
    });
  });
  document.addEventListener("click", (event) => {
    if (document.body.classList.contains("menu-open") &&
        !event.target.closest(".app-header")) closeMobileMenu();
  });
  bindRouteLinks();
  window.addEventListener("popstate", applyRoute);
  if (IS_ONLINE) {
    $("btn-delete-game").addEventListener("click", deleteOnlineGame);
  }
  document.querySelectorAll("[data-action-info]").forEach((btn) => {
    btn.addEventListener("pointerenter", (e) => {
      if (e.pointerType === "mouse") showActionTooltip(btn.dataset.actionInfo, btn);
    });
    btn.addEventListener("pointerleave", hideActionTooltip);
    btn.addEventListener("focus", () => showActionTooltip(btn.dataset.actionInfo, btn));
    btn.addEventListener("blur", hideActionTooltip);
    btn.addEventListener("click", () => {
      hideActionTooltip();
      showActionInfo(btn.dataset.actionInfo);
    });
  });
  window.addEventListener("scroll", hideActionTooltip, true);
  window.addEventListener("resize", hideActionTooltip);
  $("dlg-action").addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      hideActionTooltip();
      $("action-cancel").click();
    }
  });
  $("btn-submit").addEventListener("click", submitMove);
  $("btn-recall").addEventListener("click", recall);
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
    if (IS_ONLINE) {
      const player = STATE.players[STATE.yourIndex] || {};
      rememberOnlineGame({
        gameId: ONLINE_GAME,
        token: ONLINE_TOKEN,
        playerIndex: STATE.yourIndex,
        playerName: player.name || getPlayerName(),
      });
      api("/api/player/active-games", {
        playerId: getPlayerId(),
        displayName: getPlayerName(),
        games: [{gameId: ONLINE_GAME, token: ONLINE_TOKEN}],
      }).catch(() => {});
    }
    knownPlayerIndex = STATE.currentIndex;
    rackOrder = [...STATE.rack];
    if (IS_ONLINE) {
      showGameView();
      closeNewDialog(true);
      renderAll();
      if (STATE.over) showEnd();
      startOnlinePolling();
      if (STATE.canAct) startTurnAlertLoop();
    } else {
      stopTurnAlertLoop();
      applyRoute();
      if (APP_VIEW === "game") {
        renderAll();
        if (STATE.over) showEnd();
      }
    }
  } else {
    stopTurnAlertLoop();
    applyRoute();
  }
  renderBotCards($("landing-bot-grid"));
}
init();
