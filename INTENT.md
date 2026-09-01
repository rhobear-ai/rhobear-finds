# INTENT.md — why RHOBEAR Finds is the way it is

**Read this before flagging anything as a bug, dead code, or a wrong turn.**
This file exists because a reviewer can see WHAT the code does but not WHY. Every
entry below is a decision the owner made or approved, in his own words where
possible. If code contradicts this file, the code is wrong. If code looks wrong
and is NOT in this file, flag it.

---

## Who this is for

The owner (Dearien) is a small-business owner in Anaheim, CA: fifteen years in
sales and management (opened an office, ran a $1M+/yr P&L, coached a Rep of the
Year), self-taught in AI/agent infrastructure, no degree, one non-violent
possession record from ~2018, English/Spanish. He needs income NOW and a
career in technical/solutions work forever. The product serves him first and is
a framework for anyone else second — same code, different
`config/candidate.yaml` + `config/thresholds.yaml`.

## The two tracks — and why they never close

- **EARN** ("earn today"): honest employment in ANY industry that pays now and
  that he would actually get. It funds the run at the other track. It is NOT a
  failure state and NOT scored as a lesser thing — being hireable is the point.
- **CHASE** ("never stop"): the work he intends to stay in. Curated, permanently
  open, closes only when hired into it.

WHY: he rejected "just get a job" framing explicitly — "it's not speed to
income. It's quality. Something I'm actually gonna wanna do for a long time."
The grader scores the tracks on DIFFERENT scales on purpose: earn is judged on
odds-of-hire and terms; chase on fit × odds.

## The readiness axis — "can we get him in, and how long"

The agent's job is not "does he qualify" but "how does his skill apply, does he
fit, can coaching and prep get him in, and how long." `days_to_ready` (0 =
apply today … weeks_6 … not_realistic) exists so a gap reads as an ASSIGNMENT
with a horizon, never as a verdict. Gaps listed in `study_plan` are the
coaching plan. WHY: owner framing verbatim; he does not want a pep talk or a
rejection — he wants the distance and the plan.

## Honesty is mechanical, not tonal

- `tailor.py` can ONLY select and reorder evidence that exists in verified
  config. There is no code path that can invent an employer, date, title,
  number, or skill. "It never lies" is a property of the system, not a promise.
- Self-reported evidence (from chat) lands `verified: false` and is never
  treated as proof until the user confirms it.
- Pay: `stated` vs `estimated`. An estimate can NEVER disqualify him or fake
  reachability. (Once an invented $90k–$140k estimate made a UK maintenance
  job look earn-now — that bug class is regression-tested now.)
- The background section is chat-immutable by design. It was disclosed once,
  deliberately, and no parsing mistake or prompt injection may touch it. It
  also NEVER touches the resume or portfolio — it only (a) flags postings that
  actually care and (b) prefers fair-chance employers. Flag, not reject.

## The approval ledger — nothing ever auto-submits

`browser_adapter.py` / `apply_engine.start()` refuse to open a browser unless
that EXACT job has an `approved` row, and every submit/handoff/session is an
event in `application_events`. WHY: the owner approves each application
himself. The system's authority is the ledger, not a mood.

## Replay is DISABLED in v1 — this is deliberate, not missing

The compiled AutomatiQ script bakes in the values on screen during the
demonstration. Replaying it against a DIFFERENT posting would submit stale
personal data to a real employer — the one unforgivable bug. So scripts are
stored and versioned, replay is refused with an explanation, and the next
build step is field parameterization (LLM maps script fields → resume plan).
If you see "replay not enabled" — that's the guard working.

## No Playwright/Selenium in the apply path — deliberate absence

An automation-context browser gets fingerprinted in seconds (our first test
was Cloudflare-walled in under a minute). The apply path uses AutomatiQ:
record the task in the user's REAL Chrome (real fingerprint, real session),
compile to a standalone `requests` script, replay as pure HTTP through a
residential IP. If you find Playwright in `tests/` and `ux_acceptance.py`
only — correct. It must never come back into the engine.

