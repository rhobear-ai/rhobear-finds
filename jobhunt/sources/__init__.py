"""Job sources.

Every endpoint here is public, free, unauthenticated, and published BY the ATS vendor
for exactly this purpose (aggregators, job boards, company career pages). No scraping,
no login, no cookies, no evasion, nothing to get an account banned over.

Each module exposes: fetch(token) -> list[dict] in the `jobs` table shape.
"""
from . import (greenhouse, ashby, lever, smartrecruiters, workable,  # noqa: F401
               remoteok, hackernews, aggregators)

REGISTRY = {
    "greenhouse": greenhouse,
    "ashby": ashby,
    "lever": lever,
    "smartrecruiters": smartrecruiters,
    "workable": workable,
    "remoteok": remoteok,
    "hackernews": hackernews,
    "aggregators": aggregators,
}
