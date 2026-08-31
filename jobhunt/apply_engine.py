"""The apply engine, built on AutomatiQ. No Playwright, no Selenium, ever.

AutomatiQ (MIT, `pip install automatiq`) records the task in the user's REAL
Chrome — network requests, cookies, and interactions — then a vision LLM
compiles the recording into a standalone `requests` script. Replay needs no
browser at all, which is why it does not trip the fingerprinting that got our
Playwright test wall'd by Cloudflare in under a minute.

Flow the user sees (the dashboard narrates every step):
  starting   — "opening your Chrome"
  recording  — "I'm recording you. Do the application yourself; I'm learning
                this site." (real Chrome, residential IP via Bright Data)
  compiling  — "done — hands off. I'm writing the script for this site."
  ready      — "learned <domain>. Next time on this site I go from here."
  handoff    — "I need you back." Compile failed or the replay broke: re-record.
  done       — session saved, ledger written.

Honesty constraints:
  - Replay is DISABLED in v1. The compiled script bakes in the values that were
    on screen during the demonstration; replaying it against a DIFFERENT
    posting would submit stale personal data to a real employer. That is the
    one unforgivable bug, so the script is stored, versioned, and waitlisted
    until the goal-compiler parameterizes fields per job.
  - The human solves every human-check in their own browser. No captcha AI.
  - Traces, cookies, and scripts live in data/sessions/ — local only.
"""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import threading
import time

from . import db, notify, proxy_provider, sessions

from .paths import ROOT
_STATE = {
    "phase": "idle",     # idle|starting|recording|compiling|ready|handoff|done
    "session_id": None,
    "job_id": None,
    "domain": None,
    "url": None,
    "mode": None,        # record | drive
    "message": "",
    "since": None,
    "engine": "automatiq",
    "proxy": False,
}
_LOCK = threading.RLock()
_PROC = None                # the running automatiq subprocess
_WORKDIR = None


def _set(**kw):
    with _LOCK:
        _STATE.update(kw)


def state() -> dict:
    with _LOCK:
        return dict(_STATE)


def _automatiq_bin() -> str | None:
    for candidate in (
        os.environ.get("AUTOMATIQ_BIN", "").strip(),
        str(ROOT / ".venv-automatiq" / "Scripts" / "automatiq.exe"),
        str(ROOT / ".venv-automatiq" / "bin" / "automatiq"),
        shutil.which("automatiq"),
    ):
        if candidate and pathlib.Path(candidate).exists() or (
                candidate and "/" not in candidate and "\\" not in candidate):
            return candidate
    return None


def _model_args() -> list[str]:
    """AutomatiQ model flags from whatever BYO key this machine actually has.

    Precedence: explicit env overrides > DeepSeek direct (text agent,
    api.deepseek.com) > Z.ai (agent glm-5.3-flash, vision recorder glm-4.5v)
    > OpenRouter rung. NO Google Gemini anywhere: not a provider of ours, not
    a fallback. The recorder model MUST be vision-capable (it watches the
    recorded clips) and DeepSeek's direct API is text-only, so the recorder
    rides Z.ai GLM vision.
    """
    model = os.environ.get("FINDS_AQ_MODEL", "").strip()
    recorder = os.environ.get("FINDS_AQ_RECORDER_MODEL", "").strip()
    base = os.environ.get("FINDS_AQ_BASE_URL", "").strip()
    if not model:
        if os.environ.get("DEEPSEEK_API_KEY"):
            model = "deepseek/deepseek-chat"
        if os.environ.get("ZAI_API_KEY"):
            model = model or "zai/glm-5.3-flash"
            recorder = recorder or "zai/glm-4.5v"
        elif not model and os.environ.get("OPENROUTER_API_KEY"):
            model = "openrouter/deepseek/deepseek-chat"
    if not recorder and os.environ.get("OPENROUTER_API_KEY"):
        recorder = recorder or "openrouter/z-ai/glm-4.5v"
    args = []
    if model:
        args += ["--model", model]
    if recorder:
        args += ["--recorder-model", recorder]
    if base:
        args += ["--base-url", base]
    return args


def start(job_id: str, mode: str = "record") -> dict:
    con = db.connect()
    approved = con.execute(
        "SELECT 1 FROM applications WHERE job_id=? AND status='approved'",
        (job_id,)).fetchone()
    con.close()
    if not approved:
        return {"error": "job must be approved before the browser opens"}

    binpath = _automatiq_bin()
    if not binpath:
        _set(phase="handoff",
             message="AutomatiQ is not installed on this machine — run "
                     "`pip install automatiq` (into .venv-automatiq) and retry.")
        notify.push("Apply engine not installed",
                    "AutomatiQ is missing. Install it, then start the session again.",
                    priority="high")
        return {"error": "automatiq not installed", "state": state()}

    if mode == "drive":
        # v1: replay disabled — see module docstring. Never submit stale data.
        return {"error": "replay is not enabled yet: the learned script needs "
                         "per-job field parameterization first (submitting a "
                         "recording's baked-in values to a different posting "
                         "would send stale data). Record the new posting instead.",
                "state": state()}

    with _LOCK:
        if _STATE["phase"] not in ("idle", "done", "handoff"):
            return {"error": f"a session is already {_STATE['phase']}", "state": state()}
        _set(phase="starting", job_id=job_id, mode=mode,
             session_id=f"aq{int(time.time())}",
             message="opening your Chrome", since=db.now(),
             proxy=proxy_provider.configured())

    threading.Thread(target=_record_flow, args=(job_id, binpath),
                     daemon=True, name="finds-apply").start()
    return {"started": True, "mode": mode, "state": state()}


