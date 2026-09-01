"""Onboarding: the agent interviews you, or hands you the wheel from a resume.

Two doors, same destination:
  "Start my service" (guided) — the agent asks. One question at a time, each
  answer written into the user's own config as soon as it's given.
  "I have a resume" — paste or upload an old resume; the agent extracts a draft
  and then asks only what's missing.

At the finish: config files written, portfolio generated, the board build
kicked, free credits granted if hosted mode is on. The user should go from
"nothing" to "a working, graded board" in one sitting.

Sensitive-by-design: the background question is SKIPPABLE with one tap, never
required, and its answers only ever feed the flag-not-reject policy. If a user
skips it, nothing downstream breaks.
"""
from __future__ import annotations

import json
import threading

import yaml

from . import candidate, credits, db, llm, portfolio_page

from .paths import ROOT
CONFIG = ROOT / "config" / "credits.yaml"

_STATE_KEY = "onboarding"

QUESTIONS = [
    {"id": "name", "q": "First things first — what name should applications carry?",
     "type": "text", "into": "identity.name"},
    {"id": "location", "q": "Where are you based? (city, state — this anchors 'local' jobs)",
     "type": "text", "into": "identity.location"},
    {"id": "email", "q": "What email goes on the resume?",
     "type": "text", "into": "identity.email"},
    {"id": "phone", "q": "Phone number for recruiters?",
     "type": "text", "into": "identity.phone", "optional": True},
    {"id": "languages", "q": "Languages you can work in? (comma separated)",
     "type": "list", "into": "identity.languages", "default": ["English"]},
    {"id": "education", "q": "Highest education? Say 'none' proudly if that's the truth — the grader never punishes honesty.",
     "type": "text", "into": "identity.education", "default": "self-taught"},
    {"id": "chase", "q": "What work do you want to STAY in? (the track that never closes — be specific: 'AI solutions engineering', 'operations management')",
     "type": "text", "into": "chase_direction"},
    {"id": "pay_floor", "q": "Lowest total pay you'd accept for an earn-today job? (USD/year)",
     "type": "number", "into": "pay_floor_usd", "default": 50000},
    {"id": "target", "q": "The number the chase track is hunting? (USD/year)",
     "type": "number", "into": "chase_target_usd", "default": 120000},
    {"id": "travel", "q": "Max travel % you'll tolerate?",
     "type": "number", "into": "max_travel_percent", "default": 25},
    {"id": "never", "q": "Hard nos, comma separated (default: door-to-door sales, outside sales, commission-only work, unpaid)",
     "type": "list", "into": "never_list",
     "default": ["door-to-door sales", "outside sales", "commission-only work", "unpaid or volunteer roles"]},
    {"id": "open_to", "q": "Industries you're OPEN to for earn-today work? (warehouse, retail management, logistics, trades, anything)",
     "type": "list", "into": "open_to",
     "default": ["operations and general management in any industry"]},
    {"id": "evidence", "q": "Now the good stuff: things you've BUILT, RUN, or SHIPPED that prove you can do the chase work. One per line. Verbatim, no inflation — the system never inflates either.",
     "type": "textarea", "into": "evidence_lines"},
    {"id": "background", "q": "Anything in your background (record, gap, whatever) the system should FACTOR IN? It never touches your resume or portfolio — it only flags postings that actually care and prefers fair-chance employers. Skip is a perfectly good answer.",
     "type": "textarea", "into": "background_note", "optional": True, "skip_label": "Skip — keep this out"},
    {"id": "key_mode", "q": "Last thing — the brain. Bring your own LLM key (free to run, never metered) or use RHOBEAR credits?",
     "type": "choice", "choices": ["I have my own key", "Use RHOBEAR credits"],
     "into": "key_mode"},
]


def _state() -> dict:
    con = db.connect()
    raw = db.get_state(con, _STATE_KEY, None)
    con.close()
    return json.loads(raw) if raw else {"mode": None, "step": 0, "draft": {}, "done": False}


def _save(st: dict):
    con = db.connect()
    db.set_state(con, _STATE_KEY, json.dumps(st, default=str))
    con.commit()
    con.close()


def started() -> bool:
    st = _state()
    return bool(st.get("mode"))


def done() -> bool:
    return bool(_state().get("done"))


def needs_onboarding() -> bool:
    """Whether the first-run overlay belongs in front of the board.

    Finds existed before the guided onboarding flow. Those established profiles
    have real identity and evidence files but no ``onboarding.done`` row, which
    made the new overlay cover the working board and look like the product had
    reset itself. A complete existing profile is already onboarded; never ask
    its owner to paste a résumé again.
    """
    if done() or started():
        return False
    try:
        identity = candidate.load().get("identity", {})
        claims = candidate.claims().get("claims", [])
        return not bool(identity.get("name") and identity.get("email")
                        and identity.get("location") and claims)
    except Exception:                             # no config is first-run
        return True


