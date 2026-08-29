"""RemoteOK public API. Their ToS asks for attribution and a followed link back;
ATTRIBUTION is written into every export that contains one of their rows.
`token` is an optional comma-separated tag filter, or "" for everything."""
from ._util import get, strip_html

NAME = "remoteok"
ATTRIBUTION = "Some listings sourced from Remote OK - https://remoteok.com"


def fetch(token=""):
    data = get("https://remoteok.com/api").json()
    tags = {t.strip().lower() for t in token.split(",") if t.strip()}
    out = []
    for j in data:
        if not isinstance(j, dict) or "id" not in j:
            continue                     # element 0 is their legal/ToS notice
        jtags = {str(t).lower() for t in (j.get("tags") or [])}
        if tags and not (tags & jtags):
            continue
        out.append({
            "id": f"remoteok::{j['id']}",
            "provider": NAME,
            "company": j.get("company", ""),
            "title": j.get("position") or j.get("title", ""),
            "location": j.get("location") or "Remote",
            "remote": 1,
            "url": j.get("url") or j.get("apply_url") or "",
            "description": strip_html(j.get("description")),
            "posted_at": j.get("date"),
        })
    return out
