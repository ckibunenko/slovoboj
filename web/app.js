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
let revealNextAiMove = false;
let rackDrag = null;
let suppressRackClick = false;
let boardFocusIndex = 7 * 15 + 7;
let rackFocusIndex = 0;
let soundEnabled = localStorage.getItem("recmecSound") !== "off";
let audioCtx = null;
let audioOutput = null;
let tileNoiseBuffer = null;
const SFX_OUTPUT_GAIN = 3;
const URL_PARAMS = new URLSearchParams(window.location.search);
const ONLINE_GAME = URL_PARAMS.get("game");
const ONLINE_TOKEN = URL_PARAMS.get("token");
const IS_ONLINE = Boolean(ONLINE_GAME && ONLINE_TOKEN);
const PLAYER_ID_KEY = "recmecPlayerId";
const PLAYER_AUTH_KEY = "recmecPlayerAuth";
const PLAYER_NAME_KEY = "recmecPlayerName";
const KNOWN_GAMES_KEY = "recmecKnownOnlineGames";
const REPORTED_WORDS_KEY = "recmecReportedWords";
const ANALYTICS_ROUTES = new Set(["/", "/igraj", "/botovi", "/pravila", "/privatnost", "/partije", "/igra"]);
let pollTimer = null;
let pollInFlight = false;
let lastRevision = null;
let lastCanAct = null;
let turnAlertTimer = null;
let turnAlertSessionKey = null;
const DESKTOP_FULLSCREEN_QUERY = "(min-width: 901px) and (hover: hover) and (pointer: fine)";
let profileTab = "active";
let APP_VIEW = "boot";
let SETUP_MODE = "ai";
let SETUP_STEP = 1;
let stateRefreshSeq = 0;
let renderedSideSignature = "";
let renderedScorelessStreak = null;
let clockTimer = null;
let clockServerOffsetMs = 0;
let clockStartRefreshPending = false;
let lastTrackedRoute = null;
let analyticsAdminKey = "";
let analyticsRangeDays = 30;
const renderedBoardKeys = Array(15 * 15).fill(null);
const modalStack = [];
const modalManagedInert = new Map();
const MODAL_FOCUSABLE = [
  'a[href]', 'button:not([disabled])', 'input:not([disabled])',
  'select:not([disabled])', 'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(",");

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
    points: ["Добијаш 0 поена.", "Потез прелази противнику.", "Повећава низ потеза без поена; 6 таквих заредом завршава партију.", "На крају се вредност неодиграних плочица на сталку одузима од резултата."],
  },
};

const ACTION_ICON_SVG = {
  submit: '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.2 4.2L19 7"/></svg>',
  recall: '<svg viewBox="0 0 24 24"><path d="M9 7l-5 5 5 5"/><path d="M4 12h10a5 5 0 1 1 0 10h-2"/></svg>',
  exchange: '<svg viewBox="0 0 24 24"><path d="M17 2l4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15"/><path d="M7 22l-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/></svg>',
  pass: '<svg viewBox="0 0 24 24"><path d="M5 6v4a4 4 0 0 0 4 4h10"/><path d="M15 10l4 4-4 4"/></svg>',
};

const PUBLIC_ROUTES = new Set(["/", "/igraj", "/botovi", "/pravila", "/privatnost", "/partije", "/igra", "/dnevni", "/admin"]);
const VIEW_MAIN_TARGET = {
  hub: "start-screen",
  setup: "start-screen",
  content: "content-screen",
  game: "main",
  system: "start-screen",
};
const BOT_ASSETS = {
  easy: {slug: "baka-mara", playName: "Баке Маре", tagline: "Топла и стрпљива", style: "Кратке, познате речи", alt: "Бака Мара, опуштени AI противник"},
  normal: {slug: "luka", playName: "Луке", tagline: "Радознао и уравнотежен", style: "Прилагодљива игра", alt: "Лука, уравнотежени AI противник"},
  hard: {slug: "vuk", playName: "Вука", tagline: "Оштар тактичар", style: "Лови премијум поља", alt: "Вук, тактички AI противник"},
  expert: {slug: "sofija", playName: "Софије", tagline: "Мирна стратегиња", style: "Планира неколико потеза", alt: "Софија, експертски AI противник"},
};

function botPortrait(key, info, size = "main") {
  const asset = BOT_ASSETS[key];
  if (!asset) return `<span class="bot-fallback">${info.avatar || "AI"}</span>`;
  const loading = size === "small" || size === "main" ? "eager" : "lazy";
  return `<picture class="bot-portrait bot-portrait-${size}"><source srcset="/assets/bots/${asset.slug}.webp" type="image/webp"><img src="/assets/bots/${asset.slug}.png" alt="${asset.alt}" loading="${loading}" width="320" height="320"></picture>`;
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

function analyticsMarkup() {
  return `<div class="product-page analytics-page">
    <header class="analytics-masthead">
      <div><span class="page-eyebrow">АДМИНИСТРАЦИЈА</span><h1 id="content-title">Дневна посета</h1></div>
      <p>Анонимни дневни агрегати · Europe/Belgrade</p>
    </header>
    <section id="analytics-auth" class="analytics-auth" aria-labelledby="analytics-auth-title">
      <div><span class="page-section-label">ЗАШТИЋЕН ПРИСТУП</span><h2 id="analytics-auth-title">Унеси администраторски кључ</h2><p>Кључ остаје само у меморији овог таба и не чува се у прегледачу.</p></div>
      <form id="analytics-login-form">
        <label for="analytics-key">Администраторски кључ</label>
        <div class="analytics-key-row"><input id="analytics-key" type="password" autocomplete="current-password" required><button type="submit">Отвори преглед →</button></div>
        <p id="analytics-auth-status" class="analytics-status" role="status" aria-live="polite"></p>
      </form>
    </section>
    <section id="analytics-dashboard" class="analytics-dashboard" aria-labelledby="analytics-dashboard-title" hidden>
      <div class="analytics-toolbar">
        <div><span class="page-section-label">ПРЕГЛЕД</span><h2 id="analytics-dashboard-title">Саобраћај и покренуте партије</h2><p id="analytics-freshness">Учитавање…</p></div>
        <div class="analytics-range" role="group" aria-label="Период извештаја">
          <button type="button" data-analytics-days="7">7 дана</button><button type="button" data-analytics-days="30" aria-pressed="true">30 дана</button><button type="button" data-analytics-days="90">90 дана</button><button type="button" data-analytics-days="365">Година</button>
        </div>
      </div>
      <section class="analytics-self-filter" aria-labelledby="analytics-self-filter-title">
        <div><span class="analytics-filter-state" aria-hidden="true">✓</span><div><h3 id="analytics-self-filter-title">Сопствене посете су филтриране</h3><p id="analytics-filter-copy">Овај прегледач се не рачуна у статистику након успешне admin пријаве.</p></div></div>
        <button id="analytics-network-toggle" type="button">Искључи и ову мрежу</button>
        <p id="analytics-filter-status" class="sr-only" role="status" aria-live="polite"></p>
      </section>
      <div id="analytics-kpis" class="analytics-kpis" aria-live="polite"></div>
      <section class="analytics-trend-section" aria-labelledby="analytics-trend-title">
        <div class="analytics-section-head"><div><span class="page-section-label">ТРЕНД</span><h3 id="analytics-trend-title">Посете кроз време</h3></div><div class="analytics-legend"><span><i class="views"></i>Прегледи</span><span><i class="visitors"></i>Посетиоци</span></div></div>
        <div id="analytics-trend" class="analytics-trend"></div>
      </section>
      <div class="analytics-breakdowns">
        <section aria-labelledby="analytics-routes-title"><span class="page-section-label">САДРЖАЈ</span><h3 id="analytics-routes-title">Најпосећеније руте</h3><div id="analytics-routes"></div></section>
        <section aria-labelledby="analytics-games-title"><span class="page-section-label">КОНВЕРЗИЈА</span><h3 id="analytics-games-title">Покренуте партије</h3><div id="analytics-games"></div></section>
      </div>
      <section class="analytics-audience" aria-labelledby="analytics-audience-title">
        <div class="analytics-section-head"><div><span class="page-section-label">ПУБЛИКА</span><h3 id="analytics-audience-title">Посетиоци и локације</h3></div><p id="analytics-privacy-note">Псеудонимни профили, без чувања IP адресе.</p></div>
        <div class="analytics-audience-grid">
          <section aria-labelledby="analytics-locations-title"><h4 id="analytics-locations-title">Локације</h4><div id="analytics-locations"></div></section>
          <section aria-labelledby="analytics-visitors-title"><h4 id="analytics-visitors-title">Недавни посетиоци</h4><div id="analytics-visitors"></div></section>
        </div>
      </section>
      <section class="analytics-table-section" aria-labelledby="analytics-table-title">
        <div class="analytics-section-head"><div><span id="analytics-table-kicker" class="page-section-label">ДНЕВНИ ПРЕГЛЕД</span><h3 id="analytics-table-title">Сви дани у периоду</h3></div><p>Јединствени посетиоци су дневни, не вишедневни идентификатори.</p></div>
        <div class="analytics-table-scroll"><table><thead><tr><th id="analytics-table-first" scope="col">Датум</th><th scope="col">Посетиоци</th><th scope="col">Прегледи</th><th scope="col">Партије</th><th scope="col">Конверзија</th></tr></thead><tbody id="analytics-table-body"></tbody></table></div>
      </section>
    </section>
  </div>`;
}

function publicHttpUrl(value) {
  try {
    const url = new URL(String(value || ""));
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : "";
  } catch {
    return "";
  }
}

function supportLinkMarkup(className = "support-link") {
  const url = publicHttpUrl(CONFIG?.supportUrl);
  return url
    ? `<a class="${className}" href="${escapeHtml(url)}" target="_blank" rel="noopener">☕ Части ме кафом</a>`
    : "";
}

function syncPublicConfigLinks() {
  const nav = document.querySelector(".content-footer nav");
  if (!nav || nav.querySelector(".support-link")) return;
  const markup = supportLinkMarkup();
  if (markup) nav.insertAdjacentHTML("beforeend", markup);
}

function contentMarkup(route) {
  const masthead = (eyebrow, title, lead, meta = "", art = "") => `<header class="page-masthead"><span class="page-eyebrow">${eyebrow}</span><h1 id="content-title">${title}</h1><p>${lead}</p>${meta ? `<div class="page-meta">${meta}</div>` : ""}${art}</header>`;
  const tileWord = (word) => `<div class="masthead-tiles" aria-hidden="true">` +
    [...word].map((ch) => {
      const pts = CONFIG?.letterPoints?.[ch];
      return `<span>${ch}${pts ? `<i>${pts}</i>` : ""}</span>`;
    }).join("") + `</div>`;
  if (route === "/pravila") return `<div class="product-page rules-page">${masthead("КАКО СЕ ИГРА", "Од слова до победе.", "Све што ти треба за прву партију — без ситних слова и дугог правилника.", "<span>2–4 играча</span><span>7 плочица</span><span>15 × 15 поља</span>")}<section class="rules-section"><div class="page-section-heading"><span>БРЗИ ПОЧЕТАК</span><h2>Три корака до прве речи</h2></div><div class="rules-steps"><article><b>01</b><div><h3>Постави реч</h3><p>Прва реч мора прећи преко звездице. Наредне речи се укрштају или настављају постојеће.</p></div></article><article><b>02</b><div><h3>Сабери поене</h3><p>Сабери вредности слова, па примени премије поља. Премија важи само када је први пут покријеш.</p></div></article><article><b>03</b><div><h3>Допуни сталак</h3><p>После потеза узимаш плочице до укупно седам. Игра се наставља у смеру казаљке на сату.</p></div></article></div></section><section class="score-guide"><div class="score-copy"><span class="page-section-label">ПРЕМИЈУМ ПОЉА</span><h2>Боја мења резултат.</h2><p>Премије за слово примени пре премије за целу реч. Ако једним потезом направиш више речи, бодује се свака.</p><strong>Свих 7 плочица у једном потезу: +50 поена.</strong></div><div class="score-tiles" aria-label="Врсте премијум поља"><span class="score-tile letter-two">2×<small>слово</small></span><span class="score-tile letter-three">3×<small>слово</small></span><span class="score-tile word-two">2×<small>реч</small></span><span class="score-tile word-three">3×<small>реч</small></span><span class="score-tile start-star">★<small>старт</small></span></div></section><section class="move-guide"><div class="page-section-heading"><span>НА СВОМ ПОТЕЗУ</span><h2>Изабери једну акцију</h2></div><div class="move-grid"><article><i>→</i><h3>Одиграј реч</h3><p>Постави једну или више плочица у истом реду или колони.</p></article><article><i>↻</i><h3>Замени плочице</h3><p>Врати изабране плочице у кесу и узми нове. Потез се завршава.</p></article><article><i>—</i><h3>Прескочи</h3><p>Предај потез без поена. Шест узастопних потеза без поена завршава партију.</p></article></div></section><section class="rules-details"><div class="page-section-heading"><span>ВАЖНИ ДЕТАЉИ</span><h2>Када ти затреба прецизно правило</h2></div><div class="rules-accordion"><details open><summary>Која реч је важећа?</summary><p>Важи реч дозвољена правилима игре. Имена, топоними, скраћенице и недозвољени облици се одбијају.</p></details><details><summary>Како ради бланко плочица?</summary><p>Бланко може представљати било које слово, али сама плочица вреди 0 поена. Изабрано слово остаје исто до краја партије.</p></details><details><summary>Када се партија завршава?</summary><p>Партија се завршава када се кеса испразни и играч потроши све плочице, или после шест узастопних потеза без поена. У оба случаја следи завршни обрачун плочица на сталцима.</p></details><details open><summary>Како се рачуна завршни резултат?</summary><p>Сваком играчу се од резултата одузима вредност неодиграних плочица које су му остале на сталку — не плочица на табли. Зато резултат може бити негативан: 0 поена и сталак вредан 16 дају −16. Ако је неко испразнио сталак, добија и збир вредности противничких преосталих плочица.</p></details></div></section><section class="page-cta"><div><span>СПРЕМАН ЗА ТАБЛУ?</span><h2>Најбрже се учи играјући.</h2></div><button class="content-primary" type="button" data-route="/igraj">Изабери начин игре →</button></section></div>`;
  if (route === "/privatnost") {
    const email = String(CONFIG?.contactEmail || "recmec.igra@gmail.com").trim();
    return `<div class="product-page privacy-page">${masthead("ПРИВАТНОСТ", "Твоја игра, без праћења.", "Кратко и јасно: шта чувамо, зашто и колико дуго.", "<span>Без налога</span><span>Без маркетиншких колачића</span>")}<section class="privacy-grid" aria-label="Како чувамо податке"><article><span>01</span><h2>Без налога и пријаве</h2><p>Игра не тражи ни име ни мејл. Надимак се чува само у локалном складишту твог прегледача (localStorage).</p></article><article><span>02</span><h2>Аналитика без праћења</h2><p>Посете бројимо агрегатно по дану, помоћу хеша са дневном сољу. Нема колачића за праћење ни трећих страна, а IP адреса се не чува.</p></article><article><span>03</span><h2>Онлајн партије</h2><p>Стање партије и надимци чувају се у бази док партија траје. Приватни линкови су једини кључ за приступ.</p></article><article><span>04</span><h2>Пријава речи</h2><p>Пријава шаље само реч и опциону напомену.</p></article><article><span>05</span><h2>Колачићи</h2><p>Користимо само техничке колачиће за сесију локалне партије, без маркетиншких колачића.</p></article><article><span>06</span><h2>Контакт</h2><p>Имаш питање о приватности? Пиши на <a href="mailto:${escapeHtml(email)}">${escapeHtml(email)}</a>.</p></article></section></div>`;
  }
  if (route === "/botovi") return `<div class="product-page bots-page">${masthead("AI ПРОТИВНИЦИ", "Четири стила. Твој темпо.", "Изабери личност и начин размишљања, не само ниво тежине.", "<span>4 противника</span><span>Од почетника до експерта</span>")}<div class="bot-principles"><span><b>ЛАКО</b> за прву партију</span><span><b>СРЕДЊЕ</b> за уравнотежен меч</span><span><b>ТЕШКО+</b> за тактички изазов</span></div><section aria-labelledby="bot-list-title"><h2 id="bot-list-title" class="sr-only">Изабери AI противника</h2><div id="content-bot-grid" class="bot-grid bot-grid-detailed"></div></section><section class="page-cta"><div><span>НЕ МОЖЕШ ДА ОДЛУЧИШ?</span><h2>Лука је најбољи почетак.</h2></div><button class="content-primary" type="button" data-route="/igraj?rezim=ai&bot=normal">Играј против Луке →</button></section></div>`;
  if (route === "/partije") return `<div class="product-page games-page">${masthead("МОЈЕ ПАРТИЈЕ", "Твој простор за игру.", "Настави активан меч, прегледај историју или упореди личне рекорде — без налога и пријаве.", "<span>Локални профил</span><span>Подаци остају на уређају</span>", tileWord("РЕКОРДИ"))}<section class="embedded-profile"><div class="embedded-profile-head"><div id="profile-identity" class="profile-identity"></div><button class="content-primary" type="button" data-route="/igraj">Нова партија →</button></div><div class="profile-tabs embedded-profile-tabs" role="tablist" aria-label="Моје партије"><button type="button" role="tab" aria-selected="true" class="active" data-profile-page-tab="active">Активне</button><button type="button" role="tab" aria-selected="false" data-profile-page-tab="history">Историја</button><button type="button" role="tab" aria-selected="false" data-profile-page-tab="records">Рекорди</button></div>${supportLinkMarkup("games-support-link")}<div id="content-profile-content" class="profile-content embedded-profile-content" aria-live="polite"></div></section></div>`;
  if (route === "/admin") return analyticsMarkup();
  return `<div class="product-page not-found-page">${masthead("ГРЕШКА 404", "Овде нема плочица.", "Страница коју тражиш не постоји или је премештена.")}<section class="page-cta"><div><span>НАЗАД У ИГРУ</span><h2>Почетна је један потез далеко.</h2></div><button class="content-primary" type="button" data-route="/">На почетну →</button></section></div>`;
}

function syncSkipLinkTarget(view = APP_VIEW) {
  const skipLink = $("skip-link");
  if (!skipLink) return;
  skipLink.setAttribute("href", `#${VIEW_MAIN_TARGET[view] || "start-screen"}`);
}

function focusSkipTarget(event) {
  const targetId = event.currentTarget.getAttribute("href")?.slice(1);
  const target = targetId ? $(targetId) : null;
  if (!target || target.hidden) return;
  event.preventDefault();
  target.focus({preventScroll: true});
  target.scrollIntoView({block: "start"});
}

function showContentPage(route) {
  APP_VIEW = "content";
  document.body.dataset.view = "content";
  $("start-screen").hidden = true;
  $("main").hidden = true;
  if (!$("dlg-new").hidden) closeModal($("dlg-new"), {restoreFocus: false});
  $("content-screen").hidden = false;
  $("content-page").innerHTML = contentMarkup(route);
  if (route === "/botovi") renderBotCards($("content-bot-grid"), true);
  if (route === "/partije") {
    renderProfileIdentity();
    document.querySelectorAll("[data-profile-page-tab]").forEach((button) => {
      button.addEventListener("click", () => loadEmbeddedProfileTab(button.dataset.profilePageTab));
    });
    loadEmbeddedProfileTab("active");
    if (!hasChosenPlayerName()) openNicknameDialog(renderProfileIdentity);
  }
  if (route === "/admin") bindAnalyticsPage();
  bindRouteLinks($("content-page"));
  syncSkipLinkTarget();
  syncViewChrome();
  window.scrollTo(0, 0);
}

function trackPageView(path) {
  const route = String(path || "").split("?", 1)[0].replace(/\/$/, "") || "/";
  if (route === lastTrackedRoute) return;
  lastTrackedRoute = route;
  if (!CONFIG?.analyticsEnabled || !ANALYTICS_ROUTES.has(route)) return;
  // Аутоматизовани прегледачи (тестови, провере после објаве) нису посетиоци.
  if (navigator.webdriver) return;
  fetch("/api/analytics/visit", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({path: route}),
    keepalive: true,
  }).catch(() => {});
}

