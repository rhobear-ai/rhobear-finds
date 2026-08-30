"""User settings: which model, whose key, which proxy.

This is the "easy place to put your API key and pick a model." Values are
stored in the LOCAL SQLite state (git-ignored, never committed, never printed).
Environment variables ALWAYS win over stored settings, so power users and CI
are unaffected and a key in the env is never overridden by a stale stored one.

A key you paste here lives only on your machine. It is never logged, never sent
anywhere except the provider you chose, and never returned to the browser in
full — the settings API reports only whether a key is present and its last 4.
"""
from __future__ import annotations

import json
import os

from . import db

_KEY = "llm_settings"

# provider -> how to reach it. wire "openai" = chat/completions shape (the
# common case); "anthropic" = messages shape. base_url has no trailing slash.
PROVIDERS = {
    "openrouter": {
        "label": "OpenRouter (any model)",
        "base_url": "https://openrouter.ai/api/v1",
        "env": "OPENROUTER_API_KEY", "wire": "openai",
        "default_model": "deepseek/deepseek-chat",
        "models": ["deepseek/deepseek-chat", "openai/gpt-4o-mini",
                   "anthropic/claude-3.5-sonnet", "meta-llama/llama-3.3-70b-instruct",
                   "z-ai/glm-5.2:free", "google/gemini-2.0-flash-001"],
        "can_list": True,
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "env": "OPENAI_API_KEY", "wire": "openai",
        "default_model": "gpt-4o-mini",
        "models": ["gpt-4o-mini", "gpt-4o", "o4-mini"],
        "can_list": True,
    },
    "zai": {
        "label": "Z.ai (GLM)",
        "base_url": os.environ.get("ZAI_BASE_URL", "https://api.z.ai/api/paas/v4"),
        "env": "ZAI_API_KEY", "wire": "openai",
        "default_model": "glm-5.3-flash",
        "models": ["glm-5.3-flash", "glm-4-flash"],
        "can_list": False,
    },
    "gemini": {
        "label": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "env": "GEMINI_API_KEY", "wire": "openai",
        "default_model": "gemini-2.0-flash",
        "models": ["gemini-2.0-flash", "gemini-1.5-flash", "gemini-1.5-pro"],
        "can_list": False,
    },
    "anthropic": {
        "label": "Anthropic (Claude)",
        "base_url": "https://api.anthropic.com/v1",
        "env": "ANTHROPIC_API_KEY", "wire": "anthropic",
        "default_model": "claude-3-5-sonnet-latest",
        "models": ["claude-3-5-sonnet-latest", "claude-3-5-haiku-latest"],
        "can_list": False,
    },
    "custom": {
        "label": "Local / custom (OpenAI-compatible: Ollama, LM Studio, groq…)",
        "base_url": "http://localhost:11434/v1",
        "env": "FINDS_CUSTOM_API_KEY", "wire": "openai",
        "default_model": "llama3.1",
        "models": [],
        "can_list": True,
    },
}


_cache: dict | None = None


def _load() -> dict:
    """Stored settings, cached in-process (static between saves) so the hot LLM
    path doesn't reopen sqlite on every resolve()."""
    global _cache
    if _cache is not None:
        return _cache
    con = db.connect()
    try:
        raw = db.get_state(con, _KEY, None)
    finally:
        con.close()
    _cache = json.loads(raw) if raw else {}
    return _cache


def _save(d: dict) -> None:
    global _cache
    con = db.connect()
    try:
        db.set_state(con, _KEY, json.dumps(d))
        con.commit()
    finally:
        con.close()
    _cache = d


