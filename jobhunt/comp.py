"""Pull the pay range out of a posting body.

Why this exists: every one of the 4,517 harvested postings had `salary_max = NULL`,
because the ATS APIs almost never populate a structured salary field. The scorer's
bridge queue required `salary_max >= 50000`, so the condition could never be true
and the bridge queue was permanently empty. That was read as "nothing he qualifies
for", when in fact nothing had ever been measured.

The pay is usually in the description text, not a field. California, New York,
Colorado, Washington and Illinois pay-transparency laws force US employers to
publish a range in the posting body, so parsing the body recovers most of it.

Everything here reports its own confidence. A parsed range is `stated`; a range
inferred from the title's seniority is `estimated` and is never allowed to satisfy
a hard compensation gate on its own.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, asdict

# Postings arrive as raw ATS HTML. The ranges are separated by entities and
# typographic dashes ("$240,000 &mdash; $315,000 USD"), which is why the first
# pass here recovered only single figures: the range separator never matched.
_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")


def _clean(text: str) -> str:
    return (html.unescape(text or "")
            .translate(_DASHES)
            .replace("\xa0", " "))


# $120,000 - $180,000  /  $120K-$180K  /  120,000 to 180,000 USD
_RANGE = re.compile(
    r"\$?\s*(\d{2,3}(?:,\d{3})|\d{2,3}(?:\.\d)?\s*k)\b"
    r"\s*(?:-{1,3}|to|through|and|up to)\s*"
    r"\$?\s*(\d{2,3}(?:,\d{3})|\d{2,3}(?:\.\d)?\s*k)\b",
    re.I,
)
# a single figure: "$145,000 per year", "$72K annually", "base salary of $95,000"
_SINGLE = re.compile(
    r"\$\s*(\d{2,3}(?:,\d{3})|\d{2,3}(?:\.\d)?\s*k)\b"
    r"(?:\s*(?:per year|/ ?yr|/ ?year|annually|annualized|base|salary))?",
    re.I,
)
# hourly: "$32.50/hour", "$28 - $35 per hour"
_HOURLY = re.compile(
    r"\$\s*(\d{1,3}(?:\.\d{1,2})?)\s*(?:-|to)?\s*\$?\s*(\d{1,3}(?:\.\d{1,2})?)?"
    r"\s*(?:per hour|/ ?hour|/ ?hr|an hour|hourly)",
    re.I,
)

# Text near the number that says it is not annual base pay.
_NOT_SALARY = re.compile(
    r"(revenue|arr|funding|raised|valuation|quota|pipeline|bonus pool|"
    r"equity value|market cap|budget of|savings of|contract value)",
    re.I,
)
# Sections that mean the number IS pay.
_PAY_CONTEXT = re.compile(
    r"(salary|compensation|pay range|base pay|base salary|annual|ote|"
    r"on[- ]target earnings|total cash|hiring range|expected range|pay scale)",
    re.I,
)

_OTE = re.compile(r"(ote|on[- ]target earnings|total (?:target )?compensation)", re.I)

# Seniority to a defensible US market band, used only when nothing is published.
# These are ranges, not promises, and are marked `estimated` so no gate trusts them.
SENIORITY_BANDS = [
    (("chief", "vp ", "vice president", "svp", "evp", "head of"), 200_000, 350_000),
    (("principal", "staff", "distinguished", "director"), 175_000, 260_000),
    (("senior", "sr.", "sr ", "lead ", "manager"), 130_000, 190_000),
    (("associate", "junior", "jr.", "entry", "i ", " i", "coordinator",
      "assistant", "apprentice", "intern"), 50_000, 80_000),
]
DEFAULT_BAND = (90_000, 140_000)   # unmarked mid-level individual contributor


@dataclass
class Pay:
    low: int | None
    high: int | None
    kind: str          # "base", "ote", "hourly-converted"
    confidence: str    # "stated" | "estimated" | "unknown"
    text: str          # the snippet we parsed, for the UI to show verbatim

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def top(self) -> int | None:
        """Best single number to compare against a policy threshold."""
        return self.high or self.low


def _num(tok: str) -> int:
    t = tok.strip().lower().replace(",", "").replace(" ", "")
    if t.endswith("k"):
        return int(float(t[:-1]) * 1000)
    return int(float(t))


def _window(text: str, start: int, end: int, pad: int = 90) -> str:
    return text[max(0, start - pad):min(len(text), end + pad)].replace("\n", " ").strip()


def _is_ote(body: str, start: int, end: int) -> bool:
    """Employers announce 'the range provided is OTE' well above the number, so
    look further back than the snippet we display."""
    return bool(_OTE.search(_window(body, start, end, pad=600)))


def parse(description: str, compensation_text: str = "", title: str = "") -> Pay:
    """Find a stated range; fall back to a labelled seniority estimate."""
    body = _clean(f"{compensation_text}\n{description or ''}")
    if not body.strip():
        return _estimate(title)

    # Annual range - the strongest signal.
    for m in _RANGE.finditer(body):
        lo, hi = _num(m.group(1)), _num(m.group(2))
        ctx = _window(body, m.start(), m.end())
        if _NOT_SALARY.search(ctx) and not _PAY_CONTEXT.search(ctx):
            continue
        if not (20_000 <= lo <= 900_000 and lo <= hi <= 900_000):
            continue
        kind = "ote" if _is_ote(body, m.start(), m.end()) else "base"
        return Pay(lo, hi, kind, "stated", ctx)

    # Hourly, converted at 2,080 hours.
    for m in _HOURLY.finditer(body):
        lo = float(m.group(1))
        hi = float(m.group(2)) if m.group(2) else lo
        if not (10 <= lo <= 400):
            continue
        ctx = _window(body, m.start(), m.end())
        return Pay(int(lo * 2080), int(hi * 2080), "hourly-converted", "stated", ctx)

    # A single annual figure inside an explicit pay sentence.
    for m in _SINGLE.finditer(body):
        val = _num(m.group(1))
        ctx = _window(body, m.start(), m.end())
        if not _PAY_CONTEXT.search(ctx) or _NOT_SALARY.search(ctx):
            continue
        if not (20_000 <= val <= 900_000):
            continue
        kind = "ote" if _is_ote(body, m.start(), m.end()) else "base"
        return Pay(val, val, kind, "stated", ctx)

    return _estimate(title)


def _estimate(title: str) -> Pay:
    t = f" {(title or '').lower()} "
    for markers, lo, hi in SENIORITY_BANDS:
        if any(mk in t for mk in markers):
            return Pay(lo, hi, "base", "estimated",
                       "No range published; estimated from the title's seniority.")
    lo, hi = DEFAULT_BAND
    return Pay(lo, hi, "base", "estimated",
               "No range published; estimated as a mid-level US individual "
               "contributor role.")


def comp_score(pay: Pay, primary_target: int, floor: int) -> int:
    """0-100 on how well the pay meets policy.

    An estimate never scores as confidently as a published range - an unpublished
    band gets pulled toward the middle so a guess cannot outrank a real number.
    """
    top = pay.top or 0
    if top >= primary_target:
        raw = 100
    elif top >= floor:
        span = max(1, primary_target - floor)
        raw = 50 + int(50 * (top - floor) / span)
    elif top > 0:
        raw = max(10, int(50 * top / max(1, floor)))
    else:
        raw = 45
    if pay.confidence != "stated":
        raw = int(round(raw * 0.6 + 45 * 0.4))   # shrink guesses toward neutral
    return max(0, min(100, raw))
