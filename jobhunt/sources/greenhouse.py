"""Greenhouse job board API: https://boards-api.greenhouse.io/v1/boards/{token}/jobs"""
from ._util import get, strip_html, is_remote

NAME = "greenhouse"


def fetch(token):
    data = get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs",
               params={"content": "true"}).json()
    out = []
    for j in data.get("jobs", []):
        loc = (j.get("location") or {}).get("name")
        out.append({
            "id": f"greenhouse:{token}:{j['id']}",
            "provider": NAME,
            "company": token,
            "title": j.get("title", ""),
            "location": loc,
            "remote": is_remote(loc, j.get("title")),
            "url": j.get("absolute_url", ""),
            "description": strip_html(j.get("content")),
            "posted_at": j.get("updated_at"),
        })
    return out
