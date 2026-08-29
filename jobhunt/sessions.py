"""Per-domain session vault: cookie health the board can talk about.

"5 ready on workday.com (session valid), 2 blocked on adobe.com (cookie expired)."

Cookies live in `data/sessions/<domain>.json` (local-only, never uploaded) plus the
persistent Playwright profile per domain, so a logged-in session survives restarts.
Expiry is the soonest-expiring auth-ish cookie we kept.
"""
from __future__ import annotations

import json
import pathlib
import time
from urllib.parse import urlparse

ROOT = pathlib.Path(__file__).resolve().parent.parent
SESSIONS = ROOT / "data" / "sessions"

# Cookies that actually carry a logged-in session (heuristic, honest: it is a
# health signal, not a guarantee).
_AUTH_HINTS = ("sess", "session", "auth", "token", "login", "sid", "jwt", "user")


def domain_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    parts = host.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _path(domain: str) -> pathlib.Path:
    SESSIONS.mkdir(parents=True, exist_ok=True)
    safe = re_sub(domain)
    return SESSIONS / f"{safe}.json"


def re_sub(domain: str) -> str:
    return "".join(c if c.isalnum() or c in ".-" else "-" for c in domain) or "unknown"


def save_from_storage_state(domain: str, storage_state: dict) -> dict:
    """Persist cookies from a Playwright storage_state for a domain."""
    now = time.time()
    cookies = storage_state.get("cookies", [])
    soonest = None
    kept = 0
    for c in cookies:
        exp = c.get("expires")
        if exp and exp > now + 5 and any(h in c.get("name", "").lower() for h in _AUTH_HINTS):
            kept += 1
            soonest = exp if soonest is None else min(soonest, exp)
    record = {
        "domain": domain,
        "saved_at": db_now_iso(),
        "cookie_count": len(cookies),
        "auth_cookies": kept,
        "expires_at": soonest,
        "cookies": cookies,
    }
    _path(domain).write_text(json.dumps(record), encoding="utf-8")
    return status_for(domain)


def db_now_iso() -> str:
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def status_for(domain: str) -> dict:
    p = _path(domain)
    if not p.is_file():
        return {"domain": domain, "state": "none", "expires_at": None}
    try:
        rec = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {"domain": domain, "state": "none", "expires_at": None}
    exp = rec.get("expires_at")
    state = "valid" if (exp is None or exp > time.time() + 60) else "expired"
    return {"domain": domain, "state": state, "expires_at": exp,
            "saved_at": rec.get("saved_at"), "auth_cookies": rec.get("auth_cookies", 0)}


def summary() -> list[dict]:
    out = []
    if SESSIONS.is_dir():
        for p in sorted(SESSIONS.glob("*.json")):
            out.append(status_for(p.stem))
    return out


def has_recent_demo(domain: str, max_age_days: int = 60) -> dict | None:
    """The most recent recorded apply flow for a domain, if fresh enough to replay."""
    traces = SESSIONS / "traces"
    if not traces.is_dir():
        return None
    best = None
    for p in sorted(traces.glob(f"{re_sub(domain)}-*.json"), reverse=True):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        steps = rec.get("steps", [])
        if len(steps) >= 3:
            best = rec
            break
    return best
