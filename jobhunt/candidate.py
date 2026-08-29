"""Canonical candidate profile and provenance hashes."""
from __future__ import annotations
import json, pathlib, yaml
from .db import stable_hash

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROFILE_PATH = ROOT / "config" / "candidate.yaml"
CLAIMS_PATH = ROOT / "config" / "evidence_claims.yaml"
FILTERS_PATH = ROOT / "config" / "filters.json"

def load() -> dict:
    return yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8")) or {}
def claims() -> dict:
    return yaml.safe_load(CLAIMS_PATH.read_text(encoding="utf-8")) or {}
def filters() -> dict:
    return json.loads(FILTERS_PATH.read_text(encoding="utf-8"))
def profile_hash() -> str:
    return stable_hash(load())
def evidence_hash() -> str:
    return stable_hash(claims())
def filter_hash() -> str:
    return stable_hash(filters())
def public_view() -> dict:
    p = load()
    return {"version": p.get("version"), "identity": {k:v for k,v in p.get("identity",{}).items() if k not in {"phone","email"}},
            "positioning": p.get("positioning",{}), "lanes": p.get("lanes",{}), "history": p.get("history",{}), "public_policy": p.get("public_policy",{})}
