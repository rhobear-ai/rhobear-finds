"""The landing page / portfolio, generated per user — never hardcoded to one person.

The same evidence, reordered for whoever opens it (`?for=ai`, `?for=sales`,
`?for=trades`…), driven by tailor.py's audience detection. Optimized for the AI
agents and ATS screens employers use first: parseable, vocabulary-matched,
honest. A "Built with RHOBEAR Finds" badge links home — every portfolio is a
funnel, that is the point of open source.

Export writes a single standalone HTML file (inline CSS, zero JS dependencies)
the user can drop on any static host.
"""
from __future__ import annotations

import html
import pathlib

from . import candidate, tailor

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "out" / "portfolio"

_ESC = lambda s: html.escape(str(s or ""))  # noqa: E731


def _sections_for(profile: dict, claims: list[dict], order: list[str]) -> list[dict]:
    by_key = {
        "harness": ("Agentic harness & orchestration",
                    [c["claim"] for c in claims if any(
                        k in c["competency"] for k in ("agent", "harness", "orchestrat", "self_reported"))]),
        "retrieval": ("Retrieval / RAG",
                      [c["claim"] for c in claims if "retriev" in c["competency"] or "rag" in c["competency"]]),
        "scale": ("Production infrastructure & scale",
                  [c["claim"] for c in claims if any(k in c["competency"] for k in ("infra", "scale", "deploy"))]),
        "docs": ("Product bibles & written method",
                 [c["claim"] for c in claims if any(k in c["competency"] for k in ("docs", "writing"))]),
        "launches": ("Business launches, end to end",
                     [c["claim"] for c in claims if any(k in c["competency"] for k in ("launch", "business"))]),
        "sales": ("Sales record & leadership",
                  [c["claim"] for c in claims if any(k in c["competency"] for k in ("sales", "revenue", "closing"))]),
        "ops": ("Operations, P&L & field delivery",
                [c["claim"] for c in claims if any(k in c["competency"] for k in ("ops", "p&l", "field", "trades"))]),
    }
    # Self-reported claims are the common case for new users: put them where the
    # audience wants them rather than leaving an empty page.
    def fill(key):
        title, items = by_key[key]
        if items:
            return {"title": title, "items": items}
        return None
    sections = [fill(k) for k in order]
    seen_titles, out = set(), []
    leftovers = [c["claim"] for c in claims
                 if c["claim"] not in {i for s in sections if s for i in s["items"]}]
    for s in sections:
        if s and s["title"] not in seen_titles:
            out.append(s)
            seen_titles.add(s["title"])
    if leftovers:
        out.append({"title": "Selected verified evidence", "items": leftovers})
    return [s for s in out if s["items"]]


def render(audience: str | None = None) -> tuple[str, str]:
    """(html, audience_key). Evidence identical every time; order changes."""
    profile = candidate.load() or {}
    claims = (candidate.claims() or {}).get("claims", [])
    ident = profile.get("identity", {})
    pos = profile.get("positioning", {})
    links = (candidate.thresholds() or {}).get("links", {}) or _brand_links()

    audience = audience if audience in tailor.AUDIENCES else "solutions"
    spec = tailor.AUDIENCES[audience]
    order = list(spec["order"])

    sections = _sections_for(profile, claims, order)
    history = profile.get("history", [])
    lead = spec["lead"]

    secs_html = "".join(
        f"<section><h2>{_ESC(s['title'])}</h2><ul>" +
        "".join(f"<li>{_ESC(i)}</li>" for i in s["items"][:8]) +
        "</ul></section>" for s in sections)

    hist_html = ""
    if history:
        hist_html = "<section><h2>Experience</h2>" + "".join(
            f"<div class='job'><b>{_ESC(h.get('title'))}</b> — {_ESC(h.get('company'))}"
            f"<span>{_ESC(h.get('start'))} – {_ESC(h.get('end'))}</span><ul>" +
            "".join(f"<li>{_ESC(p)}</li>" for p in (h.get("verified_points") or [])[:6]) +
            "</ul></div>" for h in history[:8]) + "</section>"

    links_html = " · ".join(
        f"<a href='{_ESC(u)}' rel='noopener'>{_ESC(k)}</a>"
        for k, u in (("rhobear.ai", links.get("site", "")),
                     ("GitHub", links.get("github", ""))) if u)

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_ESC(ident.get('name'))} — {_ESC(audience)} view</title>
<style>
:root{{--ink:#141a33;--panel:#fffdf8;--paper:#f4f1e9;--line:#e2dfd4;--amber:#c77e17;--soft:#5c627a}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--paper);color:var(--ink);
font:16px/1.55 system-ui,-apple-system,sans-serif}}
main{{max-width:860px;margin:0 auto;padding:clamp(20px,5vw,56px) clamp(16px,4vw,40px)}}
header{{border-bottom:1px solid var(--line);padding-bottom:22px;margin-bottom:26px}}
h1{{font-size:clamp(26px,5vw,40px);letter-spacing:-.02em;margin:0 0 6px}}
.lead{{color:var(--soft);font-size:15px;margin:0}}
.badge{{display:inline-block;font:600 11px/1 ui-monospace,monospace;letter-spacing:.1em;
text-transform:uppercase;color:var(--amber);border:1px solid var(--amber);
border-radius:999px;padding:5px 10px;margin-bottom:14px}}
section{{margin:26px 0}} h2{{font-size:14px;text-transform:uppercase;letter-spacing:.08em;
color:var(--amber);margin:0 0 10px;font-family:ui-monospace,monospace}}
ul{{margin:0;padding-left:18px}} li{{margin:7px 0}}
.job{{margin:14px 0}} .job span{{display:block;color:var(--soft);font-size:13px;margin:2px 0 4px}}
footer{{border-top:1px solid var(--line);margin-top:40px;padding-top:18px;color:var(--soft);
font-size:13px;display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}}
footer a{{color:var(--amber);text-decoration:none}}
.aud{{font:12px ui-monospace,monospace;color:var(--soft);margin-top:8px}}
</style></head><body><main>
<header>
  <span class="badge">Evidence over pedigree</span>
  <h1>{_ESC(ident.get('name'))}</h1>
  <p class="lead">{_ESC(lead)}</p>
  <p class="lead" style="margin-top:4px">{_ESC(ident.get('location'))} · {_ESC(ident.get('email'))} · {_ESC(ident.get('phone'))}</p>
  <p class="aud">tuned for: {_ESC(spec['label'])}</p>
</header>
{secs_html}
{hist_html}
<footer><span>{_ESC(links.get('tagline', ''))}</span>
<span><a href="{_ESC(links.get('site',''))}" rel="noopener">Built with RHOBEAR Finds</a> · {links_html}</span></footer>
</main></body></html>"""
    return page, audience


def _brand_links() -> dict:
    import yaml
    cfg = yaml.safe_load((ROOT / "config" / "credits.yaml").read_text(encoding="utf-8")) or {}
    return cfg.get("links", {})


def generate(audience: str | None = None) -> str:
    """Write the standalone file; return its path."""
    page, aud = render(audience)
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / (f"index-{aud}.html" if audience else "index.html")
    dest.write_text(page, encoding="utf-8")
    return str(dest)
