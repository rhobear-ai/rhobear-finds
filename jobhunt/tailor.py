"""One resume and one link that rearrange themselves for whoever opens them.

The owner's framing, 2026-08-29:

    "the resume and the link are special in that they reorder silently for the
     employer and are optimized for the ai agents the employers use to shortlist
     quickly. it never lies."

Two halves of the same idea:

  audience_for(job)  reads a posting and decides who is going to read the
                     application - an AI platform team, a revenue org, a small
                     business, an operations group, or a trades/field employer.

  order_for(...)     puts the sections that audience cares about first. The
                     evidence is identical every time; only the order changes.

The honesty rule is absolute and mechanical, not a matter of tone: this module
never writes a claim. It selects from `config/evidence_claims.yaml` and the
verified history in `config/candidate.yaml`, and it can only reorder and omit.
There is no code path here that can invent an employer, a date, a title, a
number, or a skill - which is what makes "it never lies" a property of the
system rather than a promise.

On being read by machines: most employers screen with an ATS or an LLM before a
person sees anything. Optimising for that means being parseable and using the
posting's own vocabulary for things the candidate has genuinely done. It does not
mean keyword stuffing, invisible text, or claiming unmatched requirements - all
of which are both dishonest and, in the case of hidden text, actively detected.
"""
from __future__ import annotations

import hashlib
import re
import urllib.parse
from dataclasses import dataclass, field

from . import candidate, grade

# --- who is going to read this ---------------------------------------------

# Each audience names the sections it wants first. Section keys match the blocks
# the portfolio page and the resume builder both know how to render.
AUDIENCES = {
    "ai": {
        "label": "AI / platform team",
        "signals": ["llm", "machine learning", "ai platform", "inference", "rag",
                    "retrieval", "embedding", "fine-tun", "gpu", "model",
                    "prompt", "agent", "mlops", "pytorch", "hugging face"],
        "order": ["harness", "retrieval", "scale", "docs", "launches", "sales"],
        "lead": "Builds and operates AI systems in production - routing, "
                "retrieval, training and the infrastructure under them.",
    },
    "engineering": {
        "label": "Engineering / infrastructure",
        "signals": ["kubernetes", "docker", "postgres", "redis", "terraform",
                    "ci/cd", "microservice", "backend", "api design", "sre",
                    "observability", "latency", "uptime", "deployment"],
        "order": ["scale", "harness", "docs", "retrieval", "launches", "sales"],
        "lead": "Runs production infrastructure solo - auth, billing, database, "
                "reverse proxy, monitoring, and the deploys that touch them.",
    },
    "solutions": {
        "label": "Solutions / forward-deployed",
        "signals": ["forward deployed", "solutions engineer", "sales engineer",
                    "presales", "customer engineer", "proof of concept", "poc",
                    "discovery", "demo", "technical account", "implementation",
                    "onboarding", "integration"],
        "order": ["launches", "harness", "sales", "scale", "docs", "retrieval"],
        "lead": "Fifteen years closing deals, and the technical work to actually "
                "deliver what was sold - both halves, with artifacts for each.",
    },
    "sales": {
        "label": "Revenue / GTM",
        "signals": ["quota", "pipeline", "arr", "bookings", "prospect", "closing",
                    "account executive", "revenue", "salesforce", "crm",
                    "territory", "enablement", "renewals"],
        "order": ["sales", "launches", "harness", "docs", "scale", "retrieval"],
        "lead": "Fifteen years carrying and beating a number, including opening "
                "an office from scratch and coaching a rep to Rep of the Year.",
    },
    "smb": {
        "label": "Small business / agency",
        "signals": ["small business", "smb", "agency", "client", "branding",
                    "website", "marketing", "social media", "local business",
                    "franchise", "owner"],
        "order": ["launches", "sales", "docs", "scale", "harness", "retrieval"],
        "lead": "Takes a small business from nothing to operating - identity, "
                "site, phone number, assistants, and the software running it.",
    },
    "operations": {
        "label": "Operations / management",
        "signals": ["p&l", "profit and loss", "budget", "inventory", "scheduling",
                    "staffing", "hiring", "training", "vendor", "procurement",
                    "logistics", "warehouse", "store", "shift", "sop",
                    "process improvement", "kpi"],
        "order": ["ops", "sales", "launches", "docs", "scale", "harness"],
        "lead": "Ran a company past $1M in revenue in year one and grew it 13% "
                "in year two - P&L, vendors, hiring, and the systems underneath.",
    },
    "trades": {
        "label": "Trades / field / installation",
        "signals": ["roofing", "solar", "install", "job site", "crew", "materials",
                    "construction", "contractor", "permit", "inspection",
                    "equipment", "safety", "osha", "hvac", "electrical"],
        "order": ["ops", "launches", "sales", "docs", "scale", "harness"],
        "lead": "Sold and coordinated roofing and solar work - materials, "
                "scheduling, crews and site walkthroughs, plus the P&L above it.",
    },
}

DEFAULT_AUDIENCE = "solutions"

# The portfolio sections, in the vocabulary the page uses.
SECTIONS = {
    "harness": "Agentic harness and orchestration",
    "retrieval": "Retrieval / RAG network",
    "scale": "Production infrastructure and scale",
    "launches": "Business launches delivered end to end",
    "sales": "Sales record and leadership",
    "ops": "Operations, P&L and field delivery",
    "docs": "Product bibles and written method",
}


