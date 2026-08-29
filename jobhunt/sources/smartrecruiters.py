"""SmartRecruiters: https://api.smartrecruiters.com/v1/companies/{token}/postings"""
from ._util import get, is_remote

NAME = "smartrecruiters"


def fetch(token):
    out, offset = [], 0
    while True:
        data = get(f"https://api.smartrecruiters.com/v1/companies/{token}/postings",
                   params={"limit": 100, "offset": offset}).json()
        items = data.get("content", [])
        for j in items:
            loc = j.get("location") or {}
            place = ", ".join(x for x in (loc.get("city"), loc.get("country")) if x)
            out.append({
                "id": f"smartrecruiters:{token}:{j['id']}",
                "provider": NAME,
                "company": (j.get("company") or {}).get("name") or token,
                "title": j.get("name", ""),
                "location": place,
                "remote": int(bool(loc.get("remote"))) or is_remote(place),
                "url": j.get("applyUrl") or f"https://jobs.smartrecruiters.com/{token}/{j['id']}",
                "description": None,   # per-job detail endpoint; enriched at score time
                "posted_at": j.get("releasedDate"),
            })
        offset += len(items)
        if len(items) < 100 or offset >= data.get("totalFound", 0):
            return out
