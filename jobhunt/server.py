"""RHOBEAR Finds — the graded board, the tailored link, and the onboard agent.

Serves the dashboard in `ui/dashboard.html` plus a small dependency-free API.
Loopback only; production sits behind the existing RHOBEAR auth proxy.

Routes the frontend actually calls:
  GET  /                          the dashboard page
  GET  /healthz                   liveness
  GET  /api/status                {state, jobs, scored, earn, chase, applications}
  GET  /api/jobs?track=&limit=    graded cards, best first
  GET  /api/jobs/<id>             one card + per-employer tailoring + résumé link
  POST /api/jobs/<id>/approve     record owner approval (per-job, required to apply)
  POST /api/jobs/<id>/reject      hide from the board, keep the reason
  POST /api/chat                  the onboard agent; may write dials/evidence
  POST /api/refresh               kick the worker cycle in a background thread
  GET  /api/artifacts/<id>?token= signed résumé download

The chat endpoint is the owner's framing made real: you tell the agent something
true about yourself and the whole board is re-graded against the new belief. The
agent can only write dials and self-reported evidence — never the background
section, never invented history (see agent.py for the guard rails).
"""
from __future__ import annotations

import html
import json
import mimetypes
import os
import pathlib
import threading
from types import SimpleNamespace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import agent, career, credits, db, notify, onboard, tailor
from . import apply_engine, portfolio_page, sessions, settings

BRAND = "RHOBEAR Finds"
HOST = os.environ.get("FINDS_HOST", "127.0.0.1")
# 8787 belongs to RHOBEAR Companion; Finds lives on 8797 (see HANDOFF.md #10).
PORT = int(os.environ.get("FINDS_PORT", "8797"))
UI = pathlib.Path(__file__).resolve().parent / "ui" / "dashboard.html"
ASSETS = pathlib.Path(__file__).resolve().parent / "ui" / "assets"

GEO_LABELS = {
    "home": "Local - SoCal",
    "remote_us": "Remote - US",
    "remote_unclear": "Remote unclear",
    "us_anchored": "On-site - US",
    "remote_foreign": "Remote - abroad",
    "foreign": "Abroad",
}

# The tailored résumé is generated per employer audience; map audience -> the
# résumé lane whose verified content leads the same way.
AUDIENCE_LANE = {
    "ai": "platform", "engineering": "platform", "solutions": "solutions",
    "sales": "operations", "smb": "operations", "operations": "operations",
    "trades": "operations",
}

_refresh_lock = threading.Lock()
_refresh_state = {"running": False, "error": None, "started_at": None}


def _loads(text, fallback):
    if not text:
        return fallback
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return fallback


def _display_text(value):
    """Decode source HTML and the common UTF-8-as-Latin-1 corruption once.

    Several upstream ATS feeds stored a valid UTF-8 em dash as ``â€”`` before
    the posting reached the board.  The browser then faithfully rendered the
    broken bytes, making otherwise normal job titles look glitchy.  Only repair
    the unmistakable mojibake markers so genuine names are never rewritten.
    """
    text = html.unescape(str(value or ""))
    if any(marker in text for marker in ("â", "Ã", "Â", "\x80", "\x94")):
        # Sources vary between a Windows-1252 decode (printable ``â€”``) and
        # a literal Latin-1 decode (``â\x80\x94``). Try both, accepting only a
        # real UTF-8 reconstruction; failing closed preserves the source text.
        for codec in ("cp1252", "latin-1"):
            try:
                repaired = text.encode(codec).decode("utf-8")
                if "\ufffd" not in repaired:
                    return repaired
            except UnicodeError:
                continue
    return text


def _card(row) -> dict:
    """One posting as the dashboard renders it."""
    j = dict(row)
    # Some source feeds store HTML entities in text fields; esc() would show
    # them literally ("Partners &amp; Logistics") or as mojibake ("â€”"). Decode
    # once, then re-escape safely in the browser.
    for field in ("title", "company", "location", "pay_text", "geo_reason"):
        if j.get(field):
            j[field] = _display_text(j[field])
    j["reasons"] = _loads(row["reasons"], [])
    j["gaps"] = _loads(row["gaps"], [])
    j["hooks"] = _loads(row["hooks"], [])
    j["study_plan"] = _loads(row["study_plan"], [])
    j["background_flags"] = _loads(row["background_flags"], [])
    j["fair_chance"] = bool(row["fair_chance"])
    j["geo_label"] = GEO_LABELS.get(row["geo_scope"], row["geo_scope"] or "")
    return j


