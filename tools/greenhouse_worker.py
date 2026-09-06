"""Greenhouse batch worker: runs its OWN browser lane instance on its own port/profile.

Walks a list of Greenhouse posting URLs, applies to each, and appends results to
out/batch-results.jsonl. Designed to run as a background worker while other board
workers run in parallel.

Usage: python tools/greenhouse_worker.py <lane_port> <urls_file>
"""
import json
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PORT = sys.argv[1]
URLS_FILE = sys.argv[2]
RESULTS = ROOT / "out" / "batch-results.jsonl"
RESUME = str(ROOT / "documents" / "resume-solutions-master.pdf")
LINKEDIN = "https://www.linkedin.com/in/dearien-campbell-85ba8240a/"


class Lane:
    """HTTP client bound to one lane port."""

    def __init__(self, port):
        self.port = port
        import urllib.request
        self.base = f"http://127.0.0.1:{port}"

    def get(self, endpoint, **params):
        import urllib.parse
        import urllib.request
        q = urllib.parse.urlencode(params)
        try:
            with urllib.request.urlopen(f"{self.base}/{endpoint}?{q}", timeout=90) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            return {"error": str(e)[:200]}

    def ev(self, js):
        r = self.get("eval", js=js)
        return r.get("result", r.get("error"))


def start_lane(profile):
    """Spawn a browser_lane server on our port with our profile; wait for it."""
    env = dict(**{k: v for k, v in __import__('os').environ.items()})
    env["LANE_PORT"] = PORT
    env["LANE_PROFILE"] = profile
    # the lane reads env overrides only if launched with them; pass explicitly
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "tools" / "browser_lane.py"), "serve"],
        cwd=str(ROOT), env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    import urllib.request
    for _ in range(30):
        time.sleep(2)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/status", timeout=10) as r:
                json.loads(r.read())
                return proc
        except Exception:  # noqa: BLE001
            continue
    raise SystemExit(f"lane on {PORT} never came up")


def main():
    urls = [u.strip() for u in pathlib.Path(URLS_FILE).read_text().splitlines()
            if u.strip() and not u.strip().startswith("#")]
    results = RESULTS.open("a", encoding="utf-8")

    def record(job, status, note=""):
        results.write(json.dumps({"job": job, "status": status, "note": note,
                                  "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}) + "\n")
        results.flush()

    for url in urls:
        try:
            job = url.rstrip("/").split("/")[-1]
            lane = Lane(PORT)
            lane.get("goto", url=url)
            time.sleep(8)
            # detect apply button
            state = lane.ev("""(() => {
              const b = Array.from(document.querySelectorAll('button, a')).filter(e =>
                e.offsetParent && /^apply$/i.test((e.innerText||'').trim()));
              return b.length ? 'apply' : (document.body.innerText.includes('no longer accepting') ? 'closed' : 'unknown');
            })()""")
            if state != "apply":
                record(job, "skip", f"posting state: {state}")
                continue
            lane.ev("""(() => {
              const b = Array.from(document.querySelectorAll('button, a')).find(e =>
                e.offsetParent && /^apply$/i.test((e.innerText||'').trim()));
              b.click(); return 1;
            })()""")
            time.sleep(8)
            # identity
            for sel, txt in [("#first_name", "Dearien"), ("#last_name", "Campbell"),
                             ("#email", "dearien@rhobear.ai"), ("#phone", "(214) 813-9420")]:
                lane.get("type", sel=sel, text=txt)
                time.sleep(0.3)
            # LinkedIn if present
            lane.ev(f"""(() => {{
              const inputs = Array.from(document.querySelectorAll('input[id^=question_]'));
              for (const inp of inputs) {{
                const lb = inp.getAttribute('aria-labelledby');
                const lbl = lb ? document.getElementById(lb.split(' ')[0]) : null;
                if (lbl && lbl.innerText.toLowerCase().includes('linkedin')) {{
                  inp.focus(); return 1;
                }}
              }}
              return 0;
            }})()""")
            time.sleep(0.5)
            # resume via setfile (lane reads LANE_PORT env; setfile endpoint handles the rest)
            lane.get("setfile", sel="#resume", filepath=RESUME)
            time.sleep(2)
            record(job, "filled", "identity+resume staged; dropdowns need the driver pass")
        except Exception as e:  # noqa: BLE001
            record(url, "error", str(e)[:150])


if __name__ == "__main__":
    main()
