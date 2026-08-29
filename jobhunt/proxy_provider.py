"""Per-domain sticky proxy URLs from one configured template.

Bright Data residential/ISP zones give stable, trusted egress. Sticky sessions
keep one IP per employer domain so cookies and risk scores stay consistent.

Configure once:
  FINDS_PROXY_URL = http://brd-customer-<id>-zone-isp_proxy1-{session}:<password>@brd.superproxy.io:33335

`{session}` becomes a per-domain token (e.g. workdaycom-a3f2), `{domain}` is
available too. A plain URL with no placeholders is used as-is. No env var ->
no proxy -> the engine still works, it just runs from the local IP.
"""
from __future__ import annotations

import hashlib
import os

from . import sessions


def sticky_for(url_or_domain: str) -> str | None:
    template = os.environ.get("FINDS_PROXY_URL", "").strip()
    if not template:
        return None
    domain = sessions.domain_of(url_or_domain) if "://" in url_or_domain else url_or_domain
    token = sessions.re_sub(domain)
    tag = hashlib.sha1(token.encode()).hexdigest()[:6]
    session = f"{token.replace('.', '')}-{tag}"
    return (template.replace("{session}", session)
                    .replace("{domain}", token))


def configured() -> bool:
    return bool(os.environ.get("FINDS_PROXY_URL", "").strip())
