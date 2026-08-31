"""Two numbers, not one: would he want it, and would they actually hire him.

The old scorer collapsed both questions into a single "fit" and computed it by
counting title keywords. That produced a specific, visible absurdity: "Principal
Presales Customer Engineer" scored 78 while a job he would actually be hired into
scored nothing, because seniority words are keyword-dense. Seniority was *raising*
the score when in reality it lowers the odds.

So this module reports two axes and keeps them apart:

  FIT   (0-100)  How good is this job for him - pay, location, lane, growth.
  ODDS  (0-100)  Realistic chance of getting past a screen, given a real resume
                 with no degree, no salaried engineering title, and 15 years of
                 sales history.

GRADE blends them the way expected value works: a role he would love with 3% odds
is not an A, and a $70k role he lands 4 times out of 5 is not an F. A grade is only
useful if it ranks by "what should I spend today on", which is fit x odds, not fit.

The deterministic pass runs on every posting for free. The LLM pass (llm.chat_json,
free GLM 5.2 first, paid GLM 5.3-flash only when that rung is busy) runs on the
survivors and adjusts the two axes with reasons tied to real evidence claims.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict, field

from . import candidate, comp, geo

# --- what he is actually competitive for ----------------------------------

# Lanes, in the owner's stated priority order. A posting can hit several; the
# strongest match names the lane.
LANES = {
    "solutions": [
        "forward deployed", "solutions engineer", "sales engineer",
        "solutions architect", "solutions consultant", "presales", "pre-sales",
        "customer engineer", "technical account", "partner engineer",
        "professional services", "implementation engineer", "deployment engineer",
        "developer advocate", "developer relations", "devrel", "gtm engineer",
        "technical consultant", "field engineer", "integration engineer",
    ],
    "platform": [
        "ai platform", "agent engineer", "llm", "llmops", "ai engineer",
        "ai product", "automation engineer", "platform engineer", "devops",
        "site reliability", "infrastructure engineer", "data engineer",
        "technical program", "ai operations", "applied ai",
    ],
    "delivery": [
        "implementation", "onboarding", "customer success", "technical support",
        "support engineer", "solutions specialist", "product specialist",
        "technical success", "professional services", "client services",
        "account manager", "customer operations", "renewals",
    ],
    "operations": [
        "revenue operations", "revops", "sales operations", "business systems",
        "sales enablement", "web production", "digital operations",
        "operations manager", "operations coordinator", "program manager",
        "project coordinator", "office manager", "business operations",
        "marketing operations",
    ],
    # The bridge track. Owner directive 2026-08-29: "I would work at McDonalds if
    # the hours were good and we got paid well." Tech is the career; this is honest
    # employment that funds getting there, and it is not a lesser search.
    "bridge": [
        "general manager", "store manager", "assistant manager", "branch manager",
        "district manager", "shift lead", "shift supervisor", "team lead",
        "department manager", "warehouse", "logistics", "inventory", "receiving",
        "dispatch", "scheduler", "estimator", "field supervisor",
        "customer service", "front desk", "installer", "technician",
        "materials", "purchasing", "procurement", "supply", "fulfillment",
        "production supervisor", "site manager", "project manager",
        "facilities", "maintenance", "driver", "crew lead", "foreman",
    ],
}

# Which lanes are the career and which are the bridge. Two different scales:
# a career role is judged on whether he still wants it in three years; a bridge
# role is judged on pay, hours, and whether he would actually get hired.
# The owner's names, used verbatim in the UI:
#   CHASE - "the job you never stop looking for until you land" (curated, tech)
#   EARN  - "the job you earn on today" (any industry, judged on getting hired)
CHASE_LANES = {"solutions", "platform", "delivery", "operations"}
EARN_LANES = {"bridge"}

# Experience that transfers OUT of tech and sales into operations, management and
# trades-adjacent work. Owner directive: never reject one of these for lack of
# industry experience. He has not been a store manager; he has run a company that
# did $1M+ in year one and grew 13% in year two, and he sold roofing and solar,
# which is materials, scheduling and crews.
TRANSFERABLE = {
    "pl-ownership": {
        "signals": ["p&l", "p and l", "profit and loss", "budget", "revenue",
                    "forecast", "margin", "cost control", "financial performance",
                    "sales targets", "store performance"],
        "claim": "Ran a company past $1M in revenue in year one and grew it 13% in "
                 "year two, owning P&L, pricing and vendors.",
    },
    "trades-materials": {
        "signals": ["materials", "building", "home improvement", "hardware",
                    "lumber", "roofing", "solar", "construction", "contractor",
                    "installation", "inventory", "ordering", "supply", "tools",
                    "job site", "crew", "trade"],
        "claim": "Sold and coordinated roofing and solar installs: materials "
                 "ordering, scheduling, crew coordination, site walkthroughs.",
    },
    "hiring-training": {
        "signals": ["hire", "hiring", "train", "training", "coach", "mentor",
                    "onboard", "staffing", "schedule", "performance management",
                    "team of", "direct reports", "supervise", "develop talent"],
        "claim": "Hired, trained and managed sales teams; wrote the scripts and "
                 "SOPs; opened an office from scratch; coached a rep to Rep of "
                 "the Year.",
    },
    "bilingual-floor": {
        "signals": ["bilingual", "spanish", "customer service", "guest",
                    "face-to-face", "in person", "retail", "hospitality",
                    "shift", "floor"],
        "claim": "Bilingual English/Spanish with fifteen years of face-to-face "
                 "customer work.",
    },
}

# Roles the owner has ruled out permanently. Not a score penalty - a hard stop.
# The door-knock family (door-to-door, canvass, outside/territory/route/field
# sales and the industries built on it) stays out. Inside sales is IN: the
# owner's 2026-08-31 directive is "include sales, exclude door to door" —
# SDR/BDR and sales development roles are office/remote and explicitly wanted.
HARD_NO = [
    "door to door", "door-to-door", "d2d", "outside sales", "field sales",
    "territory sales", "route sales", "canvass", "commission only",
    "commission-only", "1099 only", "solar sales", "roofing sales",
    "pest control", "alarm sales", "knocking",
    "car sales", "insurance agent",
    "unpaid", "volunteer", "internship", "intern,",
]

# Licensed/credentialed professions he cannot enter regardless of fit.
CREDENTIALED = [
    "nurse", "rn ", "physician", "attorney", "counsel", "paralegal", "cpa",
    "accountant", "phlebotom", "dental", "pharmac", "therapist", "veterinar",
    "surgeon", "radiolog", "actuary", "architect (licensed)", "professional engineer",
]

# Seniority markers, as MULTIPLIERS on the odds rather than additive bonuses.
# Additive bonuses were the first attempt and they stacked to 97% odds on a
# $320k Anthropic role, which is not true and is not useful. Multipliers compose
# the way real screening does: each obstacle cuts the remaining chance.
SENIORITY = [
    (("chief", "vp ", "vice president", "svp", "evp", "head of", "president"), 0.06),
    (("principal", "distinguished", "director"), 0.14),
    (("staff ", "staff,"), 0.22),
    (("senior", "sr.", "sr ", "lead "), 0.45),
    (("iii", " iv"), 0.5),
    (("associate", "junior", "jr.", "entry level", "entry-level",
      "coordinator", "assistant", "apprentice"), 1.25),
]

# Companies whose hiring bar is the hardest in the industry. A cold application
# from a self-taught candidate with no engineering employment is a long shot at
# these regardless of how well the posting matches, and saying otherwise wastes
# the owner's day. This is about the screen, never about the work.
TIER1 = {
    "anthropic", "openai", "databricks", "stripe", "figma", "ramp", "linear",
    "cloudflare", "reddit", "robinhood", "discord", "airbnb", "coinbase",
    "palantir", "vercel", "modal", "scaleai", "deel", "supabase", "replit",
}

# Requirements that gate on credentials he does not have.
DEGREE_REQ = re.compile(
    r"(bachelor'?s? degree (?:is )?(?:required|or equivalent)?"
    r"|b\.?s\.?/b\.?a\.?|requires? a (?:ba|bs|bachelor)"
    r"|master'?s? degree|phd|ph\.d)", re.I)
DEGREE_FLEX = re.compile(
    r"(or equivalent (?:practical )?experience|equivalent combination"
    r"|degree or equivalent|in lieu of a degree|no degree required"
    r"|we (?:do not|don'?t) require a degree"
    r"|equivalent practical experience)", re.I)
YEARS_REQ = re.compile(r"(\d{1,2})\+?\s*(?:-\s*\d{1,2}\s*)?years?", re.I)
CLEARANCE = re.compile(r"(security clearance|ts/sci|top secret|public trust|polygraph)", re.I)

# Language a posting uses when it genuinely values builders over pedigree. These
# are the postings where his profile wins, so they are worth finding explicitly.
# Employers that have already published fair-chance language. California requires
# most of them to consider a record individually, and the ones that say so up front
# are strictly better places to spend an application on.
FAIR_CHANCE = re.compile(
    r"(fair chance|qualified applicants with (?:arrest and )?conviction records"
    r"|criminal histories in a manner consistent"
    r"|ban[- ]the[- ]box|second chance employer"
    r"|los angeles fair chance|san francisco fair chance ordinance)", re.I)

# Roles where an eight-year-old possession charge is worth knowing about in
# advance. None of these are rejections - they are a heads-up so a background
# question is never a surprise mid-process.
BACKGROUND_SENSITIVE = {
    "federal or government contract": re.compile(
        r"(federal government|public trust|government contract|gsa |fedramp"
        r"|us citizenship (?:is )?required)", re.I),
    "finance or FINRA": re.compile(
        r"(finra|series 7|series 63|broker[- ]dealer|fingerprint|"
        r"banking regulation|fdic)", re.I),
    "healthcare or vulnerable populations": re.compile(
        r"(hipaa|patient care|childcare|minors|vulnerable adults|school district"
        r"|clinical setting)", re.I),
    "commercial driving": re.compile(
        r"(cdl|dot (?:physical|regulated)|motor vehicle record|mvr"
        r"|clean driving record)", re.I),
    "standard background check": re.compile(
        r"(background (?:check|screening)|criminal background|pre[- ]employment "
        r"screening)", re.I),
}

PEDIGREE_FRIENDLY = re.compile(
    r"(what you'?ve built|show us what you|portfolio|side projects?|"
    r"self[- ]taught|non[- ]traditional background|slope over intercept|"
    r"care less about where you|bootcamp|career changer|we hire for potential|"
    r"open source contributions)", re.I)

# Competencies from config/evidence_claims.yaml, mapped to the words a posting
# uses for them. A hit means he can point at a real artifact, not just a claim.
EVIDENCE_SIGNALS = {
    "agent_systems": ["agent", "orchestration", "multi-agent", "tool use",
                      "workflow automation", "llm routing"],
    "retrieval_rag": ["rag", "retrieval", "embedding", "vector", "semantic search",
                      "knowledge base", "bm25"],
    "model_routing": ["llm gateway", "model routing", "inference", "openai api",
                      "anthropic", "prompt", "token", "cost optimization"],
    "model_training": ["fine-tun", "lora", "qlora", "training", "gpu", "hugging face",
                       "quantiz", "evaluation harness"],
    "infrastructure": ["postgres", "redis", "docker", "systemd", "caddy", "nginx",
                       "cloudflare", "linux", "ci/cd", "terraform", "deployment"],
    "integrations_auth": ["api", "oauth", "sso", "webhook", "integration", "mcp",
                          "authentication", "rest", "sdk"],
    "customer_delivery": ["onboarding", "implementation", "customer", "stakeholder",
                          "training", "enablement", "poc", "proof of concept",
                          "discovery", "demo"],
    "sales_leadership": ["quota", "pipeline", "closing", "revenue", "account",
                         "prospect", "negotiat", "crm", "salesforce"],
    "product_engineering": ["python", "javascript", "typescript", "sql", "bash",
                            "git", "open source", "shipped"],
}

GRADE_BANDS = [
    (88, "A+"), (81, "A"), (75, "A-"), (69, "B+"), (62, "B"), (56, "B-"),
    (48, "C+"), (40, "C"), (30, "D"), (0, "F"),
]


def letter(value: int) -> str:
    for floor, mark in GRADE_BANDS:
        if value >= floor:
            return mark
    return "F"


@dataclass
class Grade:
    fit: int
    odds: int
    grade_value: int
    grade: str
    lane: str
    track: str = "chase"         # "chase" (never stop) or "earn" (today)
    place: dict = field(default_factory=dict)
    pay: dict = field(default_factory=dict)
    # named subscores, all 0-100, all shown in the UI so a rank is explainable
    capability: int = 0
    evidence: int = 0
    location: int = 0
    compensation: int = 0
    seniority_reach: int = 0
    access: int = 0
    exit_cost: int = 40          # how hard it would be to leave this cleanly
    background_flags: list = field(default_factory=list)  # heads-up, never a reject
    fair_chance: bool = False
    # "can we get him in with the right coaching and prep, and how long does it
    # take". Days of focused prep before he should apply; 0 means apply today.
    days_to_ready: int = 0
    readiness: str = "ready_now"
    fit_penalty: int = 0         # applied for taking on responsibility at low pay
    reasons: list = field(default_factory=list)
    gaps: list = field(default_factory=list)
    hooks: list = field(default_factory=list)
    matched_evidence: list = field(default_factory=list)
    blocker: str | None = None
    study_plan: list = field(default_factory=list)
    model: str = "deterministic-v3"

    def as_dict(self) -> dict:
        return asdict(self)


def _lane(title: str, blob: str):
    """Return (lane, hits) for the best-matching lane.

    Weighted heavily toward the title: a description that happens to mention
    inventory does not make a Backend Engineer posting warehouse work.
    """
    best, best_hits, best_score = "operations", [], -1.0
    for name, terms in LANES.items():
        t_hits = [t for t in terms if t in title]
        b_hits = [t for t in terms if t in blob and t not in t_hits]
        score = 3.0 * len(t_hits) + 0.35 * len(b_hits)
        if score > best_score:
            best, best_hits, best_score = name, t_hits + b_hits, score
    # No title signal at all means we are guessing from body text, and body text
    # lies: "Software Engineer L3" landed in the warehouse lane because its
    # description mentioned inventory and logistics. With no title match we return
    # no hits, which caps capability at 12 and keeps the posting out of the queues.
    if not any(t in title for t in LANES[best]):
        return best, []
    return best, best_hits


def _seniority_mult(title: str) -> float:
    t = f" {title.lower()} "
    for markers, mult in SENIORITY:
        if any(m in t for m in markers):
            return mult
    return 1.0


def _years_demanded(text: str) -> int:
    """Largest 'N years' requirement in the first part of the posting."""
    return max((int(m.group(1)) for m in YEARS_REQ.finditer(text[:4000])
                if int(m.group(1)) <= 25), default=0)


def deterministic(row, filters=None, profile=None) -> Grade:
    """Free pass, run on every posting. Never calls a model."""
    profile = profile or candidate.load()
    policy = profile["constraints"]["compensation_policy"]
    want = candidate.willingness()
    primary = want.get("chase_target_usd") or policy["primary_target_usd"]
    floor = want.get("pay_floor_usd") or policy["fallback_floor_usd"]
    lead_threshold = (want.get("responsibility_at_low_pay", {})
                      .get("leadership_pay_threshold_usd", 85_000))

    title = (row["title"] or "")
    desc = (row["description"] or "")
    title_l = title.lower()
    blob = f"{title_l} {desc.lower()}"

    # The employing entity's name is geography as well: a "3M Poland Employment"
    # posting is in Poland no matter how the location field reads.
    place = geo.resolve(f"{title} {row['company'] or ''}", row["location"] or "",
                        desc, bool(row["remote"]))
    pay = comp.parse(desc, (row["compensation_text"] if "compensation_text" in row.keys()
                            else "") or "", title)
    lane, lane_hits = _lane(title_l, blob)

    track = "earn" if lane in EARN_LANES else "chase"
    g = Grade(fit=0, odds=0, grade_value=0, grade="F", lane=lane, track=track,
              place=place.as_dict(), pay=pay.as_dict())

    # --- hard stops -------------------------------------------------------
    hard = next((h for h in HARD_NO if h in title_l), None)
    if hard:
        g.blocker = f'Ruled out permanently: "{hard}".'
        g.reasons = [g.blocker]
        return g
    cred = next((c for c in CREDENTIALED if c in title_l), None)
    if cred:
        g.blocker = f'Requires a licence he does not hold ("{cred.strip()}").'
        g.reasons = [g.blocker]
        return g
    if CLEARANCE.search(desc[:6000]):
        g.blocker = "Requires an active security clearance."
        g.reasons = [g.blocker]
        return g
    if not place.eligible:
        g.blocker = place.blocker or place.reason
        g.reasons = [place.reason]
        g.location = geo.location_score(place)
        return g
    # Owner floor: over $50k for anything, career or bridge. Only a *published*
    # number can disqualify - an estimate is our guess and never his answer.
    if pay.confidence == "stated" and (pay.top or 0) < floor:
        g.blocker = (f"Published pay tops out at ${pay.top:,}, under his "
                     f"${floor:,} floor.")
        g.reasons = [g.blocker]
        g.pay = pay.as_dict()
        return g

    # --- capability: does the work match what he can do -------------------
    # A posting with no lane vocabulary at all is not his work, whatever else it
    # mentions. "Data Center Electrical Engineer" ranked highly on the first pass
    # purely on generic words, so zero lane hits now caps capability hard.
    lane_weight = {"solutions": 1.0, "platform": 0.85, "delivery": 0.92,
                   "operations": 0.78, "bridge": 0.7}[lane]
    if not lane_hits:
        g.capability = 12
        g.gaps.append("Nothing in this posting matches the kind of work he does.")
    else:
        g.capability = min(100, int((26 + 13 * min(len(lane_hits), 5)) * lane_weight
                                    + (8 if len(lane_hits) >= 3 else 0)))

    # --- evidence: can he PROVE it with a named artifact ------------------
    matched = []
    for competency, signals in EVIDENCE_SIGNALS.items():
        hits = sum(1 for s in signals if s in blob)
        if hits:
            matched.append((competency, hits))
    matched.sort(key=lambda x: -x[1])
    g.matched_evidence = [c for c, _ in matched[:5]]
    g.evidence = min(100, 22 + 9 * sum(h for _, h in matched[:6]))

    # Work outside tech is graded on what transfers, never on industry tenure.
    # A Home Depot GM posting is materials, crews, scheduling, hiring and P&L -
    # all of which he has actually done, just not in home improvement.
    transferred = []
    for tid, spec in TRANSFERABLE.items():
        if sum(1 for sig in spec["signals"] if sig in blob) >= 2:
            transferred.append(tid)
            g.hooks.append(spec["claim"])
    if transferred:
        g.matched_evidence += transferred
        g.evidence = min(100, g.evidence + 14 * len(transferred))
        if track == "earn":
            g.reasons.append(
                "Judged on transferable record, not industry tenure: he has not "
                "held this title, but he has run the P&L, the crews and the hiring.")

    # --- location ---------------------------------------------------------
    g.location = geo.location_score(place)

    # --- compensation -----------------------------------------------------
    g.compensation = comp.comp_score(pay, primary, floor)

    # --- odds: the half the old scorer never computed ---------------------
    # Base rate for a cold application from a strong but non-traditional
    # candidate. Every obstacle multiplies it down; only genuine advantages
    # multiply it up. Nothing here can reach certainty, because nothing about a
    # cold application is certain.
    odds = 38.0

    sm = _seniority_mult(title_l)
    odds *= sm
    g.seniority_reach = max(0, min(100, int(50 * sm) if sm < 1 else 72))
    if sm <= 0.25:
        g.gaps.append("Principal/Staff/Director level: they will want a decade of "
                      "this exact title. He has none of it on paper.")
    elif sm <= 0.5:
        g.gaps.append("Senior-level title; expect them to screen for prior "
                      "senior experience in this function.")

    years = _years_demanded(desc)
    if years >= 10:
        odds *= 0.42
        g.gaps.append(f"Asks for {years}+ years in this function. His 15 years are "
                      f"in sales, not in this title.")
    elif years >= 7:
        odds *= 0.6
        g.gaps.append(f"Asks for {years}+ years in this function.")
    elif years >= 5:
        odds *= 0.78

    if (row["company"] or "").lower() in TIER1:
        odds *= 0.45
        g.gaps.append(f"{row['company']} screens against an extremely deep applicant "
                      f"pool. Worth applying, but not worth counting on.")

    if DEGREE_REQ.search(desc) and not DEGREE_FLEX.search(desc):
        odds *= 0.55
        g.gaps.append("States a degree requirement with no equivalent-experience "
                      "clause; he is self-taught with no degree.")
    elif DEGREE_FLEX.search(desc):
        odds *= 1.3
        g.reasons.append("Accepts equivalent experience in place of a degree.")

    if PEDIGREE_FRIENDLY.search(desc):
        odds *= 1.45
        g.reasons.append("Posting explicitly values what a candidate has built over "
                         "where they trained - his strongest possible framing.")

    # Background context. A single eight-year-old possession charge is not a
    # rejection anywhere here, and California's Fair Chance Act keeps it out of
    # the conversation until after an offer. These flags exist so a background
    # question never arrives as a surprise, and so employers who have already
    # said they do not care get preferred.
    if FAIR_CHANCE.search(desc):
        g.fair_chance = True
        odds *= 1.15
        g.reasons.append("Publishes fair-chance hiring language - they have already "
                         "said a record is considered individually.")
    for label, pattern in BACKGROUND_SENSITIVE.items():
        if pattern.search(desc):
            g.background_flags.append(label)

    # The bridge itself: roles that need BOTH halves are where he beats people
    # who only have one. This is the whole thesis of the search.
    has_sales = any(w in blob for w in ("customer", "client", "stakeholder", "quota",
                                        "revenue", "sales", "presales", "demo",
                                        "discovery", "enablement", "account"))
    has_tech = any(w in blob for w in ("api", "python", "sql", "technical", "engineer",
                                       "integration", "architecture", "code",
                                       "infrastructure", "platform"))
    if has_sales and has_tech:
        odds *= 1.55
        g.reasons.append("Wants the technical and the customer-facing half at once - "
                         "the combination is his differentiator, not a compromise.")
    elif has_tech and not has_sales:
        odds *= 0.5
        g.gaps.append("Pure engineering role; he would be screened against candidates "
                      "holding salaried engineering titles.")
    elif has_sales and not has_tech:
        odds *= 1.2

    if lane in ("operations", "delivery", "bridge"):
        odds *= 1.2      # closest to work he has actually been paid to do
    if not lane_hits:
        odds *= 0.3

    # Compress the top end. Everything was landing on the cap, which made the
    # ranking useless exactly where it matters most. Nothing about a cold
    # application deserves 88%.
    if odds > 55:
        odds = 55 + (odds - 55) ** 0.55
    g.odds = max(2, min(82, int(round(odds))))
    g.access = g.odds

    # Exit cost. Owner directive 2026-08-29: at bridge pay he would rather NOT be
    # "head of something", because he intends to leave for the career job and does
    # not want to leave people stranded. "If it's 50k and I'm highly replaceable,
    # that's awesome." So responsibility is a COST at low pay, not a bonus.
    leads_people = any(w in title_l for w in (
        "general manager", "store manager", "head of", "director", "branch manager",
        "district manager", "principal", "chief", "vp ", "lead ", "supervisor",
        "foreman", "crew lead"))
    top_pay = pay.top or 0
    if track == "earn" and leads_people and top_pay < lead_threshold:
        g.exit_cost = 80
        g.fit_penalty = 16
        g.gaps.append(
            "Leadership title at bridge pay. He would be the one people depend on, "
            "and he plans to leave when the career offer lands - taking this puts "
            "him in a bad spot, not a good one.")
    elif track == "earn" and not leads_people:
        g.exit_cost = 15
        g.fit_penalty = -8      # a bonus: clean to start, clean to leave
        g.reasons.append(
            "Replaceable individual-contributor role - he can start fast and leave "
            "cleanly when the career job lands. That is exactly what he asked for.")
    else:
        g.exit_cost = 40

    # --- fit --------------------------------------------------------------
    g.fit = max(0, min(100, int(
        0.34 * g.capability + 0.22 * g.evidence
        + 0.26 * g.location + 0.18 * g.compensation) - g.fit_penalty))

    # --- grade: expected value, not preference ----------------------------
    g.days_to_ready, g.readiness = _readiness(g)
    g.grade_value = _blend(g.fit, g.odds)
    g.grade = letter(g.grade_value)

    if pay.confidence == "stated":
        g.reasons.append(
            f"Published pay ${pay.low:,}-${pay.high:,} ({pay.kind}).")
    else:
        g.gaps.append("No pay range published; the band shown is an estimate from "
                      "the title, not a number from the employer.")
    g.reasons.append(place.reason)
    return g


def _readiness(g: "Grade"):
    """How much focused prep stands between him and a credible application.

    A gap is an assignment, not a verdict - the owner has explicitly asked to be
    given coursework. This turns each gap into a horizon he can plan against, and
    says "not realistic" out loud when that is the honest answer.
    """
    horizons = (candidate.thresholds().get("readiness", {})
                .get("horizons", {"ready_now": 0, "days_3": 3,
                                  "weeks_2": 14, "weeks_6": 42}))
    hard_gaps = sum(1 for gap in g.gaps
                    if any(w in gap.lower() for w in
                           ("degree", "years", "principal", "staff", "director",
                            "salaried engineering")))
    if g.odds < 8:
        return (horizons.get("weeks_6", 42), "not_realistic")
    if hard_gaps >= 2:
        return (horizons.get("weeks_6", 42), "weeks_6")
    if hard_gaps == 1:
        return (horizons.get("weeks_2", 14), "weeks_2")
    if g.capability < 45 or g.evidence < 45:
        return (horizons.get("days_3", 3), "days_3")
    return (horizons.get("ready_now", 0), "ready_now")


READINESS_LABEL = {
    "ready_now": "Apply today",
    "days_3": "2-3 days of prep first",
    "weeks_2": "2 weeks of focused study",
    "weeks_6": "6 weeks - only worth it for a chase role",
    "not_realistic": "Not a realistic target right now",
}


def _blend(fit: int, odds: int) -> int:
    """Expected value with a floor, so a strong-fit long shot still ranks above
    a weak-fit sure thing, but never above a strong-fit likely win."""
    ev = (fit * odds) / 100.0
    return int(round(0.62 * ev + 0.23 * fit + 0.15 * odds))


# --- LLM pass -------------------------------------------------------------

SYSTEM = """You grade job postings for one specific candidate. You are the hiring
manager's screener, not the candidate's friend. Your job is accuracy, not comfort.

