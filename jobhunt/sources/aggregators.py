"""Free public job-board APIs that carry the whole market, not just AI companies.

The board was 17 elite AI employers - Databricks, OpenAI, Stripe, Anthropic and
Cloudflare were 87% of 4,517 postings. That is the hardest hiring market on earth
and nothing else, which is why a $50k search returned nothing: there were no $50k
jobs in the corpus to find.

Each source here is a public, unauthenticated JSON endpoint published by the board
for aggregation. Same rules as the ATS adapters: no scraping, no login, no evasion.

  remotive   remote roles across every industry, salary often published
  jobicy     remote roles, strong on support/ops/marketing, has a US filter
  himalayas  remote roles with structured pay data
  arbeitnow  broad board; EU-heavy, so geo.py earns its keep here
  usajobs    federal jobs - huge $50-120k band, explicit grades and locations,
             needs a free API key in USAJOBS_API_KEY (skipped when absent)
"""
from __future__ import annotations

import os

from ._util import get, strip_html, is_remote

NAME = "aggregators"


def _row(provider, ext_id, company, title, location, url, desc,
         posted=None, remote=None, comp_text=""):
    return {
        "id": f"{provider}::{ext_id}",
        "provider": provider,
        "external_id": str(ext_id),
        "company": (company or "").strip(),
        "title": (title or "").strip(),
        "location": (location or "").strip(),
        "remote": is_remote(location, title) if remote is None else int(remote),
        "url": url or "",
        "direct_url": url or "",
        "description": strip_html(desc),
        "compensation_text": comp_text or "",
        "posted_at": posted,
    }


def remotive(token=""):
    """https://remotive.com/api/remote-jobs - public, no key."""
    data = get("https://remotive.com/api/remote-jobs").json()
    out = []
    for j in data.get("jobs", []):
        out.append(_row("remotive", j.get("id"), j.get("company_name"),
                        j.get("title"), j.get("candidate_required_location") or "Remote",
                        j.get("url"), j.get("description"),
                        j.get("publication_date"), remote=1,
                        comp_text=j.get("salary") or ""))
    return out


def jobicy(token="usa"):
    """https://jobicy.com/api/v2/remote-jobs - public. `token` is a geo filter."""
    # count caps at 100 per call; geo takes a lowercase country slug ("usa").
    out, seen = [], set()
    pages = [f"https://jobicy.com/api/v2/remote-jobs?count=100&geo={token or 'usa'}",
             "https://jobicy.com/api/v2/remote-jobs?count=100"]
    jobs = []
    for url in pages:
        for j in get(url).json().get("jobs", []):
            if j.get("id") in seen:
                continue
            seen.add(j.get("id"))
            jobs.append(j)
    for j in jobs:
        sal = ""
        if j.get("annualSalaryMin"):
            sal = (f"{j.get('salaryCurrency', 'USD')} {j['annualSalaryMin']} - "
                   f"{j.get('annualSalaryMax', j['annualSalaryMin'])} per year")
        out.append(_row("jobicy", j.get("id"), j.get("companyName"),
                        j.get("jobTitle"), j.get("jobGeo") or "Remote",
                        j.get("url"), j.get("jobDescription"),
                        j.get("pubDate"), remote=1, comp_text=sal))
    return out


def himalayas(token=""):
    """https://himalayas.app/jobs/api - public, structured pay."""
    out, jobs = [], []
    for offset in range(0, 400, 20):
        page = get(f"https://himalayas.app/jobs/api?limit=20&offset={offset}").json()
        got = page.get("jobs", [])
        jobs += got
        if len(got) < 20:
            break
    for j in jobs:
        sal = ""
        if j.get("minSalary"):
            sal = f"USD {j['minSalary']} - {j.get('maxSalary', j['minSalary'])} per year"
        loc = ", ".join(j.get("locationRestrictions") or []) or "Remote"
        out.append(_row("himalayas", j.get("guid") or j.get("id"),
                        j.get("companyName"), j.get("title"), loc,
                        j.get("applicationLink") or j.get("url"),
                        j.get("description"), j.get("pubDate"), remote=1,
                        comp_text=sal))
    return out


def arbeitnow(token=""):
    """https://www.arbeitnow.com/api/job-board-api - public, broad, EU-heavy."""
    data = get("https://www.arbeitnow.com/api/job-board-api").json()
    out = []
    for j in data.get("data", []):
        out.append(_row("arbeitnow", j.get("slug"), j.get("company_name"),
                        j.get("title"), j.get("location") or "",
                        j.get("url"), j.get("description"),
                        j.get("created_at"),
                        remote=1 if j.get("remote") else None))
    return out


def usajobs(token="Anaheim, California"):
    """Federal postings. Free API key, requested at developer.usajobs.gov and set
    in USAJOBS_API_KEY / USAJOBS_EMAIL. Skipped silently when unconfigured.

    Worth having: the federal GS bands are exactly the $50k-$120k range that was
    missing, the locations are explicit, and many roles are open to applicants
    without a degree."""
    key = os.environ.get("USAJOBS_API_KEY")
    email = os.environ.get("USAJOBS_EMAIL", "dearien@rhobear.ai")
    if not key:
        return []
    out = []
    for keyword in ("information technology", "customer support", "operations",
                    "program analyst"):
        r = get("https://data.usajobs.gov/api/search",
                params={"Keyword": keyword, "LocationName": token,
                        "ResultsPerPage": 100, "WhoMayApply": "public"},
                headers={"Host": "data.usajobs.gov", "User-Agent": email,
                         "Authorization-Key": key})
        for item in r.json().get("SearchResult", {}).get("SearchResultItems", []):
            d = item.get("MatchedObjectDescriptor", {})
            pay = (d.get("PositionRemuneration") or [{}])[0]
            sal = ""
            if pay.get("MinimumRange"):
                sal = (f"USD {pay['MinimumRange']} - {pay.get('MaximumRange')} "
                       f"per {pay.get('RateIntervalCode', 'Year')}")
            loc = ", ".join(l.get("LocationName", "")
                            for l in (d.get("PositionLocation") or [])[:3])
            out.append(_row("usajobs", d.get("PositionID"),
                            d.get("OrganizationName"), d.get("PositionTitle"),
                            loc, d.get("PositionURI"),
                            (d.get("UserArea", {}).get("Details", {})
                             .get("JobSummary", "")),
                            d.get("PublicationStartDate"), comp_text=sal))
    return out


FETCHERS = {
    "remotive": remotive,
    "jobicy": jobicy,
    "himalayas": himalayas,
    "arbeitnow": arbeitnow,
    "usajobs": usajobs,
}


def fetch(token=""):
    """`token` is the aggregator name, optionally 'name:arg'."""
    name, _, arg = token.partition(":")
    fn = FETCHERS.get(name.strip())
    if not fn:
        raise ValueError(f"unknown aggregator {name!r}; have {sorted(FETCHERS)}")
    return fn(arg.strip())