def resolve() -> dict:
    """Effective settings: stored, with env vars taking precedence for keys."""
    s = _load()
    provider = s.get("provider") or _detect_provider_from_env() or "openrouter"
    spec = PROVIDERS.get(provider, PROVIDERS["openrouter"])
    key = os.environ.get(spec["env"]) or s.get("keys", {}).get(provider, "")
    return {
        "provider": provider,
        "wire": spec["wire"],
        "base_url": (s.get("base_url") if provider == "custom" and s.get("base_url")
                     else spec["base_url"]),
        "model": s.get("model") or spec["default_model"],
        "key": key,
        "proxy_url": os.environ.get("FINDS_PROXY_URL") or s.get("proxy_url", ""),
        "brightdata_key": os.environ.get("BRIGHTDATA_API_KEY") or s.get("brightdata_key", ""),
    }


def _detect_provider_from_env() -> str | None:
    for name, spec in PROVIDERS.items():
        if os.environ.get(spec["env"]):
            return name
    return None


def public() -> dict:
    """Safe view for the browser — presence and last-4 only, never the raw key."""
    s = _load()
    eff = resolve()
    keys_present = {}
    for name, spec in PROVIDERS.items():
        k = os.environ.get(spec["env"]) or s.get("keys", {}).get(name, "")
        keys_present[name] = {"present": bool(k), "last4": k[-4:] if k else "",
                              "from_env": bool(os.environ.get(spec["env"]))}
    return {
        "provider": eff["provider"],
        "model": eff["model"],
        "base_url": eff["base_url"],
        "proxy_set": bool(eff["proxy_url"]),
        "brightdata_set": bool(eff["brightdata_key"]),
        "keys": keys_present,
        "providers": {n: {"label": p["label"], "default_model": p["default_model"],
                          "models": p["models"], "can_list": p["can_list"],
                          "env": p["env"]}
                      for n, p in PROVIDERS.items()},
    }


def update(patch: dict) -> dict:
    """Apply a settings patch from the UI. A blank api_key is ignored (keeps the
    existing one); the sentinel '__clear__' removes it."""
    s = _load()
    if "provider" in patch and patch["provider"] in PROVIDERS:
        s["provider"] = patch["provider"]
    if patch.get("model"):
        s["model"] = str(patch["model"]).strip()
    if "base_url" in patch:
        s["base_url"] = str(patch["base_url"]).strip()
    if "proxy_url" in patch:
        s["proxy_url"] = str(patch["proxy_url"]).strip()
    if "brightdata_key" in patch and patch["brightdata_key"] not in (None, ""):
        s["brightdata_key"] = str(patch["brightdata_key"]).strip()
    ak = patch.get("api_key")
    if ak == "__clear__":
        s.get("keys", {}).pop(patch.get("provider", s.get("provider", "")), None)
    elif ak:
        prov = patch.get("provider", s.get("provider", "openrouter"))
        s.setdefault("keys", {})[prov] = str(ak).strip()
    _save(s)
    return public()


def test() -> dict:
    """A real 1-token round-trip through the CURRENT settings. Proves the key,
    the model id, and the endpoint actually work together — no guessing."""
    import time
    from . import llm
    eff = resolve()
    if not eff["key"]:
        return {"ok": False, "provider": eff["provider"], "model": eff["model"],
                "error": "no API key set for this provider"}
    t = time.time()
    try:
        out = llm.chat([{"role": "user", "content": "Reply with exactly: ok"}],
                       cascade=[("byo", "byo", eff["model"])], max_tokens=20)
        return {"ok": True, "provider": eff["provider"], "model": eff["model"],
                "latency_ms": round((time.time() - t) * 1000),
                "reply": out[:40]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "provider": eff["provider"], "model": eff["model"],
                "latency_ms": round((time.time() - t) * 1000), "error": str(e)[:200]}


def list_models(provider: str, key: str, base_url: str) -> list[str]:
    """Live model list for providers that expose GET /models (OpenAI-compatible)."""
    import requests
    try:
        r = requests.get(f"{base_url}/models",
                         headers={"Authorization": f"Bearer {key}"}, timeout=20)
        if r.ok:
            data = r.json().get("data", [])
            ids = sorted(m.get("id", "") for m in data if m.get("id"))
            return ids[:400]
    except Exception:  # noqa: BLE001
        pass
    return PROVIDERS.get(provider, {}).get("models", [])
