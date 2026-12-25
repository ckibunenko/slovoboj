# -*- coding: utf-8 -*-
"""Privacy-preserving helpers for daily traffic analytics.

The module deliberately has no persistence or HTTP concerns.  It only
normalizes public routes, computes the Belgrade calendar day and derives a
daily, non-reversible visitor identifier without retaining its inputs.
"""
from datetime import date, datetime, timedelta
import hashlib
import hmac
import re
from zoneinfo import ZoneInfo


ANALYTICS_TIMEZONE = ZoneInfo("Europe/Belgrade")
ANALYTICS_RETENTION_DAYS = 35
ANALYTICS_RANGES = (7, 30, 90, 365)
PUBLIC_ANALYTICS_ROUTES = frozenset(
    ("/", "/igraj", "/botovi", "/pravila", "/partije", "/igra")
)

_BOT_PATTERN = re.compile(
    r"bot|crawler|spider|slurp|preview|facebookexternalhit|headless|lighthouse|"
    r"uptimerobot|monitoring|pingdom|curl|wget|"
    # automatizovani pregledači, merači brzine i HTTP biblioteke
    r"phantomjs|puppeteer|playwright|selenium|webdriver|cypress|prerender|"
    r"pagespeed|gtmetrix|statuscake|site24x7|datadog|newrelic|"
    r"google-inspectiontool|googleother|python-requests|"
    r"go-http-client|okhttp|node-fetch|axios|scrapy|httpclient|libwww",
    re.IGNORECASE,
)
_SAFE_LOCATION_PATTERN = re.compile(r"[^\w\s.'’\-/()]", re.UNICODE)


def belgrade_day(now_timestamp=None):
    """Return an ISO calendar date in Europe/Belgrade."""
    if now_timestamp is None:
        current = datetime.now(tz=ANALYTICS_TIMEZONE)
    else:
        current = datetime.fromtimestamp(float(now_timestamp), tz=ANALYTICS_TIMEZONE)
    return current.date().isoformat()


def retention_cutoff(day, retention_days=ANALYTICS_RETENTION_DAYS):
    """Oldest visitor-hash day to retain (inclusive)."""
    current = date.fromisoformat(str(day))
    return (current - timedelta(days=int(retention_days) - 1)).isoformat()


def normalize_public_route(value):
    """Return a tracked route or ``None`` for private/unknown surfaces."""
    route = str(value or "").split("?", 1)[0].split("#", 1)[0]
    if route != "/":
        route = route.rstrip("/")
    return route if route in PUBLIC_ANALYTICS_ROUTES else None


def is_probable_bot(user_agent):
    user_agent = str(user_agent or "").strip()
    return not user_agent or bool(_BOT_PATTERN.search(user_agent[:500]))


def daily_visitor_hash(salt, day, address, user_agent):
    """Derive a daily HMAC; raw address and user-agent are never persisted."""
    secret = str(salt or "").encode("utf-8")
    if not secret:
        raise ValueError("analytics salt is required")
    message = "\0".join((
        str(day),
        str(address or "")[:80],
        str(user_agent or "")[:500],
    )).encode("utf-8")
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def stable_visitor_hash(salt, visitor_id):
    """Return a stable pseudonymous key without persisting the cookie value."""
    secret = str(salt or "").encode("utf-8")
    visitor_id = str(visitor_id or "")
    if not secret or not visitor_id:
        raise ValueError("analytics salt and visitor id are required")
    return hmac.new(
        secret, ("visitor\0" + visitor_id).encode("utf-8"),
        hashlib.sha256).hexdigest()


def daily_hash_for_visitor(salt, day, visitor_key):
    """Rotate a stable pseudonymous visitor key at the local day boundary."""
    secret = str(salt or "").encode("utf-8")
    visitor_key = str(visitor_key or "")
    if not secret or not visitor_key:
        raise ValueError("analytics salt and visitor key are required")
    return hmac.new(
        secret, ("day\0" + str(day) + "\0" + visitor_key).encode("utf-8"),
        hashlib.sha256).hexdigest()


def network_visitor_hash(salt, address):
    """Return a non-reversible key used only for admin network exclusions."""
    secret = str(salt or "").encode("utf-8")
    address = str(address or "")
    if not secret or not address:
        raise ValueError("analytics salt and address are required")
    return hmac.new(
        secret, ("network\0" + address).encode("utf-8"),
        hashlib.sha256).hexdigest()


def visitor_label(visitor_key):
    """Short admin-facing pseudonym; never exposes the full stable key."""
    value = str(visitor_key or "").upper()
    return "V-" + (value[:8] if value else "UNKNOWN")


def _clean_location(value, limit=80):
    value = " ".join(str(value or "").strip().split())[:limit]
    return _SAFE_LOCATION_PATTERN.sub("", value)


def visitor_location(headers, trusted=False):
    """Read coarse Cloudflare location headers when the proxy is trusted.

    Exact coordinates, postal codes and the source IP are deliberately omitted.
    """
    if not trusted:
        return {"countryCode": "", "region": "", "city": ""}
    country = str(headers.get("CF-IPCountry") or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{2}", country):
        country = ""
    return {
        "countryCode": country,
        "region": _clean_location(headers.get("CF-Region")),
        "city": _clean_location(headers.get("CF-IPCity")),
    }


def visitor_client(user_agent):
    """Return coarse device/browser labels without storing the raw UA string."""
    ua = str(user_agent or "")[:500]
    lower = ua.lower()
    if "ipad" in lower or "tablet" in lower:
        device = "tablet"
    elif any(token in lower for token in ("mobile", "android", "iphone")):
        device = "mobile"
    else:
        device = "desktop"
    if "edg/" in lower or "edgios/" in lower:
        browser = "edge"
    elif "opr/" in lower or "opera" in lower:
        browser = "opera"
    elif "firefox/" in lower or "fxios/" in lower:
        browser = "firefox"
    elif "chrome/" in lower or "crios/" in lower:
        browser = "chrome"
    elif "safari/" in lower:
        browser = "safari"
    else:
        browser = "other"
    return {"deviceType": device, "browserFamily": browser}


def clean_range_days(value):
    try:
        days = int(value)
    except (TypeError, ValueError):
        days = 30
    if days not in ANALYTICS_RANGES:
        raise ValueError("analytics range must be 7, 30, 90 or 365 days")
    return days