_CARD_QUERY = """
    SELECT j.id, j.title, j.company, j.location, j.direct_url, j.url,
           s.lane, s.track, s.grade, s.grade_value, s.fit, s.odds, s.verdict,
           s.pay_low, s.pay_high, s.pay_confidence, s.pay_text,
           s.geo_scope, s.geo_country, s.geo_reason,
           s.days_to_ready, s.readiness, s.fair_chance, s.background_flags,
           s.reasons, s.gaps, s.hooks, s.study_plan, s.matched_evidence
    FROM scores s JOIN jobs j ON j.id = s.job_id
    WHERE s.stale = 0 AND s.eligible = 1 AND s.verdict != 'PASS'
"""


def _query_cards(track: str = "all", limit: int = 60) -> list[dict]:
    sql, args = _CARD_QUERY, []
    if track in ("earn", "chase"):
        sql += " AND s.track = ?"
        args.append(track)
    sql += " ORDER BY s.grade_value DESC, s.odds DESC LIMIT ?"
    args.append(max(1, min(int(limit), 200)))
    con = db.connect()
    rows = con.execute(sql, args).fetchall()
    con.close()
    return [_card(r) for r in rows]


def _one_card(job_id: str) -> dict | None:
    con = db.connect()
    row = con.execute(_CARD_QUERY + " AND j.id = ?", (job_id,)).fetchone()
    if row is not None:
        posting = con.execute(
            "SELECT id, title, company, description FROM jobs WHERE id = ?",
            (job_id,)).fetchone()
    con.close()
    if row is None:
        return None
    card = _card(row)
    if posting is not None:
        # tailor.tailor reads g.track/g.lane via attribute access, which a plain
        # sqlite3.Row does not honour — hand it a real namespace instead.
        grade_like = SimpleNamespace(track=row["track"], lane=row["lane"])
        t = tailor.tailor(posting, grade_like)
        card["tailoring"] = t.as_dict()
        lane = AUDIENCE_LANE.get(t.audience, "solutions")
        art = career.artifact_download(job_id=job_id, kind="resume")
        if art is None:
            try:
                from . import resume
                resume.generate(lane, job_id)
                art = career.artifact_download(job_id=job_id, kind="resume")
            except Exception:                     # noqa: BLE001 — the card must
                art = None                        # render even if docs fail
        card["resume_download"] = art
        if art:
            # Owner review (2026-08-31): the tailored résumé is never a black
            # box — one click opens the full text in the browser, every line
            # visible and editable, before any download leaves the machine.
            from urllib.parse import quote
            card["resume_review"] = {
                "view_path": f"/resume/view?job={quote(job_id, safe='')}&token={career.artifact_token(art['artifact_id'])}",
                "job_id": job_id, "lane": lane,
            }
    return card


def _status() -> dict:
    con = db.connect()
    state = db.get_state(con, "career_status", "active")
    jobs = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    scored = con.execute(
        "SELECT COUNT(*) FROM scores WHERE stale=0 AND eligible=1").fetchone()[0]
    earn = con.execute(
        "SELECT COUNT(*) FROM scores WHERE stale=0 AND eligible=1 "
        "AND track='earn' AND verdict!='PASS'").fetchone()[0]
    chase = con.execute(
        "SELECT COUNT(*) FROM scores WHERE stale=0 AND eligible=1 "
        "AND track='chase' AND verdict!='PASS'").fetchone()[0]
    applications = con.execute(
        "SELECT COUNT(*) FROM applications WHERE status NOT IN "
        "('rejected','closed')").fetchone()[0]
    con.close()
    return {"service": BRAND, "state": state, "jobs": jobs, "scored": scored,
            "earn": earn, "chase": chase, "applications": applications}