function formatAnalyticsDate(value, options = {day: "2-digit", month: "short"}) {
  const date = new Date(`${value}T12:00:00`);
  return Number.isNaN(date.getTime()) ? String(value || "") : date.toLocaleDateString("sr-RS", options);
}

function analyticsKpis(data) {
  const totals = data.totals || {};
  const today = data.today || {};
  const items = [
    ["Дневне посете", totals.uniqueVisitors || 0, `Данас ${today.uniqueVisitors || 0}`],
    ["Прегледи", totals.pageViews || 0, `Данас ${today.pageViews || 0}`],
    ["Покренуте партије", totals.gameStarts || 0, `Данас ${today.gameStarts || 0}`],
    ["Конверзија", `${Number(totals.conversionRate || 0).toFixed(1)}%`, `${data.rangeDays} дана`],
  ];
  return items.map(([label, value, note]) => `<div><span>${label}</span><strong>${value}</strong><small>${note}</small></div>`).join("");
}

function analyticsTrend(data) {
  const daily = data.daily || [];
  if (!daily.length) return `<p class="analytics-empty">Нема података за изабрани период.</p>`;
  const width = 900;
  const height = 240;
  const padX = 24;
  const padTop = 18;
  const padBottom = 30;
  const plotHeight = height - padTop - padBottom;
  const maximum = Math.max(1, ...daily.flatMap((item) => [item.pageViews || 0, item.uniqueVisitors || 0]));
  const x = (index) => padX + (daily.length === 1 ? 0 : index * (width - padX * 2) / (daily.length - 1));
  const y = (value) => padTop + plotHeight - Number(value || 0) * plotHeight / maximum;
  const points = (key) => daily.map((item, index) => `${x(index).toFixed(1)},${y(item[key]).toFixed(1)}`).join(" ");
  const grids = [0, 0.25, 0.5, 0.75, 1].map((ratio) => {
    const lineY = (padTop + plotHeight * ratio).toFixed(1);
    return `<line x1="${padX}" y1="${lineY}" x2="${width - padX}" y2="${lineY}"/>`;
  }).join("");
  const middle = daily[Math.floor((daily.length - 1) / 2)];
  const label = `Тренд за ${data.rangeDays} дана. Укупно ${data.totals.pageViews} прегледа и ${data.totals.uniqueVisitors} дневних посета.`;
  return `<div class="analytics-chart" role="img" aria-label="${escapeHtml(label)}"><svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" aria-hidden="true"><g class="chart-grid">${grids}</g><polyline class="chart-line chart-views" points="${points("pageViews")}"/><polyline class="chart-line chart-visitors" points="${points("uniqueVisitors")}"/></svg><div class="analytics-axis"><span>${formatAnalyticsDate(daily[0].day)}</span><span>${formatAnalyticsDate(middle.day)}</span><span>${formatAnalyticsDate(daily[daily.length - 1].day)}</span></div></div>`;
}

function analyticsBarList(items, key, labels) {
  if (!items?.length) return `<p class="analytics-empty">Још нема података.</p>`;
  const maximum = Math.max(1, ...items.map((item) => Number(item.count || 0)));
  return `<div class="analytics-bars">${items.map((item) => {
    const raw = String(item[key] || "");
    const label = labels[raw] || raw;
    const width = Math.max(2, Number(item.count || 0) * 100 / maximum);
    return `<div class="analytics-bar-row"><div><span>${escapeHtml(label)}</span><strong>${Number(item.count || 0)}</strong></div><i><b style="width:${width.toFixed(1)}%"></b></i></div>`;
  }).join("")}</div>`;
}

function analyticsCountryName(code) {
  const value = String(code || "").toUpperCase();
  if (!value) return "Непозната локација";
  if (value === "XX") return "Непозната држава";
  if (value === "T1") return "Tor мрежа";
  try {
    return new Intl.DisplayNames(["sr-Cyrl"], {type: "region"}).of(value) || value;
  } catch (_error) {
    return value;
  }
}

function analyticsLocationLabel(item) {
  const parts = [item?.city, item?.region, analyticsCountryName(item?.countryCode)].filter(Boolean);
  return parts.join(", ");
}

function analyticsClientLabel(visitor) {
  const devices = {desktop: "рачунар", mobile: "телефон", tablet: "таблет", other: "уређај"};
  const browsers = {chrome: "Chrome", safari: "Safari", firefox: "Firefox", edge: "Edge", opera: "Opera", other: "други прегледач"};
  return `${devices[visitor?.deviceType] || devices.other} · ${browsers[visitor?.browserFamily] || browsers.other}`;
}

function analyticsTimestamp(value) {
  const parsed = new Date(Number(value || 0) * 1000);
  if (Number.isNaN(parsed.getTime())) return "—";
  return parsed.toLocaleString("sr-RS", {dateStyle: "short", timeStyle: "short"});
}

function analyticsLocations(items) {
  if (!items?.length) return `<p class="analytics-empty">Локација још није доступна.</p>`;
  const maximum = Math.max(1, ...items.map((item) => Number(item.visitors || 0)));
  return `<div class="analytics-location-list">${items.map((item) => {
    const visitors = Number(item.visitors || 0);
    const width = Math.max(3, visitors * 100 / maximum);
    return `<div class="analytics-location-row"><div><strong>${escapeHtml(analyticsLocationLabel(item))}</strong><span>${visitors} посетилаца · ${Number(item.pageViews || 0)} прегледа</span></div><i><b style="width:${width.toFixed(1)}%"></b></i></div>`;
  }).join("")}</div>`;
}

function analyticsVisitors(items) {
  if (!items?.length) return `<p class="analytics-empty">Још нема профила посетилаца.</p>`;
  return `<div class="analytics-visitors-scroll"><table><thead><tr><th scope="col">Посетилац</th><th scope="col">Локација и уређај</th><th scope="col">Последња посета</th><th scope="col">Прегледи</th><th scope="col">Партије</th></tr></thead><tbody>${items.map((visitor) => `<tr><th scope="row"><strong>${escapeHtml(visitor.id || "V-UNKNOWN")}</strong><small>${Number(visitor.daysActive || 0)} активних дана</small></th><td><span>${escapeHtml(analyticsLocationLabel(visitor))}</span><small>${escapeHtml(analyticsClientLabel(visitor))}</small></td><td>${escapeHtml(analyticsTimestamp(visitor.lastSeen))}</td><td>${Number(visitor.pageViews || 0)}</td><td>${Number(visitor.gameStarts || 0)}</td></tr>`).join("")}</tbody></table></div>`;
}

function renderAnalyticsSelfFilter(selfFilter = {}) {
  const networkExcluded = Boolean(selfFilter.networkExcluded);
  const days = Number(selfFilter.networkExclusionDays || 90);
  const section = document.querySelector(".analytics-self-filter");
  const toggle = $("analytics-network-toggle");
  section.dataset.networkExcluded = String(networkExcluded);
  toggle.dataset.networkExcluded = String(networkExcluded);
  toggle.setAttribute("aria-pressed", String(networkExcluded));
  toggle.textContent = networkExcluded ? "Укључи ову мрежу" : "Искључи и ову мрежу";
  $("analytics-filter-copy").textContent = networkExcluded
    ? `Овај прегледач и тренутна јавна мрежа не улазе у статистику. Мрежно правило важи ${days} дана.`
    : "Овај прегледач се више не рачуна. По потреби можеш искључити и целу тренутну јавну мрежу.";
}

function renderAnalytics(data) {
  $("analytics-kpis").innerHTML = analyticsKpis(data);
  $("analytics-trend").innerHTML = analyticsTrend(data);
  const routeLabels = {"/": "Почетна", "/igraj": "Избор игре", "/botovi": "AI противници", "/pravila": "Правила", "/partije": "Моје партије", "/igra": "Табла"};
  $("analytics-routes").innerHTML = analyticsBarList(data.routes, "route", routeLabels);
  const modeLabels = {local: "Исти уређај", ai: "Против AI", online: "Онлајн"};
  const timeLabels = {none: "Без сата", quick60: "Брзопотезно", competitive: "Такмичарски"};
  $("analytics-games").innerHTML = `<h4>Начин игре</h4>${analyticsBarList(data.gameModes, "mode", modeLabels)}<h4>Темпо</h4>${analyticsBarList(data.timeControls, "timeControl", timeLabels)}`;
  $("analytics-locations").innerHTML = analyticsLocations(data.locations);
  $("analytics-visitors").innerHTML = analyticsVisitors(data.recentVisitors);
  $("analytics-privacy-note").textContent = `Псеудонимни профили се чувају ${Number(data.visitorProfileRetentionDays || data.retentionDays || 35)} дана; без IP адресе и прецизних координата.`;
  renderAnalyticsSelfFilter(data.selfFilter);
  const byMonth = Number(data.rangeDays) > 90 && Array.isArray(data.monthly);
  $("analytics-table-kicker").textContent = byMonth ? "МЕСЕЧНИ ПРЕГЛЕД" : "ДНЕВНИ ПРЕГЛЕД";
  $("analytics-table-title").textContent = byMonth ? "Сви месеци у периоду" : "Сви дани у периоду";
  $("analytics-table-first").textContent = byMonth ? "Месец" : "Датум";
  const tableRow = (label, item) => `<tr><th scope="row">${label}</th><td>${item.uniqueVisitors}</td><td>${item.pageViews}</td><td>${item.gameStarts}</td><td>${Number(item.conversionRate || 0).toFixed(1)}%</td></tr>`;
  $("analytics-table-body").innerHTML = byMonth
    ? [...data.monthly].reverse().map((item) => tableRow(escapeHtml(formatAnalyticsDate(`${item.month}-15`, {month: "long", year: "numeric"})), item)).join("")
    : [...(data.daily || [])].reverse().map((item) => tableRow(formatAnalyticsDate(item.day, {day: "2-digit", month: "2-digit", year: "numeric"}), item)).join("");
  const generated = new Date(Number(data.generatedAt || 0) * 1000);
  const since = data.dataSince && data.daily?.length && data.dataSince > data.daily[0].day
    ? ` · подаци постоје од ${formatAnalyticsDate(data.dataSince, {day: "2-digit", month: "2-digit", year: "numeric"})}` : "";
  $("analytics-freshness").textContent = `Ажурирано ${generated.toLocaleString("sr-RS", {dateStyle: "short", timeStyle: "short"})} · ${data.rangeDays} дана${since}`;
}

async function loadAnalytics(days = analyticsRangeDays) {
  if (!analyticsAdminKey) return false;
  analyticsRangeDays = Number(days);
  const dashboard = $("analytics-dashboard");
  dashboard.setAttribute("aria-busy", "true");
  const response = await api("/api/admin/analytics", {adminKey: analyticsAdminKey, days: analyticsRangeDays});
  dashboard.removeAttribute("aria-busy");
  if (!response.ok) {
    if (response.code === "ADMIN_FORBIDDEN") analyticsAdminKey = "";
    $("analytics-auth-status").textContent = response.message || "Није успело учитавање аналитике.";
    $("analytics-auth").hidden = false;
    dashboard.hidden = true;
    $("analytics-key")?.focus();
    return false;
  }
  $("analytics-auth").hidden = true;
  dashboard.hidden = false;
  document.querySelectorAll("[data-analytics-days]").forEach((button) => {
    button.setAttribute("aria-pressed", String(Number(button.dataset.analyticsDays) === analyticsRangeDays));
  });
  renderAnalytics(response);
  return true;
}

async function updateAnalyticsNetworkExclusion(networkExcluded) {
  const toggle = $("analytics-network-toggle");
  const status = $("analytics-filter-status");
  toggle.disabled = true;
  toggle.setAttribute("aria-busy", "true");
  status.textContent = networkExcluded ? "Искључујем тренутну мрежу…" : "Уклањам мрежно правило…";
  try {
    const response = await api("/api/admin/analytics/exclusion", {
      adminKey: analyticsAdminKey,
      networkExcluded,
    });
    if (!response.ok) {
      status.textContent = response.message || "Промена филтера није успела.";
      return;
    }
    renderAnalyticsSelfFilter(response.selfFilter);
    status.textContent = networkExcluded ? "Тренутна мрежа је искључена." : "Тренутна мрежа је поново укључена.";
    await loadAnalytics(analyticsRangeDays);
  } finally {
    toggle.disabled = false;
    toggle.removeAttribute("aria-busy");
  }
}

function bindAnalyticsPage() {
  const form = $("analytics-login-form");
  if (!CONFIG?.analyticsEnabled) {
    $("analytics-auth-status").textContent = "Аналитика није укључена у овом окружењу.";
    $("analytics-key").disabled = true;
    form.querySelector("button").disabled = true;
    return;
  }
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    analyticsAdminKey = $("analytics-key").value;
    $("analytics-auth-status").textContent = "Провера кључа…";
    await loadAnalytics(analyticsRangeDays);
  });
  document.querySelectorAll("[data-analytics-days]").forEach((button) => {
    button.addEventListener("click", () => loadAnalytics(Number(button.dataset.analyticsDays)));
  });
  $("analytics-network-toggle").addEventListener("click", () => {
    const currentlyExcluded = $("analytics-network-toggle").dataset.networkExcluded === "true";
    updateAnalyticsNetworkExclusion(!currentlyExcluded);
  });
  if (analyticsAdminKey) loadAnalytics(analyticsRangeDays);
  else requestAnimationFrame(() => $("analytics-key")?.focus());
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
  document.body.dataset.route = route;
  trackPageView(path);
  if (IS_ONLINE || path === "/igra") {
    // мора рендеровати таблу: in-session навигација/popstate на /igra иначе
    // показује празну/устајалу таблу (boot је раније имао компензацију, нав није)
    if (STATE?.active) { showGameView(); renderAll(); } else showStartScreen();
    return;
  }
  if (route === "/") {
    showStartScreen();
    syncDailyCard();
  } else if (route === "/dnevni") {
    // Дубоки линк: директно у дневни изазов (или његов резултат).
    showStartScreen();
    window.scrollTo(0, 0);
    syncDailyCard();
    openDailyChallenge();
  } else if (route === "/igraj") {
    $("content-screen").hidden = true;
    showStartScreen();
    syncDailyCard();
    // /igraj је фокусирана површина за избор режима, не сидро усред
    // почетне стране. Враћање на врх чува header и контекст на свим ширинама.
    window.scrollTo(0, 0);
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
async function readApiResponse(res) {
  const text = await res.text();
  let payload = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }
  if (!payload || typeof payload !== "object") {
    return {
      ok: false,
      code: "BAD_RESPONSE",
      status: res.status,
      message: res.status >= 500
        ? "Сервер се тренутно опоравља. Покушај поново за тренутак."
        : "Сервер је вратио неисправан одговор.",
    };
  }
  if (!res.ok && payload.ok !== false) payload.ok = false;
  return payload;
}

async function requestJson(path, request) {
  try {
    return await readApiResponse(await fetch(path, request));
  } catch (error) {
    if (error.name === "AbortError") throw error;
    return {
      ok: false,
      code: "NETWORK_ERROR",
      message: "Сервер тренутно није доступан. Покушај поново за тренутак.",
    };
  }
}

function onlineActionRequestId(storageKey) {
  try {
    const existing = sessionStorage.getItem(storageKey);
    if (existing) return existing;
    const id = globalThis.crypto?.randomUUID
      ? globalThis.crypto.randomUUID()
      : `req-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    sessionStorage.setItem(storageKey, id);
    return id;
  } catch (_) {
    return globalThis.crypto?.randomUUID
      ? globalThis.crypto.randomUUID()
      : `req-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  }
}

