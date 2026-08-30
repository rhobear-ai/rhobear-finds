"""Model cascade: burn free capacity first, fall back gracefully, never stall.

Owner routing directive 2026-08-29 — free first, and OpenRouter is NOT the default
path for paid traffic:

  rung 1  z-ai/glm-5.2:free   OpenRouter   $0            256K ctx, tools
  rung 2  glm-5.3-flash       Z.ai DIRECT  paid          the workhorse

Verified 2026-08-29: rung 1 has tools support at $0 but returns upstream 429 under
load, which is exactly why this cascade exists.

**PAID glm-5.2 is deliberately NOT a rung.** Z.ai does not mirror the free tier — a
`glm-5.2` call on the Z.ai key billed 105 tokens — and paid 5.2 costs far more than
5.3-flash while losing to it on benchmarks. Owner directive: take 5.2 only while it
is free; the moment it wants money, skip straight to 5.3-flash. Do not re-add a paid
5.2 rung unless its price actually drops below 5.3-flash.

**Paid GLM traffic goes to Z.ai direct (ZAI_API_KEY), never through OpenRouter.**
OpenRouter is used only for the free rung and for models Z.ai does not serve.

Two traps already paid for on this box:
1. glm-5.3-flash ALWAYS reasons. `thinking:{type:"disabled"}` is rejected; the working
   knob is top-level `reasoning_effort` ("low"|"high"|"max"). At "low" a trivial call
   costs 3 completion tokens instead of 112.
2. A reasoning model can return finish_reason="length" with content=="" when the whole
   budget went to reasoning tokens. Empty content is a FAILURE, never a pass — see the
   Reviews regression where a blank response was posted as a green review.
"""
import os, json, time, re, requests

ZAI_BASE = os.environ.get("ZAI_BASE_URL", "https://api.z.ai/api/paas/v4")
OR_BASE = "https://openrouter.ai/api/v1"

# (label, provider, model) in descending preference.
CASCADE = [
    ("glm-5.2-free",  "openrouter", "z-ai/glm-5.2:free"),
    ("glm-5.3-flash", "zai",        "glm-5.3-flash"),
]

# Errors that mean "this rung is busy/exhausted" -> descend. Anything else is a real
# bug and must surface rather than silently burning money on the next rung.
_DESCEND_STATUS = {402, 408, 429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    pass


def _key(provider):
    var = "ZAI_API_KEY" if provider == "zai" else "OPENROUTER_API_KEY"
    k = os.environ.get(var)
    if not k:
        raise LLMError(f"{var} is not set")
    return k


def _post(provider, model, messages, effort, max_tokens, temperature):
    if provider == "hosted":
        # Our relay injects OUR key server-side; the user authenticates with
        # their RHOBEAR Finds account token. Metering happens on the response.
        from . import credits
        url = credits.hosted_relay()
        token = os.environ.get("FINDS_ACCOUNT_TOKEN", "")
        headers = {"Authorization": f"Bearer {token}",
                   "Content-Type": "application/json"}
        payload = {"model": model, "messages": messages, "max_tokens": max_tokens,
                   "temperature": temperature}
        return requests.post(url, headers=headers, json=payload, timeout=180)
    if provider == "zai":
        url, extra = f"{ZAI_BASE}/chat/completions", {"reasoning_effort": effort}
        headers = {"Authorization": f"Bearer {_key('zai')}",
                   "Content-Type": "application/json"}
    else:
        url, extra = f"{OR_BASE}/chat/completions", {"reasoning": {"effort": effort}}
        headers = {"Authorization": f"Bearer {_key('openrouter')}",
                   "Content-Type": "application/json",
                   "HTTP-Referer": "https://rhobear.ai", "X-Title": "RHOBEAR jobhunt"}
    payload = {"model": model, "messages": messages, "max_tokens": max_tokens,
               "temperature": temperature, **extra}
    return requests.post(url, headers=headers, json=payload, timeout=180)


def chat(messages, *, effort="low", max_tokens=4000, temperature=0.2,
         cascade=None, on_rung=None, purpose="general"):
    """Try each rung in order. Returns text. Raises only if every rung fails.

    Hosted mode (no BYO key, relay configured): one rung through our relay,
    metered against the user's credit balance. BYO key: unmetered cascade.
    """
    from . import credits
    if credits.metering_active():
        credits.require(purpose)
        cascade = [("hosted", "hosted", None)]
    rungs = cascade or CASCADE
    errors = []
    for label, provider, model in rungs:
        budget = max_tokens
        for attempt in range(2):
            try:
                r = _post(provider, model, messages, effort, budget, temperature)
                # Charset-less responses get latin-1 decoded by requests, which
                # turned every em-dash into mojibake. The API is UTF-8; force it.
                r.encoding = "utf-8"
                if r.status_code in _DESCEND_STATUS:
                    errors.append(f"{label}: HTTP {r.status_code}")
                    break                      # busy -> next rung, do not retry here
                body = r.json()
                if "error" in body:
                    msg = body["error"].get("message", str(body["error"]))
                    errors.append(f"{label}: {msg}")
                    break
                choice = body["choices"][0]
                content = (choice["message"].get("content") or "").strip()
                if provider == "hosted":
                    usage = body.get("usage") or {}
                    credits.record_usage(model, usage.get("prompt_tokens", 0),
                                         usage.get("completion_tokens", 0), purpose)
                if not content:
                    # budget went entirely to reasoning - raise ceiling and retry once
                    budget = int(budget * 2)
                    errors.append(f"{label}: empty "
                                  f"(finish={choice.get('finish_reason')}), retrying")
                    continue
                if on_rung:
                    on_rung(label)
                return content
            except requests.RequestException as e:
                errors.append(f"{label}: {type(e).__name__}")
                break
        time.sleep(0.4)
    raise LLMError("all rungs failed -> " + " | ".join(errors[-6:]))


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def chat_json(messages, **kw):
    """chat() that insists on a JSON object back."""
    raw = chat(messages, **kw)
    m = _FENCE.search(raw)
    if m:
        raw = m.group(1).strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end == -1:
        raise LLMError(f"no JSON object in response: {raw[:200]}")
    return json.loads(raw[start:end + 1])


if __name__ == "__main__":       # python -m jobhunt.llm  -> probe every rung
    msg = [{"role": "user", "content": "Reply with exactly: ok"}]
    for label, provider, model in CASCADE:
        try:
            t = time.time()
            out = chat(msg, cascade=[(label, provider, model)], max_tokens=1500)
            print(f"  {label:<16} {provider:<12} OK  {time.time()-t:5.1f}s  {out[:30]!r}")
        except LLMError as e:
            print(f"  {label:<16} {provider:<12} DOWN  {e}")
