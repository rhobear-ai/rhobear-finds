# RHOBEAR Finds handoff

Date: 2026-08-29
Current agent: `/root` (Codex primary agent in this thread)
Workspace: `C:\Users\slang\OneDrive\Desktop\_Active\jobhunt`
Branch: `codex/rhobear-finds`
Current HEAD: `9a3e6b6 fix: bind Finds dashboard to dedicated port`
Owner instruction: local UX must be tested before final installer/public route is finalized.

## ADDENDUM 2026-08-29 (later session — grade v3, server, onboard agent)

The Claude session that built grade v3 died on a session limit immediately after
writing `jobhunt/agent.py`. The receiving session (pi) finished that step and
verified the product end to end. Additions on top of everything below:

- `jobhunt/grade.py`, `geo.py`, `comp.py`, `tailor.py`, `sources/aggregators.py`,
  `config/thresholds.yaml`: the two-track grader (EARN / CHASE), readiness axis
  (`days_to_ready`), background-sensitivity flags + fair-chance preference,
  per-employer audience tailoring, word-boundary keyword matching, short `ref`
  ids. Board: 6,251 postings / 3,764 graded / 31 earn + 514 chase live.
- `jobhunt/server.py` (NEW, `finds-ui` console script, port 8797): serves
  `ui/dashboard.html` and the API the frontend calls — status, track-filtered
  graded cards, per-job detail with tailoring + on-demand tailored résumé
  (signed artifact link), approve/reject (owner actor), `/api/chat` wired to the
  onboard agent, `/api/refresh` background worker kick. Verified 16/16 by real
  browser (`tests/ux_acceptance.py`); screenshots in `out/`.
- `jobhunt/llm.py`: forced UTF-8 response decoding (latin-1 default was
  mojibake-ing every em-dash — same class as the Reviews blank-review bug).
- `jobhunt/agent.py` chat config edits are now SURGICAL text edits, not
  `yaml.safe_dump` — a dump silently deleted the owner's dictated comments in
  `thresholds.yaml` once (reconstructed from session history; do not regress —
  see `tests/test_geo_and_agent.py`).
- Geo honesty fixes (all with regression tests): Bahamas/Caribbean + Bulgaria/
  Sri Lanka/Europe tokens; unplaceable named locations ("Hammersmith,") are
  treated as physically-located-there and gated out instead of earning
  EARN_NOW on an invented US salary; work-mode labels ("Hybrid", "In-Office")
  and region labels ("North America") are not places; stored HTML entities in
  job text decoded once and unescaped at card render.
- Bright Data snapshots `sd_mternzsvpnl5j0lmr` + `sd_mtero98io8czn3tmt` were
  still `running` at 2026-08-29 ~20:00 PDT. `data/brightdata-snapshots.txt`
  tracks pending ingestion. Check progress, download, upsert, rescore when done.
- Config edit safety: chat can only write dials and self-reported (unverified)
  evidence; the background section is chat-immutable; the test dials/evidence
  used during verification were reverted before commit.

---
## What this thread was trying to build

The requested product is the persistent RHOBEAR career operating system, not a static portfolio.
Canonical company/product branding is `RHOBEAR` and `RHOBEAR Finds`. Do not use the voice-transcription
variant `Robear` in product-facing copy, service names, MCP metadata, or UI.

Career policy is two lanes:

- Primary: $120,000+ total compensation prioritized by evidence-backed fit and interview probability.
- Bridge: $50,000+ if remote or immediate-start, prioritized by speed to start and clean transition/exit.
- Remote first; SoCal/Anaheim second; maximum 25% travel.
- Reject door-to-door, outside/territory/field sales, canvassing, commission-only, SDR/BDR, and field-level sales management.
- Technical bridge first; AI systems/product operations second; office revenue/enablement/web-production/business-systems management third.
- Canonical career email: `dearien@rhobear.ai`.
- No application submission without per-job owner/Pocket Pal approval.

## Existing work inherited before this thread

The existing `jobhunt` project already contained:

- SQLite database with jobs, scores, applications, snapshots, evidence claims, skill grades, research, artifacts, alerts, agent events, run cycles, and system state.
- 5,500-ish harvested jobs on the VPS after public ATS + RemoteOK expansion (VPS count was 5,501 during final checks; local checkout DB is a different 4,517-row snapshot).
- Existing evidence ledger: 14 claims and 12 skill grades.
- Existing deterministic scoring, lane classification, salary normalization, hard field-sales rejection, primary `APPLY_NOW`, and bridge `APPLY_BRIDGE` verdicts.
- Existing scheduled worker and timers: morning 08:00 UTC, midday 13:00 UTC, evening 18:00 UTC, and reboot catch-up.
- Existing Hermes/Pocket Pal career MCP with 13 original `career_*` tools.
- Existing three master resume lanes: solutions, platform, operations; generated DOCX/PDF/TXT artifacts.
- Existing Firecrawl source module and `/etc/rhobear/career.env` hook.
- Existing Bright Data targeted Indeed attempt (0 normalized rows); Bright Data spend remains capped by prior work.

