"""The agent you talk to, that changes what the system believes about you.

The owner's framing, 2026-08-29:

    "it never lies and has an onboard ai agent you can chat with and update the
     way i'm doing you rn ... the agent isn't thinking how do i get this guy a job
     in ai, it's how does his skills apply and does he fit, can we get him in with
     the right coaching and prep, and how long does it take"

So this is not a chatbot bolted to a dashboard. Everything the grader uses lives in
`config/*.yaml`, and this module is the conversational way to edit those files. Tell
it "I'd take night shifts" or "I ran a million-dollar P&L" and it writes the dial or
the evidence claim, then the whole board is re-graded against the new truth.

Two hard rules:

1. It may only write into the config the user owns. It cannot invent employment
   history - `record_evidence` appends to a `self_reported` list that the resume
   builder marks as unverified until the user confirms it.
2. It never edits the background section from chat. That is sensitive, it was
   disclosed once deliberately, and it is not something a parsing mistake should
   be allowed to touch.
"""
from __future__ import annotations

import json
import pathlib
import re

import yaml

from . import candidate, db, llm

ROOT = pathlib.Path(__file__).resolve().parent.parent
THRESHOLDS = ROOT / "config" / "thresholds.yaml"

SYSTEM = """You are the career agent inside RHOBEAR Finds. You are talking to the
person whose job search this is. You already have their whole profile.

You are NOT trying to sell them on a field. You answer exactly these questions:
  - how do their existing skills apply to a given role
  - do they fit it honestly
  - could the right coaching and prep get them in
  - how long would that take

Two tracks are always running and neither one closes:
  EARN  - the job that pays today. Any industry. Judged on whether they would
          actually be hired and whether the terms clear their stated dials.
  CHASE - the work they intend to stay in. Curated and permanently open.

THEIR PROFILE
{profile}

THEIR DIALS
{dials}

BOARD RIGHT NOW
{board}

When they tell you something new about themselves or their willingness, call it out
and emit a CHANGE block so it gets saved. Use exactly this format, at the very end
of your reply, and only for things they actually said:

<change>
{{"kind": "dial", "path": "willingness.pay_floor_usd", "value": 55000, "why": "..."}}
</change>

Valid kinds:
  dial     -> writes into config/thresholds.yaml at `path` (dotted)
  evidence -> {{"kind":"evidence","claim":"...","competency":"...","applies_to":[...]}}
              appends to their self-reported evidence, marked unverified

Rules:
- Never invent employment, dates, titles, degrees, or numbers.
- A missing requirement is a gap stated plainly, plus what would close it and how
  long that takes. Gaps are assignments, not verdicts.
- Be direct and short. They read fast and they do not want a pep talk.
- Never discuss or write to the background section.
"""


def _board_summary() -> str:
    con = db.connect()
    rows = con.execute("""
        SELECT s.track, s.grade, COUNT(*) n FROM scores s
        WHERE s.stale=0 AND s.eligible=1 AND s.verdict!='PASS'
        GROUP BY s.track, s.grade ORDER BY n DESC LIMIT 12""").fetchall()
    top = con.execute("""
        SELECT j.title, j.company, s.grade, s.fit, s.odds, s.track
        FROM scores s JOIN jobs j ON j.id=s.job_id
        WHERE s.stale=0 AND s.eligible=1 AND s.verdict!='PASS'
        ORDER BY s.grade_value DESC LIMIT 8""").fetchall()
    total = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    con.close()
    lines = [f"{total} postings on the board.",
             "Graded: " + ", ".join(f"{r['track']}/{r['grade']}={r['n']}" for r in rows),
             "Best right now:"]
    lines += [f"  [{r['grade']}] {r['title']} at {r['company']} "
              f"(want {r['fit']}, get {r['odds']}, {r['track']})" for r in top]
    return "\n".join(lines)


def _profile_brief() -> str:
    p = candidate.load()
    claims = candidate.claims().get("claims", [])
    ident = p.get("identity", {})
    out = [f"{ident.get('name')} - {ident.get('location')}",
           f"Education: {ident.get('education')}",
           f"Languages: {', '.join(ident.get('languages', []))}",
           "History (verbatim, never exceed this):"]
    for h in p.get("history", []):
        out.append(f"  {h['title']} at {h['company']}, {h['start']} to {h['end']}")
        out += [f"    - {v}" for v in h.get("verified_points", [])]
    out.append("Built and operates (founder/solo, not salaried engineering):")
    out += [f"  [{c['competency']}] {c['claim']}" for c in claims]
    for t in p.get("transferable_experience", []):
        out.append(f"  [transferable/{t['id']}] {t['claim']}")
    return "\n".join(out)


def _dials_brief() -> str:
    t = candidate.thresholds()
    safe = {k: v for k, v in t.items() if k != "background"}
    return yaml.safe_dump(safe, sort_keys=False, width=90)


_CHANGE = re.compile(r"<change>\s*(\{.*?\})\s*</change>", re.S)


