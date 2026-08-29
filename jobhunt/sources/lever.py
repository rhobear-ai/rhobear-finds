"""Lever postings API: https://api.lever.co/v0/postings/{token}?mode=json"""
from ._util import get, strip_html, is_remote

NAME = "lever"


def fetch(token):
    data = get(f"https://api.lever.co/v0/postings/{token}", params={"mode": "json"}).json()
    if isinstance(data, dict):          # {"ok": false, ...} = company is not on Lever
        return []
    out = []
    for j in data:
        cats = j.get("categories") or {}
        loc = cats.get("location")
        out.append({
            "id": f"lever:{token}:{j['id']}",
            "provider": NAME,
            "company": token,
            "title": j.get("text", ""),
            "location": loc,
            "remote": is_remote(loc, cats.get("commitment"), j.get("workplaceType")),
            "url": j.get("hostedUrl") or j.get("applyUrl") or "",
            "description": strip_html(j.get("descriptionPlain") or j.get("description")),
            "posted_at": None,
        })
    return out
