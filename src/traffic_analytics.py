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
ANALYTICS_RANGES = (7, 30, 90)
PUBLIC_ANALYTICS_ROUTES = frozenset(
    ("/", "/igraj", "/botovi", "/pravila", "/partije", "/igra")
)

_BOT_PATTERN = re.compile(
    r"bot|crawler|spider|slurp|preview|facebookexternalhit|headless|lighthouse|"
    r"uptimerobot|monitoring|pingdom|curl|wget",
    re.IGNORECASE,
)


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


def clean_range_days(value):
    try:
        days = int(value)
    except (TypeError, ValueError):
        days = 30
    if days not in ANALYTICS_RANGES:
        raise ValueError("analytics range must be 7, 30 or 90 days")
    return days
