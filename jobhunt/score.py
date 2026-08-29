"""Score harvested postings against the profile.

Three stages, so spend lands where it changes the answer - NOT to be cheap:

  stage 0  deterministic prefilter   free       4500 -> ~300   throws out wrong
                                                               discipline/seniority/geo
  stage 1  glm-5.3-flash effort=high ~$        ~300 -> ranked  the real judgement call
  stage 2  draft.py effort=max       ~$$        top 20         where words matter most

Stage 0 exists so stage 1 can afford to think hard, not so we can skip thinking.
A posting is never rejected by an LLM at low effort.

Run: python -m jobhunt.score [--limit 300] [--min-fit 55]
"""
import argparse, json, pathlib, re, sys, concurrent.futures as cf

from . import db
from .llm import chat_json, LLMError

PROFILE = pathlib.Path(__file__).resolve().parent.parent / "config" / "profile.md"

SYSTEM = """You are a hiring-side technical recruiter scoring one job posting against one \
candidate. You have seen thousands of real hiring loops and you know what actually gets \
someone an interview versus what reads well on paper.

Rules:
- Judge ONLY on evidence in the candidate profile. Never assume a skill that is not stated.
- A gap is a gap. Say it. Do not soften it and do not invent a bridge that is not there.
- "hooks" must quote or closely paraphrase SPECIFIC evidence from the profile - a named
  project, a shipped system, a number. Generic strengths ("strong communicator") are useless
  and must not appear.
- Be harsh on fit. A 70 should mean a real shot. Most postings are not a real shot.

Verdicts:
  STRONG    - clears the bar on the core requirement; apply today
  WORTH_IT  - real shot, one soft gap the cover letter can address honestly
  STRETCH   - two or more hard gaps; only worth it if the candidate wants this badly
  NO        - wrong discipline, wrong seniority, or a hard blocker (clearance, licence, geo)

Return ONLY a JSON object:
{"fit": 0-100, "verdict": "...", "reasons": ["..."], "gaps": ["..."],
 "hooks": ["specific evidence to lead with"], "blocker": "text or null"}"""


def load_profile():
    if not PROFILE.exists():
        sys.exit(f"No profile at {PROFILE} - run: python -m jobhunt.profile_init")
    text = PROFILE.read_text(encoding="utf-8")
    n = text.count("<<FILL")
    if n:
        print(f"  note: profile has {n} unfilled <<FILL>> field(s) - scoring anyway, "
              f"but fill them for sharper results")
    return text


# ---------------------------------------------------------------- stage 0

def load_filters():
    cfg = PROFILE.parent / "filters.json"
    return json.loads(cfg.read_text(encoding="utf-8")) if cfg.exists() else {}


def prefilter(rows, f):
    """Deterministic, free, and conservative: only drops things that are certainly wrong."""
    inc = [w.lower() for w in f.get("title_any", [])]
    exc = [w.lower() for w in f.get("title_none", [])]
    seniority_out = [w.lower() for w in f.get("exclude_seniority", [])]
    geo_ok = [w.lower() for w in f.get("locations_any", [])]
    geo_no = [w.lower() for w in f.get("locations_none", [])]
    remote_ok = f.get("remote_ok", True)

    kept = []
    for r in rows:
        t = (r["title"] or "").lower()
        if exc and any(w in t for w in exc):
            continue
        if seniority_out and any(re.search(rf"\b{re.escape(w)}\b", t) for w in seniority_out):
            continue
        if inc and not any(w in t for w in inc):
            continue
        loc = (r["location"] or "").lower()
        # A "remote" flag never overrides an explicitly foreign location -
        # "Remote - India" is not a US remote role.
        if geo_no and any(g in loc for g in geo_no):
            continue
        if geo_ok:
            if not ((remote_ok and r["remote"]) or any(g in loc for g in geo_ok)):
                continue
        kept.append(r)
    return kept


# ---------------------------------------------------------------- stage 1

def score_one(profile, row):
    desc = (row["description"] or "")[:14000]
    user = (f"CANDIDATE PROFILE\n{profile}\n\n"
            f"---\nPOSTING\nCompany: {row['company']}\nTitle: {row['title']}\n"
            f"Location: {row['location']} (remote={bool(row['remote'])})\n"
            f"URL: {row['url']}\n\n{desc}")
    return chat_json(
        [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
        effort="high", max_tokens=6000, temperature=0.15)


def run(limit=400, min_fit=0, workers=6):
    profile = load_profile()
    con = db.connect()
    rows = con.execute("""SELECT j.* FROM jobs j
                          LEFT JOIN scores s ON s.job_id = j.id
                          WHERE s.job_id IS NULL""").fetchall()
    print(f"unscored postings: {len(rows)}")

    kept = prefilter(rows, load_filters())
    print(f"after deterministic prefilter: {len(kept)}")
    kept = kept[:limit]
    print(f"sending {len(kept)} to glm-5.3-flash at effort=high\n")

    done = failed = 0
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(score_one, profile, r): r for r in kept}
        for fut in cf.as_completed(futs):
            r = futs[fut]
            try:
                v = fut.result()
            except (LLMError, ValueError) as e:
                failed += 1
                print(f"  FAIL {r['company']} / {r['title'][:50]}: {e}")
                continue
            con.execute(
                """INSERT OR REPLACE INTO scores
                   (job_id,fit,verdict,reasons,gaps,hooks,model,scored_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (r["id"], int(v.get("fit", 0)), v.get("verdict", "NO"),
                 json.dumps(v.get("reasons", [])), json.dumps(v.get("gaps", [])),
                 json.dumps(v.get("hooks", [])), "glm-5.3-flash:high", db.now()))
            done += 1
            if done % 25 == 0:
                con.commit()
                print(f"  scored {done}/{len(kept)}")
    con.commit()

    print(f"\nscored {done}, failed {failed}")
    top = con.execute("""SELECT j.company,j.title,j.url,s.fit,s.verdict
                         FROM scores s JOIN jobs j ON j.id=s.job_id
                         WHERE s.fit >= ? ORDER BY s.fit DESC LIMIT 25""",
                      (min_fit,)).fetchall()
    print(f"\n{'FIT':<5}{'VERDICT':<11}{'COMPANY':<22}TITLE")
    for t in top:
        print(f"{t['fit']:<5}{t['verdict']:<11}{t['company'][:20]:<22}{t['title'][:60]}")
    con.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=400)
    ap.add_argument("--min-fit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    run(limit=a.limit, min_fit=a.min_fit, workers=a.workers)