Prior important commits already in branch history include:

`28df01b`, `00f7c7b`, `96c498f`, `3de9e46`, `070ed4a`, `a5be76b`, `cab3a68`, `bcf36bc`, `c6fd7ee`.

`c6fd7ee` changed Firecrawl IDs from Python's process-random `hash(url)` to deterministic SHA-256 URL IDs.

## What this thread changed

### Database and provenance

`jobhunt/db.py`

- Added additive `application_events` table with event type, actor, details, job hash, profile hash,
  evidence hash, résumé hash, browser run ID, result/error, timestamp.
- Added index for application-event history.
- Added `db.application_event(...)` helper that captures current job and score provenance hashes.
- Existing migrations remain additive and preserve existing jobs/scores.

### Career API logic

`jobhunt/career.py`

- `mark_status` now appends an application event.
- Added `application_events(job_id)`.
- Added `approve_job(job_id)`, `reject_job(job_id)`, `start_application(job_id)`, and
  `application_status(job_id)`.
- `start_application` refuses unapproved jobs with `PermissionError`.
- Added HMAC signed, short-lived résumé token generation and verification.
- Added `artifact_download(...)` metadata with short-lived `/api/artifacts/<id>?token=...` path.
- Public `get_artifact(...)` now strips raw filesystem `path` and returns safe metadata/download path.
- `top_jobs(...)` now includes capability fit, evidence strength, transition risk, compatibility,
  interview probability, and `resume_download` metadata.
- Development fallback signing secret exists for local use; production should set
  `RHOBEAR_FINDS_SIGNING_SECRET` in protected runtime env.

### MCP

`jobhunt/career_mcp.py`

- FastMCP server name changed from `rhobear-career` to `rhobear-finds`.
- Original `career_*` tools remain for compatibility.
- Added original-name tools for approval, rejection, browser start, and application status.
- Added canonical `finds_*` wrappers for status, top jobs, refresh, details, research, résumé,
  approval/rejection, application start/status, status marking, interview prep, pause/resume, and hired.
- `finds_start_application` and `career_start_application` call the AutoMaticQ adapter.
- Hermes config on VPS still registers the old `rhobear-career` command; this remains compatible
  because the same module exposes both names. Config has not yet been renamed to `rhobear-finds`.

### Dashboard/API

`jobhunt/finds_app.py`

- Added dependency-free threaded HTTP dashboard/API.
- Dashboard title/brand is exactly `RHOBEAR Finds`.
- Visual treatment is sodium/indigo, responsive/mobile-first, with RHOBEAR-style cards and mono labels.
- Dashboard has Primary / Bridge / All queue tabs.
- Cards show verdict, lane, company, location, salary, fit, capability, evidence, interview probability,
  direct application link, signed résumé link, and per-job approval button.
- API routes:
  - `GET /`
  - `GET /healthz`
  - `GET /api/status`
  - `GET /api/jobs?queue=primary|bridge|all&limit=N`
  - `GET /api/jobs/<id>`
  - `GET /api/jobs/<id>/events`
  - `POST /api/jobs/<id>/approve`
  - `POST /api/jobs/<id>/reject`
  - `POST /api/jobs/<id>/start`
  - `GET /api/artifacts/<artifact-id>?token=...`
- It is intended to sit behind existing RHOBEAR auth proxy. The app itself binds loopback only;
  no direct public socket is exposed.
- Current dashboard route has not been added to Caddy/DNS yet. A local snippet was created but remains
  untracked: `deploy/rhobear-finds.caddy`. Do not deploy it until owner has tested UX and route/auth choice.

### CLI/package

`jobhunt/finds_cli.py`

- Added `finds` commands: `status`, `top`, `refresh`, `resume`, `pause`, `hired`, `approve`, `reject`,
  `application`, `start-application`.

`pyproject.toml`

- Added package metadata `rhobear-finds`.
- Added console scripts `finds` and `finds-dashboard`.

### Browser boundary

`jobhunt/browser_adapter.py`

- Added approval-gated AutoMaticQ boundary.
- Requires application status `approved` before browser start.
- Generates browser run ID and event history.
- Sends a JSON payload containing job ID, application URL, run ID, and submit=true to
  `AUTOMATICQ_RUNNER` when configured.