def begin(mode: str, resume_text: str | None = None) -> dict:
    st = {"mode": mode, "step": 0, "draft": {}, "done": False}
    if mode == "resume" and resume_text:
        st["draft"]["resume_text"] = resume_text
    _save(st)
    return question()


def question() -> dict:
    st = _state()
    if st.get("done"):
        return {"done": True}
    i = st["step"]
    if i >= len(QUESTIONS):
        return {"done": False, "finished_questions": True,
                "next": "review and finish"}
    q = QUESTIONS[i]
    out = {"step": i, "total": len(QUESTIONS), "id": q["id"], "into": q["into"],
           "q": q["q"], "type": q["type"], "optional": bool(q.get("optional"))}
    if q["type"] == "choice":
        out["choices"] = q.get("choices", [])
    if q.get("skip_label"):
        out["skip_label"] = q["skip_label"]
    if q["type"] == "list" and q.get("default"):
        out["default"] = q["default"]
    return out


def answer(value) -> dict:
    st = _state()
    i = st["step"]
    if i >= len(QUESTIONS):
        return question()
    q = QUESTIONS[i]
    if q["type"] == "list":
        value = [v.strip() for v in (value or []) if v.strip()] or q.get("default", [])
    st["draft"][q["into"]] = value          # store under the CONFIG path, not the id
    st["step"] = i + 1
    _save(st)
    return question()


def skip() -> dict:
    st = _state()
    st["step"] = st["step"] + 1
    _save(st)
    return question()


def extract_resume(text: str) -> dict:
    """LLM-reads a pasted resume into a draft. Never fabricates: what isn't
    stated stays out, and the agent asks for the rest."""
    draft = _state().get("draft", {})
    out = llm.chat_json([{
        "role": "system",
        "content": "Extract a job-search profile from this resume as JSON with keys: "
                   "identity (name, location, email, phone, languages, education), "
                   "chase_direction (the work they should stay in, one phrase), "
                   "evidence_lines (array of concrete things they built/ran/shipped, "
                   "verbatim, no inflation), history (array of {company,title,start,end}). "
                   "Use null for anything not stated. Never invent. "
                   "A missing field stays null."},
        {"role": "user", "content": text[:12000]}], effort="high")
    draft["resume_extract"] = out
    _save(_state() | {"draft": draft})
    return out


# --- config generation ------------------------------------------------------

def _write_profile(draft: dict):
    ex = draft.get("resume_extract") or {}
    ident = {
        "name": draft.get("identity.name") or ex.get("identity", {}).get("name") or "",
        "location": draft.get("identity.location") or ex.get("identity", {}).get("location") or "",
        "phone": draft.get("identity.phone") or ex.get("identity", {}).get("phone") or "",
        "email": draft.get("identity.email") or ex.get("identity", {}).get("email") or "",
        "linkedin": "", "github": "",
        "languages": draft.get("identity.languages") or ex.get("identity", {}).get("languages") or ["English"],
        "education": draft.get("identity.education") or ex.get("identity", {}).get("education") or "self-taught",
    }
    floor = int(draft.get("pay_floor_usd") or 50000)
    target = int(draft.get("chase_target_usd") or 120000)
    travel = int(draft.get("max_travel_percent") or 25)
    chase = draft.get("chase_direction") or "technical and customer-facing work"
    history = []
    for h in (ex.get("history") or []):
        if h.get("company"):
            history.append({"company": h.get("company", ""), "title": h.get("title", ""),
                            "location": "", "start": h.get("start") or "", "end": h.get("end") or "",
                            "verified_points": []})
    profile = {
        "version": 1,
        "updated_at": db.now(),
        "identity": ident,
        "positioning": {
            "headline": f"{chase} — evidence over pedigree",
            "thesis": "Judged on what was built, run, and shipped.",
            "engineering_context": "Owner-operated technical work; represented honestly.",
        },
        "constraints": {
            "compensation_policy": {
                "primary_target_usd": target,
                "primary_priority": "evidence-backed fit and interview probability",
                "fallback_floor_usd": floor,
                "fallback_conditions": "remote or immediate start",
                "fallback_purpose": "funds the run at the chase track",
            },
            "employment_types": ["full_time", "contract_to_hire"],
            "remote_preferred": True,
            "onsite_regions": [ident["location"]],
            "max_travel_percent": travel,
            "exclude": draft.get("never_list") or [],
            "transition_priority": "technical bridge first; adjacent second",
        },
        "work_tracks": {
            "career": {"definition": chase, "why": "the work to stay in",
                       "target_usd": target, "weight_fit": "grade"},
            "bridge": {"definition": "honest employment that pays now, any industry",
                       "why": "funds the chase", "floor_usd": floor,
                       "weight_odds": "odds",
                       "rule": "judged on getting hired and getting paid"},
        },
        "transferable_experience": [],
        "lanes": {"solutions": {"weight": 3, "titles": []},
                  "platform": {"weight": 2, "titles": []},
                  "operations": {"weight": 2, "titles": []}},
        "history": history,
        "references": [],
        "public_policy": {"mode": "private",
                          "allow": [], "deny": ["phone", "email"]},
    }
    candidate.PROFILE_PATH.write_text(
        yaml.safe_dump(profile, sort_keys=False, allow_unicode=True, width=95),
        encoding="utf-8")
    _write_thresholds(draft, floor, target, travel)
    _write_claims(draft, ex)
    if draft.get("background_note"):
        _write_background(draft["background_note"])
    candidate.reload()


