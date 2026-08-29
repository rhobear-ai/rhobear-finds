"""Evidence-aware, repeatable job scoring."""
from __future__ import annotations
import argparse, json
from . import db, candidate, evidence

HARD=["door to door","door-to-door","field sales","outside sales","territory sales","canvass","commission only","commission-only","sdr","bdr","sales development representative","business development representative","field sales manager","territory manager"]
LANE_TERMS={"solutions":["solutions engineer","sales engineer","forward deployed","implementation","customer engineer","technical account","professional services","developer advocate"],"platform":["ai platform","agent","llm","ai product","technical program","integration engineer"],"operations":["revenue operations","revops","business systems","sales enablement","web production","digital operations","customer operations","sales operations","operations manager","office manager","general manager","venue manager","theater manager","production manager"]}
def load_filters(): return candidate.filters()
def prefilter(rows,f=None):
    f=f or load_filters(); inc=[x.lower() for x in f.get("title_any",[])]; exc=[x.lower() for x in f.get("title_none",[])]; out=[]
    for r in rows:
        title=(r["title"] or "").lower(); loc=(r["location"] or "").lower(); context=title+" "+loc+" "+(r["description"] or "").lower()
        if any(x in title for x in HARD) or any(x in title for x in exc): continue
        if inc and not any(x in title for x in inc): continue
        if any(x in context for x in f.get("locations_none",[])): continue
        if f.get("locations_any") and not (r["remote"] or any(x in loc for x in f["locations_any"])): continue
        fallback=f.get("compensation_policy",{}).get("fallback_floor_usd",50000)
        if r["salary_max"] is not None and r["salary_max"] < fallback: continue
        out.append(r)
    return out
def lane_for(title):
    t=title.lower(); return max(LANE_TERMS,key=lambda k:sum(x in t for x in LANE_TERMS[k]))
def score_row(row):
    title=(row["title"] or "").lower(); blob=title+" "+(row["description"] or "").lower(); lane=lane_for(title)
    capability=min(100,35+sum(8 for terms in LANE_TERMS.values() for term in terms if term in blob)); evidence=min(100,45+(20 if any(x in blob for x in ["api","integration","customer","production","implementation"]) else 0)+(15 if lane=="operations" else 0))
    policy=candidate.load()["constraints"]["compensation_policy"]; primary=policy["primary_target_usd"]; fallback=policy["fallback_floor_usd"]; salary=row["salary_max"] or 0; comp=70 if salary>=primary else 45 if salary>=fallback else 25; regions=candidate.load()["constraints"]["onsite_regions"]; speed=85 if any(x in blob for x in ["immediate","asap","urgent","start date"] ) else 60; compatibility=min(100,(100 if row["remote"] else 75 if any(x in (row["location"] or "").lower() for x in regions) else 35)+round(speed*.15)); risk=max(0,65-(10 if "senior" in title else 0)); fit=round(.30*capability+.25*evidence+.20*compatibility+.15*comp+.10*risk)
    band="primary_120k" if salary>=primary else "fallback_50k_plus" if salary>=fallback else "salary_unknown"; bridge_ok=band=="fallback_50k_plus" and (bool(row["remote"]) or speed>=85); verdict="APPLY_NOW" if fit>=78 and band=="primary_120k" else "APPLY_BRIDGE" if fit>=60 and bridge_ok else "RESEARCH" if fit>=62 else "PREP_FIRST" if fit>=50 else "PASS"; hooks=[c["claim"] for c in candidate.claims().get("claims",[]) if c["competency"] in ("agent_systems","retrieval_rag","infrastructure","customer_delivery","sales_leadership")][:3]
    return {"fit":fit,"verdict":verdict,"capability_fit":capability,"evidence_strength":evidence,"transition_risk":100-risk,"compatibility":compatibility,"interview_probability":max(5,min(95,fit-5)),"lane":lane,"reasons":[f"{lane} lane; {band}; speed/transition considered"],"gaps":[],"hooks":hooks,"blocker":None if verdict!="PASS" else "below fit or fallback compensation threshold","study_plan":[]}
def run(limit=400,min_fit=0,workers=1,rescore_stale=True):
    evidence.sync(); con=db.connect(); ph,eh,fh=candidate.profile_hash(),candidate.evidence_hash(),candidate.filter_hash(); where="s.job_id IS NULL OR s.stale=1" if rescore_stale else "s.job_id IS NULL"; rows=prefilter(con.execute(f"SELECT j.* FROM jobs j LEFT JOIN scores s ON s.job_id=j.id WHERE {where}").fetchall())[:limit]
    for row in rows:
        v=score_row(row); con.execute("""INSERT INTO scores(job_id,fit,verdict,reasons,gaps,hooks,model,scored_at,capability_fit,evidence_strength,transition_risk,compatibility,interview_probability,lane,blocker,study_plan,profile_hash,evidence_hash,filter_hash,posting_hash,stale) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, ?,0) ON CONFLICT(job_id) DO UPDATE SET fit=excluded.fit,verdict=excluded.verdict,reasons=excluded.reasons,gaps=excluded.gaps,hooks=excluded.hooks,model=excluded.model,scored_at=excluded.scored_at,capability_fit=excluded.capability_fit,evidence_strength=excluded.evidence_strength,transition_risk=excluded.transition_risk,compatibility=excluded.compatibility,interview_probability=excluded.interview_probability,lane=excluded.lane,blocker=excluded.blocker,study_plan=excluded.study_plan,profile_hash=excluded.profile_hash,evidence_hash=excluded.evidence_hash,filter_hash=excluded.filter_hash,posting_hash=excluded.posting_hash,stale=0""",(row["id"],v["fit"],v["verdict"],json.dumps(v["reasons"]),json.dumps(v["gaps"]),json.dumps(v["hooks"]),"deterministic-v2",db.now(),v["capability_fit"],v["evidence_strength"],v["transition_risk"],v["compatibility"],v["interview_probability"],v["lane"],v["blocker"],json.dumps(v["study_plan"]),ph,eh,fh,row["posting_hash"])); con.execute("UPDATE scores SET stale=0 WHERE job_id=?",(row["id"],))
    # Legacy scores that fail deterministic gates are still explicitly rescored:
    # retain their audit row, but make the current rejection and hashes visible.
    con.execute("UPDATE scores SET fit=0,verdict='PASS',blocker=COALESCE(blocker,'hard filter or compensation/location gate'),model='deterministic-v2',profile_hash=?,evidence_hash=?,filter_hash=?,stale=0 WHERE stale=1",(ph,eh,fh))
    con.commit(); top=con.execute("SELECT j.id,j.company,j.title,j.direct_url,j.url,s.fit,s.verdict,s.lane FROM scores s JOIN jobs j ON j.id=s.job_id WHERE s.stale=0 AND s.fit>=? ORDER BY s.fit DESC LIMIT 25",(min_fit,)).fetchall(); con.close(); return [dict(x) for x in top]
if __name__=="__main__":
    ap=argparse.ArgumentParser(); ap.add_argument("--limit",type=int,default=400); ap.add_argument("--min-fit",type=int,default=0); ap.add_argument("--no-rescore-stale",action="store_true"); a=ap.parse_args(); print(json.dumps(run(a.limit,a.min_fit,rescore_stale=not a.no_rescore_stale),indent=2))
