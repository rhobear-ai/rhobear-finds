"""Canonical candidate profile and provenance hashes."""
from __future__ import annotations
import json, pathlib, yaml
from functools import lru_cache
from .db import stable_hash

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROFILE_PATH = ROOT / "config" / "candidate.yaml"
CLAIMS_PATH = ROOT / "config" / "evidence_claims.yaml"
FILTERS_PATH = ROOT / "config" / "filters.json"
THRESHOLDS_PATH = ROOT / "config" / "thresholds.yaml"

@lru_cache(maxsize=1)
def load() -> dict:
    return yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8")) or {}
@lru_cache(maxsize=1)
def claims() -> dict:
    return yaml.safe_load(CLAIMS_PATH.read_text(encoding="utf-8")) or {}
@lru_cache(maxsize=1)
def filters() -> dict:
    return json.loads(FILTERS_PATH.read_text(encoding="utf-8"))
@lru_cache(maxsize=1)
def thresholds() -> dict:
    """The user's own dials. Swap this file and the system serves someone else."""
    return yaml.safe_load(THRESHOLDS_PATH.read_text(encoding="utf-8")) or {}
def willingness() -> dict:
    return thresholds().get("willingness", {})
def profile_hash() -> str:
    return stable_hash(load())
def evidence_hash() -> str:
    return stable_hash(claims())
def filter_hash() -> str:
    return stable_hash({"filters": filters(), "thresholds": thresholds()})
def public_view() -> dict:
    p = load()
    return {"version": p.get("version"), "identity": {k:v for k,v in p.get("identity",{}).items() if k not in {"phone","email"}},
            "positioning": p.get("positioning",{}), "lanes": p.get("lanes",{}), "history": p.get("history",{}), "public_policy": p.get("public_policy",{})}

def reload() -> None:
    """Drop cached config after an edit (the chat agent updates these live)."""
    for fn in (load, claims, filters, thresholds):
        fn.cache_clear()