- Records submitted or failed result/error events.
- If runner is not configured, records a recoverable `adapter_not_configured` result and does not submit.
- No Selenium/Playwright implementation was invented here.
- AutoMaticQ repository/fork was not discoverable in local active repos or GitHub searches. Exact upstream/fork
  URL is still missing, so only the stable adapter boundary exists.

### CI/deploy

`.github/workflows/finds.yml`

- Added GitHub Actions verify job: checkout, Python setup, editable install, compileall, unittest,
  CLI status, wheel build, package artifact upload.
- Added production deploy job gated to `main`, using `FINDS_VPS_SSH_KEY` and `FINDS_VPS_HOST` secrets,
  rsync to `/opt/rhobear/projects/jobhunt`, compile smoke check, optional service restart, and rollback commit artifact.
- Workflow has not run in GitHub in this thread; only local tests were run.

`deploy/rhobear-finds-dashboard.service`

- Added systemd unit for dashboard.
- Binds service to 127.0.0.1:8797 via `FINDS_PORT=8797` to avoid existing RHOBEAR Companion on 8787.
- Uses `/opt/rhobear/projects/jobhunt/.venv/bin/python -m jobhunt.finds_app`.
- Enabled and active on VPS.

## VPS deployment state

Host: `rhobear-vps` (`ubuntu-4gb-nbg1-1`, 162.55.223.220)

Canonical runtime: `/opt/rhobear/projects/jobhunt`

Dashboard service:

- `/etc/systemd/system/rhobear-finds-dashboard.service`
- Enabled and active.
- Listening on `127.0.0.1:8797`.
- Health response observed: `{"ok": true, "service": "RHOBEAR Finds"}`.
- API status observed: state active, 5,501 jobs, 337 scored, 2 pending alerts, 0 applications.

Career worker:

- Existing `rhobear-career-worker.service` remains a oneshot service triggered by the four timers.
- It is normally inactive between runs; this is expected for oneshot and is not a failure.
- Timers observed enabled/scheduled at 08:00, 13:00, 18:00 UTC plus catch-up.
- Last scheduled cycle completed successfully before this thread, with no source failures.

Hermes:

- `/root/.hermes/config.yaml` registers `rhobear-career` MCP command using module `jobhunt.career_mcp`.
- `/root/.hermes/skills/career-agent/SKILL.md` still describes two queues and says never submit automatically.
- Hermes registration was not renamed because compatibility is preserved and no owner-facing Pocket Pal break was wanted.

Firecrawl:

- Owner supplied an API key in chat; it was installed into `/etc/rhobear/career.env` without printing it.
- File mode observed `600`, owner `root:root`.
- Firecrawl direct search was tested with key loaded: configured=true and 18 rows returned across bridge queries.
- The scheduled cycle had already run for that UTC hour, so no fresh full Firecrawl-backed worker cycle was forced.
- Never print, commit, or place the key in GitHub Actions/repository files.

## Local UX preview state

- Local server is running from `C:\Users\slang\OneDrive\Desktop\_Active\jobhunt` using `python -m jobhunt.finds_app`.
- Current terminal session ID from the desktop tool: `59438`; it is a long-running server session.
- Local URL: `http://127.0.0.1:8787/`.
- In-app browser tab was opened and marked deliverable at that URL.
- Browser DOM visibly showed:
  - `RHOBEAR Finds` title;
  - ACTIVE state;
  - 4 stats: 4517 jobs, 264 scored, 1 alert, 0 applications (local DB snapshot);
  - queue tabs;
  - Cloudflare scored cards with direct links, signed résumé links, and approval buttons.
- Owner explicitly requested local UX review before final installer/public route. Do not close the preview session
  or claim final installer completion until owner tests and gives feedback.

## Tests and probes actually run

Local:

- `python -m compileall -q jobhunt` passed.
- `python -m unittest discover -s tests -v` passed: 2 tests.
  - Approval gate refuses unapproved start.
  - Bad résumé token is rejected.
- `python -m jobhunt.finds_cli status` passed.
- `python -m jobhunt.finds_cli top --queue primary --limit 1` passed and returned a scored Cloudflare job with
  signed résumé metadata.
- MCP import and fallback `career_status` dispatch passed.

VPS:

- Dashboard service enabled/active after port conflict fix.
- `GET /healthz` passed on 8797.
- `GET /api/status` passed.
- `GET /api/jobs?queue=primary&limit=1` passed and returned Cloudflare job, score dimensions, and signed résumé path.
- `POST /api/jobs/<current>/start` without approval returned HTTP 403 and exact error
  `job must be approved before browser start`.
- Firecrawl direct fetch returned 18 rows with key loaded.
- Existing timers and worker service state inspected.

Browser:

- Fresh in-app browser opened local preview.
- DOM snapshot after JS load showed title, stats, queue tabs, Cloudflare cards, direct application links,
  résumé download links, and approval controls.
- No final application was submitted.

## Not tested / incomplete

- No GitHub Actions run; no GitHub-hosted deploy proof.
- No final installer build/release artifact yet; intentionally held for UX review.
- No Caddy route/DNS route for `finds.rhobear.ai` or `/finds/`; local snippet is untracked and not deployed.
- No real RHOBEAR auth-through-Caddy browser test for dashboard; current service is loopback only.
- No AutoMaticQ fork/upstream integration because exact repository URL was not found.
- No dedicated VPS Chrome profile, VPN routing, persistent browser credentials, or real employer-site browser run.
- No real approved application submission.
- No screenshot/confirmation evidence capture from AutoMaticQ.
- No retry/idempotency test for duplicate browser submissions.
- No company-research freshness test through dashboard API.
- No interview role-play UI test.
- No mobile screenshot acceptance beyond responsive CSS/DOM inspection.
- No ATS PDF/DOCX visual render QA in this thread; previous resume generation and text outputs existed.
- No public LinkedIn/Indeed/portfolio publication; those remain approval-gated as intended.

## Known issues and regressions

1. **Caddy route absent by design.** Dashboard is not yet reachable from an authenticated public RHOBEAR URL.
   Add route only after owner accepts local UX and confirms host/path.
2. **AutoMaticQ runner absent.** `AUTOMATICQ_RUNNER` is not configured on VPS. Starting an approved job currently
   records `adapter_not_configured`; it cannot submit anything yet.
3. **Hermes name is old.** Config remains `rhobear-career`, but module now exposes both old and `finds_*` names.
   Rename only with a live MCP smoke test to avoid Pocket Pal breakage.
4. **Development signing fallback.** Set `RHOBEAR_FINDS_SIGNING_SECRET` in protected VPS env before treating
   signed résumé URLs as production-grade.
5. **Artifact endpoint behavior.** Signed `/api/artifacts/<numeric-id>?token=...` downloads; tokenless numeric access
   is rejected/does not expose a file. Dashboard uses signed links from `/api/jobs`.
6. **Dashboard auth is delegated.** The Python app has no internal login middleware; it must remain loopback behind
   the existing RHOBEAR `forward_auth` proxy.
7. **Local/VPS DB differ.** Local preview shows 4,517 jobs/264 scores; VPS shows 5,501/337. This is expected because
   generated DBs are ignored and not synced.
8. **Primary scoring can surface geographically specific titles** such as East China, Canberra, Bangalore, and NYC
   while source location says Distributed. Location/title reconciliation still needs tightening before broad auto-approval.
9. **Firecrawl env file was initially written with CRLF**, causing a shell `$'\\r'` warning. It was rewritten with LF;
   key presence and direct fetch work now.
10. **Port 8787 was already occupied** by existing RHOBEAR Companion Node process. Finds correctly moved to 8797;
    do not reclaim 8787.
11. **One local temporary untracked file exists:** `deploy/rhobear-finds.caddy`. Decide whether to keep as deployment
    asset or remove only after owner confirms route strategy; do not confuse it with an accidental duplicate product.

## Exact next actions for receiving agent

1. Leave local preview running; ask owner to test `http://127.0.0.1:8787/` and collect UX changes.
2. Do not build final installer or expose Caddy route until owner approves UX.
3. Tighten title/location reconciliation and add tests for East China/Canberra/Bangalore/NYC remote ambiguity.
4. Set a protected production `RHOBEAR_FINDS_SIGNING_SECRET` on VPS and restart dashboard.
5. Locate exact AutoMaticQ fork/upstream URL from owner or protected repo context; verify source before forking/updating.
6. Implement AutoMaticQ runner command contract with dedicated browser profile/VPN supervision and fixture-only test.
7. Add Caddy authenticated route after host/path decision; validate with a fresh browser session through RHOBEAR auth.
8. Add missing dashboard/API tests, GitHub Actions run, package build, and deploy smoke checks.
9. Add signed artifact HTTP download test and application event hash assertions.
10. Run one controlled approved fixture through AutoMaticQ; never use a real job until owner explicitly approves that job.

## Safety/authority reminders

- Owner approved the full build plan, but still requires local UX review before final installer/public route.
- Per-job approval is mandatory before any application submit.
- Never auto-submit jobs without a recorded approval for that exact job.
- Never expose raw artifact filesystem paths.
- Never print or commit Firecrawl key, signing secret, browser credentials, VPN credentials, or private infrastructure details.
- Do not use voice-transcription branding; canonical name is `RHOBEAR Finds`.