CANDIDATE (this is the whole truth; never assume anything beyond it):
{profile}

You return TWO independent numbers.

FIT 0-100: how good this job is FOR HIM. Pay, location, whether the work is the
technical+customer "bridge" he is targeting, whether he would still want it in
three years.

ODDS 0-100: the realistic probability a recruiter screens him IN. Be harsh and
concrete. He has no degree, no salaried engineering job title, and 15 years of
sales history. A Principal/Staff/Director title at a top-tier company is a long
shot no matter how good his projects are - say so with a number under 15. A role
that names equivalent experience, or wants a builder who can also talk to
customers, is genuinely reachable - say so with a number over 60.

Rules:
- Never invent employment, titles, dates, or a degree.
- A missing requirement is a GAP, stated plainly. Do not soften it.
- HOOKS must reference something in his evidence list that this posting actually
  asks for. No generic flattery.
- STUDY_PLAN: if a gap is closable before an interview, give 1-3 concrete items.
  He has asked to be assigned work. An empty list is fine when nothing would help.
- DAYS_TO_READY: how many days of focused prep (about 12 hours a week) stand
  between him and a credible application. 0 means apply today. Say a big number,
  or refuse the role, when that is the truth.

You are NOT asked "how do I get this person a job in AI". You are asked: how do
their existing skills apply here, do they fit, could the right coaching get them
in, and how long would that take.