## Residential proxies — ban protection, BYO

`proxy_provider.py` builds sticky per-domain sessions from `FINDS_PROXY_URL`
(Bright Data residential/ISP). The owner's account has `isp_proxy1` (static
residential — preferred) and `residential_proxy1`. WHY: protect the user's
accounts and identity; one stable IP per employer domain keeps cookies and
risk scores consistent. The zone password is BYO (dashboard-only value) —
absence of the env var degrades gracefully to direct egress with a warning.

## Geography: honest labeling beats optimistic guessing

`geo.py` exists because of real damage: a Bahamas resort club graded US-remote
on 401(k) language; RemoteOK strips regions ("Hammersmith,") and an invented
US salary made it earn-now; a Poland role slipped through on a company name.
The rules now: named-but-unplaceable locations are treated as
physically-located-there and gated out; "Hybrid"/"In-Office"/"North America"
are not places; bare "nassau"/"jamaica"/"freeport" are intentionally NOT
tokens (Nassau County NY, Jamaica Queens, Freeport TX — a wrong foreign guess
costs a real opportunity). If rejection counts look high, that's the point:
the owner said he doesn't want listings he can't verify.

## Comments in config files are owner-dictated POLICY

`config/thresholds.yaml` comments are the owner's dictated intent (the "never"
list, the responsibility-at-low-pay rule, the two-track purpose statements).
A `yaml.safe_dump` once deleted every comment; it was reconstructed from chat
history and `agent.py` now edits lines surgically with a regression test.
Never "simplify" the config by round-tripping it through a dumper.

## Port 8797, not 8787

8787 belongs to the existing RHOBEAR Companion. Finds binds 8797 (loopback
only). Do not "fix" this back.

## Notifications: silence is a bug

The system talks: new top matches, board refresh done, cron failure, apply
handoffs, site learned. Channels are BYO (in-app always; Telegram/webhook via
env). WHY: the owner is on his phone; a job search that requires staring at a
dashboard is a dead job search.

## The LLM is a hard dependency, BYO key

Setup IS a conversation with the onboard agent, and the apply-flow compile is
LLM work. No key = no product, so first run asks for a key. The cascade is
free-first (OpenRouter free rung → Z.ai paid → local/self-hosted intended);
`llm.py` is the one place to add a rung. The product must work for someone who
refuses cloud keys (Ollama-style endpoints) — that is a requirement, not a
nice-to-have. Empty model output is a FAILURE (a reasoning model can return
finish_reason=length with empty content) — never treat blank as success.

## The onboard agent's voice and limits

It answers exactly four questions: how do his skills apply, does he fit
honestly, can coaching get him in, how long. It is direct and short — no pep
talks, no selling him on a field. It writes only the user's own dials and
self-reported evidence. It never invents history and never touches background.

## The UX narrates the machine

The apply bar says what the engine is doing in every phase: "I'm recording
you" → "hands off, writing the script" → "I need you back" → "session saved."
WHY: semi-automation the user can't see is abandonment. The user must know
when they're being watched, when the machine is driving, and when they're
needed. If a phase exists in `apply_engine.py` but not in the bar, flag it.

## Framework-for-others requirements (do not regress)

- Provenance hashes (`profile_hash`, `evidence_hash`, `filter_hash`,
  `posting_hash`) on every score row — grades must be attributable and
  re-gradable when config changes.
- Swapping `candidate.yaml`/`thresholds.yaml` must re-serve the whole system
  for a different person with zero code changes.
- Legacy `career_*` MCP names stay alongside `finds_*` — external agents
  (Hermes/Pocket Pal) still register the old command. Not dead code.
- `server.py` is the only production dashboard endpoint. `finds_app.py` is a
  retained legacy surface and must never be used by the service or console
  entry points; it has no current apply-session API.

## Known gaps (owned, not forgotten)