def _record_flow(job_id: str, binpath: str):
    global _PROC, _WORKDIR
    con = db.connect()
    row = con.execute("SELECT j.title, j.company, j.direct_url, j.url FROM jobs j "
                      "WHERE j.id = ?", (job_id,)).fetchone()
    con.close()
    if row is None:
        _set(phase="idle", message="no such job")
        return
    url = row["direct_url"] or row["url"]
    domain = sessions.domain_of(url)

    workdir = sessions.SESSIONS / "automatiq" / f"{sessions.re_sub(domain)}-{int(time.time())}"
    workdir.mkdir(parents=True, exist_ok=True)
    _WORKDIR = workdir

    proxy = proxy_provider.sticky_for(url)
    cmd = [binpath, "record", url, *_model_args()]
    if proxy:
        cmd += ["--proxy", proxy]

    _set(phase="recording", domain=domain, url=url,
         message=f"watching — the application is in your hands. Ctrl+C in the AutomatiQ "
                 f"window (or Done here) when it's in.",
         proxy=bool(proxy))

    notify.push("Recording an application",
                f"{row['title']} at {row['company']} — apply in the Chrome window "
                f"that just opened. I'm learning {domain} from what you do."
                + ("" if proxy else " (No residential proxy configured — set "
                                    "FINDS_PROXY_URL for protected egress.)"),
                payload={"job_id": job_id, "domain": domain}, job_id=job_id)

    creation = 0
    if os.name == "nt":
        creation = subprocess.CREATE_NEW_CONSOLE   # the recording console, visible
    _PROC = subprocess.Popen(cmd, cwd=workdir, creationflags=creation)

    # Wait for the human to finish (Ctrl+C in the console or Done in the dashboard).
    while _PROC.poll() is None and state()["phase"] not in ("done", "idle"):
        time.sleep(1.5)

    if state()["phase"] in ("done", "idle"):
        _terminate()
        return
    _compile(job_id, domain, workdir)


def _compile(job_id: str, domain: str, workdir: pathlib.Path):
    _set(phase="compiling",
         message="done — hands off. I'm writing the script for this site.")
    binpath = _automatiq_bin()
    try:
        out = subprocess.run(
            [binpath, "agent", "--target", str(workdir)],
            cwd=str(workdir), capture_output=True, text=True, timeout=60 * 25)
        ok = out.returncode == 0
        script = _find_script(workdir)
    except Exception as exc:                           # noqa: BLE001
        ok, script = False, None
        out = type("R", (), {"returncode": 1, "stdout": "", "stderr": str(exc)})()

    if ok and script:
        code = pathlib.Path(script).read_text(encoding="utf-8", errors="replace")
        vault = sessions.SESSIONS / "scripts"
        vault.mkdir(parents=True, exist_ok=True)
        dest = vault / f"{sessions.re_sub(domain)}-{int(time.time())}.py"
        dest.write_text(code, encoding="utf-8")
        con = db.connect()
        db.application_event(con, job_id, "flow-learned", actor="automatiq",
                             details={"domain": domain, "script": str(dest),
                                      "steps_recorded": True})
        con.commit()
        con.close()
        _set(phase="ready",
             message=f"learned {domain}. Next time on this site I go from here — "
                     f"replay unlocks once fields are parameterized per job.")
        notify.push("Site learned",
                    f"{domain}: the apply flow is compiled and stored. Future "
                    f"applications here get the semi-auto treatment.",
                    payload={"job_id": job_id, "domain": domain,
                             "script": str(dest)}, job_id=job_id)
    else:
        _set(phase="handoff",
             message="the compile failed — re-record when you have a minute. "
                     "Nothing was submitted.")
        notify.push("Compile failed",
                    f"{domain}: could not compile the apply flow "
                    f"(exit {getattr(out, 'returncode', '?')}). Nothing was "
                    f"submitted; re-record when ready.",
                    payload={"job_id": job_id, "stderr": getattr(out, "stderr", "")[-800:]},
                    job_id=job_id, priority="high")


def _find_script(workdir: pathlib.Path) -> str | None:
    pycandidates = sorted(workdir.rglob("*.py"), key=lambda p: p.stat().st_size,
                          reverse=True)
    return str(pycandidates[0]) if pycandidates else None


def _terminate():
    global _PROC
    if _PROC and _PROC.poll() is None:
        try:
            _PROC.terminate()
        except Exception:                              # noqa: BLE001
            pass
    _PROC = None


def finish(submitted: bool = False) -> dict:
    st = state()
    _terminate()
    job_id = st.get("job_id")
    if job_id:
        con = db.connect()
        db.application_event(con, job_id,
                             "submitted" if submitted else "record-session",
                             actor="owner",
                             details={"mode": st["mode"], "domain": st["domain"],
                                      "ended_phase": st["phase"]})
        con.commit()
        con.close()
    if submitted and job_id:
        notify.push("Application submitted",
                    f"{st.get('domain')}: you marked it submitted.",
                    payload={"job_id": job_id}, job_id=st["job_id"])
    _set(phase="done",
         message="application submitted" if submitted else "session saved")
    return state()


def cancel() -> dict:
    _terminate()
    _set(phase="idle", message="canceled", job_id=None, url=None)
    return state()


def resume() -> dict:
    # Recording runs in the user's real browser; "resume" just re-narrates.
    if _STATE["phase"] == "handoff":
        _set(phase="recording", message="back at it — keep going, I'm recording")
    return state()


def take_over() -> dict:
    return resume()
