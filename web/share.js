"use strict";

/* Дељење садржаја: Web Share API на мобилном, clipboard fallback на десктопу.
   Учитава се пре app.js; ослања се на toast() из app.js тек у тренутку позива. */

function shareUrlWithUtm(url, medium) {
  try {
    const parsed = new URL(url, window.location.origin);
    parsed.searchParams.set("utm_source", "share");
    parsed.searchParams.set("utm_medium", medium);
    return parsed.toString();
  } catch {
    return url;
  }
}

async function shareText(text, url) {
  if (navigator.share) {
    try {
      await navigator.share(url ? {text, url} : {text});
      return "shared";
    } catch (err) {
      if (err && err.name === "AbortError") return "failed";
    }
  }
  try {
    await navigator.clipboard.writeText(url ? `${text}\n${url}` : text);
    toast("Копирано ✓", false);
    return "copied";
  } catch {
    toast("Дељење није успело; текст можеш ручно да копираш.");
    return "failed";
  }
}