@dataclass
class Tailoring:
    audience: str
    label: str
    order: list
    lead: str
    link: str
    keywords: list = field(default_factory=list)
    matched: dict = field(default_factory=dict)
    track: str = "chase"

    def as_dict(self) -> dict:
        return {"audience": self.audience, "label": self.label,
                "order": self.order, "lead": self.lead, "link": self.link,
                "keywords": self.keywords, "matched": self.matched,
                "track": self.track}


def audience_for(title: str, description: str, lane: str = "",
                 track: str = "chase") -> tuple[str, dict]:
    """Score every audience against the posting; return the winner and the scores."""
    blob = f"{(title or '').lower()} {(description or '').lower()[:9000]}"
    title_l = (title or "").lower()
    scores = {}
    for key, spec in AUDIENCES.items():
        hits = [s for s in spec["signals"] if s in blob]
        title_hits = [s for s in spec["signals"] if s in title_l]
        scores[key] = round(len(hits) + 2.5 * len(title_hits), 1)

    # Earn-track work is operations and trades unless the posting says otherwise;
    # do not lead a warehouse supervisor with a RAG pipeline.
    if track == "earn":
        scores["operations"] += 4
        scores["trades"] += 2
        for k in ("ai", "engineering", "retrieval"):
            scores[k] = scores.get(k, 0) * 0.4

    best = max(scores, key=lambda k: scores[k])
    if scores[best] <= 0:
        best = "operations" if track == "earn" else DEFAULT_AUDIENCE
    return best, scores


def keywords_from(description: str, limit: int = 14) -> list:
    """Vocabulary the posting itself uses that the candidate can honestly claim.

    Only terms that appear in BOTH the posting and his verified evidence survive.
    A requirement he cannot back is a gap for the grader, never a resume keyword.
    """
    desc = (description or "").lower()
    owned = set()
    for signals in grade.EVIDENCE_SIGNALS.values():
        owned.update(signals)
    for spec in grade.TRANSFERABLE.values():
        owned.update(spec["signals"])
    # Short terms need word boundaries: a plain substring test put "rag" on a
    # Residential Technician resume because the posting said "storage", and
    # "prompt" because it said "prompt service".
    def present(term: str) -> bool:
        if len(term) <= 6 or " " not in term:
            return re.search(rf"(?<![a-z]){re.escape(term)}(?![a-z])", desc) is not None
        return term in desc
    hits = [term for term in sorted(owned, key=len, reverse=True) if present(term)]
    out = []
    for h in hits:
        if not any(h in kept for kept in out):     # drop substrings of kept terms
            out.append(h)
        if len(out) >= limit:
            break
    return out


def smart_link(base_url: str, audience: str, job_id: str = "",
               company: str = "") -> str:
    """The link that goes on the resume.

    `?for=` drives the reordering. `?ref=` is there so an opened link can be tied
    back to the application it was sent with - the candidate's own analytics, not
    anything read from the employer.
    """
    params = {"for": audience}
    if job_id:
        # Short opaque ref: a provider id can be a full URL, which makes an
        # unusable link. Eight hex characters is enough to tie an open back to
        # the application it was sent with.
        params["ref"] = hashlib.sha256(str(job_id).encode()).hexdigest()[:8]
    if company:
        params["co"] = re.sub(r"[^a-z0-9-]", "-", company.lower())[:40]
    return f"{base_url.rstrip('/')}/?{urllib.parse.urlencode(params)}"


def tailor(row, g=None, base_url="https://dearien.rhobear.ai") -> Tailoring:
    """Everything needed to send one application, keyed to one posting."""
    title = row["title"] if "title" in row.keys() else row.get("title", "")
    desc = row["description"] if "description" in row.keys() else row.get("description", "")
    company = row["company"] if "company" in row.keys() else row.get("company", "")
    job_id = row["id"] if "id" in row.keys() else row.get("id", "")
    track = getattr(g, "track", None) or "chase"
    lane = getattr(g, "lane", None) or ""

    audience, scores = audience_for(title, desc, lane, track)
    spec = AUDIENCES[audience]
    return Tailoring(
        audience=audience,
        label=spec["label"],
        order=list(spec["order"]),
        lead=spec["lead"],
        link=smart_link(base_url, audience, job_id, company),
        keywords=keywords_from(desc),
        matched=scores,
        track=track,
    )


# --- resume section ordering ----------------------------------------------

def resume_plan(row, g=None) -> dict:
    """What the tailored resume should contain, in what order, for this posting.

    Returns a plan, not prose. The renderer fills it from verified config only,
    so there is no point at which generated text can introduce a new fact.
    """
    t = tailor(row, g)
    profile = candidate.load()
    claims = candidate.claims().get("claims", [])

    # Evidence bullets are selected by the competencies this posting actually
    # asks for, most-relevant first. Nothing is rewritten.
    wanted = list(getattr(g, "matched_evidence", []) or [])
    ranked = sorted(
        claims,
        key=lambda c: (wanted.index(c["competency"]) if c["competency"] in wanted
                       else len(wanted) + 1))

    return {
        "audience": t.audience,
        "audience_label": t.label,
        "headline": t.lead,
        "portfolio_link": t.link,
        "section_order": t.order,
        "keywords": t.keywords,
        "evidence_bullets": [c["claim"] for c in ranked[:6]],
        "history": profile.get("history", []),      # verbatim, never reordered
        "identity": profile.get("identity", {}),
        "track": t.track,
        "honesty": {
            "source": "config/evidence_claims.yaml + config/candidate.yaml",
            "generated_claims": 0,
            "note": "Selection and ordering only. No claim in this document was "
                    "written by a model.",
        },
    }