Return ONLY this JSON object:
{{"fit": int, "odds": int, "lane": "solutions|platform|delivery|operations|bridge",
  "days_to_ready": int, "reasons": [str], "gaps": [str], "hooks": [str],
  "study_plan": [str], "one_line": str}}"""


def _profile_brief() -> str:
    p = candidate.load()
    claims = candidate.claims().get("claims", [])
    lines = [
        f"Name: {p['identity']['name']}, {p['identity']['location']}",
        f"Education: {p['identity']['education']}",
        f"Languages: {', '.join(p['identity']['languages'])}",
        "Employment history: 15 years in direct sales, sales training, sales "
        "management, and founder/operator roles (Vivint, SolarCity, Fusion Power, "
        "Sun Sponge). NO salaried engineering employment, ever.",
        "Built and operates (founder/solo work, verifiable, not a salaried title):",
    ]
    lines += [f"  - [{c['competency']}] {c['claim']}" for c in claims]
    lines.append("Wants: remote-first US, or Southern California onsite. Target "
                 "$120k+; will take $50k+ if remote or immediate. Will not take "
                 "field/door-to-door/territory sales again at any price.")
    return "\n".join(lines)


def llm_pass(row, base: Grade, effort: str = "high") -> Grade:
    """Refine a deterministic grade with a model. Returns `base` unchanged on any
    failure - a grading outage must never silently downgrade a real posting."""
    from . import llm   # imported late so the deterministic path needs no network

    desc = (row["description"] or "")[:7000]
    user = (f"POSTING\nTitle: {row['title']}\nCompany: {row['company']}\n"
            f"Location as listed: {row['location']}\n"
            f"Resolved location: {base.place['scope']} / {base.place['country']} "
            f"- {base.place['reason']}\n"
            f"Pay: {base.pay['low']}-{base.pay['high']} "
            f"({base.pay['confidence']}, {base.pay['kind']})\n\n"
            f"DESCRIPTION\n{desc}")
    try:
        got = llm.chat_json(
            [{"role": "system", "content": SYSTEM.format(profile=_profile_brief())},
             {"role": "user", "content": user}],
            effort=effort, max_tokens=3000)
    except Exception as exc:                      # noqa: BLE001 - never fail a run
        base.reasons.append(f"Model grading unavailable ({type(exc).__name__}); "
                            f"deterministic grade shown.")
        return base

    out = Grade(**base.as_dict())
    out.fit = max(0, min(100, int(got.get("fit", base.fit))))
    out.odds = max(1, min(99, int(got.get("odds", base.odds))))
    if got.get("lane") in LANES:
        out.lane = got["lane"]
    for key in ("reasons", "gaps", "hooks", "study_plan"):
        vals = [str(x).strip() for x in (got.get(key) or []) if str(x).strip()]
        if vals:
            setattr(out, key, vals[:5])
    if isinstance(got.get("days_to_ready"), (int, float)):
        out.days_to_ready = max(0, min(180, int(got["days_to_ready"])))
        out.readiness = ("ready_now" if out.days_to_ready == 0 else
                         "days_3" if out.days_to_ready <= 4 else
                         "weeks_2" if out.days_to_ready <= 16 else
                         "weeks_6" if out.days_to_ready <= 45 else "not_realistic")
    one = str(got.get("one_line", "")).strip()
    if one:
        out.reasons = [one] + [r for r in out.reasons if r != one]
    # Location and hard blockers stay deterministic. A model does not get to
    # decide that a Shenzhen role is commutable from Anaheim.
    out.location = base.location
    out.blocker = base.blocker
    out.grade_value = _blend(out.fit, out.odds)
    out.grade = letter(out.grade_value)
    out.model = "glm-graded-v3"
    return out


VERDICTS = {
    "APPLY_NOW":   "Apply today. Strong fit and a real chance.",
    "APPLY_SOON":  "Worth a tailored application this week.",
    "STRETCH":     "You would want it; the odds are long. Apply if you have time.",
    "EARN_NOW":    "Take the interview. It pays, and you would likely get it.",
    "EARN_SOON":   "Reachable earn work. Worth an application this week.",
    "BRIDGE":      "Reachable and pays the bills, but not the destination.",
    "PREP_FIRST":  "Close a named gap before applying.",
    "PASS":        "Do not spend time here.",
}


def verdict(g: Grade, floor: int, primary: int) -> str:
    """Route a grade into a queue. Reads off both axes, never off pay alone."""
    if g.blocker:
        return "PASS"
    top = g.pay.get("high") or g.pay.get("low") or 0
    stated = g.pay.get("confidence") == "stated"
    # Bridge work is judged on getting hired and getting paid, not on whether
    # it is the destination. A replaceable $60k role he lands is a good outcome.
    if g.track == "earn":
        if g.odds >= 45 and (top >= floor or not stated):
            return "EARN_NOW"
        if g.odds >= 28:
            return "EARN_SOON"
        return "PREP_FIRST" if g.grade_value >= 35 else "PASS"
    if g.grade_value >= 72 and g.odds >= 45:
        return "APPLY_NOW"
    if g.grade_value >= 60 and g.odds >= 35:
        return "APPLY_SOON"
    if g.odds >= 55 and (top >= floor or not stated):
        return "BRIDGE"
    if g.fit >= 70 and g.odds < 35:
        return "STRETCH"
    if g.grade_value >= 40:
        return "PREP_FIRST"
    return "PASS"
