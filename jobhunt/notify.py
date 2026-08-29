"""Notifications: in-app alerts first, then push channels. Never blocks the caller.

Channels (all BYO, all optional):
  - in-app: rows in the alerts table, surfaced on the dashboard bell
  - telegram: FINDS_TELEGRAM_BOT_TOKEN + FINDS_TELEGRAM_CHAT_ID
  - generic webhook: FINDS_WEBHOOK_URL (POSTs {subject, body, payload})

The owner's rule from the start: the system talks to you — a top match lands,
a cron fails, the apply engine needs you back at a Cloudflare wall, a session
died. Silence is a bug.
"""
from __future__ import annotations

import json
import os

import requests

from . import db


def push(subject: str, body: str, payload: dict | None = None,
         job_id: str | None = None, priority: str = "normal") -> dict:
    """Record an in-app alert and fire every configured push channel. Best-effort."""
    con = db.connect()
    con.execute(
        "INSERT OR IGNORE INTO alerts(job_id, priority, subject, body, payload, created_at) "
        "VALUES(?,?,?,?,?,?)",
        (job_id, priority, subject, body, json.dumps(payload or {}, default=str), db.now()))
    con.commit()
    con.execute("DELETE FROM alerts WHERE id NOT IN (SELECT id FROM alerts ORDER BY id DESC LIMIT 500)")
    con.commit()
    con.close()

    out = {"in_app": True, "telegram": _telegram(subject, body),
           "webhook": _webhook(subject, body, payload or {})}
    return out


def _telegram(subject: str, body: str) -> bool:
    token = os.environ.get("FINDS_TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("FINDS_TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        return False
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": f"{subject}\n\n{body}"[:4000]},
                      timeout=10)
        return True
    except Exception:                                  # noqa: BLE001 — best effort
        return False


def _webhook(subject: str, body: str, payload: dict) -> bool:
    url = os.environ.get("FINDS_WEBHOOK_URL", "").strip()
    if not url:
        return False
    try:
        requests.post(url, json={"subject": subject, "body": body, "payload": payload},
                      timeout=10)
        return True
    except Exception:                                  # noqa: BLE001
        return False


def unread_count() -> int:
    con = db.connect()
    n = con.execute("SELECT COUNT(*) FROM alerts WHERE acknowledged_at IS NULL").fetchone()[0]
    con.close()
    return n


def feed(limit: int = 30) -> list[dict]:
    con = db.connect()
    rows = con.execute(
        "SELECT a.id, a.job_id, a.priority, a.subject, a.body, a.created_at, "
        "a.acknowledged_at, j.title, j.company FROM alerts a "
        "LEFT JOIN jobs j ON j.id = a.job_id "
        "ORDER BY a.id DESC LIMIT ?", (max(1, min(int(limit), 100)),)).fetchall()
    con.close()
    return [dict(r) for r in rows]


def acknowledge(alert_id: int) -> bool:
    con = db.connect()
    cur = con.execute("UPDATE alerts SET acknowledged_at=? WHERE id=?", (db.now(), alert_id))
    con.commit()
    con.close()
    return cur.rowcount > 0