async function api(path, body, {signal} = {}) {
  let actualPath = path;
  let actualBody = body;
  let onlineRequestStorageKey = null;
  if (IS_ONLINE) {
    if (path === "/api/state") {
      const q = new URLSearchParams({game: ONLINE_GAME, token: ONLINE_TOKEN,
                                     player: getPlayerId()});
      if (lastRevision !== null) q.set("since", String(lastRevision));
      return requestJson(`/api/online/state?${q}`, {
        cache: "no-store", headers: {Accept: "application/json"}, signal,
      });
    }
    const onlineActions = {
      "/api/preview": "/api/online/preview",
      "/api/move": "/api/online/move",
      "/api/exchange": "/api/online/exchange",
      "/api/pass": "/api/online/pass",
    };
    if (onlineActions[path]) {
      actualPath = onlineActions[path];
      const revision = STATE?.revision;
      onlineRequestStorageKey = [
        "recmec-online-request", ONLINE_GAME, revision, path,
        JSON.stringify(body || {}),
      ].join(":");
      actualBody = Object.assign({}, body || {}, {
        game: ONLINE_GAME,
        token: ONLINE_TOKEN,
        revision,
        requestId: onlineActionRequestId(onlineRequestStorageKey),
      });
    }
  }
  const request = actualBody === undefined
    ? {cache: "no-store", headers: {Accept: "application/json"}, signal}
    : {
    method: "POST", headers: {"Content-Type": "application/json", Accept: "application/json"},
    body: JSON.stringify(actualBody),
    signal,
  };
  const result = await requestJson(actualPath, request);
  if (onlineRequestStorageKey && result.ok) {
    try { sessionStorage.removeItem(onlineRequestStorageKey); } catch (_) { /* noop */ }
  }
  return result;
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

function getPlayerAuth() {
  return localStorage.getItem(PLAYER_AUTH_KEY) || "";
}

function rememberPlayerAuth(response) {
  if (response?.playerAuth) {
    localStorage.setItem(PLAYER_AUTH_KEY, response.playerAuth);
  }
  return getPlayerAuth();
}

function getPlayerName() {
  return (localStorage.getItem(PLAYER_NAME_KEY) || $("name1")?.value || "Играч 1").trim().slice(0, 20) || "Играч 1";
}

/* Да ли је играч икада сам изабрао надимак (а не default „Играч 1”). */
function hasChosenPlayerName() {
  const stored = (localStorage.getItem(PLAYER_NAME_KEY) || "").trim();
  return Boolean(stored) && stored !== "Играч 1";
}

function openNicknameDialog(onSaved) {
  const input = $("nickname-input");
  input.value = hasChosenPlayerName() ? getPlayerName() : "";
  const save = () => {
    const name = input.value.trim();
    if (!name) { input.focus(); return; }
    setPlayerName(name);
    closeModal($("dlg-nickname"), {restoreFocus: false});
    toast("Надимак је сачуван ✓", false);
    if (onSaved) onSaved();
  };
  $("btn-nickname-save").onclick = save;
  input.onkeydown = (e) => { if (e.key === "Enter") save(); };
  $("btn-nickname-cancel").onclick = () => {
    closeModal($("dlg-nickname"), {restoreFocus: false});
    if (onSaved) onSaved();
  };
  openModal($("dlg-nickname"), {initialFocus: "nickname-input"});
}

/* Бедж идентитета: поздрав + „Промени”, без отвореног input поља.
   Пуни све [data-identity-chip] контејнере (сетап, профил) и #profile-identity. */
function identityChipHtml() {
  const chosen = hasChosenPlayerName();
  const name = getPlayerName();
  return chosen
    ? `<span class="identity-avatar" aria-hidden="true">${escapeHtml(name[0].toUpperCase())}</span>` +
      `<div class="identity-text"><span>Играш као</span><b>${escapeHtml(name)}</b></div>` +
      `<button class="identity-edit" type="button" data-identity-edit>Промени</button>`
    : `<span class="identity-avatar unset" aria-hidden="true">?</span>` +
      `<div class="identity-text"><span>Још немаш надимак</span><b>Играч 1</b></div>` +
      `<button class="identity-edit" type="button" data-identity-edit>Изабери надимак</button>`;
}

function renderIdentityChips() {
  const html = identityChipHtml();
  document.querySelectorAll("[data-identity-chip]").forEach((box) => {
    box.innerHTML = html;
  });
  const page = $("profile-identity");
  if (page) page.innerHTML = html;
}

function renderProfileIdentity() {
  renderIdentityChips();
}

function setPlayerName(value) {
  const name = String(value || "").trim().slice(0, 20) || "Играч 1";
  localStorage.setItem(PLAYER_NAME_KEY, name);
  const input = $("name1");
  if (input && input.value !== name) input.value = name;
  if (typeof renderIdentityChips === "function") renderIdentityChips();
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
  return `${window.location.origin}/igra?${q}`;
}

function toast(msg, isErr = true) {
  const t = $("toast");
  const target = isErr ? $("toast-alert") : $("toast-status");
  $("toast-status").textContent = "";
  $("toast-alert").textContent = "";
  cancelAnimationFrame(t._announceFrame);
  t._announceFrame = requestAnimationFrame(() => { target.textContent = msg; });
  t.textContent = msg;
  t.className = isErr ? "err" : "";
  t.hidden = false;
  clearTimeout(t._timer);
  t._timer = setTimeout(() => { t.hidden = true; }, isErr ? 5200 : 3600);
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

function setElementInert(element, value) {
  element.inert = value;
  element.toggleAttribute("inert", value);
}

function syncModalInert() {
  modalManagedInert.forEach((wasInert, element) => {
    setElementInert(element, wasInert);
  });
  modalManagedInert.clear();
  const active = modalStack[modalStack.length - 1]?.overlay;
  if (!active) return;
  [...document.body.children].forEach((element) => {
    if (element === active || element.id === "toast" || element.tagName === "SCRIPT") return;
    modalManagedInert.set(element, element.hasAttribute("inert"));
    setElementInert(element, true);
  });
}

function modalFocusable(overlay) {
  return [...overlay.querySelectorAll(MODAL_FOCUSABLE)].filter((element) =>
    !element.hidden && !element.closest("[hidden]") && element.getClientRects().length > 0);
}

function modalFocusTarget(overlay, requested) {
  let target = typeof requested === "function" ? requested() : requested;
  if (typeof target === "string") target = $(target) || overlay.querySelector(target);
  if (target instanceof HTMLElement && overlay.contains(target) && !target.hidden) return target;
  const first = modalFocusable(overlay)[0];
  if (first) return first;
  const dialog = overlay.querySelector('[role="dialog"]');
  if (dialog) dialog.tabIndex = -1;
  return dialog;
}

function openModal(overlay, {
  initialFocus = null,
  closeOnEscape = true,
  onEscape = null,
  trigger = document.activeElement,
} = {}) {
  const existing = modalStack.findIndex((entry) => entry.overlay === overlay);
  if (existing >= 0) modalStack.splice(existing, 1);
  overlay.hidden = false;
  modalStack.push({
    overlay,
    initialFocus,
    closeOnEscape,
    onEscape,
    trigger: trigger instanceof HTMLElement ? trigger : null,
  });
  syncModalInert();
  requestAnimationFrame(() => {
    const top = modalStack[modalStack.length - 1];
    if (top?.overlay !== overlay || overlay.hidden) return;
    modalFocusTarget(overlay, initialFocus)?.focus({preventScroll: true});
  });
}

function closeModal(overlay, {restoreFocus = true} = {}) {
  const index = modalStack.findIndex((entry) => entry.overlay === overlay);
  const entry = index >= 0 ? modalStack.splice(index, 1)[0] : null;
  overlay.hidden = true;
  syncModalInert();
  if (!restoreFocus || !entry?.trigger?.isConnected) return;
  requestAnimationFrame(() => {
    if (!entry.trigger.inert && !entry.trigger.closest("[inert]")) {
      entry.trigger.focus({preventScroll: true});
    }
  });
}

function closeAllModals() {
  modalStack.splice(0).forEach((entry) => { entry.overlay.hidden = true; });
  document.querySelectorAll(".overlay").forEach((overlay) => { overlay.hidden = true; });
  syncModalInert();
}

function handleModalKeydown(event) {
  const entry = modalStack[modalStack.length - 1];
  if (!entry || entry.overlay.hidden) return;
  if (event.key === "Escape") {
    if (!entry.closeOnEscape) return;
    event.preventDefault();
    event.stopPropagation();
    if (entry.onEscape) entry.onEscape();
    else closeModal(entry.overlay);
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = modalFocusable(entry.overlay);
  if (!focusable.length) {
    event.preventDefault();
    modalFocusTarget(entry.overlay, entry.initialFocus)?.focus({preventScroll: true});
    return;
  }
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (!entry.overlay.contains(document.activeElement)) {
    event.preventDefault();
    first.focus({preventScroll: true});
  } else if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus({preventScroll: true});
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus({preventScroll: true});
  }
}

function keepModalFocus(event) {
  const entry = modalStack[modalStack.length - 1];
  if (!entry || entry.overlay.hidden || entry.overlay.contains(event.target)) return;
  modalFocusTarget(entry.overlay, entry.initialFocus)?.focus({preventScroll: true});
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
  initialFocus = "confirm",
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
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      closeModal(dlg);
      resolve(value);
    };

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
        finish(option.value);
      });
      optionsEl.appendChild(btn);
    });

    cancelBtn.textContent = cancelText;
    cancelBtn.hidden = !showCancel;
    confirmBtn.textContent = confirmText;
    confirmBtn.hidden = !showConfirm;
    confirmBtn.className = confirmClass;
    actionsEl.classList.toggle("single-action", !showCancel || !showConfirm);

    cancelBtn.onclick = () => finish(false);
    closeBtn.onclick = () => finish(false);
    confirmBtn.onclick = () => finish(true);
    dlg.onclick = (e) => {
      if (e.target === dlg) finish(false);
    };
    openModal(dlg, {
      initialFocus: () => initialFocus === "cancel" && showCancel
        ? cancelBtn
        : showConfirm
          ? confirmBtn
          : optionsEl.querySelector("button") || cancelBtn,
      onEscape: () => finish(false),
    });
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
  if (card) card.scrollTop = 0;
  openModal(dialog, {initialFocus: "rules-close", onEscape: closeRules});
}

