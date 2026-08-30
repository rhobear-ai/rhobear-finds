"""Credits: the meter and the gate for HOSTED model usage. BYO keys are never metered.

The owner's model:
  - the framework is MIT and free,
  - a user with their own LLM key pays nothing and is never gated,
  - a user without a key buys credit packs from us ($5 up) and pipes OUR LLM;
    the meter runs the balance down until it's empty or they find a job,
  - the app tells them what the search cost them.

Ledger is append-only (`credit_ledger`); balance is derived. Redemption codes
are issued locally with `python -m jobhunt.credits issue --credits 50000`
(the SaaS relay replaces this when the hosted service exists).
"""
from __future__ import annotations

import os
import secrets

import yaml

from . import db

from .paths import ROOT
CONFIG = ROOT / "config" / "credits.yaml"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS credit_ledger (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  kind TEXT NOT NULL,             -- grant|redeem|usage
  credits INTEGER NOT NULL,       -- negative = spend
  tokens_in INTEGER DEFAULT 0,
  tokens_out INTEGER DEFAULT 0,
  model TEXT,
  purpose TEXT,
  balance_after INTEGER NOT NULL,
  note TEXT
);
CREATE TABLE IF NOT EXISTS credit_codes (
  code TEXT PRIMARY KEY,
  credits INTEGER NOT NULL,
  issued_at TEXT NOT NULL,
  redeemed_at TEXT,
  note TEXT
);
"""


def ensure_tables(con):
    con.executescript(_SCHEMA)
    return con


def _con():
    return ensure_tables(db.connect())


def config() -> dict:
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8")) or {}


def packs() -> dict:
    return config().get("packs", {})


def links() -> dict:
    return config().get("links", {})


def pack_estimates() -> dict:
    """Honest 'what does this pack buy me' math, per pack.

    Applications funded is MECHANICAL: pack credits / conservative cost per
    fully-worked application. Interviews is a labelled ESTIMATE, computed from a
    realistic focused-search size and a conservative tailored-application
    callback rate — both visible in config/credits.yaml so nobody has to trust
    a magic number. This never promises an outcome; you approve every send.
    """
    est = config().get("estimate", {}) or {}
    per_app = int(est.get("credits_per_application", 120)) or 120
    ta = est.get("typical_search_applications") or [40, 120]
    lo_apps = int(ta[0]) if len(ta) > 0 else 40
    hi_apps = int(ta[1]) if len(ta) > 1 else lo_apps
    r_lo = float(est.get("interview_rate_low", 0.06))
    r_hi = float(est.get("interview_rate_high", 0.12))
    # A focused search is bounded by the human, not by credits — so interviews
    # are estimated against a real search size, capped by what the pack funds.
    out = {}
    for key, p in packs().items():
        funded = int(p.get("credits", 0)) // per_app
        search = min(hi_apps, funded)
        out[key] = {
            "applications": funded,
            "interviews_low": max(1, round(min(lo_apps, funded) * r_lo)),
            "interviews_high": max(1, round(search * r_hi)),
        }
    return out


def hosted_relay() -> str:
    return (config().get("hosted_llm", {}).get("relay_url") or "").strip()


def hosted_enabled() -> bool:
    return bool(hosted_relay())


def byo_key_present() -> bool:
    if any(os.environ.get(k) for k in
           ("ZAI_API_KEY", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY",
            "GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY",
            "XAI_API_KEY")):
        return True
    # A key pasted into the Settings panel counts too — otherwise a BYO user
    # who used the UI (not env) would still be metered/gated. INTENT.md: a user
    # with their own key pays nothing and is never gated.
    try:
        from . import settings
        return any(v for v in settings._load().get("keys", {}).values())
    except Exception:  # noqa: BLE001
        return False


def metering_active() -> bool:
    """Metering applies ONLY to hosted usage. BYO key = free, ungated."""
    return hosted_enabled() and not byo_key_present()


def balance() -> int:
    """Hosted mode: the RELAY is the meter of record. BYO/local: local ledger."""
    if metering_active():
        try:
            import requests
            token = os.environ.get("FINDS_ACCOUNT_TOKEN", "")
            url = hosted_relay().rsplit("/", 1)[0] + "/balance"
            r = requests.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=10)
            if r.ok:
                return int(r.json()["balance"])
        except Exception:                              # noqa: BLE001 — offline:
            pass                                       # fall back to local ledger
    con = _con()
    row = con.execute("SELECT balance_after FROM credit_ledger "
                      "ORDER BY id DESC LIMIT 1").fetchone()
    con.close()
    return row[0] if row else 0


def grant(credits: int, note: str = "", kind: str = "grant") -> int:
    con = _con()
    bal = balance() + credits
    con.execute("INSERT INTO credit_ledger(ts,kind,credits,balance_after,note) "
                "VALUES(?,?,?,?,?)", (db.now(), kind, credits, bal, note))
    con.commit()
    con.close()
    return bal


def issue(credits: int, note: str = "") -> str:
    code = "FINDS-" + secrets.token_hex(4).upper()
    con = _con()
    con.execute("INSERT INTO credit_codes(code,credits,issued_at,note) VALUES(?,?,?,?)",
                (code, credits, db.now(), note))
    con.commit()
    con.close()
    return code


def redeem(code: str) -> int | None:
    con = _con()
    row = con.execute("SELECT credits FROM credit_codes WHERE code=? AND redeemed_at IS NULL",
                      ((code or "").strip().upper(),)).fetchone()
    if not row:
        con.close()
        return None
    con.execute("UPDATE credit_codes SET redeemed_at=? WHERE code=?",
                (db.now(), (code or "").strip().upper()))
    con.commit()
    con.close()
    return grant(row[0], note=f"redeemed {code}", kind="redeem")


def record_usage(model: str, tokens_in: int, tokens_out: int, purpose: str) -> int:
    """Debit a hosted-model call. Returns the new balance."""
    cfg = config().get("hosted_llm", {})
    per_in = cfg.get("credits_per_1k_input", 2)
    per_out = cfg.get("credits_per_1k_output", 6)
    cost = max(1, round(tokens_in / 1000 * per_in + tokens_out / 1000 * per_out))
    con = _con()
    bal = balance() - cost
    con.execute("INSERT INTO credit_ledger(ts,kind,credits,tokens_in,tokens_out,model,"
                "purpose,balance_after,note) VALUES(?,?,?,?,?,?,?,?,?)",
                (db.now(), "usage", -cost, tokens_in, tokens_out, model, purpose, bal,
                 None))
    con.commit()
    con.close()
    return bal


def require(purpose: str) -> None:
    """The gate. Raises PermissionError when hosted credits are exhausted."""
    if not metering_active():
        return
    if balance() <= 0:
        raise PermissionError(
            "credits exhausted — buy a pack or bring your own key; "
            "the free parts of the app (board, grading) keep working")


def spent_summary() -> dict:
    con = _con()
    row = con.execute("SELECT COALESCE(SUM(CASE WHEN kind='usage' THEN -credits ELSE 0 END),0), "
                      "COALESCE(SUM(tokens_in+tokens_out),0), COUNT(*) FROM credit_ledger "
                      "WHERE kind='usage'").fetchone()
    by_purpose = con.execute("SELECT purpose, SUM(-credits) FROM credit_ledger "
                             "WHERE kind='usage' GROUP BY purpose ORDER BY 2 DESC").fetchall()
    first = con.execute("SELECT MIN(ts) FROM credit_ledger").fetchone()[0]
    con.close()
    return {"spent": row[0], "tokens": row[1], "calls": row[2],
            "by_purpose": {p or "unlabeled": c for p, c in by_purpose},
            "running_since": first, "balance": balance()}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(prog="finds-credits")
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("issue")
    i.add_argument("--credits", type=int, required=True)
    i.add_argument("--note", default="")
    b = sub.add_parser("balance")
    a = sub.add_parser("args", help="noop")
    args = ap.parse_args()
    if args.cmd == "issue":
        print(issue(args.credits, args.note))
    elif args.cmd == "balance":
        print(balance())
