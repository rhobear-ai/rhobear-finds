# SECURITY.md — read before exposing the gateway

## What this gateway is

`gateway/gateway.py` is the only component that ever holds a hosted-model key.
The desktop app authenticates with a per-user account token; the gateway swaps
in the real key server-side, meters the call against the token's balance, and
returns the response. The key never crosses that boundary in either direction.

## What it does right

- upstream key lives ONLY in the gateway process env (`FINDS_UPSTREAM_KEY`);
  never in responses, never in logs, never in the client;
- account tokens stored SHA-256 hashed, single purpose, constant-ish compare
  (hash lookup — no early-exit string compare on the token itself);
- model allowlist — arbitrary model names are rejected, not proxied;
- request fields are whitelisted (messages / max_tokens capped / temperature);
  nothing else is forwarded upstream;
- upstream error BODIES are never echoed to clients (status only);
- every call appends to an immutable usage ledger with balance-after;
- exhausted accounts get a hard 402 — metering is enforced before upstream.

## What needs a security professional before public exposure — FLAGGED

The owner's directive: if you are not confident in server security, do not
expose this. Specifically, get a professional for:

1. **TLS + edge.** The gateway binds loopback by design. TLS termination,
   real certificates, and putting it behind Caddy/nginx with rate limiting is
   deployment work this file does not do.
2. **Brute force / credential stuffing.** There is no lockout, no throttling,
   no captcha on bad tokens. Rate-limit at the edge proxy (e.g. Caddy
   `rate_limit` module or fail2ban reading access logs) before going public.
3. **Request-size / abuse caps.** The 8k token cap is enforced, but body-size
   limits, concurrent-connection caps, and slowloris resistance belong to the
   reverse proxy and OS tuning.
4. **SQLite concurrency.** Single-writer sqlite is fine for hundreds of users;
   if this ever serves thousands, move the ledger to Postgres.
5. **Key rotation + audit export.** Rotating `FINDS_UPSTREAM_KEY` is a manual
   env change; there is no audit log export or anomaly alerting (a token
   burning credits at 3am will empty itself silently — the client will show
   it, but nobody is watching server-side).
6. **Payment fulfillment.** Redemption codes are issued by the operator
   manually. If you wire Stripe webhooks to auto-issue, that webhook endpoint
   needs signature verification and replay protection — do not DIY that
   without review.

## Deployment sketch (minimum viable, still get a review)

    VPS: caddy (443, TLS, rate-limit) -> 127.0.0.1:8801 (this gateway)
         FINDS_UPSTREAM_KEY in /etc/rhobear/career.env (600, root)
    client: config/credits.yaml -> hosted_llm.relay_url = https://gw.rhobear.ai/v1/chat/completions
            env FINDS_ACCOUNT_TOKEN = <issued token>

Issue a token: `python gateway.py issue --credits 150000 --label "stripe order 1234"`