function closeRules() {
  closeModal($("dlg-rules"));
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

function selectedAiDifficulty() {
  const checked = document.querySelector('input[name="ai-difficulty"]:checked');
  return checked ? checked.value : (CONFIG.defaultAiDifficulty || "normal");
}

function beginAction(name) {
  if (pendingAction) return false;
  pendingAction = name;
  renderControls();
  if (!IS_ONLINE && STATE?.mode === "ai" && ["submit", "exchange", "pass"].includes(name)) {
    const box = $("preview");
    box.hidden = false;
    setPreviewMessage(box, "thinking", "AI размишља", "Противник припрема потез…", "·");
  }
  return true;
}

function prepareAiReveal() {
  if (!IS_ONLINE && STATE?.mode === "ai") revealNextAiMove = true;
}

async function handleNoActiveGame(res) {
  if (res?.code !== "NO_ACTIVE_GAME") return false;
  toast(res.message || "Нема активне партије.");
  try {
    await refreshState();
  } catch {
    showStartScreen();
  }
  return true;
}

function endAction(name) {
  if (pendingAction === name) pendingAction = null;
  const box = $("preview");
  if (box?.classList.contains("thinking")) {
    if (temp.length) refreshPreview();
    else box.hidden = true;
  }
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
  btn.setAttribute("aria-label", soundEnabled ? "Искључи звук" : "Укључи звук");
  btn.innerHTML = `<span class="header-action-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M4 10v4h4l5 4V6l-5 4z"/>` +
    (soundEnabled ? `<path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a7.5 7.5 0 0 1 0 11"/>` : `<path d="m17 10 4 4m0-4-4 4"/>`) +
    `</svg></span><span>${soundEnabled ? "Звук" : "Тишина"}</span>`;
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
  btn.setAttribute("aria-label", active ? "Изађи из пуног екрана" : "Отвори пун екран");
  btn.innerHTML = `<span class="header-action-icon" aria-hidden="true"><svg viewBox="0 0 24 24">` +
    (active
      ? `<path d="M9 3v6H3M15 3v6h6M9 21v-6H3M15 21v-6h6"/>`
      : `<path d="M9 3H3v6M15 3h6v6M9 21H3v-6M15 21h6v-6"/>`) +
    `</svg></span><span>${active ? "Изађи" : "Пун екран"}</span>`;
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
  $("btn-new").hidden = IS_ONLINE;
  $("btn-delete-game").hidden = !(inGame && IS_ONLINE);
  const route = window.location.pathname || "/";
  document.querySelectorAll(".site-nav-link, .content-footer a[data-route]").forEach((link) => {
    const isCurrent = link.dataset.route === route;
    if (isCurrent) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  [["btn-profile", "/partije"], ["btn-new", "/igraj"]].forEach(([id, target]) => {
    const control = $(id);
    if (route === target) control.setAttribute("aria-current", "page");
    else control.removeAttribute("aria-current");
  });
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
    ? "Настави онлајн партију"
    : (STATE.mode === "ai" ? "Настави партију против AI" : "Настави локалну партију");
  $("hub-continue-detail").textContent = names.length ? names.join(" · ") : "Партија је сачувана";
}

function showStartScreen() {
  APP_VIEW = "hub";
  document.body.dataset.view = "hub";
  if (!$("dlg-new").hidden) closeModal($("dlg-new"), {restoreFocus: false});
  $("main").hidden = true;
  $("content-screen").hidden = true;
  $("start-screen").hidden = false;
  renderHubContinue();
  syncSkipLinkTarget();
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
  if (!$("dlg-new").hidden) closeModal($("dlg-new"), {restoreFocus: false});
  $("main").hidden = false;
  syncSkipLinkTarget();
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
    kicker: "ОНЛАЈН ПАРТИЈА",
    title: "Позови пријатеља",
    subtitle: "Направи приватну партију и пошаљи линк супарнику.",
    profileLabel: "Мој надимак",
    player2Label: "Име пријатеља",
    hint: "После креирања добићеш два приватна линка — по један за сваког играча.",
    benefits: ["Два приватна линка", "Партија се аутоматски чува", "Наставите када вам одговара"],
  },
  local: {
    symbol: "2",
    kicker: "ЛОКАЛНА ПАРТИЈА",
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
  renderIdentityChips();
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
  $("time-control-choice").hidden = !CONFIG?.timedGamesEnabled;
  if (!CONFIG?.timedGamesEnabled) {
    const noClock = document.querySelector('input[name="time-control"][value="none"]');
    if (noClock) noClock.checked = true;
  }
  syncCompetitiveTimeCopy();
}

function setupSelectionSummary() {
  const preset = document.querySelector('input[name="preset"]:checked')?.closest("label")?.querySelector("b")?.textContent || "Класик";
  const tempo = document.querySelector('input[name="time-control"]:checked')?.closest("label")?.querySelector("b")?.textContent || "Без сата";
  const opponent = SETUP_MODE === "ai"
    ? document.querySelector('input[name="ai-difficulty"]:checked')?.closest("label")?.querySelector("b")?.textContent || "AI противник"
    : (SETUP_MODE === "online" ? "Онлајн са пријатељем" : "Двоје на истом уређају");
  return `${opponent} · ${preset} · ${tempo}`;
}

function selectedTimeControl() {
  if (!CONFIG?.timedGamesEnabled) return "none";
  return document.querySelector('input[name="time-control"]:checked')?.value || "none";
}

function syncCompetitiveTimeCopy() {
  const preset = document.querySelector('input[name="preset"]:checked')?.value || "klasik";
  const minutes = CONFIG?.timeControls?.competitive?.minutesByPreset?.[preset] ||
    ({klasik: 20, brza: 15, blic: 10}[preset] || 20);
  $("competitive-time-copy").textContent = `${minutes} минута по играчу`;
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
  APP_VIEW = "setup";
  document.body.dataset.view = "setup";
  configureSetupMode(mode);
  syncSetupStep(window.matchMedia("(max-width: 900px)").matches ? 1 : 2);
  hideStartScreen();
  $("main").hidden = true;
  syncNewDialogCloseControls();
  syncSkipLinkTarget();
  syncViewChrome();
  openModal($("dlg-new"), {
    initialFocus: null,
    onEscape: () => closeNewDialog(),
  });
}

function closeNewDialog(force = false) {
  if (!force && !canCloseNewDialog()) return false;
  closeModal($("dlg-new"), {restoreFocus: !force});
  if (!force) {
    showStartScreen();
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
  localStorage.setItem("recmecSound", soundEnabled ? "on" : "off");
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

function getAudioOutput(ctx) {
  if (audioOutput && audioOutput.ctx === ctx) return audioOutput.input;
  const input = ctx.createGain();
  const limiter = ctx.createDynamicsCompressor();
  input.gain.setValueAtTime(SFX_OUTPUT_GAIN, ctx.currentTime);
  limiter.threshold.setValueAtTime(-6, ctx.currentTime);
  limiter.knee.setValueAtTime(4, ctx.currentTime);
  limiter.ratio.setValueAtTime(12, ctx.currentTime);
  limiter.attack.setValueAtTime(0.003, ctx.currentTime);
  limiter.release.setValueAtTime(0.18, ctx.currentTime);
  input.connect(limiter);
  limiter.connect(ctx.destination);
  audioOutput = {ctx, input, limiter};
  return input;
}

function unlockAudio() {
  if (!soundEnabled) return;
  const ctx = getAudioContext();
  if (ctx) getTileNoiseBuffer(ctx);
}

function getTileNoiseBuffer(ctx) {
  if (tileNoiseBuffer && tileNoiseBuffer.sampleRate === ctx.sampleRate) {
    return tileNoiseBuffer;
  }
  const duration = 0.06;
  tileNoiseBuffer = ctx.createBuffer(
    1, Math.floor(ctx.sampleRate * duration), ctx.sampleRate,
  );
  const data = tileNoiseBuffer.getChannelData(0);
  for (let i = 0; i < data.length; i++) {
    const fade = 1 - i / data.length;
    data[i] = (Math.random() * 2 - 1) * fade * fade;
  }
  return tileNoiseBuffer;
}

let activeBellGains = [];

function disconnectAudioNodes(nodes) {
  nodes.forEach((node) => {
    try { node.disconnect(); } catch { /* already disconnected */ }
  });
}

function silenceTurnBell() {
  if (!activeBellGains.length) return;
  activeBellGains.forEach((bell) => {
    const {ctx, master, nodes} = bell;
    clearTimeout(bell.cleanupTimer);
    try {
      const now = ctx.currentTime;
      master.gain.cancelScheduledValues(now);
      master.gain.setValueAtTime(Math.max(master.gain.value, 0.0001), now);
      master.gain.exponentialRampToValueAtTime(0.0001, now + 0.06);
      setTimeout(() => disconnectAudioNodes(nodes), 120);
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
  master.connect(getAudioOutput(ctx));
  const nodes = [master];
  const bellRef = {ctx, master, nodes, cleanupTimer: null};
  activeBellGains.push(bellRef);
  bellRef.cleanupTimer = setTimeout(() => {
    activeBellGains = activeBellGains.filter((b) => b !== bellRef);
    disconnectAudioNodes(nodes);
  }, 2100);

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
      nodes.push(osc, toneGain);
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

function playTilePlaceSound(delayMs = 0) {
  if (!soundEnabled) return;
  const ctx = getAudioContext();
  if (!ctx) return;
  if (ctx.state === "suspended") {
    ctx.resume()
      .then(() => { if (soundEnabled) playTilePlaceSound(delayMs); })
      .catch(() => {});
    return;
  }

  const now = ctx.currentTime + 0.003 + Math.max(0, delayMs) / 1000;
  const duration = 0.07;
  const master = ctx.createGain();
  master.gain.setValueAtTime(0.16, now);
  master.gain.exponentialRampToValueAtTime(0.001, now + duration);
  master.connect(getAudioOutput(ctx));

  const noise = ctx.createBufferSource();
  noise.buffer = getTileNoiseBuffer(ctx);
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

  setTimeout(() => {
    disconnectAudioNodes([noise, band, knock, knockGain, master]);
  }, Math.max(0, delayMs) + 180);
}

function playTileSequence(cells) {
  (cells || []).forEach((_, index) => {
    playTilePlaceSound(Math.min(index * 70, 280));
  });
}

/* ------------------------------------------------------------- render */
function boardCoordinate(r, c) {
  return `${String.fromCharCode(65 + c)}${r + 1}`;
}

function pointLabel(points) {
  return `${points} ${points === 1 ? "поен" : "поена"}`;
}

function boardPremiumLabel(r, c) {
  if (r === 7 && c === 7) return "центар, двострука вредност речи";
  return {
    TW: "трострука вредност речи",
    DW: "двострука вредност речи",
    TL: "трострука вредност слова",
    DL: "двострука вредност слова",
  }[premiumOf(r, c)] || "";
}

function updateBoardCellAccessibility(cell, r, c, pending, boardTile, isLast) {
  const parts = [boardCoordinate(r, c)];
  if (pending) {
    const points = pending.isBlank ? 0 : CONFIG.letterPoints[pending.letter];
    parts.push(pending.isBlank ? `бланко као ${pending.letter}` : `слово ${pending.letter}`);
    parts.push(pointLabel(points), "привремено постављено");
  } else if (boardTile) {
    parts.push(boardTile.p === 0 ? `бланко као ${boardTile.l}` : `слово ${boardTile.l}`);
    parts.push(pointLabel(boardTile.p));
    if (isLast) parts.push("последњи потез");
  } else {
    parts.push("празно");
    const premium = boardPremiumLabel(r, c);
    if (premium) parts.push(premium);
  }
  cell.setAttribute("aria-label", parts.join(", "));
  cell.setAttribute("aria-selected", pending ? "true" : "false");
}

function setBoardFocus(index, moveFocus = false) {
  const cells = [...$("board").children];
  if (!cells.length) return;
  boardFocusIndex = Math.max(0, Math.min(cells.length - 1, index));
  cells.forEach((cell, cellIndex) => {
    cell.tabIndex = cellIndex === boardFocusIndex ? 0 : -1;
  });
  if (moveFocus) cells[boardFocusIndex].focus();
}

function buildBoard() {
  const board = $("board");
  board.innerHTML = "";
  for (let r = 0; r < 15; r++) {
    for (let c = 0; c < 15; c++) {
      const cell = document.createElement("div");
      cell.className = "cell";
      cell.dataset.row = r; cell.dataset.col = c;
      cell.setAttribute("role", "gridcell");
      cell.setAttribute("aria-rowindex", String(r + 1));
      cell.setAttribute("aria-colindex", String(c + 1));
      cell.tabIndex = r * 15 + c === boardFocusIndex ? 0 : -1;
      const prem = premiumOf(r, c);
      if (r === 7 && c === 7) { cell.classList.add("star"); addCellLabel(cell, "★"); }
      else if (prem) {
        cell.classList.add(prem.toLowerCase());
        addCellLabel(cell, {TW: "3×Р", DW: "2×Р", TL: "3×С", DL: "2×С"}[prem]);
      }
      board.appendChild(cell);
    }
  }
  board.addEventListener("click", (event) => {
    const cell = event.target.closest(".cell");
    if (!cell || cell.parentElement !== board) return;
    const row = Number(cell.dataset.row);
    const col = Number(cell.dataset.col);
    setBoardFocus(row * 15 + col);
    onCellClick(row, col);
  });
  board.addEventListener("focusin", (event) => {
    const cell = event.target.closest(".cell");
    if (!cell || cell.parentElement !== board) return;
    boardFocusIndex = Number(cell.dataset.row) * 15 + Number(cell.dataset.col);
  });
  board.addEventListener("keydown", (event) => {
    const cell = event.target.closest(".cell");
    if (!cell || cell.parentElement !== board) return;
    const row = Number(cell.dataset.row);
    const col = Number(cell.dataset.col);
    let nextIndex = null;
    if (event.key === "ArrowUp") nextIndex = Math.max(0, row - 1) * 15 + col;
    else if (event.key === "ArrowDown") nextIndex = Math.min(14, row + 1) * 15 + col;
    else if (event.key === "ArrowLeft") nextIndex = row * 15 + Math.max(0, col - 1);
    else if (event.key === "ArrowRight") nextIndex = row * 15 + Math.min(14, col + 1);
    else if (event.key === "Home") nextIndex = event.ctrlKey ? 0 : row * 15;
    else if (event.key === "End") nextIndex = event.ctrlKey ? 224 : row * 15 + 14;
    else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      onCellClick(row, col);
      return;
    }
    if (nextIndex !== null) {
      event.preventDefault();
      setBoardFocus(nextIndex, true);
    }
  });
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
  const aiReveal = revealNextAiMove && Boolean(STATE.lastMove?.cells?.length);
  const aiRevealOrder = new Map(
    (STATE.lastMove?.cells || []).map((x, index) => [`${x[0]},${x[1]}`, index]));
  const temporary = new Map(temp.map((p) => [`${p.row},${p.col}`, p]));
  for (let r = 0; r < 15; r++) {
    for (let c = 0; c < 15; c++) {
      const cell = cellAt(r, c);
      const coord = `${r},${c}`;
      const pending = temporary.get(coord);
      const boardTile = STATE.board[r][c];
      const renderKey = pending
        ? `t:${pending.letter}:${pending.isBlank ? 0 : CONFIG.letterPoints[pending.letter]}`
        : boardTile
          ? `b:${boardTile.l}:${boardTile.p}:${last.has(coord) ? 1 : 0}`
          : "empty";
      const keyIndex = r * 15 + c;
      updateBoardCellAccessibility(cell, r, c, pending, boardTile, last.has(coord));
      if (renderedBoardKeys[keyIndex] === renderKey) continue;
      renderedBoardKeys[keyIndex] = renderKey;
      const old = cell.querySelector(".tile");
      if (old) old.remove();
      cell.classList.remove("occupied");
      if (pending) {
        const points = pending.isBlank ? 0 : CONFIG.letterPoints[pending.letter];
        const el = tileEl(pending.letter, points, "temp");
        if (pending.isBlank) el.classList.add("blank");
        cell.appendChild(el);
        cell.classList.add("occupied");
      } else if (boardTile) {
        const el = tileEl(boardTile.l, boardTile.p, boardTile.p === 0 ? "blank" : "");
        if (last.has(coord)) el.classList.add("lastmove");
        if (aiReveal && aiRevealOrder.has(coord)) {
          el.classList.add("ai-reveal");
          el.style.setProperty("--ai-reveal-order", aiRevealOrder.get(coord));
        }
        cell.appendChild(el);
        cell.classList.add("occupied");
      }
    }
  }
  if (aiReveal) playTileSequence(STATE.lastMove?.cells);
  revealNextAiMove = false;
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
  document.querySelectorAll("#rack .rack-drop-target").forEach((el) => {
    el.classList.remove("rack-drop-target");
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

function boardCellFromPoint(x, y) {
  const hit = document.elementFromPoint(x, y);
  const cell = hit && hit.closest && hit.closest("#board .cell");
  return cell && cell.parentElement === $("board") ? cell : null;
}

function canDragRackTile(index) {
  return Boolean(STATE && !STATE.over && !pendingAction && !exchangeMode &&
    STATE.canAct !== false && !temp.some((placement) => placement.rackIndex === index));
}

function startRackPointerDrag(e, index, tile) {
  if (!canDragRackTile(index) || e.button !== 0) return;
  rackDrag = {
    fromIndex: index,
    toIndex: null,
    startX: e.clientX,
    startY: e.clientY,
    clientX: e.clientX,
    clientY: e.clientY,
    active: false,
    tile,
    ghost: null,
    dropCell: null,
    frame: null,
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
  rackDrag.clientX = e.clientX;
  rackDrag.clientY = e.clientY;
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
    document.body.classList.add("is-dragging-tile");
  }
  e.preventDefault();
  if (rackDrag.frame === null) {
    rackDrag.frame = requestAnimationFrame(updateRackPointerDrag);
  }
}

function updateRackPointerDrag() {
  if (!rackDrag || !rackDrag.active) return;
  rackDrag.frame = null;
  const {clientX, clientY, ghost} = rackDrag;
  ghost.style.transform = `translate3d(${clientX}px, ${clientY}px, 0) translate(-50%, -50%) scale(1.04)`;

  const cell = boardCellFromPoint(clientX, clientY);
  let validCell = null;
  if (cell) {
    const row = Number(cell.dataset.row);
    const col = Number(cell.dataset.col);
    if (!STATE.board[row][col] && !temp.some((p) => p.row === row && p.col === col)) {
      validCell = cell;
    }
  }
  if (rackDrag.dropCell !== validCell) {
    rackDrag.dropCell?.classList.remove("droptarget");
    validCell?.classList.add("droptarget");
    rackDrag.dropCell = validCell;
  }

  const toIndex = validCell || !canReorderRack()
    ? null
    : rackIndexFromPoint(clientX, clientY);
  if (rackDrag.toIndex !== toIndex) {
    rackDrag.toIndex = toIndex;
    if (toIndex === null || Number.isNaN(toIndex)) clearRackDropTarget();
    else markRackDropTarget(toIndex);
  }
}

function finishRackPointerDrag(commit) {
  if (!rackDrag) return;
  if (rackDrag.active && rackDrag.frame !== null) {
    cancelAnimationFrame(rackDrag.frame);
    rackDrag.frame = null;
    updateRackPointerDrag();
  }
  const {fromIndex, toIndex, active, ghost, tile, dropCell, frame} = rackDrag;
  const dropRow = dropCell ? Number(dropCell.dataset.row) : null;
  const dropCol = dropCell ? Number(dropCell.dataset.col) : null;
  if (frame !== null) cancelAnimationFrame(frame);
  tile.removeEventListener("pointermove", moveRackPointerDrag);
  tile.removeEventListener("pointerup", endRackPointerDrag);
  tile.removeEventListener("pointercancel", cancelRackPointerDrag);
  tile.classList.remove("rack-dragging-source");
  $("rack").classList.remove("reorder-active");
  document.body.classList.remove("is-dragging-tile");
  dropCell?.classList.remove("droptarget");
  if (ghost) ghost.remove();
  rackDrag = null;
  clearRackDropTarget();
  if (!active) return;
  setTimeout(() => { suppressRackClick = false; }, 0);
  if (!commit) return;
  if (dropRow !== null && dropCol !== null) placeFromRack(fromIndex, dropRow, dropCol);
  else if (toIndex !== null && !Number.isNaN(toIndex)) reorderRack(fromIndex, toIndex);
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
  rack.setAttribute("aria-multiselectable", exchangeMode ? "true" : "false");
  rack.setAttribute("aria-label", exchangeMode ? "Изабери плочице за замену" : "Твоје плочице");
  const usedIdx = new Set(temp.map((p) => p.rackIndex));
  const availableIndexes = rackOrder.map((_, index) => index)
    .filter((index) => !usedIdx.has(index));
  if (!availableIndexes.includes(rackFocusIndex)) {
    rackFocusIndex = availableIndexes.includes(selectedRack)
      ? selectedRack
      : (availableIndexes[0] ?? 0);
  }
  rackOrder.forEach((tileLetter, i) => {
    if (usedIdx.has(i)) {
      const slot = document.createElement("div");
      slot.className = "rack-slot empty";
      slot.dataset.rackIndex = i;
      slot.setAttribute("aria-hidden", "true");
      rack.appendChild(slot);
      return;
    }
    const points = tileLetter === "?" ? 0 : CONFIG.letterPoints[tileLetter];
    const el = tileEl(tileLetter, points);
    el.dataset.rackIndex = i;
    el.setAttribute("role", "option");
    el.tabIndex = i === rackFocusIndex ? 0 : -1;
    el.addEventListener("pointerdown", (e) => startRackPointerDrag(e, i, el));
    const selected = exchangeMode ? exchangePicks.has(i) : selectedRack === i;
    el.setAttribute("aria-selected", selected ? "true" : "false");
    const tileName = tileLetter === "?" ? "бланко плочица" : `плочица ${tileLetter}`;
    el.setAttribute(
      "aria-label",
      `${tileName}, ${pointLabel(points)}, позиција ${i + 1} од ${rackOrder.length}` +
      (selected ? ", изабрана" : ""));
    if (exchangeMode) {
      if (exchangePicks.has(i)) el.classList.add("exchange-pick");
      el.addEventListener("click", () => {
        if (suppressRackClick) { suppressRackClick = false; return; }
        activateRackTile(i);
      });
    } else {
      if (selectedRack === i) el.classList.add("selected");
      el.addEventListener("click", () => {
        if (suppressRackClick) { suppressRackClick = false; return; }
        activateRackTile(i);
      });
    }
    rack.appendChild(el);
  });
}

function focusRackTile(index) {
  const options = [...$("rack").querySelectorAll('[role="option"]')];
  const target = options.find((option) => Number(option.dataset.rackIndex) === index);
  if (!target) return;
  rackFocusIndex = index;
  options.forEach((option) => { option.tabIndex = option === target ? 0 : -1; });
  target.focus();
}

function activateRackTile(index, fromKeyboard = false) {
  rackFocusIndex = index;
  if (exchangeMode) {
    exchangePicks.has(index) ? exchangePicks.delete(index) : exchangePicks.add(index);
    renderRack();
    if (fromKeyboard) requestAnimationFrame(() => focusRackTile(index));
    return;
  }
  const willSelect = selectedRack !== index;
  selectedRack = willSelect ? index : null;
  renderRack();
  if (!fromKeyboard) return;
  requestAnimationFrame(() => {
    if (willSelect) setBoardFocus(boardFocusIndex, true);
    else focusRackTile(index);
  });
}

function onRackKeyDown(event) {
  const option = event.target.closest('[role="option"]');
  if (!option || option.parentElement !== $("rack")) return;
  const indexes = [...$("rack").querySelectorAll('[role="option"]')]
    .map((item) => Number(item.dataset.rackIndex));
  const current = indexes.indexOf(Number(option.dataset.rackIndex));
  let target = null;
  if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
    target = indexes[Math.max(0, current - 1)];
  } else if (event.key === "ArrowRight" || event.key === "ArrowDown") {
    target = indexes[Math.min(indexes.length - 1, current + 1)];
  } else if (event.key === "Home") {
    target = indexes[0];
  } else if (event.key === "End") {
    target = indexes[indexes.length - 1];
  } else if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    activateRackTile(Number(option.dataset.rackIndex), true);
    return;
  }
  if (target !== null && target !== undefined) {
    event.preventDefault();
    focusRackTile(target);
  }
}

function pointsUnit(value) {
  const n = Math.abs(Number(value) || 0) % 100;
  return n % 10 === 1 && n !== 11 ? "поен" : "поена";
}

// Лик у картици играча: портрет бота, иначе плочица са почетним словом имена.
function playerBadge(player, index) {
  const isBot = STATE.mode === "ai" && !IS_ONLINE && index === 1;
  const asset = isBot ? BOT_ASSETS[STATE.aiDifficulty] : null;
  if (asset) {
    return `<span class="player-badge is-bot" aria-hidden="true">` +
      `<img src="/assets/bots/${asset.slug}.webp" alt="" width="84" height="84"></span>`;
  }
  const letter = String(player.name || "").trim().charAt(0).toUpperCase();
  const points = CONFIG?.letterPoints?.[letter];
  return `<span class="player-badge is-tile" aria-hidden="true">${escapeHtml(letter)}` +
    `${points === undefined || points === null ? "" : `<small>${Number(points)}</small>`}</span>`;
}

function setPlayerScore(index, value) {
  const score = document.querySelector(`[data-player-score="${index}"]`);
  if (score) {
    score.textContent = String(value);
    score.dataset.unit = pointsUnit(value);
  }
  const mirror = document.querySelector(`[data-header-score="${index}"]`);
  if (mirror) {
    mirror.textContent = String(value);
    if (mirror.nextElementSibling) mirror.nextElementSibling.textContent = pointsUnit(value);
  }
}

function renderHeaderScore() {
  const el = $("header-score");
  if (!el) return;
  if (!STATE || STATE.players.length !== 2) { el.hidden = true; el.innerHTML = ""; return; }
  el.hidden = false;
  el.innerHTML = STATE.players.map((p, i) =>
    `<span class="header-score-row${i === STATE.currentIndex && !STATE.over ? " is-current" : ""}">` +
    `<i></i><span>${escapeHtml(p.name)}</span>` +
    `<b><span data-header-score="${i}">${p.score}</span><small>${pointsUnit(p.score)}</small></b></span>`).join("");
}

function renderSide() {
  const signature = JSON.stringify({
    players: STATE.players, currentIndex: STATE.currentIndex, over: STATE.over,
    mode: STATE.mode, aiBotName: STATE.aiBotName, aiBotAvatar: STATE.aiBotAvatar,
    aiDifficulty: STATE.aiDifficulty, aiDifficultyLabel: STATE.aiDifficultyLabel, presetLabel: STATE.presetLabel,
    bagCount: STATE.bagCount, scorelessStreak: STATE.scorelessStreak,
    bestWord: STATE.bestWord, lastMove: STATE.lastMove, history: STATE.history,
    timeControl: STATE.timeControl,
  });
  if (signature === renderedSideSignature) return;
  renderedSideSignature = signature;
  const wrap = $("players");
  wrap.innerHTML = "";
  STATE.players.forEach((p, i) => {
    const div = document.createElement("div");
    div.className = "player" + (i === STATE.currentIndex && !STATE.over ? " current" : "");
    const clock = STATE.clock ? `<div class="player-clock" data-player-clock="${i}" aria-label="Сат за ${escapeHtml(p.name)}">--:--</div>` : "";
    div.innerHTML = `${playerBadge(p, i)}<div class="player-main"><div class="player-name">${escapeHtml(p.name)}</div>
      ${i === STATE.currentIndex && !STATE.over ? '<div class="turnmark">НА ПОТЕЗУ</div>' : ""}</div>
      <div class="player-score-block">${clock}<div class="score" data-player-score="${i}" data-unit="${pointsUnit(p.score)}">${p.score}</div></div>`;
    wrap.appendChild(div);
  });
  renderHeaderScore();
  const aiLabel = STATE.aiBotName || STATE.aiDifficultyLabel || "Нормалан";
  const modeLabel = IS_ONLINE ? "Онлајн" : STATE.mode === "ai"
    ? `Против AI · ${escapeHtml(aiLabel)}`
    : "На истом уређају";
  $("game-info").innerHTML =
    `<h3>Партија</h3><div class="game-preset">${escapeHtml(STATE.presetLabel)}</div>` +
    `<div class="game-mode">${modeLabel} · ${escapeHtml(STATE.timeControlLabel || "Без сата")}</div>`;
  $("bag-info").innerHTML =
    `<h3>Кеса</h3><div class="bag-count"><span class="bag-icon" aria-hidden="true"><span></span></span>` +
    `<div class="bag-copy"><span class="bag-number">${STATE.bagCount}</span>` +
    `<span class="bag-label">број преосталих плочица</span></div></div>`;
  const best = $("best-word");
  if (STATE.bestWord) {
    best.hidden = false;
    best.innerHTML = `<h3>Најјача реч</h3>${wordTiles(STATE.bestWord.word)}` +
      `<div class="best-word-meta"><span>${escapeHtml(STATE.bestWord.player)}</span>` +
      `<b>${STATE.bestWord.score} ${pointsUnit(STATE.bestWord.score)}</b></div>`;
  } else best.hidden = true;
  const lm = $("last-move");
  if (STATE.lastMove && STATE.lastMove.words) {
    lm.hidden = false;
    const words = STATE.lastMove.words;
    lm.innerHTML = `<h3>Последњи потез</h3><div class="last-move-line">` +
      `<span>${escapeHtml(STATE.lastMove.player)}</span>` +
      `<span class="last-move-words">${words.length === 1 ? escapeHtml(words[0].word)
        : words.map((w) => `${escapeHtml(w.word)} <small>${w.score}</small>`).join(" + ")}</span>` +
      `<b>${STATE.lastMove.score} ${pointsUnit(STATE.lastMove.score)}</b></div>` +
      (STATE.lastMove.bingo ? `<div class="last-move-bingo">БИНГО +50 поена</div>` : "");
    appendLastMoveReports(lm, STATE.lastMove.words);
  } else if (STATE.lastMove?.timeout) {
    lm.hidden = false;
    lm.innerHTML = `<h3>Последњи потез</h3>${escapeHtml(STATE.lastMove.player)}: ` +
      (STATE.lastMove.forfeit ? "пораз на време" : "време је истекло — потез је прескочен");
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
        : h.action === "pass" ? "прескочен потез"
        : h.action === "timeout" ? "време је истекло" : h.detail;
      li.innerHTML = `<span class="move-text">${escapeHtml(h.player)}: ${escapeHtml(what)}</span><span></span>`;
    }
    hist.appendChild(li);
  });
  renderClockTick();
}

function formatClockMs(ms, overtime = false) {
  const totalSeconds = Math.max(0, Math.ceil(Number(ms || 0) / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${overtime ? "+" : ""}${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

function estimatedServerNow() {
  return Date.now() + clockServerOffsetMs;
}

function clockPlayerView(index) {
  const clock = STATE?.clock;
  if (!clock) return null;
  const base = Object.assign({}, clock.players?.[index] || {});
  const now = estimatedServerNow();
  if (clock.phase === "running" && index === clock.activePlayerIndex) {
    if (clock.control === "quick60" && clock.deadlineAtMs) {
      base.remainingMs = Math.max(0, clock.deadlineAtMs - now);
    } else if (clock.control === "competitive" && clock.deadlineAtMs) {
      if (now <= clock.deadlineAtMs) {
        base.remainingMs = clock.deadlineAtMs - now;
        base.overtimeMs = 0;
        base.penaltyPoints = 0;
      } else {
        base.remainingMs = 0;
        base.overtimeMs = now - clock.deadlineAtMs;
        base.penaltyPoints = 10 * Math.ceil(base.overtimeMs / 60000);
      }
    }
  }
  return base;
}

function renderClockTick() {
  if (!STATE?.clock) return;
  const clock = STATE.clock;
  document.querySelectorAll("[data-player-clock]").forEach((el) => {
    const index = Number(el.dataset.playerClock);
    const player = clockPlayerView(index);
    if (!player) return;
    const active = clock.phase === "running" && index === clock.activePlayerIndex;
    const overtime = Number(player.overtimeMs) > 0;
    const value = overtime
      ? formatClockMs(player.overtimeMs, true)
      : formatClockMs(player.remainingMs);
    const seconds = Number(player.remainingMs || 0) / 1000;
    const warning = clock.control === "quick60" ? seconds <= 15 : seconds <= 180;
    const danger = overtime || (clock.control === "quick60" ? seconds <= 5 : seconds <= 60);
    const meta = clock.control === "quick60" && player.timeouts
      ? `${player.timeouts}/${CONFIG?.timeControls?.quick60?.timeoutForfeitCount || 3} истека`
      : overtime ? `−${player.penaltyPoints} поена` : "";
    el.innerHTML = `${value}${meta ? `<small>${escapeHtml(meta)}</small>` : ""}`;
    el.classList.toggle("is-active", active);
    el.classList.toggle("is-warning", active && warning);
    el.classList.toggle("is-danger", active && danger);
    el.setAttribute("aria-label", `${STATE.players[index].name}: ${value}${meta ? `, ${meta}` : ""}`);
    if (clock.control === "competitive") {
      const syncedPenalty = Number(clock.players?.[index]?.penaltyPoints || 0);
      setPlayerScore(index,
        Number(STATE.players[index].score) + syncedPenalty - Number(player.penaltyPoints || 0));
    }
  });
  const now = estimatedServerNow();
  const active = clockPlayerView(Number(clock.activePlayerIndex));
  const deadlineReached = clock.phase === "running" && active && (
    (clock.control === "quick60" && Number(active.remainingMs || 0) <= 0) ||
    (clock.control === "competitive" && clock.forfeitAtMs && now >= clock.forfeitAtMs)
  );
  if (deadlineReached && !clockStartRefreshPending) {
    clockStartRefreshPending = true;
    refreshState().finally(() => { clockStartRefreshPending = false; });
  }
  syncClockDialog();
}

function stopClockTicker() {
  if (clockTimer) clearInterval(clockTimer);
  clockTimer = null;
}

function syncClockState() {
  if (!STATE?.clock) {
    stopClockTicker();
    return;
  }
  clockServerOffsetMs = Number(STATE.clock.serverNowMs || Date.now()) - Date.now();
  if (STATE.clock.phase === "finished") {
    renderClockTick();
    stopClockTicker();
    return;
  }
  if (!clockTimer) clockTimer = setInterval(renderClockTick, 250);
  renderClockTick();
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

// Реч исписана малим плочицама (бочна трака).
function wordTiles(word) {
  const letters = [...String(word || "")];
  const size = letters.length <= 9 ? "" : letters.length <= 12 ? " is-small" : " is-tiny";
  return `<span class="word-tiles${size}" role="img" aria-label="${escapeHtml(word)}">` +
    letters.map((ch) => `<i>${escapeHtml(ch)}</i>`).join("") + `</span>`;
}

function moveSummary(words, score, bingo) {
  if (words.length === 1) {
    return `${words[0].word} · ${score} ${pointsUnit(score)}` + (bingo ? " · БИНГО +50!" : "");
  }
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

function renderScorelessStatus(overrideCount = null) {
  const sourceCount = overrideCount === null ? STATE.scorelessStreak : overrideCount;
  const count = Math.max(0, Math.min(6, Number(sourceCount) || 0));
  if (count === renderedScorelessStreak) return;
  renderedScorelessStreak = count;
  const status = $("scoreless-status");
  const remaining = 6 - count;
  status.style.setProperty("--scoreless-hue", String(132 - count * 22));
  status.classList.toggle("is-active", count > 0);
  status.classList.toggle("is-danger", count >= 4);
  $("scoreless-status-count").textContent = String(count);
  $("scoreless-status-detail").textContent =
    "Шести узастопни потез без поена завршава партију. " +
    "Потез са поенима враћа бројач на 0." +
    (count > 0 && remaining > 0 ? ` Још ${remaining} до краја.` : "");
  status.querySelectorAll(".scoreless-meter span").forEach((segment, index) => {
    segment.classList.toggle("filled", index < count);
  });
}

function renderAll() {
  renderBoard(); renderRack(); renderSide(); renderScorelessStatus(); renderControls();
  renderTurnNotice();
  $("btn-show-result").hidden = !(STATE?.active && STATE.over);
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

function cancelBlankPicker() {
  const rackIndex = pendingBlankCell?.rackIndex;
  pendingBlankCell = null;
  selectedRack = null;
  closeModal($("dlg-blank"), {restoreFocus: false});
  renderRack();
  if (rackIndex !== undefined) {
    requestAnimationFrame(() => focusRackTile(rackIndex));
  }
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
      closeModal($("dlg-blank"));
      playTilePlaceSound();
      renderAll(); refreshPreview();
    });
    grid.appendChild(b);
  });
  openModal($("dlg-blank"), {
    initialFocus: () => grid.querySelector("button"),
    onEscape: cancelBlankPicker,
  });
}

/* ------------------------------------------------------- пријава речи */
/* Пријављене речи се памте у прегледачу: дугме остаје искључено и после
   поновног исцртавања, а иста реч се не шаље двапут. */
function loadReportedWords() {
  try {
    const saved = JSON.parse(localStorage.getItem(REPORTED_WORDS_KEY) || "[]");
    return new Set(Array.isArray(saved) ? saved : []);
  } catch (_) {
    return new Set();
  }
}
const reportedWords = loadReportedWords();

function rememberReportedWord(key) {
  reportedWords.add(key);
  localStorage.setItem(REPORTED_WORDS_KEY, JSON.stringify([...reportedWords].slice(-300)));
}

/* detail одбијене речи је „РЕЧ (статус)”; вулгаризми се не нуде за пријаву. */
function rejectedWordFromDetail(detail) {
  const [word, status = ""] = String(detail || "").split(" ");
  if (status === "(vulgar)") return "";
  return /^[А-ЯЂЈЉЊЋЏ]{2,15}$/.test(word) ? word : "";
}

async function reportWord(word, kind) {
  try {
    const res = await api("/api/report-word", {
      word, kind,
      lexiconMode: (STATE && STATE.lexiconMode) || "",
      gameId: IS_ONLINE ? ONLINE_GAME : "",
      playerName: getPlayerName(),
    });
    if (!res.ok) throw new Error(res.code || "REPORT_FAILED");
    rememberReportedWord(`${kind}:${word}`);
    toast(`Пријава за реч „${word}” је забележена. Хвала!`, false);
    return true;
  } catch (_) {
    toast("Пријава није успела. Покушај поново.");
    return false;
  }
}

function makeReportButton(word, kind, label) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "report-word";
  const done = () => {
    btn.disabled = true;
    btn.textContent = kind === "wrongly_rejected" ? "Пријављено" : `${word} ✓`;
    btn.title = `Реч „${word}” је пријављена`;
  };
  if (reportedWords.has(`${kind}:${word}`)) {
    done();
    return btn;
  }
  btn.textContent = label;
  btn.title = kind === "wrongly_rejected"
    ? `Пријави да реч „${word}” треба да буде у речнику`
    : `Пријави да реч „${word}” не треба да буде у речнику`;
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    if (await reportWord(word, kind)) done();
    else btn.disabled = false;
  });
  return btn;
}

function offerWordReport(box, res) {
  if (!res || res.code !== "WORD_NOT_VALID") return;
  const word = rejectedWordFromDetail(res.detail);
  if (!word) return;
  box.classList.add("has-report");
  box.appendChild(makeReportButton(word, "wrongly_rejected", "Пријави реч"));
}

function appendLastMoveReports(panel, words) {
  const flags = document.createElement("div");
  flags.className = "report-flags";
  const hint = document.createElement("span");
  hint.className = "report-hint";
  hint.textContent = "Спорна реч? Пријави:";
  flags.appendChild(hint);
  words.forEach((w) => {
    flags.appendChild(makeReportButton(w.word, "wrongly_accepted", w.word));
  });
  panel.appendChild(flags);
}

let previewTimer = null;
let previewController = null;
let previewSeq = 0;
function setPreviewMessage(box, tone, title, message, icon) {
  box.className = `preview ${tone}`;
  box.title = message || title || "";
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

async function handleClockActionError(result) {
  if (!result || !["TURN_TIMED_OUT", "GAME_NOT_STARTED", "STALE_REVISION"].includes(result.code)) {
    return false;
  }
  toast(result.message || "Сат је променио стање партије.");
  await refreshState();
  return true;
}

function refreshPreview() {
  const box = $("preview");
  clearTimeout(previewTimer);
  if (previewController) previewController.abort();
  previewController = null;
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
    previewController = new AbortController();
    try {
      const res = await api("/api/preview", {placements}, {signal: previewController.signal});
      if (seq !== previewSeq || pendingAction ||
          JSON.stringify(placements) !== JSON.stringify(temp)) return;
      box.hidden = false;
      if (res.ok) {
        previewValid = true;
        setPreviewMessage(box, "ok", "Важи", moveSummary(res.words, res.score, res.bingo), "✓");
      } else {
        if (await handleClockActionError(res)) return;
        previewValid = false;
        setPreviewMessage(box, "err", "Исправи", res.message, "!");
        offerWordReport(box, res);
      }
      renderControls();
    } catch (error) {
      if (error.name !== "AbortError" && seq === previewSeq) {
        previewValid = false;
        box.hidden = false;
        setPreviewMessage(box, "err", "Веза је прекинута", "Покушај поново.", "!");
        renderControls();
      }
    } finally {
      if (seq === previewSeq) previewController = null;
    }
  }, 45);
}

async function submitMove() {
  if (!beginAction("submit")) return;
  stopTurnAlertLoop();
  clearTimeout(previewTimer);
  if (previewController) previewController.abort();
  previewController = null;
  previewSeq += 1;
  const placements = temp.map((p) => Object.assign({}, p));
  try {
    const res = await api("/api/move", {placements});
    if (!res.ok) {
      if (await handleNoActiveGame(res)) return;
      if (await handleClockActionError(res)) return;
      toast(`Потез није одигран: ${res.message}`);
      return;
    }   // casual: без казне, исправи потез
    temp = [];
    $("preview").hidden = true;
    prepareAiReveal();
    await refreshState(res.state);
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
    if (!res.ok) {
      if (await handleNoActiveGame(res)) return;
      if (await handleClockActionError(res)) return;
      toast(res.message);
      return;
    }
    exchangeMode = false; exchangePicks.clear();
    prepareAiReveal();
    await refreshState(res.state);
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
  renderScorelessStatus(Math.min(6, (Number(STATE.scorelessStreak) || 0) + 1));
  try {
    const res = await api("/api/pass", {});
    if (!res.ok) {
      if (await handleNoActiveGame(res)) return;
      if (await handleClockActionError(res)) return;
      toast(res.message);
      return;
    }
    prepareAiReveal();
    await refreshState(res.state);
  } finally {
    renderScorelessStatus();
    endAction("pass");
  }
}

async function deleteOnlineGame() {
  const playerNames = (STATE?.players || [])
    .map((player) => String(player.name || "").trim())
    .filter(Boolean)
    .slice(0, 2);
  const gameLabel = playerNames.length === 2 ? playerNames.join(" — ") : "ову онлајн партију";
  const ok = await openActionDialog({
    title: `Обрисати ${playerNames.length === 2 ? `партију ${gameLabel}` : gameLabel}?`,
    kicker: "Трајно брисање",
    icon: "×",
    tone: "danger",
    body: "Партија ће одмах бити уклоњена са сервера.",
    points: [
      "Ни ти ни супарник више нећете моћи да наставите.",
      "Ова радња не може да се поништи.",
    ],
    confirmText: "Обриши партију",
    confirmClass: "danger",
    initialFocus: "cancel",
  });
  if (!ok) return;
  const res = await fetch("/api/online/delete", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({game: ONLINE_GAME, token: ONLINE_TOKEN}),
  }).then((r) => r.json());
  if (!res.ok) { toast(res.message); return; }
  stopTurnAlertLoop();
  if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
  closeAllModals();
  STATE = null;
  APP_VIEW = "system";
  document.body.dataset.view = "system";
  $("main").hidden = true;
  syncSkipLinkTarget();
  openModal($("dlg-deleted"), {
    initialFocus: "btn-deleted-home",
    closeOnEscape: false,
  });
}

/* ------------------------------------------------------ stanje/handover */
async function refreshState(providedState) {
  const refreshSeq = ++stateRefreshSeq;
  const oldRevision = lastRevision;
  const oldCanAct = lastCanAct;
  let nextState;
  try {
    nextState = providedState || await api("/api/state");
  } catch {
    if (STATE?.active) {
      toast("Не могу да освежим партију. Покушај поново за тренутак.");
      return;
    }
    throw new Error("state refresh failed");
  }
  if (refreshSeq !== stateRefreshSeq) return;
  if (nextState?.unchanged) {
    if (STATE?.active && nextState.clock) {
      STATE.clock = nextState.clock;
      STATE.timeControl = nextState.timeControl || STATE.timeControl;
      syncClockState();
    }
    return;
  }
  if (nextState?.ok === false && nextState.active === undefined) {
    if (STATE?.active) {
      toast(nextState.message || "Не могу да освежим партију.");
      return;
    }
    showStartScreen();
    return;
  }
  const wasLiveGame = Boolean(STATE?.active && !STATE.over);
  STATE = nextState;
  syncClockState();
  if (STATE.active === false) {
    stopTurnAlertLoop();
    stopClockTicker();
    showStartScreen();
    return;
  }
  if (IS_ONLINE) {
    if (oldRevision !== null && STATE.revision !== oldRevision &&
        STATE.canAct && oldCanAct === false) {
      revealNextAiMove = Boolean(STATE.lastMove?.cells?.length);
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
  if (IS_ONLINE && oldRevision !== null && STATE.revision === oldRevision &&
      STATE.canAct === oldCanAct) return;
  showGameView();
  if (!sameTileMultiset(rackOrder, STATE.rack)) rackOrder = [...STATE.rack];
  temp = []; selectedRack = null; previewValid = false;
  $("preview").hidden = true;
  if (STATE.over) {
    stopTurnAlertLoop();
    renderAll();
    revealEnd(wasLiveGame);
    return;
  }
  currentEndIsDaily = false;
  lastDailyEndRecord = null;
  clearTimeout(endRevealTimer);
  $("end-banner").hidden = true;
  if (!IS_ONLINE && STATE.mode !== "ai" &&
      knownPlayerIndex !== null && knownPlayerIndex !== STATE.currentIndex) {
    showHandover();
  }
  knownPlayerIndex = STATE.currentIndex;
  renderAll();
  syncClockDialog();
}

function scheduleOnlinePoll(delay) {
  if (!IS_ONLINE) return;
  if (pollTimer) clearTimeout(pollTimer);
  pollTimer = setTimeout(runOnlinePoll, delay);
}

async function runOnlinePoll() {
  pollTimer = null;
  if (!IS_ONLINE) return;
  if (document.hidden) return;
  if (shouldDeferOnlineRefresh() || pollInFlight) {
    scheduleOnlinePoll(800);
    return;
  }
  pollInFlight = true;
  try {
    await refreshState();
  } catch {
    // Мрежа може кратко да нестане; наредни poll покушава поново.
  } finally {
    pollInFlight = false;
    scheduleOnlinePoll(STATE?.canAct === false ? 1200 : 3500);
  }
}

function startOnlinePolling() {
  if (!IS_ONLINE || pollTimer || pollInFlight) return;
  scheduleOnlinePoll(1200);
}

function wakeOnlinePolling() {
  if (!IS_ONLINE || document.hidden || shouldDeferOnlineRefresh()) return;
  scheduleOnlinePoll(80);
}

function showHandover() {
  const next = STATE.players[STATE.currentIndex].name;
  $("handover-title").textContent = `Предај уређај: ${next}`;
  $("handover-sub").textContent = STATE.clock
    ? "Сат је паузиран, а плочице су сакривене док следећи играч не потврди спремност."
    : "Плочице су сакривене док следећи играч не потврди да је спреман.";
  $("main").style.visibility = "hidden";
  openModal($("dlg-handover"), {
    initialFocus: "btn-ready",
    closeOnEscape: false,
  });
}

function syncClockDialog() {
  // Док траје прихватање изазова, сат не сме да отвори свој дијалог преко њега.
  if (!$("dlg-accept").hidden || !$("dlg-challenge-taken").hidden) return;
  const dialog = $("dlg-clock-ready");
  const clock = STATE?.clock;
  if (clock?.phase === "handover") {
    if (!dialog.hidden) closeModal(dialog, {restoreFocus: false});
    if (!IS_ONLINE && STATE.mode !== "ai" && $("dlg-handover").hidden) showHandover();
    return;
  }
  if (!clock || clock.phase === "running" || clock.phase === "finished") {
    if (!dialog.hidden) closeModal(dialog, {restoreFocus: false});
    if (clock?.phase === "running" || !clock) $("main").style.visibility = "visible";
    return;
  }
  const now = estimatedServerNow();
  if (clock.phase === "countdown" && now >= Number(clock.startsAtMs || 0)) {
    if (!clockStartRefreshPending) {
      clockStartRefreshPending = true;
      refreshState().finally(() => { clockStartRefreshPending = false; });
    }
    return;
  }
  $("main").style.visibility = "hidden";
  const players = $("clock-ready-players");
  players.innerHTML = STATE.players.map((player, index) => {
    const ready = Boolean(clock.ready?.[index]);
    return `<div class="clock-ready-player ${ready ? "is-ready" : ""}">` +
      `<strong>${escapeHtml(player.name)}</strong><span>${ready ? "Спреман/на ✓" : "Чека потврду"}</span></div>`;
  }).join("");
  const countdown = $("clock-countdown");
  const button = $("btn-clock-ready");
  if (clock.phase === "countdown") {
    const seconds = Math.max(1, Math.ceil((Number(clock.startsAtMs) - now) / 1000));
    $("clock-ready-title").textContent = "Партија почиње";
    $("clock-ready-copy").textContent = "Припреми се — сат креће заједно за оба играча.";
    countdown.hidden = false;
    countdown.textContent = String(seconds);
    button.hidden = true;
  } else {
    $("clock-ready-title").textContent = IS_ONLINE ? "Потврди да си спреман/на" : "Спремни за партију?";
    $("clock-ready-copy").textContent = IS_ONLINE
      ? "Када оба играча потврде, почиње заједничко одбројавање."
      : "Време почиње после кратког одбројавања.";
    countdown.hidden = true;
    button.hidden = false;
    const yourIndex = IS_ONLINE ? Number(STATE.yourIndex) : 0;
    const alreadyReady = Boolean(clock.ready?.[yourIndex]);
    button.disabled = alreadyReady;
    button.textContent = alreadyReady ? "Чека се други играч…" : "Спреман сам";
  }
  if (dialog.hidden) {
    openModal(dialog, {initialFocus: clock.phase === "waiting" ? "btn-clock-ready" : null,
                       closeOnEscape: false});
  }
}

async function readyClock() {
  const path = IS_ONLINE ? "/api/online/ready" : "/api/clock/ready";
  const body = IS_ONLINE ? {game: ONLINE_GAME, token: ONLINE_TOKEN} : {};
  const result = await requestJson(path, {
    method: "POST", headers: {"Content-Type": "application/json", Accept: "application/json"},
    body: JSON.stringify(body),
  });
  if (!result.ok) {
    toast(result.message || "Није успела потврда спремности.");
    return false;
  }
  await refreshState(result.state);
  return true;
}

/* Најјачи потез играча у текућој партији; без имена — најбољи потез уопште. */
function bestPlayScore(name) {
  return (STATE.history || []).reduce((best, h) =>
    h.action === "play" && (!name || h.player === name) && h.score > best
      ? h.score : best, 0);
}

/* Спойлер-фри текст резултата: без одиграних речи, само поени. */
function shareResultFromEnd() {
  if (currentEndIsDaily) {
    shareDailyResult();
    return;
  }
  const s = STATE.standings;
  if (!s || s.length < 2) return;
  const tie = STATE.winnerIndex == null && s[0][1] === s[1][1];
  const bestScore = bestPlayScore(tie ? null : s[0][0]);
  const url = shareUrlWithUtm(`${window.location.origin}/`, "result");
  let lines;
  if (STATE.mode === "ai") {
    const me = STATE.players[0].name;
    const bot = STATE.aiBotName || STATE.players[1].name;
    const diff = STATE.aiDifficultyLabel || "";
    const myScore = (s.find(([n]) => n === me) || [me, 0])[1];
    const botScore = (s.find(([n]) => n !== me) || [bot, 0])[1];
    const won = !tie && s[0][0] === me;
    const emoji = tie ? "🟨" : won ? "🟩" : "🟥";
    const versus = tie
      ? `Нерешено против бота ${bot} (${diff}) ${myScore} : ${botScore}`
      : won
        ? `Победио сам бота ${bot} (${diff}) ${myScore} : ${botScore}`
        : `Изгубио сам од бота ${bot} (${diff}) ${myScore} : ${botScore} 😤`;
    lines = [`РЕЧМЕЧ ${emoji}`, versus,
             `Најбоља реч: ${bestScore} поена`,
             won || tie ? "⚔️ Пробај да ме престигнеш:" : "Освети ме:"];
  } else {
    const myName = IS_ONLINE ? STATE.players[Number(STATE.yourIndex)]?.name : null;
    const emoji = tie ? "🟨" : !myName || s[0][0] === myName ? "🟩" : "🟥";
    lines = [`РЕЧМЕЧ ${emoji}`,
             `${s[0][0]} ${s[0][1]} : ${s[1][1]} ${s[1][0]}`,
             `Најбоља реч: ${bestScore} поена`];
  }
  shareText(lines.join("\n"), url);
}

/* Изазов после партије: нова онлајн партија са истим подешавањима + share sheet. */
async function challengeFriendFromEnd() {
  const btn = $("btn-challenge-friend");
  btn.disabled = true;
  try {
    const myName = getPlayerName();
    const res = await api("/api/online/new-game", {
      preset: STATE.preset || "klasik",
      timeControl: STATE.timeControl || "none",
      lexiconMode: STATE.lexiconMode,
      playerNames: [myName, "Играч 2"],
      playerIds: [getPlayerId(), ""],
      displayNames: [myName, "Играч 2"],
    });
    if (!res.ok) {
      toast(res.message || "Прављење изазова није успело.");
      if (res.code === "CREATE_FORBIDDEN") {
        closeModal($("dlg-end"), {restoreFocus: false});
        openNewDialog("online");
      }
      return;
    }
    const myUrl = new URL(res.playerLinks[0].url, window.location.origin);
    rememberOnlineGame({
      gameId: res.gameId,
      token: myUrl.searchParams.get("token"),
      playerIndex: 0,
      playerName: myName,
    });
    const inviteUrl = shareUrlWithUtm(
      new URL(res.playerLinks[1].url, window.location.origin).toString(), "challenge");
    await shareText(
      "Изазивам те на РЕЧМЕЧ! 🎯\nСрпска игра речи на ћирилици — без налога, играш одмах.",
      inviteUrl);
    window.location.href = myUrl.toString();
  } finally {
    btn.disabled = false;
  }
}

async function rematchFromEnd() {
  const btn = $("btn-rematch");
  btn.disabled = true;
  try {
    const res = await api("/api/online/rematch", {game: ONLINE_GAME, token: ONLINE_TOKEN});
    if (!res.ok || !res.rematch?.token) {
      toast(res.message || "Реванш није успео.");
      return;
    }
    rememberOnlineGame({
      gameId: res.rematch.gameId, token: res.rematch.token,
      playerIndex: Number(STATE.yourIndex), playerName: getPlayerName(),
    });
    window.location.href = currentOnlineUrl(res.rematch.gameId, res.rematch.token);
  } finally {
    btn.disabled = false;
  }
}

/* Понуда реванша у дијалогу краја: обе стране је виде кроз poll стања. */
function renderRematchOffer() {
  const box = $("end-rematch-offer");
  const offer = IS_ONLINE ? STATE.rematch : null;
  if (!offer || !offer.token) {
    box.hidden = true;
    box.innerHTML = "";
    return;
  }
  const mine = Number(offer.by) === Number(STATE.yourIndex);
  const opponent = STATE.players[1 - Number(STATE.yourIndex)]?.name || "Противник";
  box.hidden = false;
  box.innerHTML = (mine
    ? `<b>Реванш је спреман — чека се противник.</b>`
    : `<b>${escapeHtml(opponent)} те изазива на реванш!</b>`) +
    `<button type="button" id="btn-rematch-go" class="primary">` +
    `${mine ? "Уђи у реванш" : "Прихвати реванш"}</button>`;
  $("btn-rematch-go").addEventListener("click", () => {
    rememberOnlineGame({
      gameId: offer.gameId, token: offer.token,
      playerIndex: Number(STATE.yourIndex), playerName: getPlayerName(),
    });
    window.location.href = currentOnlineUrl(offer.gameId, offer.token);
  });
}

/* Улазни ток изазваног играча (R1.2). */
function showAcceptChallenge() {
  const challenger = STATE.players[0]?.name || "Пријатељ";
  $("accept-title").textContent = `${challenger} те изазива на РЕЧМЕЧ`;
  $("accept-copy").textContent =
    `${STATE.presetLabel} · ${STATE.timeControlLabel || "Без сата"}`;
  $("accept-name").value =
    localStorage.getItem(PLAYER_NAME_KEY) || STATE.players[1]?.name || "";
  openModal($("dlg-accept"), {initialFocus: "accept-name", closeOnEscape: false});
}

async function acceptChallenge() {
  const btn = $("btn-accept-play");
  btn.disabled = true;
  try {
    const name = setPlayerName($("accept-name").value);
    const res = await api("/api/online/join", {
      game: ONLINE_GAME, token: ONLINE_TOKEN, name, playerId: getPlayerId(),
    });
    if (!res.ok) {
      toast(res.message || "Улазак у партију није успео.");
      return;
    }
    rememberOnlineGame({
      gameId: ONLINE_GAME, token: ONLINE_TOKEN,
      playerIndex: Number(STATE.yourIndex), playerName: name,
    });
    closeModal($("dlg-accept"), {restoreFocus: false});
    await refreshState(res.state);
    syncClockDialog();
  } finally {
    btn.disabled = false;
  }
}

function showChallengeTaken() {
  openModal($("dlg-challenge-taken"),
            {initialFocus: "btn-make-challenge", closeOnEscape: false});
}

/* ------------------------------------------------------- дневни изазов */
const DAILY_RECORD_PREFIX = "recmec.daily.";
const DAILY_STREAK_KEY = "recmec.daily.streak";
const DAILY_ACTIVE_KEY = "recmec.daily.activeDate";
let DAILY_INFO = null;
let DAILY_LEADERBOARD = null;
let currentEndIsDaily = false;
let lastDailyEndRecord = null;
let endRevealTimer = null;
let dailyCountdownTimer = null;

async function fetchDailyInfo() {
  if (DAILY_INFO) return DAILY_INFO;
  const res = await api("/api/daily");
  if (res?.ok) DAILY_INFO = res;
  return res;
}

async function fetchDailyLeaderboard(day, force = false) {
  if (!force && DAILY_LEADERBOARD?.day === day) return DAILY_LEADERBOARD;
  const query = new URLSearchParams({day, playerId: getPlayerId()});
  const result = await api(`/api/daily/leaderboard?${query}`);
  if (result?.ok) DAILY_LEADERBOARD = result;
  return result;
}

function rememberDailyPlacement(day, leaderboard) {
  if (!leaderboard?.ok || !Number(leaderboard.placement)) return;
  const record = dailyRecord(day);
  if (!record?.finished) return;
  saveDailyRecord(day, Object.assign({}, record, {
    rank: Number(leaderboard.placement),
    total: Number(leaderboard.total) || 0,
  }));
}

function renderDailyLeaderboard(leaderboard, record = {}) {
  if (!leaderboard?.ok) return "";
  const top = (leaderboard.scores || []).slice(0, 5);
  const rank = Number(leaderboard.placement || record.rank);
  const total = Number(leaderboard.total || record.total || 0);
  return `<section class="daily-leaderboard" aria-label="Данашња топ-листа">` +
    `<h3>Данашња топ-листа</h3>` +
    (top.length
      ? `<ol>${top.map((item) => `<li><span><b>${Number(item.rank)}.</b> ${escapeHtml(item.name)}</span><strong>${Number(item.score)} : ${Number(item.botScore)}</strong></li>`).join("")}</ol>`
      : `<p class="hint">Још нема уписаних резултата.</p>`) +
    (rank && total ? `<p class="daily-placement">Ти си ${rank}. од ${total}</p>` : "") +
    `</section>`;
}

async function submitDailyScore(day, record) {
  const result = await api("/api/daily/score", {
    day,
    playerId: getPlayerId(),
    name: getPlayerName(),
    score: Number(record.score),
    botScore: Number(record.botScore),
    bestMove: Number(record.bestMoveScore) || 0,
  });
  if (!result?.ok && result?.code !== "ALREADY_SUBMITTED") return null;
  const leaderboard = await fetchDailyLeaderboard(day, true);
  rememberDailyPlacement(day, leaderboard);
  const endTarget = $("daily-end-leaderboard");
  if (endTarget) endTarget.innerHTML = renderDailyLeaderboard(leaderboard, record);
  return leaderboard;
}

function dailyRecord(date) {
  try {
    const record = JSON.parse(localStorage.getItem(DAILY_RECORD_PREFIX + date));
    return record && typeof record === "object" ? record : null;
  } catch {
    return null;
  }
}

function saveDailyRecord(date, record) {
  localStorage.setItem(DAILY_RECORD_PREFIX + date, JSON.stringify(record));
}

function dailyStreak() {
  try {
    const streak = JSON.parse(localStorage.getItem(DAILY_STREAK_KEY));
    return streak && typeof streak === "object" ? streak : {};
  } catch {
    return {};
  }
}

function daysWord(n) {
  return n % 10 === 1 && n % 100 !== 11 ? "дан" : "дана";
}

/* Одиграна партија (било који исход) продужава низ; прескочен дан га ресетује. */
function updateDailyStreak(date) {
  const streak = dailyStreak();
  if (streak.lastPlayedDate === date) return streak;
  const prev = new Date(`${date}T12:00:00`);
  prev.setDate(prev.getDate() - 1);
  const yesterday = prev.toISOString().slice(0, 10);
  const current = streak.lastPlayedDate === yesterday
    ? (Number(streak.current) || 0) + 1 : 1;
  const next = {
    current,
    best: Math.max(current, Number(streak.best) || 0),
    lastPlayedDate: date,
  };
  localStorage.setItem(DAILY_STREAK_KEY, JSON.stringify(next));
  return next;
}

function formatDailyDate(iso) {
  try {
    return new Date(`${iso}T12:00:00`)
      .toLocaleDateString("sr-RS", {day: "numeric", month: "long"});
  } catch {
    return iso;
  }
}

function formatCountdown(ms) {
  const total = Math.max(0, Math.floor(ms / 1000));
  return [Math.floor(total / 3600), Math.floor((total % 3600) / 60), total % 60]
    .map((v) => String(v).padStart(2, "0")).join(":");
}

function stopDailyCountdown() {
  if (dailyCountdownTimer) {
    clearInterval(dailyCountdownTimer);
    dailyCountdownTimer = null;
  }
}

function startDailyCountdown() {
  stopDailyCountdown();
  const tick = () => {
    const targets = document.querySelectorAll("[data-daily-countdown]");
    if (!targets.length || !DAILY_INFO) return;
    const left = Number(DAILY_INFO.nextChallengeAtMs) - Date.now();
    targets.forEach((el) => { el.textContent = formatCountdown(left); });
    if (left <= 0) {
      // поноћ у Београду: следећи fetch доноси нов изазов
      DAILY_INFO = null;
      stopDailyCountdown();
    }
  };
  tick();
  dailyCountdownTimer = setInterval(tick, 1000);
}

async function syncDailyCard() {
  const info = await fetchDailyInfo();
  if (!info?.ok || !$("daily-date")) return;
  $("daily-date").textContent = formatDailyDate(info.date);
  const record = dailyRecord(info.date);
  $("btn-daily-play").textContent = record?.finished
    ? "Погледај данашњи резултат →"
    : record?.started ? "Настави данашњи изазов →" : "Играј данашњи изазов →";
  const streak = dailyStreak();
  const streakEl = $("daily-streak");
  if (Number(streak.current) > 0) {
    streakEl.hidden = false;
    streakEl.textContent = `🔥 Низ: ${streak.current} ${daysWord(streak.current)}`;
  } else {
    streakEl.hidden = true;
  }
  const leader = $("daily-leader");
  const leaderboard = await fetchDailyLeaderboard(info.date);
  const first = leaderboard?.scores?.[0];
  leader.hidden = !first;
  leader.textContent = first
    ? `🏆 Данас води ${first.name} (${Number(first.score)})`
    : "";
}

async function openDailyChallenge() {
  const info = await fetchDailyInfo();
  if (!info?.ok) {
    toast(info?.message || "Дневни изазов тренутно није доступан.");
    return;
  }
  const record = dailyRecord(info.date);
  if (record?.finished) {
    showDailyResult();
    return;
  }
  if (record?.started) {
    // Покушај је већ потрошен: настави започету партију ако још постоји,
    // иначе прикажи екран искоришћеног покушаја.
    if (localStorage.getItem(DAILY_ACTIVE_KEY) === info.date &&
        STATE?.active && !STATE.over && STATE.mode === "ai" && !IS_ONLINE) {
      APP_VIEW = "game";
      navigateRoute("/igra", true);
      return;
    }
    showDailyResult();
    return;
  }
  if (!beginStartBusy()) return;
  try {
    const myName = getPlayerName();
    const res = await api("/api/new-game", {
      preset: info.preset, seed: info.seed, vsAi: true,
      aiDifficulty: info.aiDifficulty,
      playerNames: [myName, info.botName],
      timeControl: "none",
    });
    if (!res.ok) { toast(res.message); return; }
    saveDailyRecord(info.date, {started: true});
    localStorage.setItem(DAILY_ACTIVE_KEY, info.date);
    APP_VIEW = "game";
    closeNewDialog(true);
    closeModal($("dlg-end"), {restoreFocus: false});
    closeModal($("dlg-daily-done"), {restoreFocus: false});
    knownPlayerIndex = null;
    if (leaveOnlineUrlForLocalGame()) return;
    await refreshState(res.state);
    navigateRoute("/igra", true);
  } finally {
    endStartBusy();
  }
}

async function showDailyResult() {
  const info = await fetchDailyInfo();
  if (!info?.ok) {
    toast(info?.message || "Дневни изазов тренутно није доступан.");
    return;
  }
  const record = dailyRecord(info.date) || {};
  const streak = dailyStreak();
  const leaderboard = await fetchDailyLeaderboard(info.date, true);
  rememberDailyPlacement(info.date, leaderboard);
  $("daily-done-title").textContent = record.finished
    ? record.won ? "Победа! 🟩" : record.tie ? "Нерешено 🟨" : "Пораз 🟥"
    : "Данашњи покушај је искоришћен";
  $("daily-done-details").innerHTML =
    (record.finished
      ? `<p class="daily-score">Резултат: <b>${Number(record.score)} : ${Number(record.botScore)}</b> (бот ${escapeHtml(info.botName)})</p>`
      : `<p class="daily-score">Партија је прекинута пре краја. Нови изазов стиже сутра.</p>`) +
    (Number(streak.current) > 0
      ? `<p>🔥 Низ: ${streak.current} ${daysWord(streak.current)}</p>` : "") +
    `<p class="hint">Нови изазов за <b data-daily-countdown>--:--:--</b></p>` +
    `<p class="hint">Дневни изазов #${info.dayNumber} · ${escapeHtml(info.presetLabel)} · бот ${escapeHtml(info.botName)}</p>` +
    renderDailyLeaderboard(leaderboard, record);
  $("btn-daily-share").hidden = !record.finished;
  openModal($("dlg-daily-done"), {
    initialFocus: record.finished ? "btn-daily-share" : "btn-daily-home",
  });
  startDailyCountdown();
}

async function shareDailyResult() {
  const info = await fetchDailyInfo();
  const record = info?.ok ? dailyRecord(info.date) : null;
  if (!record?.finished) return;
  const streak = dailyStreak();
  const emoji = record.won ? "🟩" : record.tie ? "🟨" : "🟥";
  const lines = [
    `РЕЧМЕЧ — Дневни изазов #${info.dayNumber} ${emoji}`,
    `Резултат: ${Number(record.score)} : ${Number(record.botScore)} (бот ${info.botName})`,
  ];
  if (Number(streak.current) > 0) {
    lines.push(`🔥 Низ: ${streak.current} ${daysWord(streak.current)}`);
  }
  if (Number(record.rank) > 0 && Number(record.total) > 0) {
    lines.push(`Пласман: ${Number(record.rank)}/${Number(record.total)}`);
  }
  lines.push("Играј данашњи:");
  shareText(lines.join("\n"),
            shareUrlWithUtm(`${window.location.origin}/dnevni`, "daily"));
}

/* По завршетку дневне партије упиши резултат и продужи низ. */
function maybeRecordDailyFinish() {
  const activeDate = localStorage.getItem(DAILY_ACTIVE_KEY);
  if (!activeDate || IS_ONLINE || STATE.mode !== "ai" || !STATE.over) return null;
  const existing = dailyRecord(activeDate);
  if (existing?.finished) return null;
  const s = STATE.standings || [];
  if (s.length < 2) return null;
  const myName = STATE.players[0].name;
  const myScore = Number((s.find(([n]) => n === myName) || [0, 0])[1]);
  const botScore = Number((s.find(([n]) => n !== myName) || [0, 0])[1]);
  const tie = STATE.winnerIndex == null && s[0][1] === s[1][1];
  const record = {
    started: true, finished: true, score: myScore, botScore,
    bestMoveScore: bestPlayScore(myName),
    won: !tie && s[0][0] === myName, tie,
  };
  saveDailyRecord(activeDate, record);
  updateDailyStreak(activeDate);
  localStorage.removeItem(DAILY_ACTIVE_KEY);
  submitDailyScore(activeDate, record).catch(() => {});
  return record;
}

function endReasonText() {
  if (STATE.endReason === "quick_timeout_forfeit") {
    return "Партија је завршена после трећег истека времена.";
  }
  if (STATE.endReason === "competitive_overtime_forfeit") {
    return "Партија је завршена после 10 минута прекорачења времена.";
  }
  if (STATE.finisher) {
    return `${escapeHtml(STATE.finisher)} је одиграо/ла све своје плочице и изашао/ла из партије.`;
  }
  return "Партија је завршена после 6 узастопних потеза без поена. " +
    "Сваком играчу је одузета вредност неодиграних плочица на сталку.";
}

function endTileHtml(letter) {
  if (letter === "?") return `<span class="end-tile blank" title="бланко"></span>`;
  const pts = CONFIG?.letterPoints?.[letter];
  return `<span class="end-tile">${escapeHtml(letter)}` +
    (pts ? `<i>${pts}</i>` : "") + `</span>`;
}

/* Велика резултатска линија: играчи у распореду табле, победник истакнут. */
function endScorelineHtml(tie, winnerName) {
  const totals = new Map(STATE.standings);
  return `<div class="end-scoreline">` + STATE.players.map((p) => {
    const win = !tie && p.name === winnerName;
    return `<div class="end-side ${win ? "win" : ""}">` +
      `<b>${totals.get(p.name) ?? p.score}</b>` +
      `<span>${win ? `<i class="end-crown" aria-hidden="true">👑</i>` : ""}` +
      `${escapeHtml(p.name)}</span></div>`;
  }).join(`<div class="end-colon" aria-hidden="true">:</div>`) + `</div>`;
}

/* Ток целе партије: сваки потез са поенима и кумулативним скором играча. */
function endMovesHtml() {
  const hist = STATE.history || [];
  if (!hist.length) return "";
  const running = {};
  const items = hist.map((h, i) => {
    let label = "";
    let quiet = false;
    if (h.action === "play") {
      label = (h.words && h.words.length ? h.words : [h.detail]).join(", ");
    } else if (h.action === "exchange") {
      label = `замена (${h.detail} пл.)`; quiet = true;
    } else if (h.action === "pass") {
      label = "прескочен потез"; quiet = true;
    } else if (h.action === "timeout") {
      label = "истекло време"; quiet = true;
    } else if (h.action === "invalid") {
      label = "неважећи потез"; quiet = true;
    } else {
      label = String(h.action); quiet = true;
    }
    const score = Number(h.score) || 0;
    running[h.player] = (running[h.player] || 0) + score;
    return `<li class="${quiet ? "quiet" : ""}">` +
      `<span class="mv-n">${i + 1}</span>` +
      `<span class="mv-p">${escapeHtml(h.player)}</span>` +
      `<span class="mv-w">${escapeHtml(label)}</span>` +
      `<span class="mv-s">${score ? `+${score}` : "·"}</span>` +
      `<span class="mv-t">${running[h.player]}</span></li>`;
  });
  return `<details class="end-moves">` +
    `<summary>Сви потези партије <span class="end-moves-count">${items.length}</span></summary>` +
    `<div class="end-moves-scroll">` +
    `<div class="end-moves-head" aria-hidden="true">` +
    `<span>#</span><span>играч</span><span>потез</span><span>поени</span><span>укупно</span></div>` +
    `<ol aria-label="Сви потези партије, редом">${items.join("")}</ol></div></details>`;
}

/* Рашчламба завршног резултата: потези − плочице + излазак − време = укупно. */
function renderEndBreakdown() {
  const b = STATE.scoreBreakdown;
  if (!Array.isArray(b) || b.length < 2) return "";
  const tie = STATE.winnerIndex == null &&
    STATE.standings[0][1] === STATE.standings[1][1];
  const winnerName = tie ? null : STATE.standings[0][0];
  const showRack = b.some((p) => p.rackPenalty > 0 || p.rackTiles.length);
  const showBonus = b.some((p) => p.leftoverBonus > 0);
  const showTime = b.some((p) => p.timePenalty > 0);
  const cell = (p, html) =>
    `<td class="num ${p.name === winnerName ? "win-col" : ""}">${html}</td>`;
  const dash = (p) => cell(p, `<span class="zero">—</span>`);
  const row = (label, render, cls = "") =>
    `<tr class="${cls}"><th scope="row">${label}</th>` +
    b.map((p) => render(p)).join("") + `</tr>`;
  const head = `<tr><td></td>` + b.map((p) =>
    `<th scope="col" class="${p.name === winnerName ? "win-col" : ""}">` +
    `${p.name === winnerName ? `<span class="end-crown" aria-hidden="true">👑</span>` : ""}` +
    `${escapeHtml(p.name)}</th>`).join("") + `</tr>`;
  const rows = [
    row("Поени из потеза", (p) => cell(p, String(p.movePoints))),
    showRack ? row("Неодигране плочице", (p) =>
      p.rackPenalty > 0 || p.rackTiles.length
        ? cell(p, `<span class="penalty">−${p.rackPenalty}</span>` +
            `<span class="end-tiles">${p.rackTiles.map(endTileHtml).join("")}</span>`)
        : dash(p)) : "",
    showBonus ? row("Бонус за излазак", (p) =>
      p.leftoverBonus > 0
        ? cell(p, `<span class="bonus">+${p.leftoverBonus}</span>`) : dash(p)) : "",
    showTime ? row("Прекорачење времена", (p) =>
      p.timePenalty > 0
        ? cell(p, `<span class="penalty">−${p.timePenalty}</span>`) : dash(p)) : "",
    row("Укупно", (p) => cell(p, `<b>${p.total}</b>`), "total-row"),
  ].join("");
  return `<div class="end-breakdown">` +
    `<table aria-label="Рашчламба завршног резултата">` +
    `<thead>${head}</thead><tbody>${rows}</tbody></table></div>`;
}

function showEnd() {
  const s = STATE.standings;
  const tie = STATE.winnerIndex == null && s[0][1] === s[1][1];
  const isAi = STATE.mode === "ai" && !IS_ONLINE;
  const myOnlineName = IS_ONLINE ? STATE.players[Number(STATE.yourIndex)]?.name : null;
  const perspectiveName = isAi ? STATE.players[0].name : myOnlineName;
  const won = !tie && perspectiveName != null && s[0][0] === perspectiveName;
  const lost = !tie && perspectiveName != null && s[0][0] !== perspectiveName;
  $("end-title").textContent = tie ? "Нерешено"
    : won ? "Победа!" : lost ? "Пораз" : "Крај партије";
  const winnerName = tie ? null : s[0][0];
  const best = STATE.bestWord;
  const breakdown = renderEndBreakdown();
  $("end-details").innerHTML =
    endScorelineHtml(tie, winnerName) +
    (best
      ? `<p class="end-best">Најјача реч партије: <b>${escapeHtml(best.word)}</b>` +
        ` (${best.score} поена) — ${escapeHtml(best.player)}</p>`
      : "") +
    (breakdown
      ? `<span class="end-section-kicker">КАКО ЈЕ НАСТАО РЕЗУЛТАТ</span>` + breakdown
      : "") +
    endMovesHtml() +
    `<p class="hint end-reason">${endReasonText()}</p>`;
  const freshDaily = maybeRecordDailyFinish();
  if (freshDaily) lastDailyEndRecord = freshDaily;
  const dailyRec = freshDaily || (currentEndIsDaily ? lastDailyEndRecord : null);
  currentEndIsDaily = Boolean(dailyRec);
  if (dailyRec) {
    const streak = dailyStreak();
    $("end-details").innerHTML +=
      `<div class="daily-end"><b>📅 Дневни изазов${DAILY_INFO ? ` #${DAILY_INFO.dayNumber}` : ""}</b>` +
      (Number(streak.current) > 0
        ? `<span>🔥 Низ: ${streak.current} ${daysWord(streak.current)}</span>` : "") +
      `<span>Нови изазов за <b data-daily-countdown>--:--:--</b></span></div>` +
      `<div id="daily-end-leaderboard"></div>`;
    startDailyCountdown();
    fetchDailyLeaderboard(DAILY_INFO?.date || localStorage.getItem(DAILY_ACTIVE_KEY), true)
      .then((leaderboard) => {
        rememberDailyPlacement(leaderboard?.day, leaderboard);
        const target = $("daily-end-leaderboard");
        if (target) target.innerHTML = renderDailyLeaderboard(leaderboard, dailyRec);
      }).catch(() => {});
    syncDailyCard();
  }
  $("btn-again").textContent = currentEndIsDaily ? "На почетну"
    : IS_ONLINE ? "Нова партија" : "Играј поново";
  $("btn-challenge-friend").hidden = currentEndIsDaily;
  $("btn-rematch").hidden = !IS_ONLINE || Boolean(STATE.rematch) || currentEndIsDaily;
  renderRematchOffer();
  openModal($("dlg-end"), {
    initialFocus: "btn-again",
    closeOnEscape: true,
  });
}

/* Одложено приказивање резултата: кратак банер, па модал — да се последњи
   потез и табла стигну видети. Одмах при повратку у већ завршену партију. */
function revealEnd(delayed) {
  clearTimeout(endRevealTimer);
  if (!delayed) { showEnd(); return; }
  const banner = $("end-banner");
  banner.hidden = false;
  banner.classList.remove("show");
  requestAnimationFrame(() => banner.classList.add("show"));
  endRevealTimer = setTimeout(() => {
    banner.hidden = true;
    banner.classList.remove("show");
    if (STATE?.over) showEnd();
  }, 1700);
}

function closeEndToBoard() {
  clearTimeout(endRevealTimer);
  closeModal($("dlg-end"), {restoreFocus: false});
  $("btn-show-result")?.focus({preventScroll: true});
}

/* „Играј поново” — иста подешавања, без одласка на почетни екран. */
async function playAgainSameSettings() {
  if (currentEndIsDaily) {
    closeModal($("dlg-end"), {restoreFocus: false});
    stopDailyCountdown();
    navigateRoute("/");
    return;
  }
  if (IS_ONLINE) {
    closeModal($("dlg-end"), {restoreFocus: false});
    navigateRoute("/igraj");
    return;
  }
  if (!beginStartBusy()) return;
  try {
    const names = STATE.players.map((p) => p.name);
    const body = {
      preset: STATE.preset || "klasik",
      playerNames: names,
      timeControl: STATE.timeControl || "none",
    };
    if (STATE.mode === "ai") {
      body.vsAi = true;
      body.aiDifficulty = STATE.aiDifficulty;
    }
    const res = await api("/api/new-game", body);
    if (!res.ok) { toast(res.message); return; }
    APP_VIEW = "game";
    closeModal($("dlg-end"), {restoreFocus: false});
    knownPlayerIndex = null;
    await refreshState(res.state);
  } finally {
    endStartBusy();
  }
}

/* --------------------------------------------------------------- start */
async function newGame() {
  if (!beginStartBusy()) return;
  try {
    const preset = document.querySelector('input[name="preset"]:checked').value;
    const names = [getPlayerName(), $("name2").value];
    const res = await api("/api/new-game", {
      preset, playerNames: names, timeControl: selectedTimeControl(),
    });
    if (!res.ok) { toast(res.message); return; }
    APP_VIEW = "game";
    closeNewDialog(true);
    hideStartScreen();
    closeModal($("dlg-end"), {restoreFocus: false});
    knownPlayerIndex = null;
    if (leaveOnlineUrlForLocalGame()) return;
    await refreshState(res.state);
  } finally {
    endStartBusy();
  }
}

async function newAiGame() {
  if (!beginStartBusy()) return;
  try {
    const preset = document.querySelector('input[name="preset"]:checked').value;
    const aiDifficulty = selectedAiDifficulty();
    const botName = CONFIG.aiDifficulties?.[aiDifficulty]?.name || "AI";
    const names = [getPlayerName(), botName];
    const res = await api("/api/new-game", {
      preset, playerNames: names, vsAi: true, aiDifficulty,
      timeControl: selectedTimeControl(),
    });
    if (!res.ok) { toast(res.message); return; }
    APP_VIEW = "game";
    closeNewDialog(true);
    hideStartScreen();
    closeModal($("dlg-end"), {restoreFocus: false});
    knownPlayerIndex = null;
    if (leaveOnlineUrlForLocalGame()) return;
    await refreshState(res.state);
  } finally {
    endStartBusy();
  }
}

async function newOnlineGame() {
  if (!beginStartBusy()) return;
  try {
    const preset = document.querySelector('input[name="preset"]:checked').value;
    const myName = getPlayerName();
    const names = [myName, $("name2").value];
    const createKey = $("online-key") ? $("online-key").value : "";
    const res = await api("/api/online/new-game", {
      preset, playerNames: names, createKey,
      timeControl: selectedTimeControl(),
      playerIds: [getPlayerId(), ""],
      displayNames: [myName, names[1]],
    });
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
    const inviteNames = names.map((name, i) => String(name || "").trim() || `Играч ${i + 1}`);
    box.innerHTML = `<div class="share-success"><span aria-hidden="true">✓</span><div><b>Партија је спремна</b><small>Сваки играч улази преко свог приватног линка.</small></div></div>` +
      res.playerLinks.map((item, i) => {
        const isCreator = i === 0;
        const label = `${inviteNames[i]} — ${isCreator ? "твој линк" : "пошаљи овај линк"}`;
        const action = isCreator ? "Копирај свој линк" : "Копирај за слање";
        return `<div class="share-row"><span>${escapeHtml(label)}</span>` +
        `<a href="${escapeHtml(item.url)}">${escapeHtml(item.url)}</a>` +
        `<button type="button" data-copy="${escapeHtml(item.url)}" data-player-index="${i}">${action}</button></div>`;
      }).join("") +
      `<p class="share-private-note">Приватно: сваки линк даје приступ само једном месту у партији.</p>`;
    box.querySelectorAll("button[data-copy]").forEach((btn) => {
      btn.addEventListener("click", () => copyText(
        btn.dataset.copy,
        btn.dataset.playerIndex === "0"
          ? "Твој приватни линк је копиран."
          : "Линк за слање је копиран.",
      ));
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
    box.innerHTML = "<b>Активне онлајн партије</b><p>Нема активних онлајн партија.</p>";
    return;
  }
  box.innerHTML = `<b>Активне онлајн партије</b>` + games.map((game) => {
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
      `<strong>${escapeHtml(game.players.map((player) => player.name).join(" против "))}</strong>` +
      `<span>${escapeHtml(game.presetLabel || game.preset)} · ${escapeHtml(game.timeControlLabel || "Без сата")}</span>` +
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
  box.innerHTML = "<b>Активне онлајн партије</b><p>Учитавање...</p>";
  const res = await fetch("/api/online/admin/games", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({createKey}),
  }).then((r) => r.json());
  if (!res.ok) {
    toast(res.message);
    if (res.code === "CREATE_FORBIDDEN" && $("online-key")) $("online-key").focus();
    box.innerHTML = "<b>Активне онлајн партије</b><p>Унеси исправан бета код.</p>";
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
    return profileEmpty("Нема активних партија", "Када направиш или отвориш онлајн партију, појавиће се овде.");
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
      `<div><span class="profile-pill">${status}</span><h3>${escapeHtml(me.name || "Ти")} против ${escapeHtml(opponent.name || "Противник")}</h3>` +
      `<p>${score}</p><small>${escapeHtml(game.timeControlLabel || "Без сата")} · ${escapeHtml(last)}${game.updatedAt ? " · " + escapeHtml(formatProfileTime(game.updatedAt)) : ""}</small></div>` +
      `<a class="profile-continue" href="${escapeHtml(currentOnlineUrl(game.gameId, local.token || ""))}">Настави</a>` +
      `</article>`;
  }).join("");
}

const historyShareGames = new Map();

/* Дељење из историје: исти спойлер-фри формат као на екрану краја. */
function shareHistoryGame(game) {
  const s = game.standings || [];
  if (s.length < 2) return;
  const tie = game.result === "tie" || (s[0][1] === s[1][1] && !game.winnerName);
  const emoji = game.result === "win" ? "🟩" : game.result === "loss" ? "🟥" : "🟨";
  const bestScore = Number(game.bestMoveScore) > 0
    ? Number(game.bestMoveScore)
    : game.bestWord && (tie || game.bestWord.player === game.winnerName)
      ? Number(game.bestWord.score) : 0;
  const lines = [`РЕЧМЕЧ ${emoji}`,
                 `${s[0][0]} ${s[0][1]} : ${s[1][1]} ${s[1][0]}`];
  if (bestScore > 0) lines.push(`Најбоља реч: ${bestScore} поена`);
  shareText(lines.join("\n"), shareUrlWithUtm(`${window.location.origin}/`, "result"));
}

function renderHistoryGames(games) {
  historyShareGames.clear();
  games.forEach((game) => historyShareGames.set(String(game.gameId), game));
  if (!games.length) {
    return profileEmpty("Историја је празна", "Завршене онлајн партије ће овде добити свој кратак преглед.");
  }
  return games.map((game) => {
    const timeVictory = ["quick_timeout_forfeit", "competitive_overtime_forfeit"].includes(game.endReason);
    const resultLabel = game.result === "win" ? (timeVictory ? "Победа на време" : "Победа") : game.result === "loss" ? "Пораз" : "Нерешено";
    const score = game.standings.map(([name, sc]) => `${escapeHtml(name)} ${sc}`).join(" · ");
    const best = game.bestWord
      ? `<span class="profile-badge">Најјача реч: ${escapeHtml(game.bestWord.word)} +${game.bestWord.score}</span>`
      : "";
    const bingo = game.bingoCount ? `<span class="profile-badge">БИНГО ×${game.bingoCount}</span>` : "";
    return `<article class="profile-game history-${game.result}">` +
      `<div><span class="profile-pill">${resultLabel}</span><h3>${score}</h3>` +
      `<p>${escapeHtml(game.presetLabel)} · ${escapeHtml(game.timeControlLabel || "Без сата")} · ${game.moveCount} потеза${timeVictory ? "" : ` · разлика ${game.scoreMargin}`}</p>` +
      `<div class="profile-badges">${best}${bingo}</div>` +
      `<small>${escapeHtml(formatProfileTime(game.completedAt))}</small></div>` +
      `<button type="button" class="profile-share" data-share-history="${escapeHtml(String(game.gameId))}">Подели резултат</button>` +
      `</article>`;
  }).join("");
}

function recordList(title, items, formatter, note = "") {
  items = (items || []).filter((item) => {
    if (Object.prototype.hasOwnProperty.call(item, "score")) return Number(item.score) > 0;
    if (Object.prototype.hasOwnProperty.call(item, "wins")) return Number(item.wins) > 0;
    if (Object.prototype.hasOwnProperty.call(item, "winRate")) return Number(item.winRate) > 0;
    if (Object.prototype.hasOwnProperty.call(item, "bingos")) return Number(item.bingos) > 0;
    if (Object.prototype.hasOwnProperty.call(item, "margin")) return Number(item.margin) > 0;
    return true;
  }).slice(0, 5);
  if (!items.length) return "";
  const body = items.map((item, i) =>
    `<li><span>${i + 1}</span>${formatter(item)}</li>`).join("");
  return `<section class="record-card"><h3>${escapeHtml(title)}` +
    (note ? `<small>${escapeHtml(note)}</small>` : "") + `</h3><ol>${body}</ol></section>`;
}

/* Лични рекорди из историје завршених онлајн партија. */
function renderMyRecords(games) {
  const head = `<div class="page-section-heading records-heading"><span>МОЈ УЧИНАК</span></div>`;
  if (!games.length) {
    return head + profileEmpty("Још нема завршених партија",
      "Кад завршиш прву онлајн партију, овде стижу твоји лични рекорди.");
  }
  const wins = games.filter((g) => g.result === "win");
  const ties = games.filter((g) => g.result === "tie");
  const winRate = Math.round((wins.length / games.length) * 100);
  const myBestScore = Math.max(0, ...wins.map((g) => Number(g.standings?.[0]?.[1]) || 0));
  const bestMargin = Math.max(0, ...wins.map((g) => Number(g.scoreMargin) || 0));
  const bestMove = Math.max(0, ...games.map((g) => Number(g.bestMoveScore) || 0));
  const stat = (value, label) =>
    `<div class="stat-tile"><b>${value}</b><span>${label}</span></div>`;
  return head + `<div class="stats-strip">` +
    stat(games.length, gamesWord(games.length)) +
    stat(wins.length, winsWord(wins.length)) +
    stat(`${winRate}%`, "победа") +
    (myBestScore > 0 ? stat(myBestScore, "најјача партија") : "") +
    (bestMargin > 0 ? stat(`+${bestMargin}`, "највећа разлика") : "") +
    (bestMove > 0 ? stat(bestMove, "најјачи потез") : "") +
    (ties.length ? stat(ties.length, "нерешено") : "") +
    `</div>`;
}

function gamesWord(n) {
  const mod10 = n % 10, mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return "партија";
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return "партије";
  return "партија";
}

function winsWord(n) {
  const mod10 = n % 10, mod100 = n % 100;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return "победе";
  return "победа";
}

function renderLeaderboard(records) {
  records = records || {};
  const cards =
    recordList("Највише поена у партији", records.highestScore || [],
      (r) => `<strong>${escapeHtml(r.name)}</strong><b>${r.score} <i>поена</i></b>`) +
    recordList("Најјача реч", records.bestWord || [],
      (r) => `<strong>${escapeHtml(r.word || "")}</strong><small>${escapeHtml(r.name)} · ${r.score} поена</small>`) +
    recordList("Највише победа", records.mostWins || [],
      (r) => `<strong>${escapeHtml(r.name)}</strong><b>${r.wins} <i>${winsWord(r.wins)}</i></b>`) +
    recordList("Проценат победа", records.bestWinRate || [],
      (r) => `<strong>${escapeHtml(r.name)}</strong><b>${Math.round((r.winRate || 0) * 100)}% <i>(${r.wins}/${r.games})</i></b>`,
      "мин. 2 партије") +
    recordList("БИНГО мајстори", records.mostBingos || [],
      (r) => `<strong>${escapeHtml(r.name)}</strong><b>${r.bingos} <i>бинго</i></b>`) +
    recordList("Највећа разлика", records.biggestMargin || [],
      (r) => `<strong>${escapeHtml(r.winner || "Нерешено")}</strong><b>+${r.margin} <i>поена</i></b>`);
  const head = `<div class="page-section-heading records-heading"><span>ГЛОБАЛНА ТАБЕЛА</span></div>`;
  if (!cards) {
    return head + profileEmpty("Табела је још празна",
      "Први завршени онлајн мечеви пуне глобалне рекорде.");
  }
  return head + `<div class="records-grid">${cards}</div>`;
}

async function loadPlayerActiveGames(playerId, displayName) {
  const response = await api("/api/player/active-games", {
    playerId,
    playerAuth: getPlayerAuth(),
    displayName,
    games: knownOnlineGames().map((game) => ({
      gameId: game.gameId, token: game.token,
    })),
  });
  rememberPlayerAuth(response);
  return response;
}

async function playerHistory(playerId, displayName) {
  if (!getPlayerAuth()) await loadPlayerActiveGames(playerId, displayName);
  return api("/api/player/history", {
    playerId, playerAuth: getPlayerAuth(),
  });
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
    const res = await loadPlayerActiveGames(playerId, displayName);
    content.innerHTML = renderActiveGames(res.activeGames || []);
  } else if (profileTab === "history") {
    const res = await playerHistory(playerId, displayName);
    content.innerHTML = renderHistoryGames(res.games || []);
  } else {
    content.innerHTML = await profileMarkupForTab("records");
  }
}

async function profileMarkupForTab(tab) {
  const playerId = getPlayerId();
  const displayName = getPlayerName();
  if (tab === "active") {
    const res = await loadPlayerActiveGames(playerId, displayName);
    return renderActiveGames(res.activeGames || []);
  }
  if (tab === "history") {
    const res = await playerHistory(playerId, displayName);
    return renderHistoryGames(res.games || []);
  }
  const [mine, global] = await Promise.all([
    playerHistory(playerId, displayName).catch(() => null),
    fetch("/api/leaderboard").then((response) => response.json()).catch(() => null),
  ]);
  return renderMyRecords(mine?.games || []) +
    renderLeaderboard(global?.records || {});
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
  renderIdentityChips();
  $("profile-id-note").textContent = "Локални профил без налога";
  const card = $("dlg-profile").querySelector(".profile-card");
  if (card) card.scrollTop = 0;
  openModal($("dlg-profile"), {
    initialFocus: "profile-close",
    onEscape: closeProfileDialog,
  });
  loadProfileTab(tab).catch(() => {
    $("profile-content").innerHTML = profileEmpty("Није успело учитавање", "Пробај поново за који тренутак.");
  });
}

function closeProfileDialog() {
  closeModal($("dlg-profile"));
}

async function init() {
  CONFIG = await api("/api/config");
  syncPublicConfigLinks();
  const initialName = getPlayerName();
  setPlayerName(initialName);
  syncAiDifficultyChoices();
  buildBoard();
  document.addEventListener("keydown", handleModalKeydown, true);
  document.addEventListener("focusin", keepModalFocus, true);
  $("rack").addEventListener("keydown", onRackKeyDown);
  $("rack").addEventListener("focusin", (event) => {
    const option = event.target.closest('[role="option"]');
    if (option && option.parentElement === $("rack")) {
      rackFocusIndex = Number(option.dataset.rackIndex);
    }
  });
  $("online-key-wrap").hidden = true;
  $("btn-online-admin").hidden = true;
  syncSoundButton();
  ["pointerdown", "keydown"].forEach((eventName) => {
    window.addEventListener(eventName, unlockAudio, {once: true, passive: true});
  });
  $("btn-sound").addEventListener("click", toggleSound);
  $("btn-fullscreen").addEventListener("click", toggleFullscreen);
  $("skip-link").addEventListener("click", focusSkipTarget);
  document.addEventListener("fullscreenchange", syncFullscreenButton);
  const fullscreenQuery = window.matchMedia(DESKTOP_FULLSCREEN_QUERY);
  if (fullscreenQuery.addEventListener) fullscreenQuery.addEventListener("change", syncFullscreenButton);
  else if (fullscreenQuery.addListener) fullscreenQuery.addListener(syncFullscreenButton);
  syncFullscreenButton();
  document.addEventListener("visibilitychange", () => {
    syncTurnAlertLoop();
    wakeOnlinePolling();
    if (!document.hidden && STATE?.clock) refreshState().catch(() => {});
  });
  window.addEventListener("focus", () => {
    syncTurnAlertLoop();
    wakeOnlinePolling();
    if (STATE?.clock) refreshState().catch(() => {});
  });
  window.addEventListener("blur", syncTurnAlertLoop);
  window.addEventListener("online", wakeOnlinePolling);
  window.addEventListener("pagehide", () => {
    if (pollTimer) clearTimeout(pollTimer);
    pollTimer = null;
    stopClockTicker();
  });
  $("btn-brand-home").addEventListener("click", () => navigateRoute("/"));
  $("btn-deleted-home").addEventListener("click", () => {
    closeModal($("dlg-deleted"), {restoreFocus: false});
    showStartScreen();
    requestAnimationFrame(() => document.querySelector(".hero-play")?.focus());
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
  document.addEventListener("click", (event) => {
    const editButton = event.target.closest("[data-identity-edit]");
    if (editButton) openNicknameDialog(renderIdentityChips);
  });
  $("btn-rules-from-new").addEventListener("click", openRules);
  $("rules-close").addEventListener("click", closeRules);
  $("rules-ok").addEventListener("click", closeRules);
  $("dlg-rules").addEventListener("click", (e) => {
    if (e.target === $("dlg-rules")) closeRules();
  });
  $("blank-cancel").addEventListener("click", cancelBlankPicker);
  $("dlg-blank").addEventListener("click", (e) => {
    if (e.target === $("dlg-blank")) cancelBlankPicker();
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
  $("btn-again").addEventListener("click", playAgainSameSettings);
  $("btn-end-close").addEventListener("click", closeEndToBoard);
  $("btn-end-board").addEventListener("click", closeEndToBoard);
  $("btn-change-setup").addEventListener("click", () => {
    closeModal($("dlg-end"), {restoreFocus: false});
    stopDailyCountdown();
    navigateRoute("/igraj");
  });
  $("btn-show-result").addEventListener("click", () => {
    if (STATE?.over) showEnd();
  });
  $("dlg-end").addEventListener("click", (e) => {
    if (e.target === $("dlg-end")) closeEndToBoard();
  });
  $("btn-share-result").addEventListener("click", shareResultFromEnd);
  $("btn-challenge-friend").addEventListener("click", challengeFriendFromEnd);
  $("btn-rematch").addEventListener("click", rematchFromEnd);
  $("btn-accept-play").addEventListener("click", acceptChallenge);
  $("accept-name").addEventListener("keydown", (e) => {
    if (e.key === "Enter") acceptChallenge();
  });
  $("btn-make-challenge").addEventListener("click", () => {
    window.location.href = "/igraj";
  });
  $("btn-enter-anyway").addEventListener("click", () => {
    closeModal($("dlg-challenge-taken"), {restoreFocus: false});
    syncClockDialog();
  });
  $("btn-daily-play").addEventListener("click", openDailyChallenge);
  $("btn-daily-share").addEventListener("click", shareDailyResult);
  $("btn-daily-home").addEventListener("click", () => {
    closeModal($("dlg-daily-done"), {restoreFocus: false});
    stopDailyCountdown();
    navigateRoute("/");
  });
  document.addEventListener("click", (event) => {
    const btn = event.target.closest("[data-share-history]");
    if (!btn) return;
    const game = historyShareGames.get(btn.dataset.shareHistory);
    if (game) shareHistoryGame(game);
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
      syncCompetitiveTimeCopy();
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
  if (window.ResizeObserver) {
    // порука о потезу стоји изнад закаченог сталка, па јој треба његова висина
    const rackArea = $("rack-area");
    new ResizeObserver(() => {
      document.body.style.setProperty("--rack-dock-height", `${rackArea.offsetHeight}px`);
    }).observe(rackArea);
  }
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
  $("btn-clock-ready").addEventListener("click", readyClock);
  $("btn-ready").addEventListener("click", async () => {
    if (STATE?.clock?.phase === "handover" && !(await readyClock())) return;
    closeModal($("dlg-handover"), {restoreFocus: false});
    $("main").style.visibility = "visible";
    requestAnimationFrame(() => setBoardFocus(boardFocusIndex, true));
  });
  STATE = await api("/api/state");
  syncClockState();
  const wasKnownOnlineGame = IS_ONLINE &&
    knownOnlineGames().some((g) => g.gameId === ONLINE_GAME);
  if (STATE.active) {
    if (IS_ONLINE) {
      lastRevision = STATE.revision;
      lastCanAct = STATE.canAct;
      const player = STATE.players[STATE.yourIndex] || {};
      rememberOnlineGame({
        gameId: ONLINE_GAME,
        token: ONLINE_TOKEN,
        playerIndex: STATE.yourIndex,
        playerName: player.name || getPlayerName(),
      });
      api("/api/player/active-games", {
        playerId: getPlayerId(),
        playerAuth: getPlayerAuth(),
        displayName: getPlayerName(),
        games: [{gameId: ONLINE_GAME, token: ONLINE_TOKEN}],
      }).then(rememberPlayerAuth).catch(() => {});
    }
    knownPlayerIndex = STATE.currentIndex;
    rackOrder = [...STATE.rack];
    if (IS_ONLINE) {
      showGameView();
      closeNewDialog(true);
      renderAll();
      syncClockDialog();
      if (STATE.over) showEnd();
      startOnlinePolling();
      if (STATE.canAct) startTurnAlertLoop();
      if (!wasKnownOnlineGame && Number(STATE.yourIndex) === 1) {
        if (STATE.over || STATE.yourSeatClaimed) showChallengeTaken();
        else showAcceptChallenge();
      }
    } else {
      stopTurnAlertLoop();
      applyRoute();  // /igra грана сада сама рендерује
      syncClockDialog();
      if (APP_VIEW === "game" && STATE.over) showEnd();
    }
  } else {
    stopTurnAlertLoop();
    applyRoute();
  }
  renderBotCards($("landing-bot-grid"));
}
init();
