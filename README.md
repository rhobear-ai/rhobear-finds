<p align="center">
  <img src="jobhunt/ui/assets/finds-wordmark.svg" alt="RHOBEAR Finds" height="52">
</p>

<p align="center"><b>The career operating system that never lies.</b><br>
A local-first job search that reads the whole market, grades every posting against <i>your</i> evidence, tailors a résumé to the posting without inventing a word, and hands you the application to approve. Runs on your machine, on your key.</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-6d5cff" alt="MIT"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-2b6cb0" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/runs-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-1a7f5a" alt="Cross-platform">
  <img src="https://img.shields.io/badge/data-stays%20local-e8892b" alt="Local-first">
</p>

---

## What it actually does

Most "AI job tools" spray generic applications and quietly make things up. RHOBEAR Finds does the opposite:

- **Reads the real market.** Pulls open roles from public ATS feeds (Greenhouse, Lever, Ashby, Workable, SmartRecruiters), aggregators (RemoteOK, Hacker News, Jobicy), and optional paid sources you bring (Firecrawl, Bright Data). Thousands of postings, deduped and stored locally.
- **Grades every posting against your evidence — on two tracks.** *Earn* (honest work that pays now) and *Chase* (the career you actually want) are scored on different scales on purpose. Each grade carries a readiness horizon: *apply today* → *N days of prep* → *not realistic yet*. A gap is an assignment with a plan, never a verdict.
- **Tailors without lying.** The tailor can only select and reorder evidence that already exists in your verified profile. There is **no code path** that can invent an employer, date, title, number, or skill. "It never lies" is a property of the system, not a promise.
- **Labels geography honestly.** Named-but-unplaceable locations are gated out, not guessed into a fake US-remote role. Estimated pay is marked *estimated* and can never fake reachability.
- **Never auto-submits.** Every application waits for your explicit per-job approval. The system's authority is an append-only ledger, not a mood.
- **Tells you what it costs.** If you use hosted credits, the panel shows exactly how much your search has spent, since day one. That number is a feature.

## Two ways to run the model

The LLM is a hard dependency (setup is a conversation; tailoring is model work). You choose how it's powered:

| Mode | You provide | Metered? | Best for |
|------|-------------|----------|----------|
| **Bring your own key** | `DEEPSEEK_API_KEY` (direct, pennies), `OPENROUTER_API_KEY` (free tier works), or Z.ai / Anthropic / OpenAI / local Ollama-style endpoint | **No — free and ungated** | Anyone comfortable pasting a key |
| **Hosted credits** | Nothing but a credit pack | Yes, transparently | People who don't want to touch an API key |

Bring-your-own-key users are never metered and never gated. Hosted users buy a pack; the credits open the usage gate and a token meter runs. **Our API key never reaches your machine** — hosted calls pass through a gateway that swaps the key in server-side and meters against your balance (see [`gateway/SECURITY.md`](gateway/SECURITY.md)).

### What a credit pack buys

Credits are cheap and are **never the bottleneck** — a focused search runs out of good jobs long before it runs out of credits.

| Pack | Price | Credits | Covers (conservative) |
|------|-------|---------|-----------------------|
| Starter | $5 | 50,000 | ~400+ tailored applications — a full search |
| Job Hunt | $10 | 150,000 | ~1,250 tailored applications |
| Serious | $25 | 500,000 | ~4,100 tailored applications |

A focused search of ~40–120 tailored, targeted applications typically returns roughly **3–14 first-round interviews**. That's an *estimate*, not a promise — you approve every send, and outcomes depend on you and the market. Any pack more than covers a complete search.

## Quick start

```bash
git clone <this-repo> rhobear-finds && cd rhobear-finds
python -m pip install -e .
export OPENROUTER_API_KEY=sk-or-...        # or another provider, or skip for hosted credits
finds-ui                                    # opens the board + onboarding on http://127.0.0.1:8797
```

On Windows, double-click **`run.ps1`** (or run `powershell -File run.ps1`); on macOS/Linux, `./run.sh`. Both create the environment, install, and open the board. First run walks you through onboarding — two doors:

- **Start my service** — the agent asks ~15 short questions, one at a time.
- **I have a résumé** — paste an old résumé; the agent extracts a draft (never inventing) and asks only what's missing.

At the finish it writes your config, generates your portfolio, and kicks off the first board build. Nothing is submitted anywhere.

## Make it yours (framework for anyone)

The same code serves a different person with **zero code changes** — swap two files:

- [`config/candidate.yaml`](config/candidate.example.yaml) — who you are, your constraints, your two-track targets.
- [`config/thresholds.yaml`](config/thresholds.yaml) — how strict the grader is; the comments in this file are policy, edited surgically, never round-tripped through a YAML dumper.

Copy `config/candidate.example.yaml` to `config/candidate.yaml` and fill it in (or just run onboarding, which writes it for you). Your real profile is git-ignored and never leaves your machine.

## The apply flow (semi-automation you can see)

There is no headless Playwright/Selenium bot in the apply path — an automation browser gets fingerprinted and walled in seconds. Instead:

1. You approve a specific job.
2. The apply bar narrates each phase: **"I'm recording you"** → **"hands off, writing the script"** → **"I need you back"** → **"session saved."** You always know when you're watched, when the machine is driving, and when you're needed.
3. The recorded task compiles to a standalone script and replays as plain HTTP through a residential IP you bring (optional). Replay against a *different* posting is deliberately refused until field-parameterization lands — stale personal data must never reach a real employer.

## Notifications

Silence is a bug. New top matches, board-refresh done, cron failures, and apply hand-offs all surface — in-app always, and via Telegram or a webhook if you set the env. A job search that requires staring at a dashboard is a dead job search.

## Tests

```bash
python -m unittest discover -s tests -v          # 21 unit tests
python tests/ux_acceptance.py                    # 16 real-browser checks (server must be running)
```

## Security & hosting

- Your profile, résumés, and job data stay in local SQLite and generated files — **git-ignored, no telemetry.**
- Never commit an API key. Keys live in your environment only.
- Exposing the hosted-credits gateway to the public internet needs a security review first — the flagged checklist (TLS, rate-limiting, brute-force lockout, webhook verification) is in [`gateway/SECURITY.md`](gateway/SECURITY.md). The desktop app is fully functional without the gateway.

## License

MIT — see [LICENSE](LICENSE). Bring your own key, or buy credits. Built by [RHOBEAR](https://rhobear.ai).

The apply-recording component builds on the MIT-licensed [AutomatiQ](https://github.com/StoneSteel27/AutomatiQ) and is kept optional.
