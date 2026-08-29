import re, html, time, requests

UA = "rhobear-jobhunt/1.0 (personal job search)"
SESSION = requests.Session()
SESSION.headers["User-Agent"] = UA


def get(url, **kw):
    """Plain, polite GET. One request, honest UA, no rotation, no disguise."""
    kw.setdefault("timeout", 25)
    r = SESSION.get(url, **kw)
    r.raise_for_status()
    time.sleep(0.4)          # be a good citizen, not to look human
    return r


def strip_html(s):
    if not s:
        return ""
    s = html.unescape(s)
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>|</p>|</li>|</div>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"[ \t]+", " ", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def is_remote(*parts):
    blob = " ".join(p for p in parts if p).lower()
    return int(any(w in blob for w in ("remote", "anywhere", "distributed", "work from home")))
