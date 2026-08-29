"""Score every posting, cheaply first and carefully second.

Three passes, in cost order:

  1. gate          free, every posting. Hard stops only - ruled-out work, a licence
                   he does not hold, a country he cannot work in. Nothing subjective.
  2. deterministic free, every survivor. Produces fit, odds, grade and the named
                   subscores. Good enough to rank the whole board.
  3. model         paid, top slice only. Rewrites fit/odds with reasons tied to his
                   real evidence. Runs at effort=high because the point of making
                   passes 1 and 2 free is to *afford* real reasoning here.

The company cap matters more than it looks. Cloudflare alone published 309 of the
4,517 postings, and an uncapped ranking filled the entire first screen with the same
company's territory roles. The cap is applied to the graded output, not the input,
so the best role from each company still competes on merit.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from . import candidate, db, evidence, grade


def _blank(g: grade.Grade):
    return g


def gate(rows, filters=None):
    """Free hard-stop pass. Returns (kept, rejection_counter)."""
    kept, why = [], Counter()
    for r in rows:
        g = grade.deterministic(r)
        if g.blocker:
            why[_bucket(g.blocker)] += 1
            continue
        kept.append((r, g))
    return kept, why


def _bucket(blocker: str) -> str:
    b = blocker.lower()
    if "relocation" in b or "authorization" in b:
        return "outside the US"
    if "fluency" in b:
        return "language he does not speak"
    if "ruled out" in b:
        return "field sales / ruled out"
    if "licence" in b or "license" in b:
        return "licensed profession"
    if "clearance" in b:
        return "security clearance"
    return "other"


def _persist(con, row, g, verdict, hashes):
    ph, eh, fh = hashes
    con.execute("""
        INSERT INTO scores(
          job_id, fit, verdict, reasons, gaps, hooks, model, scored_at,
          capability_fit, evidence_strength, transition_risk, compatibility,
          interview_probability, lane, blocker, study_plan,
          profile_hash, evidence_hash, filter_hash, posting_hash, stale,
          odds, grade_value, grade, location_score, comp_score, seniority_reach,
          eligible, geo_scope, geo_country, geo_reason,
          pay_low, pay_high, pay_kind, pay_confidence, pay_text, matched_evidence,
          track, exit_cost, days_to_ready, readiness, background_flags, fair_chance)
        VALUES(?,?,?,?,?,?,?,?, ?,?,?,?, ?,?,?,?, ?,?,?,?,0,
               ?,?,?,?,?,?, ?,?,?,?, ?,?,?,?,?,?, ?,?,?,?,?,?)
        ON CONFLICT(job_id) DO UPDATE SET
          fit=excluded.fit, verdict=excluded.verdict, reasons=excluded.reasons,
          gaps=excluded.gaps, hooks=excluded.hooks, model=excluded.model,
          scored_at=excluded.scored_at, capability_fit=excluded.capability_fit,
          evidence_strength=excluded.evidence_strength,
          transition_risk=excluded.transition_risk,
          compatibility=excluded.compatibility,
          interview_probability=excluded.interview_probability,
          lane=excluded.lane, blocker=excluded.blocker,
          study_plan=excluded.study_plan, profile_hash=excluded.profile_hash,
          evidence_hash=excluded.evidence_hash, filter_hash=excluded.filter_hash,
          posting_hash=excluded.posting_hash, stale=0,
          odds=excluded.odds, grade_value=excluded.grade_value,
          grade=excluded.grade, location_score=excluded.location_score,
          comp_score=excluded.comp_score, seniority_reach=excluded.seniority_reach,
          eligible=excluded.eligible, geo_scope=excluded.geo_scope,
          geo_country=excluded.geo_country, geo_reason=excluded.geo_reason,
          pay_low=excluded.pay_low, pay_high=excluded.pay_high,
          pay_kind=excluded.pay_kind, pay_confidence=excluded.pay_confidence,
          pay_text=excluded.pay_text, matched_evidence=excluded.matched_evidence,
          track=excluded.track, exit_cost=excluded.exit_cost,
          days_to_ready=excluded.days_to_ready, readiness=excluded.readiness,
          background_flags=excluded.background_flags,
          fair_chance=excluded.fair_chance
    """, (
        row["id"], g.fit, verdict, json.dumps(g.reasons), json.dumps(g.gaps),
        json.dumps(g.hooks), g.model, db.now(),
        g.capability, g.evidence, 100 - g.odds, g.location,
        g.odds, g.lane, g.blocker, json.dumps(g.study_plan),
        ph, eh, fh, row["posting_hash"],
        g.odds, g.grade_value, g.grade, g.location, g.compensation,
        g.seniority_reach,
        1 if not g.blocker else 0, g.place["scope"], g.place["country"],
        g.place["reason"],
        g.pay["low"], g.pay["high"], g.pay["kind"], g.pay["confidence"],
        g.pay["text"][:400], json.dumps(g.matched_evidence),
        g.track, g.exit_cost, g.days_to_ready, g.readiness,
        json.dumps(g.background_flags), 1 if g.fair_chance else 0,
    ))


def run(limit=1200, model_top=0, per_company=3, effort="high",
        rescore_stale=True, verbose=True):
    """Grade the board. `model_top` is how many of the best get the paid pass."""
    evidence.sync()
    con = db.connect()
    profile = candidate.load()
    policy = profile["constraints"]["compensation_policy"]
    primary, floor = policy["primary_target_usd"], policy["fallback_floor_usd"]
    hashes = (candidate.profile_hash(), candidate.evidence_hash(),
              candidate.filter_hash())

    where = "s.job_id IS NULL OR s.stale=1" if rescore_stale else "s.job_id IS NULL"
    rows = con.execute(
        f"SELECT j.* FROM jobs j LEFT JOIN scores s ON s.job_id=j.id "
        f"WHERE {where}").fetchall()
    if verbose:
        print(f"  candidates            {len(rows)}", flush=True)

    kept, why = gate(rows[:limit] if limit else rows)
    if verbose:
        print(f"  passed hard gate      {len(kept)}", flush=True)
        for reason, n in why.most_common():
            print(f"     rejected {n:5}  {reason}", flush=True)

    # Persist every deterministic grade first, so a model failure later never
    # leaves the board unscored.
    for row, g in kept:
        _persist(con, row, g, grade.verdict(g, floor, primary), hashes)
    con.commit()

    # Model pass over the best slice, company-capped so one employer's territory
    # postings cannot occupy the whole shortlist.
    if model_top:
        ranked = sorted(kept, key=lambda kg: -kg[1].grade_value)
        seen, shortlist = Counter(), []
        for row, g in ranked:
            if seen[row["company"]] >= per_company:
                continue
            seen[row["company"]] += 1
            shortlist.append((row, g))
            if len(shortlist) >= model_top:
                break
        if verbose:
            print(f"  model pass            {len(shortlist)} "
                  f"(<= {per_company} per company, effort={effort})", flush=True)
        for i, (row, g) in enumerate(shortlist, 1):
            refined = grade.llm_pass(row, g, effort=effort)
            _persist(con, row, refined, grade.verdict(refined, floor, primary), hashes)
            if verbose:
                print(f"    {i:3}/{len(shortlist)}  {refined.grade:>2} "
                      f"fit={refined.fit:3} odds={refined.odds:3}  "
                      f"{row['title'][:44]}", flush=True)
            if i % 10 == 0:
                con.commit()
        con.commit()

    # Anything still marked stale failed the gate this run: keep the audit row,
    # but make the current rejection visible instead of leaving a stale grade.
    con.execute(
        "UPDATE scores SET fit=0, odds=0, grade_value=0, grade='F', "
        "verdict='PASS', eligible=0, "
        "blocker=COALESCE(blocker,'rejected by current hard gate'), "
        "model='deterministic-v3', profile_hash=?, evidence_hash=?, "
        "filter_hash=?, stale=0 WHERE stale=1", hashes)
    con.commit()

    top = con.execute("""
        SELECT j.id, j.company, j.title, j.location, j.direct_url, j.url,
               s.grade, s.grade_value, s.fit, s.odds, s.verdict, s.lane,
               s.pay_low, s.pay_high, s.pay_confidence, s.geo_scope, s.track,
               s.days_to_ready, s.readiness
        FROM scores s JOIN jobs j ON j.id = s.job_id
        WHERE s.stale = 0 AND s.eligible = 1 AND s.verdict != 'PASS'
        ORDER BY s.grade_value DESC LIMIT 40""").fetchall()
    con.close()
    return [dict(r) for r in top]


def summary():
    """What the board looks like right now, by grade and by queue."""
    con = db.connect()
    out = {
        "by_grade": dict(con.execute(
            "SELECT grade, COUNT(*) FROM scores WHERE stale=0 AND eligible=1 "
            "GROUP BY grade").fetchall()),
        "by_verdict": dict(con.execute(
            "SELECT verdict, COUNT(*) FROM scores WHERE stale=0 "
            "GROUP BY verdict").fetchall()),
        "by_track": dict(con.execute(
            "SELECT track, COUNT(*) FROM scores WHERE stale=0 AND eligible=1 "
            "AND verdict!='PASS' GROUP BY track").fetchall()),
        "by_scope": dict(con.execute(
            "SELECT geo_scope, COUNT(*) FROM scores WHERE stale=0 "
            "GROUP BY geo_scope").fetchall()),
        "ineligible": con.execute(
            "SELECT COUNT(*) FROM scores WHERE stale=0 AND eligible=0").fetchone()[0],
    }
    con.close()
    return out


# Kept for callers that still import it (resume.py, career.py).
def lane_for(title: str) -> str:
    return grade._lane((title or "").lower())[0]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Grade the job board.")
    ap.add_argument("--limit", type=int, default=0,
                    help="max postings to consider (0 = all)")
    ap.add_argument("--model-top", type=int, default=0,
                    help="how many top postings get the paid model pass")
    ap.add_argument("--per-company", type=int, default=3)
    ap.add_argument("--effort", default="high", choices=["low", "high", "max"])
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args()
    if a.summary:
        print(json.dumps(summary(), indent=2))
        sys.exit(0)
    top = run(limit=a.limit, model_top=a.model_top,
              per_company=a.per_company, effort=a.effort)
    print()
    for r in top[:25]:
        pay = (f"${r['pay_low']:,}-${r['pay_high']:,}"
               if r["pay_low"] else "no range")
        star = "*" if r["pay_confidence"] != "stated" else " "
        print(f"  {r['grade']:>2} {r['track'][:6]:<6} fit {r['fit']:3} odds {r['odds']:3}  "
              f"{r['verdict']:<10} {pay:>19}{star} {r['geo_scope']:<14} "
              f"{r['title'][:44]:44} {r['company'][:16]}")
    print("\n  * estimated pay, not published by the employer")
