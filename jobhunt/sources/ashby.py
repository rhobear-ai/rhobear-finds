"""Ashby public job board API: GET https://api.ashbyhq.com/posting-api/job-board/{token}"""
from ._util import get, strip_html, is_remote

NAME = "ashby"


def fetch(token):
    data = get(f"https://api.ashbyhq.com/posting-api/job-board/{token}",
               params={"includeCompensation": "true"}).json()
    out = []
    for j in data.get("jobs", []):
        loc = j.get("location")
        out.append({
            "id": f"ashby:{token}:{j['id']}",
            "provider": NAME,
            "company": token,
            "title": (j.get("title") or "").strip(),
            "location": loc,
            "remote": int(bool(j.get("isRemote"))) or is_remote(loc),
            "url": j.get("jobUrl") or j.get("applyUrl") or "",
            "description": strip_html(j.get("descriptionHtml") or j.get("descriptionPlain")),
            "posted_at": j.get("publishedAt"),
        })
    return out