def _start_refresh() -> dict:
    with _refresh_lock:
        if _refresh_state["running"]:
            return {"started": False, "running": True}
        _refresh_state["running"] = True

    def worker():
        try:
            out = career.refresh_now()
            # The owner should not have to watch a dashboard to know the board moved.
            if isinstance(out, dict) and out.get("ranked"):
                notify.push("Board refresh complete",
                            f"{out.get('new_jobs', 0)} new postings, {out.get('ranked', 0)} "
                            f"re-graded. Check the bell for today's best.",
                            payload={"stats": out})
        except Exception as exc:                  # noqa: BLE001
            _refresh_state["error"] = str(exc)
            notify.push("Refresh failed", f"The worker cycle failed: {exc}",
                        priority="high")
        finally:
            _refresh_state["running"] = False

    threading.Thread(target=worker, daemon=True, name="finds-refresh").start()
    return {"started": True, "running": True}


SCHED_WINDOWS = ((8, 0), (13, 0), (18, 0))     # UTC — the crons the UI promises
_sched_lock = threading.Lock()
_sched_next = None                             # aware datetime of next planned fire


def _next_window(now):
    """Next scheduled window strictly after `now` (aware UTC datetime)."""
    import datetime
    cand = None
    for h, m in SCHED_WINDOWS:
        w = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if w <= now:
            w += datetime.timedelta(days=1)
        if cand is None or w < cand:
            cand = w
    return cand


def _completed_today(con, now):
    day = now.strftime("%Y-%m-%d")
    return con.execute(
        "SELECT 1 FROM run_cycles WHERE status='complete' "
        "AND substr(started_at,1,10)=? LIMIT 1", (day,)).fetchone() is not None


def _scheduler():
    """Make the promised crons real. A dashboard that only DISPLAYS 08/13/18 UTC
    while nothing fires them is not an always-on search — it is a screensaver.
    Also catches up a cold boot: if no cycle has completed today (UTC), the
    machine was off, and the search self-heals on the next tick instead of
    waiting for the next window."""
    import datetime, time as _time
    global _sched_next
    with _sched_lock:
        _sched_next = _next_window(datetime.datetime.now(datetime.timezone.utc))
    try:
        con = db.connect()
        state = db.get_state(con, "career_status", "active")
        cold = state == "active" and not _completed_today(
            con, datetime.datetime.now(datetime.timezone.utc))
        con.close()
    except Exception:
        cold = False
    if cold:
        print(f"{BRAND} scheduler: no completed cycle today — catch-up fire now")
        _start_refresh()
    while True:
        _time.sleep(30)
        try:
            now = datetime.datetime.now(datetime.timezone.utc)
            with _sched_lock:
                due = _sched_next is not None and now >= _sched_next
            if not due:
                continue
            if _refresh_state["running"]:
                # Never skip a window because a cycle is still running —
                # re-check in 5 minutes instead of pushing to the next window.
                with _sched_lock:
                    _sched_next = now + datetime.timedelta(minutes=5)
                continue
            _start_refresh()
            with _sched_lock:
                _sched_next = _next_window(now)
        except Exception as exc:              # noqa: BLE001 — never die silently
            try:
                notify.push("Scheduler error", str(exc), priority="high")
            except Exception:                 # noqa: BLE001
                pass


def _schedule() -> dict:
    """The crons, made visible: three fixed daily cycles plus catch-up on boot."""
    import datetime
    con = db.connect()
    last = con.execute("SELECT cycle_key, status, started_at, completed_at, error "
                       "FROM run_cycles ORDER BY started_at DESC LIMIT 1").fetchone()
    state = db.get_state(con, "career_status", "active")
    con.close()
    now = datetime.datetime.now(datetime.timezone.utc)
    runs = ["08:00", "13:00", "18:00"]
    upcoming = []
    for t in runs:
        h, m = map(int, t.split(":"))
        cand = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if cand <= now:
            cand += datetime.timedelta(days=1)
        upcoming.append({"utc": t, "in_hours": round((cand - now).total_seconds() / 3600, 1)})
    upcoming.sort(key=lambda x: x["in_hours"])
    with _sched_lock:
        nxt = _sched_next
    return {"state": state,
            "cycles_utc": runs, "next": upcoming[0], "upcoming": upcoming,
            "scheduler": {"armed": nxt is not None,
                          "next_utc": nxt.isoformat() if nxt else None},
            "last": dict(last) if last else None,
            "refresh_running": _refresh_state["running"]}


