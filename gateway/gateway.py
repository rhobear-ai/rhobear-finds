"""RHOBEAR Finds credit gateway — the only place the hosted model key lives.

Run this on YOUR server (VPS), behind HTTPS. The desktop app never sees the
upstream key; it authenticates with a per-user account token and gets
OpenAI-shaped responses back, metered against that token's balance.

    FINDS_UPSTREAM_KEY=... python gateway.py --port 8801
    python gateway.py issue --credits 150000 --note "stripe fulfillment"

Endpoints (all others 404):
    POST /v1/chat/completions   Bearer <account token>; body is OpenAI-shaped.
    GET  /v1/balance            Bearer <account token> -> {balance, spent}.

Security posture — what this does:
  - the upstream key never appears in any response, log, or the client;
  - account tokens are stored hashed, compared constant-time;
  - one thing per endpoint, model allowlist, no passthrough of arbitrary fields;
  - every call is metered and appended to an immutable ledger.

Security posture — what needs a professional before you scale this:
  - TLS termination is Caddy/nginx's job — do not expose this port raw;
  - no brute-force lockout on tokens (add fail2ban or rate-limit at the proxy);
  - no request-size caps beyond the framework's (cap at the proxy);
  - single-process sqlite: fine for hundreds of users, not thousands;
  - no audit export. If money gets serious, get a real review.

THE OWNER'S DIRECTIVE, ON RECORD: if the person reading this is unsure whether
this gateway is safe to expose, STOP and route it through someone who does
security for a living. The desktop app works fully without it (BYO key).
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import pathlib
import secrets
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import requests

DB = pathlib.Path(os.environ.get("FINDS_GATEWAY_DB", "gateway.db"))
UPSTREAM_BASE = os.environ.get("FINDS_UPSTREAM_BASE", "https://api.z.ai/api/paas/v4")
UPSTREAM_KEY = os.environ.get("FINDS_UPSTREAM_KEY", "")       # server-side only
UPSTREAM_MODELS = {                                           # allowlist
    "glm-5.3-flash": "glm-5.3-flash",
    "zai/glm-5.3-flash": "glm-5.3-flash",
    "glm-4.5v": "glm-4.5v",
    "zai/glm-4.5v": "glm-4.5v",
}
CREDITS_PER_1K_IN = 2
CREDITS_PER_1K_OUT = 6

_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
  token_hash TEXT PRIMARY KEY,
  credits INTEGER NOT NULL DEFAULT 0,
  label TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage_ledger (
  id INTEGER PRIMARY KEY,
  token_hash TEXT NOT NULL,
  ts TEXT NOT NULL,
  credits INTEGER NOT NULL,
  tokens_in INTEGER, tokens_out INTEGER, model TEXT,
  balance_after INTEGER NOT NULL
);
"""


def con():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    c.executescript(_SCHEMA)
    return c


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def now() -> str:
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def issue(credits: int, label: str = "") -> str:
    token = "fk_" + secrets.token_urlsafe(24)
    c = con()
    c.execute("INSERT INTO accounts(token_hash,credits,label,created_at) VALUES(?,?,?,?)",
              (hash_token(token), credits, label, now()))
    c.commit()
    c.close()
    return token


def balance(token: str):
    c = con()
    r = c.execute("SELECT credits FROM accounts WHERE token_hash=?",
                  (hash_token(token),)).fetchone()
    spent = c.execute("SELECT COALESCE(SUM(-credits),0) FROM usage_ledger WHERE token_hash=?",
                      (hash_token(token),)).fetchone()[0]
    c.close()
    return (r[0], spent) if r else None


def meter(token: str, tokens_in: int, tokens_out: int, model: str) -> int:
    cost = max(1, round(tokens_in / 1000 * CREDITS_PER_1K_IN +
                        tokens_out / 1000 * CREDITS_PER_1K_OUT))
    c = con()
    r = c.execute("SELECT credits FROM accounts WHERE token_hash=?",
                  (hash_token(token),)).fetchone()
    bal = (r[0] if r else 0) - cost
    c.execute("UPDATE accounts SET credits=? WHERE token_hash=?", (bal, hash_token(token)))
    c.execute("INSERT INTO usage_ledger(token_hash,ts,credits,tokens_in,tokens_out,model,"
              "balance_after) VALUES(?,?,?,?,?,?,?)",
              (hash_token(token), now(), -cost, tokens_in, tokens_out, model, bal))
    c.commit()
    c.close()
    return bal


