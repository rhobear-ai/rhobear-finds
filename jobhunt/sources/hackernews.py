"""HN "Who is Hiring?" - highest signal-per-post board there is, and the one place
where the person who reads your email is usually the person who decides."""
import re
from ._util import get, strip_html

NAME = "hackernews"
API = "https://hacker-news.firebaseio.com/v0"


def _latest_thread():
    subs = get(f"{API}/user/whoishiring.json").json().get("submitted", [])
    for sid in subs[:12]:
        item = get(f"{API}/item/{sid}.json").json() or {}
        if "who is hiring" in (item.get("title") or "").lower():
            return item
    return None


def fetch(token=""):
    thread = _latest_thread()
    if not thread:
        return []
    out = []
    for cid in thread.get("kids", []):
        c = get(f"{API}/item/{cid}.json").json() or {}
        if c.get("deleted") or c.get("dead") or not c.get("text"):
            continue
        body = strip_html(c["text"])
        head = body.split("\n")[0][:180]
        company = re.split(r"\s*[|]\s*|\s+-\s+", head)[0].strip()[:80]
        out.append({
            "id": f"hackernews::{cid}",
            "provider": NAME,
            "company": company or "HN poster",
            "title": head,
            "location": None,
            "remote": int("remote" in body.lower()),
            "url": f"https://news.ycombinator.com/item?id={cid}",
            "description": body,
            "posted_at": None,
        })
    return out
