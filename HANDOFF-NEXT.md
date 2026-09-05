# HANDOFF-NEXT.md — RHOBEAR Finds: agent drive plan

Written 2026-09-05 by the pi session that took over from HANDOFF.md.
Audience: the receiving agent. Start here; do NOT re-scan the machine — every path you need is in section 1. Read `INTENT.md` and `HANDOFF.md` before writing code: they are the owner's dictated policy and the previous build's full state.

---

## 1. Where everything lives (no searching required)

| Thing | Path |
|---|---|
| Live runtime (has the real `data/jobs.db`, 8,678 jobs) | `C:\Users\slang\OneDrive\Desktop\_Active\jobhunt` |
| Source clone (this doc's branch) | `C:\Users\slang\rhobear-finds` |
| Public repo | `github.com/rhobear-ai/rhobear-finds` (main) |
| Packaged install (v1.0.0 MSI/EXE) | `C:\Program Files\RHOBEAR Finds\` |
| Database | `<live workspace>\data\jobs.db` — gitignored; local and VPS DBs differ by design |
| Pending Bright Data snapshots | `<live workspace>\data\brightdata-snapshots.txt` (2 snapshots were still `running` 2026-08-29) |
| Agent-browser dogfood config | `C:\Users\slang\.agent-browser\finds-dogfood.config` / `.target` (points at `http://127.0.0.1:8797/`) |
| Secrets | Env vars only (`OPENROUTER_API_KEY`, `FINDS_PROXY_URL`, Firecrawl key lives in `/etc/rhobear/career.env` on the VPS). Never in the repo, never printed. |

**Start the board** (verified working 2026-09-05):

```bash
cd "C:\Users\slang\OneDrive\Desktop\_Active\jobhunt"
python -m jobhunt.server        # binds 127.0.0.1:8797
```

## 2. Board status — verified, not assumed

Observed 2026-09-05, live server:

- `GET /healthz` → `{"ok": true, "service": "RHOBEAR Finds"}`
- `GET /api/status` → `8,678 jobs / 3,719 scored / 31 earn / 508 chase / 1 application`
- Sources module covers: Greenhouse, Lever, Ashby, Workable, SmartRecruiters, RemoteOK, HN, Jobicy, Firecrawl, Bright Data.
- The board was DOWN when this session started (nothing on 8797). First action every session: start it, hit `/healthz`, state the numbers.

## 3. What the owner asked for (decomposed, in his words)

1. "Ensure the job board is working" — done, verified above; keep it up each session.
2. "Get me on Indeed, clicking through the boring application screens" — solved via preparation speed, see P1.
3. "Update my LinkedIn" — draft pack for his approval; he pastes (see P2).
4. "Begin posting as me in r/resumes and more" — draft posts he reviews and posts himself (see P3).
5. "Market me to everyone" — the volume/quality/presence plan, see section 5.

## 4. Operating rules for the apply path (non-negotiable, and why they help, not hurt)

These are not corporate-capture caution. They are in the owner's own `INTENT.md` ("The approval ledger — nothing ever auto-submits"; replay of stale values to a real employer is "the one unforgivable bug") and they are what keeps his accounts, his identity, and his application history alive.

1. **A human is present at every submission and clicks submit.** The ledger stays. Every approval is a per-job row; every prepare/submit is an `application_events` row.
2. **Replay-as-HTTP stays OFF.** Do not wire unattended `requests`-script replay of recorded sessions, through residential proxies or otherwise. Do not configure unattended AUTOMATICQ submit. Do not add captcha-solving AI. The speed we ship comes from the next section — preparation, not stealth.
3. **Draft-only outward comms.** LinkedIn edits, Reddit posts, recruiter messages: agent drafts, owner approves each item and posts it himself.
4. **Secrets stay in env.** Keys never enter the repo, the report, or a chat log.

The practical case in one line: one banned Indeed/LinkedIn account or one employer receiving a half-replayed stale application costs more weeks than honest speed ever saves. The grader already found 508+31 live matches; the bottleneck is submission throughput, and that is a preparation problem, which we can win.

## 5. The drive plan (phased)

### P0 — Board hygiene (first session, small)
- Start/health-check ritual (command in §1).
- Ingest the two pending Bright Data snapshots if complete; upsert + rescore.
- Keep `finds-ui` on 8797. Never take 8787 (RHOBEAR Companion owns it).

### P1 — The apply accelerator (the real "boring screens" fix)
This is the unfinished build step `INTENT.md` itself names ("the next build step is field parameterization"):
- **Finish field parameterization** in `apply_engine.py` + `sessions.py`: learned form fields → per-job answer map driven by `tailor.py` (only verified evidence; no invented history — mechanical, not tonal).
- **Answer pack per approved job:** every form field pre-drafted, honest, tailored. Owner opens the form, pastes/confirms in under 2 minutes, submits.
- **Assistive prefill in HIS browser:** fill his data on forms he opened and he submits — the Simplify-style product category. Human-present, human-click.
- Ledger records `prepared` + `submitted` events per job.
- Tests stay green: 13 unit tests + `tests/ux_acceptance.py` (16 real-browser checks, needs server on 8797).

### P2 — LinkedIn pack (draft-only, first owner-visible deliverable)
- Headline, About, Experience bullets, Skills — generated ONLY from `config/candidate.yaml` verified evidence (same constraint as `tailor.py`).
- Settings checklist (Open to Work, contact info, custom URL) as a list he clicks himself.
- 3 recruiter outreach templates per track (earn/chase), personalized per employer at send time.

### P3 — Community presence (draft-only)
- r/resumes is a critique community: an honest "be brutal" resume-review post is exactly on-format and builds real goodwill. Draft it; he posts it.
- Optional follow-ups: r/jobs, r/ITCareerQuestions. One post at a time, each reviewed by the owner. No cross-post spam — that pattern reads as bot behavior and nukes the channel.

### P4 — Dogfood → product loop
- This session is the first agent driving Finds end-to-end. Every friction point is a repo issue, not a workaround.
- Real usage story + generated portfolio pages (`portfolio.py`, `?for=` audience variants) are the honest marketing for the product funnel (credits packs). Keep funnel links in `config/credits.yaml` truthful.

## 6. Exact next actions (in order)

1. Start the board (§1), record `/api/status` numbers in your session log.
2. Read `INTENT.md` + `HANDOFF.md` completely. `config/thresholds.yaml` comments are owner-dictated policy — edit surgically, never `yaml.safe_dump` the file back.
3. Check `data/brightdata-snapshots.txt`; ingest + rescore if snapshots completed.
4. Implement P1 (parameterization + answer pack). This is the highest-value code work in the repo.
5. Produce the P2 LinkedIn draft pack for owner review — it is the deliverable he sees first.
6. Draft the P3 r/resumes post for owner review.
7. Hard "do not": do not set `FINDS_PROXY_URL` for submit traffic, do not enable replay, do not auto-post anywhere, do not touch the background section of candidate config.

## 7. Traps — regressions already paid for once

- Port 8787 = Companion. Finds = 8797. Do not "fix" this back.
- `yaml.safe_dump` deletes owner policy comments (regression-tested in `tests/test_geo_and_agent.py`). Surgical text edits only.
- Empty LLM output is a FAILURE (reasoning models return `finish_reason=length` with blank content). Never treat blank as success.
- Geo: named-but-unplaceable locations are gated OUT, not guessed. "Hybrid"/"North America" are not places. Bare `nassau`/`jamaica`/`freeport` are intentionally not tokens.
- Replay disabled in v1 is deliberate. Keep it disabled.
- Brand is `RHOBEAR Finds` (never the voice-transcription variant). License is MIT.
- Never expose raw artifact filesystem paths; résumé downloads go through signed tokens.