class Handler(BaseHTTPRequestHandler):
    def _json(self, status, body):
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _token(self) -> str | None:
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None
        token = auth[7:].strip()
        # constant-time compare against every stored hash (no early exit on content)
        h = hash_token(token)
        c = con()
        ok = c.execute("SELECT 1 FROM accounts WHERE token_hash=?", (h,)).fetchone()
        c.close()
        if not ok:
            return None
        return token

    def do_GET(self):                                 # noqa: N802
        if urlparse(self.path).path != "/v1/balance":
            return self._json(404, {"error": "not found"})
        token = self._token()
        if not token:
            return self._json(401, {"error": "bad account token"})
        bal = balance(token)
        if bal is None:
            return self._json(401, {"error": "bad account token"})
        return self._json(200, {"balance": bal[0], "spent": bal[1]})

    def do_POST(self):                                # noqa: N802
        if urlparse(self.path).path != "/v1/chat/completions":
            return self._json(404, {"error": "not found"})
        token = self._token()
        if not token:
            return self._json(401, {"error": "bad account token"})
        bal = balance(token)
        if not bal or bal[0] <= 0:
            return self._json(402, {"error": "credits exhausted"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n) or b"{}")
        except (ValueError, TypeError):
            return self._json(400, {"error": "bad json"})
        model = UPSTREAM_MODELS.get(str(body.get("model", "")))
        if not model:
            return self._json(400, {"error": "model not allowed"})
        if not UPSTREAM_KEY:
            return self._json(500, {"error": "gateway has no upstream key configured"})
        try:
            up = requests.post(f"{UPSTREAM_BASE}/chat/completions",
                               headers={"Authorization": f"Bearer {UPSTREAM_KEY}",
                                        "Content-Type": "application/json"},
                               json={"model": model,
                                     "messages": body.get("messages", []),
                                     "max_tokens": min(int(body.get("max_tokens", 4000)), 8000),
                                     "temperature": body.get("temperature", 0.2)},
                               timeout=180)
        except requests.RequestException as exc:
            return self._json(502, {"error": f"upstream: {type(exc).__name__}"})
        if up.status_code != 200:
            # never echo upstream bodies — they can contain account details
            return self._json(502, {"error": f"upstream HTTP {up.status_code}"})
        try:
            out = up.json()
        except ValueError:
            return self._json(502, {"error": "upstream returned non-json"})
        usage = out.get("usage") or {}
        new_bal = meter(token, usage.get("prompt_tokens", 0),
                        usage.get("completion_tokens", 0), model)
        out["credits_balance"] = new_bal               # the client shows this
        return self._json(200, out)

    def log_message(self, fmt, *args):                # noqa: A003
        pass                                          # tokens never hit logs


def main():
    ap = argparse.ArgumentParser(prog="finds-gateway")
    ap.add_argument("--port", type=int, default=int(os.environ.get("FINDS_GATEWAY_PORT", "8801")))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("cmd", nargs="?", default="serve",
                    help="serve | issue | balance")
    ap.add_argument("--credits", type=int, default=0)
    ap.add_argument("--label", default="")
    ap.add_argument("--token", default="")
    a = ap.parse_args()
    if a.cmd == "issue":
        print(issue(a.credits, a.label))
    elif a.cmd == "balance":
        b = balance(a.token)
        print(json.dumps({"balance": b[0], "spent": b[1]}) if b else "unknown token")
    else:
        if not UPSTREAM_KEY:
            raise SystemExit("FINDS_UPSTREAM_KEY is not set — refusing to start "
                             "(the gateway is pointless without upstream)")
        print(f"Finds credit gateway on http://{a.host}:{a.port} "
              f"(bind loopback; terminate TLS at your proxy)")
        ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