def _set_dotted(tree: dict, path: str, value):
    parts = [p for p in path.split(".") if p]
    if not parts or parts[0] == "background":
        raise ValueError("that section is not editable from chat")
    node = tree
    for p in parts[:-1]:
        node = node.setdefault(p, {})
        if not isinstance(node, dict):
            raise ValueError(f"{path} is not a section")
    node[parts[-1]] = value


def _scalar(value) -> str:
    """One value as inline YAML text (no key), quoting only when YAML needs it."""
    s = yaml.safe_dump(value, default_flow_style=True, allow_unicode=True,
                       width=1000).strip()
    if s.endswith("\n..."):
        s = s[:-4].strip()
    return s


def _edit_dial_text(text: str, path: str, value) -> str:
    """Replace one dial's value in place, preserving every comment in the file.

    yaml.safe_dump rewrites the whole document and silently deletes the owner's
    dictated comments - that actually happened once (2026-08-29) and had to be
    reconstructed from session history. Never dump the file; edit the line.
    """
    parts = [p for p in path.split(".") if p]
    if not parts or parts[0] == "background":
        raise ValueError("that section is not editable from chat")
    lines = text.splitlines()
    last_indent, search_from = -1, 0
    for depth, seg in enumerate(parts):
        found = None
        for i in range(search_from, len(lines)):
            m = re.match(r"^(\s*)([A-Za-z0-9_-]+)\s*:", lines[i])
            if m and m.group(2) == seg and int(len(m.group(1)) / 2) > last_indent:
                found = i
                last_indent = int(len(m.group(1)) / 2)
                break
        if found is None:
            raise ValueError(f"{path}: no such dial (lost track at {seg!r})")
        if depth == len(parts) - 1:
            line = lines[found]
            colon = line.index(":")
            comment = ""
            hash_at = line.find("  #")
            if hash_at > colon:
                comment = line[hash_at:]
            lines[found] = f"{line[:colon]}: {_scalar(value)}{comment}"
        else:
            search_from = found + 1
    return "\n".join(lines) + "\n"


def _append_evidence_text(text: str, item: dict) -> str:
    """Append one self-reported claim without touching any existing line."""
    block = yaml.safe_dump([item], sort_keys=False, allow_unicode=True,
                           width=100).rstrip()
    text = text.rstrip()
    if re.search(r"^self_reported:\s*$", text, re.M):
        return text + "\n" + block + "\n"
    return text + "\n\n# Self-reported through chat. Unverified: never shown as evidence\n# until the user confirms it.\nself_reported:\n" + block + "\n"


def apply_change(change: dict) -> str:
    """Write one change into the user's own config. Returns a plain confirmation."""
    kind = change.get("kind")
    text = THRESHOLDS.read_text(encoding="utf-8")

    if kind == "dial":
        path, value = change["path"], change["value"]
        # Validate the path against parsed data first, then edit the text so
        # comments survive, then re-parse to prove the write landed.
        data = yaml.safe_load(text) or {}
        _set_dotted(data, path, value)
        new_text = _edit_dial_text(text, path, value)
        THRESHOLDS.write_text(new_text, encoding="utf-8")
        landed = yaml.safe_load(THRESHOLDS.read_text(encoding="utf-8"))
        node = landed
        for p in path.split("."):
            node = node[p]
        assert node == value, f"dial write did not land: {path}"
        candidate.reload()
        return f"{path} = {value}"

    if kind == "evidence":
        claim = str(change.get("claim", "")).strip()
        if not claim:
            raise ValueError("empty claim")
        item = {
            "claim": claim,
            "competency": change.get("competency") or "unclassified",
            "applies_to": change.get("applies_to") or [],
            "verified": False,      # never treated as evidence until confirmed
            "added_at": db.now(),
        }
        THRESHOLDS.write_text(_append_evidence_text(text, item),
                              encoding="utf-8")
        candidate.reload()
        return f"recorded (unverified): {claim[:70]}"

    raise ValueError(f"unknown change kind {kind!r}")


def chat(message: str, history=None, track: str = "earn") -> dict:
    """One turn. Returns {reply, changes, profile_changed}."""
    msgs = [{"role": "system", "content": SYSTEM.format(
        profile=_profile_brief(), dials=_dials_brief(), board=_board_summary())}]
    for turn in (history or [])[-8:]:
        msgs.append({"role": turn.get("role", "user"),
                     "content": str(turn.get("content", ""))[:4000]})
    msgs.append({"role": "user", "content": message[:6000]})

    try:
        raw = llm.chat(msgs, effort="high", max_tokens=2400)
    except Exception as exc:                       # noqa: BLE001
        return {"reply": f"The model is unreachable right now ({type(exc).__name__}). "
                         f"Your board and everything saved are unaffected.",
                "changes": [], "profile_changed": False}

    applied, errors = [], []
    for m in _CHANGE.finditer(raw):
        try:
            applied.append(apply_change(json.loads(m.group(1))))
        except Exception as exc:                   # noqa: BLE001
            errors.append(str(exc))
    reply = _CHANGE.sub("", raw).strip()
    if applied:
        reply += "\n\nSaved: " + "; ".join(applied)
    if errors:
        reply += "\n\nCould not save: " + "; ".join(errors)
    return {"reply": reply, "changes": applied, "profile_changed": bool(applied)}