def _write_thresholds(draft: dict, floor: int, target: int, travel: int):
    data = {
        "version": 1, "updated_at": db.now(),
        "tracks": {
            "earn": {"label": "Earn today", "rank_by": "odds", "always_on": True},
            "chase": {"label": "Never stop", "rank_by": "grade", "always_on": True,
                      "close_only_when": "hired_into_it"},
        },
        "willingness": {
            "pay_floor_usd": floor,
            "pay_floor_applies_to": "stated_only",
            "chase_target_usd": target,
            "max_travel_percent": travel,
            "employment_types": ["full_time", "contract_to_hire", "part_time"],
            "never": draft.get("never_list") or ["door-to-door sales", "commission-only work"],
            "open_to": draft.get("open_to") or [],
        },
        "readiness": {"horizons": {"ready_now": 0, "days_3": 3, "weeks_2": 14,
                                   "weeks_6": 42, "not_realistic": None},
                      "prep_budget_hours_per_week": 12,
                      "willing_to_take_coursework": True},
    }
    candidate.THRESHOLDS_PATH.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=95),
        encoding="utf-8")


def _write_claims(draft: dict, ex: dict):
    lines = draft.get("evidence_lines") or []
    if isinstance(lines, str):                      # textarea: one claim per line
        lines = [ln.strip("-• ") for ln in lines.splitlines()]
    lines = [ln for ln in lines if ln and ln.strip()]
    claims = {"claims": [
        {"claim": ln.strip(), "competency": "self_reported",
         "source": "onboarding", "verified": False} for ln in lines if ln.strip()]}
    claims["claims"] += [
        {"claim": e, "competency": "resume_extracted", "source": "resume",
         "verified": False}
        for e in (ex.get("evidence_lines") or []) if e and e not in lines]
    candidate.CLAIMS_PATH.write_text(
        yaml.safe_dump(claims, sort_keys=False, allow_unicode=True, width=95),
        encoding="utf-8")


def _write_background(note: str):
    # This file was just generated, so a dump here cannot eat comments — but the
    # rule stands: never round-trip a config the user may have commented.
    data_out = yaml.safe_load(candidate.THRESHOLDS_PATH.read_text(encoding="utf-8")) or {}
    data_out["background"] = {
        "note": note,
        "policy": {"put_on_resume": False, "put_on_portfolio": False,
                   "volunteer_before_asked": False,
                   "disclose_when": "lawful post-offer question, or where a role legally requires it"},
        "search_impact": {
            "flag_but_do_not_reject": ["roles naming a background check",
                                       "finance and FINRA-registered roles",
                                       "healthcare, childcare, education",
                                       "commercial driving and DOT-regulated roles"],
            "hard_reject": ["roles requiring an active security clearance"],
            "prefer": ["employers that publish fair-chance language"],
        },
    }
    candidate.THRESHOLDS_PATH.write_text(
        yaml.safe_dump(data_out, sort_keys=False, allow_unicode=True, width=95),
        encoding="utf-8")


def finish() -> dict:
    """Write everything, grant hosted credits, generate the portfolio, build the board."""
    st = _state()
    draft = st.get("draft", {})
    _write_profile(draft)
    portfolio_page.generate()

    hosted = credits.hosted_enabled()
    if hosted:
        free = credits.config().get("hosted_llm", {}).get("free_grant_credits", 0)
        if free and credits.balance() == 0:
            credits.grant(free, note="welcome grant", kind="grant")

    con = db.connect()
    db.set_state(con, _STATE_KEY, json.dumps({**st, "done": True}))
    con.commit()
    con.close()

    def build():
        try:
            from .worker import run_cycle
            run_cycle("onboarded")
        except Exception:                              # noqa: BLE001 — the worker
            pass                                       # retries on its schedule

    threading.Thread(target=build, daemon=True).start()
    return {"done": True, "portfolio": "/portfolio",
            "links": credits.links(),
            "credits": credits.spent_summary() if hosted else None}
