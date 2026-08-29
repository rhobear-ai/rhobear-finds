"""Synchronize the evidence ledger and deterministic competency grades."""
from __future__ import annotations
import json, pathlib, subprocess, datetime
from . import db, candidate

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "out" / "generated"

GRADE_RULES = {
 "agent_systems": ("A", 92, 88), "retrieval_rag": ("A", 90, 85), "model_routing": ("A", 88, 82),
 "model_training": ("B", 84, 72), "infrastructure": ("A", 90, 85), "integrations_auth": ("A", 90, 85),
 "security": ("B", 82, 70), "product_engineering": ("B", 84, 76), "customer_delivery": ("A", 88, 86),
 "sales_leadership": ("A", 95, 92), "training_communication": ("A", 94, 92), "product_judgment": ("A", 90, 88),
}

def _source_status(source):
    ref = source.get("ref", "")
    if ref.startswith("http"): return "public_reference"
    return "verified_path" if pathlib.Path(ref).exists() else "claimed_path_unavailable"

def sync(con=None):
    own = con is None; con = con or db.connect()
    payload = candidate.claims(); rows = payload.get("claims", []); t = db.now(); eh = candidate.evidence_hash()
    for c in rows:
        sources = c.get("sources", []); h = db.stable_hash(c)
        con.execute("""INSERT INTO evidence_claims(claim_id,competency,claim,ownership_role,production_status,evidence_date,confidence,public_safety,transferable_skills,sources,source_status,claim_hash,updated_at)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(claim_id) DO UPDATE SET competency=excluded.competency,claim=excluded.claim,ownership_role=excluded.ownership_role,production_status=excluded.production_status,confidence=excluded.confidence,public_safety=excluded.public_safety,transferable_skills=excluded.transferable_skills,sources=excluded.sources,source_status=excluded.source_status,claim_hash=excluded.claim_hash,updated_at=excluded.updated_at""",
          (c["id"], c["competency"], c["claim"], c.get("ownership", "understands"), "production" if c.get("production") else "prototype", c.get("date"), c.get("confidence", "medium"), "public" if c.get("public_safe") is True else str(c.get("public_safe", "limited")), json.dumps(c.get("transferable",[])), json.dumps(sources), ";".join(_source_status(s) for s in sources), h, t))
    for competency, group in _group(rows).items():
        grade, conf, readiness = GRADE_RULES.get(competency, ("Unrated", 0, 0))
        ids = [c["id"] for c in group]
        rationale = "; ".join(c["claim"] for c in group)
        con.execute("""INSERT INTO skill_grades(competency,grade,evidence_confidence,market_readiness,rationale,evidence_claim_ids,evidence_hash,graded_at) VALUES(?,?,?,?,?,?,?,?)
          ON CONFLICT(competency) DO UPDATE SET grade=excluded.grade,evidence_confidence=excluded.evidence_confidence,market_readiness=excluded.market_readiness,rationale=excluded.rationale,evidence_claim_ids=excluded.evidence_claim_ids,evidence_hash=excluded.evidence_hash,graded_at=excluded.graded_at""", (competency,grade,conf,readiness,rationale,json.dumps(ids),eh,t))
    con.commit()
    OUT.mkdir(parents=True, exist_ok=True)
    ledger = [dict(r) for r in con.execute("SELECT * FROM evidence_claims ORDER BY competency,claim_id")]
    grades = [dict(r) for r in con.execute("SELECT * FROM skill_grades ORDER BY competency")]
    (OUT / "evidence-ledger.json").write_text(json.dumps({"evidence_hash":eh,"claims":ledger}, indent=2), encoding="utf-8")
    (OUT / "skill-grades.json").write_text(json.dumps({"evidence_hash":eh,"grades":grades}, indent=2), encoding="utf-8")
    (OUT / "candidate-profile.json").write_text(json.dumps(candidate.public_view(), indent=2), encoding="utf-8")
    if own: con.close()
    return {"claims":len(ledger),"grades":len(grades),"evidence_hash":eh}

def _group(rows):
    out={}
    for r in rows: out.setdefault(r["competency"], []).append(r)
    return out

if __name__ == "__main__":
    print(json.dumps(sync(), indent=2))