Replay parameterization; auth in front of the server for any network exposure;
one-command install + chat onboarding; CI actually running; Bright Data
snapshot ingestion (two still running); session-vault health panel in the UX
(API exists at `/api/apply/state` → `sessions`); mobile QA.

## If you change things

- 13 unit tests + `tests/ux_acceptance.py` (16 real-browser checks) must stay
  green. The acceptance script needs the server running on 8797.
- Never print, commit, or bundle keys. Never move secrets into the repo.
- AutomatiQ is MIT (`StoneSteel27/AutomatiQ`); keep it an optional component.

---

## Production layer (2026-08-29 evening) — signup, credits, portfolio, funnel

- **LLM billing model, in the owner's words:** "if they don't got their own key the
  credits pack should open up the usage gates and the token meter." Users WITH a key
  are never metered and never gated. Users without one buy packs ($5 up) and pipe
  RHOBEAR's hosted model through a relay (`config/credits.yaml` → `hosted_llm.relay_url`;
  the client authenticates with `FINDS_ACCOUNT_TOKEN`). Metering lives in
  `credits.record_usage`; the gate is `credits.require` inside `llm.chat`.
- **"Tell them how much it cost them to find the job":** the ledger is append-only and
  `/api/credits` returns spent/tokens/calls/per-purpose since day one — shown in the
  credits pill. That number is a feature, not a diagnostic.
- **Redemption codes** (`python -m jobhunt.credits issue --credits 150000`) are the v1
  purchase path — single-use, committed (a missing commit let codes re-redeem forever;
  regression-tested). The `payment_url` per pack is where the owner pastes his Stripe
  links; the SaaS relay replaces local codes later.
- **Onboarding IS the signup:** two doors — the agent asks (guided, 15 questions, each
  answer written into the user's own config immediately) or resume-first (paste an old
  resume; the LLM extracts a draft, never invents, then asks only what's missing). At
  finish: candidate/thresholds/claims written, portfolio generated, board build kicked,
  free grant issued if hosted. Background question is skippable with one tap and its
  answers only feed flag-not-reject policy.
- **The portfolio is generated per user, never hardcoded to the owner.** Same evidence,
  reordered per audience (`/portfolio?for=sales|ai|trades|…`), ATS/agent-parseable,
  standalone export, with the RHOBEAR funnel badge. The owner will judge the agent by
  what it produces for OTHER people.
- **Funnel surfaces** (footer, onboarding completion, portfolio badge) point at
  `config/credits.yaml → links`. Keep them real; keep them honest.
- **License is MIT** (LICENSE + pyproject). Not Apache. Do not add attribution
  requirements beyond MIT's.

---

## Single-user, by design (2026-08-29, owner directive)

This is ONE person's tool. There are no accounts, no teams, no multi-device
sync, no work-computer profile — do not add them. "Sign up" means the local
onboarding conversation; the only account-ish artifact is a gateway token for
users who buy hosted credits.

## Linux is a first-class target

Many users will run this on a VPS. Pure-Python everywhere (pathlib, no
registry tricks), POSIX-safe subprocess use, browser-detection in the
acceptance test works on both platforms. One honest constraint: the
RECORD step of an apply flow needs a real Chrome and a human, so a headless
VPS records on the user's desktop and compiles/replays anywhere.

## The gateway (hosted credits) — intent and flagged limits

The gateway exists so our API key NEVER reaches a user's machine — not in
code, not in configs, not recoverable by dissection. Users hold only a
metered account token; the key lives solely in the gateway process on the
owner's server. It is an extra layer on purpose: you cannot call the model
without passing the gateway, and the gateway only lets you pass if your
balance says so.

The owner's directive: if the implementer lacks the conceptual knowledge to
make that secure, FLAG it for a professional. `gateway/SECURITY.md` is that
flag — TLS/edge, brute-force lockout, abuse caps, sqlite-at-scale, key
rotation, and Stripe webhook verification all need review before public
exposure. The desktop app is fully functional without the gateway (BYO key).