def _resume_review_page(job_id: str, artifact: dict) -> bytes:
    """Owner review: the full tailored résumé, every line visible and
    editable, with provenance and downloads. Answers 'what did the AI do to
    my résumé' with the whole truth on one page."""
    from . import resume as resume_mod
    from urllib.parse import quote
    con = db.connect()
    job = con.execute("SELECT title, company FROM jobs WHERE id=?",
                      (job_id,)).fetchone()
    con.close()
    txt_path = pathlib.Path(artifact["path"]).with_suffix(".txt")
    if not txt_path.is_file():
        resume_mod.generate(artifact["lane"] or "solutions", job_id)
    content = txt_path.read_text(encoding="utf-8", errors="replace")

    tailoring_bits = []
    try:
        con = db.connect()
        srow = con.execute("SELECT hooks, reasons FROM scores WHERE job_id=? "
                           "ORDER BY scored_at DESC LIMIT 1", (job_id,)).fetchone()
        con.close()
        if srow and srow["hooks"]:
            hooks = json.loads(srow["hooks"])
            if isinstance(hooks, list):
                tailoring_bits = hooks[:3]
    except Exception:                             # noqa: BLE001
        pass

    def _links(a):
        tok = career.artifact_token(a["id"])
        return f"/api/artifacts/{a['id']}?token={tok}"

    con = db.connect()
    rows = con.execute(
        "SELECT * FROM artifacts WHERE job_id=? AND kind='resume' "
        "ORDER BY created_at DESC, id DESC", (job_id,)).fetchall()
    con.close()
    by_mime, seen = {}, set()
    for r in rows:
        mime = r["mime_type"] or ""
        key = ("docx" if "wordprocessing" in mime else
               "pdf" if mime == "application/pdf" else
               "txt" if mime == "text/plain" else None)
        if key and key not in seen:
            seen.add(key)
            by_mime[key] = r
    dl_docx = _links(by_mime["docx"]) if "docx" in by_mime else "#"
    dl_pdf = _links(by_mime["pdf"]) if "pdf" in by_mime else "#"
    dl_txt = _links(by_mime["txt"]) if "txt" in by_mime else "#"
    title = html.escape(job["title"] if job else str(job_id))
    company = html.escape(job["company"] if job else "")
    lane = html.escape(str(artifact["lane"] or "solutions"))
    body = html.escape(content)
    hooks_html = "".join(f"<li>{html.escape(str(h))}</li>" for h in tailoring_bits)
    hooks_section = (f"<ul class='hooks'>{''.join(hooks_html)}</ul>" if hooks_html
                     else "<p class='muted'>Deterministic lane selection only — "
                          "no model emphasis recorded for this job.</p>")
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Résumé review — {title}</title><style>
body{{font-family:system-ui,sans-serif;background:#f3f2ee;margin:0;color:#1d1c17}}
header{{background:#211f3f;color:#fff;padding:14px 20px;display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}}
header .brand b{{color:#b9b3ff}} .chip{{background:#34315e;border-radius:99px;padding:2px 10px;font-size:12px}}
main{{max-width:820px;margin:18px auto;padding:0 14px}}
.provenance{{background:#eef0ff;border:1px solid #c9c6f2;border-radius:10px;padding:12px 16px;font-size:14px}}
.paper{{background:#fff;border:1px solid #d8d5cc;border-radius:8px;padding:26px 30px;margin:14px 0;
  font-family:Arial,sans-serif;font-size:13.5px;line-height:1.5;white-space:pre-wrap;outline:none;min-height:400px}}
.paper:focus{{border-color:#6d5cff}}
.bar{{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0}}
button,.btn{{background:#211f3f;color:#fff;border:0;border-radius:8px;padding:9px 16px;font-size:14px;cursor:pointer;text-decoration:none;display:inline-block}}
.ghost{{background:#fff;color:#211f3f;border:1px solid #211f3f}}
.saved{{color:#1a7f5a;font-weight:600;display:none}}
.hooks{{margin:6px 0}} .muted{{color:#6b675f}} h4{{margin:14px 0 4px}}
</style></head><body>
<header><span class="brand"><b>RHOBEAR</b> Finds</span><span class="chip">résumé review</span>
<span class="chip">{title} · {company}</span><span class="chip">lane: {lane}</span></header>
<main>
<div class="provenance"><b>What the tailor did.</b> Every line below is selected and
reordered from your verified evidence ledger — the tailor has no code path that can
invent an employer, date, title, number, or skill. Emphasis chosen for this employer:
{hooks_section}
<b>You can change anything.</b> Click into the document and edit — fix a number,
reword a line, delete a bullet. Save regenerates the DOCX/PDF/TXT from exactly your
text and records <i>resume-owner-edited</i> in the ledger.</div>
<div class="paper" id="paper" contenteditable="true">{body}</div>
<div class="bar">
<button onclick="save()">Save my edits</button><span class="saved" id="saved">saved — downloads regenerated ✓</span>
<a class="btn ghost" id="dl-docx" href="{dl_docx}">Download DOCX</a>
<a class="btn ghost" id="dl-pdf" href="{dl_pdf}">Download PDF</a>
<a class="btn ghost" href="{dl_txt}">Download TXT</a>
</div>
<p class="muted">Nothing has been sent anywhere. This page is local-only.</p>
</main><script>
const JOB = {json.dumps(job_id)}; const LANE = {json.dumps(str(artifact['lane'] or 'solutions'))};
async function save(){{
  const text = document.getElementById('paper').innerText;
  const r = await fetch('/api/resume/save',{{method:'POST',headers:{{'Content-Type':'application/json'}},
    body:JSON.stringify({{job:JOB,lane:LANE,text:text}})}});
  const out = await r.json();
  if(out.error){{alert(out.error);return;}}
  document.getElementById('dl-docx').href = out.download.docx;
  document.getElementById('dl-pdf').href = out.download.pdf;
  document.getElementById('saved').style.display='inline';
}}
</script></body></html>""".encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):            # noqa: A003 — quiet by default
        if os.environ.get("FINDS_VERBOSE"):
            super().log_message(fmt, *args)

    def _send(self, status, body, ctype="application/json"):
        payload = body if isinstance(body, bytes) else \
            json.dumps(body, ensure_ascii=False, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length", "0"))
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except (ValueError, TypeError):
            return {}

    def do_GET(self):                             # noqa: N802
        u = urlparse(self.path)
        path, q = u.path, parse_qs(u.query)
        try:
            if path == "/":
                return self._send(200, UI.read_bytes(), "text/html; charset=utf-8")
            if path.startswith("/assets/"):
                return self._asset(path)
            if path == "/portfolio":
                page, _ = portfolio_page.render(parse_qs(u.query).get("for", [None])[0])
                return self._send(200, page.encode(), "text/html; charset=utf-8")
            if path == "/resume/view":
                q = parse_qs(u.query)
                job = (q.get("job", [""])[0])
                token = (q.get("token", [""])[0])
                aid = career.verify_artifact_token(token)
                con = db.connect()
                arow = con.execute("SELECT * FROM artifacts WHERE id=? AND kind='resume'",
                                   (aid,)).fetchone() if aid else None
                con.close()
                if arow is None or arow["job_id"] != job:
                    return self._send(403, {"error": "invalid résumé link — "
                                            "reopen it from the job card"})
                return self._send(200, _resume_review_page(job, dict(arow)),
                                  "text/html; charset=utf-8")
            if path == "/api/credits":
                packs = credits.packs()
                return self._send(200, {
                    "metering": credits.metering_active(), "byo": credits.byo_key_present(),
                    "hosted": credits.hosted_enabled(), "balance": credits.balance(),
                    "spent": credits.spent_summary(), "packs": packs,
                    "estimates": credits.pack_estimates(),
                    "links": credits.links()})
            if path == "/api/credits/redeem":
                code = (self._body().get("code") or "").strip()
                bal = credits.redeem(code)
                if bal is None:
                    return self._send(400, {"error": "code not found or already used"})
                return self._send(200, {"balance": bal})
            if path == "/api/onboard/state":
                st = (onboard.question() if onboard.started() else
                      {"not_started": onboard.needs_onboarding(),
                       "existing_profile": not onboard.needs_onboarding()})
                return self._send(200, {**st, "done": onboard.done(),
                                        "byo": credits.byo_key_present(),
                                        "hosted": credits.hosted_enabled()})
            if path == "/api/links":
                return self._send(200, credits.links())
            if path == "/api/settings":
                return self._send(200, settings.public())
            if path == "/healthz":
                return self._send(200, {"ok": True, "service": BRAND})
            if path == "/api/status":
                return self._send(200, _status())
            if path == "/api/jobs":
                return self._send(200, _query_cards(
                    q.get("track", ["all"])[0], int(q.get("limit", ["60"])[0])))
            if path == "/api/schedule":
                return self._send(200, _schedule())
            if path == "/api/alerts":
                return self._send(200, {"unread": notify.unread_count(),
                                        "items": notify.feed()})
            if path == "/api/apply/state":
                return self._send(200, {**apply_engine.state(),
                                        "sessions": sessions.summary()})
            if path.startswith("/api/jobs/"):
                jid = unquote(path.split("/")[3])
                card = _one_card(jid)
                if card is None:
                    return self._send(404, {"error": "no such job"})
                return self._send(200, card)
            if path.startswith("/api/artifacts/"):
                return self._artifact(path, q)
            return self._send(404, {"error": "not found"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:                  # noqa: BLE001
            return self._send(500, {"error": str(exc)})

    # A few extensions PyInstaller ships that a bare-minimum mime database
    # (some Linux containers ship one without image types registered) may not
    # know — guess_type() would otherwise fall back to a generic octet-stream
    # and a strict client could refuse to treat the favicon as an icon.
    _MIME_OVERRIDE = {".ico": "image/x-icon"}

    def _send_file(self, file: pathlib.Path, *, mime=None, extra_headers=None):
        """Shared file-response body for both /assets/ and /api/artifacts/."""
        mime = (mime or self._MIME_OVERRIDE.get(file.suffix.lower())
                or mimetypes.guess_type(str(file))[0] or "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", mime)
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(file.stat().st_size))
        self.end_headers()
        self.wfile.write(file.read_bytes())

    def _asset(self, path):
        """Serve the small, fixed set of static files under jobhunt/ui/assets/
        (the wordmark, the emblem, the favicon). Bundled read-only assets, not
        user data — resolve-and-contain guards path traversal regardless.

        Cache-Control is `no-cache` (always revalidate), not a long max-age:
        a future release can ship an updated icon/emblem under the same
        filename and have it actually show up on next load, at the cost of
        one cheap 304 round-trip when the file hasn't changed."""
        name = unquote(path[len("/assets/"):])
        file = (ASSETS / name).resolve()
        if ASSETS not in file.parents or not file.is_file():
            return self._send(404, {"error": "not found"})
        stat = file.stat()
        etag = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.end_headers()
            return
        self._send_file(file, extra_headers={"Cache-Control": "no-cache", "ETag": etag})

    def _artifact(self, path, q):
        token = q.get("token", [""])[0]
        aid = career.verify_artifact_token(token)
        if aid is None:
            return self._send(403, {"error": "invalid or expired link"})
        con = db.connect()
        row = con.execute("SELECT * FROM artifacts WHERE id=?", (aid,)).fetchone()
        con.close()
        if not row:
            return self._send(404, {"error": "not found"})
        file = pathlib.Path(row["path"])
        if not file.is_file():
            return self._send(404, {"error": "not found"})
        self._send_file(file, mime=row["mime_type"],
                        extra_headers={"Content-Disposition":
                                       f'attachment; filename="{file.name}"'})

    def do_POST(self):                            # noqa: N802
        path = urlparse(self.path).path
        try:
            if path == "/api/onboard/begin":
                body = self._body()
                return self._send(200, onboard.begin(body.get("mode", "guided"),
                                                     body.get("resume_text")))
            if path == "/api/onboard/answer":
                return self._send(200, onboard.answer(self._body().get("value")))
            if path == "/api/onboard/skip":
                return self._send(200, onboard.skip())
            if path == "/api/onboard/resume_extract":
                text = str(self._body().get("text", ""))
                if len(text.strip()) < 80:
                    return self._send(400, {"error": "paste the resume text first"})
                try:
                    return self._send(200, {"extract": onboard.extract_resume(text)})
                except Exception as exc:          # noqa: BLE001
                    return self._send(502, {"error": f"extraction failed: {exc}"})
            if path == "/api/onboard/finish":
                return self._send(200, onboard.finish())
            if path == "/api/credits/redeem":
                code = (self._body().get("code") or "").strip()
                bal = credits.redeem(code)
                if bal is None:
                    return self._send(400, {"error": "code not found or already used"})
                return self._send(200, {"balance": bal})
            if path == "/api/resume/save":
                b = self._body()
                job, lane = str(b.get("job", "")), str(b.get("lane", "solutions"))
                text = str(b.get("text", ""))
                if len(text.strip()) < 120:
                    return self._send(400, {"error": "that edit looks too short to "
                                            "be the résumé — nothing saved"})
                if len(text) > 20000:
                    return self._send(400, {"error": "too long — nothing saved"})
                from . import resume
                out = resume.owner_edit(job, lane, text)
                fresh = career.artifact_download(job_id=job, kind="resume")
                con = db.connect()
                pdf_row = con.execute(
                    "SELECT id FROM artifacts WHERE job_id=? AND kind='resume' AND "
                    "mime_type='application/pdf' ORDER BY id DESC LIMIT 1",
                    (job,)).fetchone()
                con.close()
                return self._send(200, {
                    "saved": True, "edited_by": "owner", "content_hash": out["content_hash"],
                    "download": {
                        "docx": fresh["download_path"] if fresh else None,
                        "pdf": (f"/api/artifacts/{pdf_row['id']}?token={career.artifact_token(pdf_row['id'])}"
                                if pdf_row else None)}})
            if path == "/api/chat":
                body = self._body()
                message = str(body.get("message", "")).strip()
                if not message:
                    return self._send(400, {"error": "empty message"})
                out = agent.chat(message, body.get("history"),
                                 body.get("track", "earn"))
                return self._send(200, out)
            if path == "/api/settings":
                return self._send(200, settings.update(self._body()))
            if path == "/api/settings/test":
                return self._send(200, settings.test())
            if path == "/api/settings/models":
                eff = settings.resolve()
                return self._send(200, {"models": settings.list_models(
                    eff["provider"], eff["key"], eff["base_url"])})
            if path == "/api/refresh":
                return self._send(200, _start_refresh())
            if path == "/api/schedule/pause":
                return self._send(200, career.pause())
            if path == "/api/schedule/resume":
                return self._send(200, career.resume_agent())
            if path.startswith("/api/alerts/") and path.endswith("/ack"):
                aid = int(path.split("/")[3])
                return self._send(200, {"acknowledged": notify.acknowledge(aid)})
            if path == "/api/apply/start":
                body = self._body()
                jid = str(body.get("job_id", ""))
                mode = body.get("mode", "record")
                if not jid:
                    return self._send(400, {"error": "job_id required"})
                out = apply_engine.start(jid, mode)
                if out.get("error"):
                    return self._send(409, out)
                return self._send(200, out)
            if path == "/api/apply/finish":
                return self._send(200, apply_engine.finish(
                    submitted=bool(self._body().get("submitted"))))
            if path == "/api/apply/cancel":
                return self._send(200, apply_engine.cancel())
            if path == "/api/apply/resume":
                return self._send(200, apply_engine.resume())
            if path == "/api/apply/takeover":
                return self._send(200, apply_engine.take_over())
            parts = path.strip("/").split("/")
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs":
                jid, action = unquote(parts[2]), parts[3]
                if action == "approve":
                    out = career.approve_job(jid, actor="owner")
                    return self._send(200, out or {"error": "no such job"})
                if action == "reject":
                    out = career.reject_job(
                        jid, actor="owner",
                        reason=self._body().get("reason", "Not for me"))
                    return self._send(200, out or {"error": "no such job"})
                if action == "start":
                    out = career.start_application(jid)
                    return self._send(200, out or {"error": "no such job"})
            return self._send(404, {"error": "not found"})
        except PermissionError as exc:
            return self._send(403, {"error": str(exc)})
        except Exception as exc:                  # noqa: BLE001
            return self._send(500, {"error": str(exc)})


def serve():
    # A restart mid-cycle leaves 'running' rows behind; name them honestly.
    con = db.connect()
    con.execute("UPDATE run_cycles SET status='interrupted', completed_at=? "
                "WHERE status='running'", (db.now(),))
    con.commit()
    con.close()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    threading.Thread(target=_scheduler, daemon=True, name="finds-scheduler").start()
    print(f"{BRAND} on http://{HOST}:{PORT}/  (tracks: earn · chase · scheduler armed)")
    server.serve_forever()


if __name__ == "__main__":
    serve()
