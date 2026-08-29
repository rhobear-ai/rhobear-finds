"""Workable public widget API: https://apply.workable.com/api/v1/widget/accounts/{token}"""
from ._util import get, strip_html, is_remote

NAME = "workable"


def fetch(token):
    data = get(f"https://apply.workable.com/api/v1/widget/accounts/{token}",
               params={"details": "true"}).json()
    company = data.get("name") or token
    out = []
    for j in data.get("jobs", []):
        loc = ", ".join(x for x in (j.get("city"), j.get("country")) if x)
        out.append({
            "id": f"workable:{token}:{j.get('shortcode') or j.get('id')}",
            "provider": NAME,
            "company": company,
            "title": j.get("title", ""),
            "location": loc,
            "remote": int(bool(j.get("telecommuting"))) or is_remote(loc),
            "url": j.get("url") or j.get("application_url") or "",
            "description": strip_html(j.get("description")),
            "posted_at": j.get("published_on"),
        })
    return out
