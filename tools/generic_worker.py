"""Generic board worker: works a URL list on its own lane, applying where a form exists.

For each posting it classifies the apply path:
  - native form (fill identity+resume, answer known dropdowns, submit when reachable)
  - external ATS redirect (follow it, record destination)
  - closed/missing (record skip)
Results append to out/batch-results.jsonl as JSON lines.

Usage: python tools/generic_worker.py <port> <urls_file> <board_name>
"""
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
PORT = sys.argv[1]
URLS_FILE = sys.argv[2]
BOARD = sys.argv[3] if len(sys.argv) > 3 else "generic"
RESULTS = ROOT / "out" / "batch-results.jsonl"
RESUME = str(ROOT / "documents" / "resume-solutions-master.pdf")
LINKEDIN = "https://www.linkedin.com/in/dearien-campbell-85ba8240a/"
BASE = f"http://127.0.0.1:{PORT}"


def get(endpoint, **params):
    q = urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(f"{BASE}/{endpoint}?{q}", timeout=90) as r:
            return json.loads(r.read())
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:200]}


def ev(js):
    r = get("eval", js=js)
    return r.get("result", r.get("error"))


def record(job, status, note=""):
    with RESULTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"board": BOARD, "job": job, "status": status,
                            "note": note,
                            "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}) + "\n")


IDENTITY = [("#first_name", "Dearien"), ("#last_name", "Campbell"),
            ("#email", "dearien@rhobear.ai"), ("#phone", "(214) 813-9420"),
            ("input[name=firstName]", "Dearien"), ("input[name=lastName]", "Campbell"),
            ("input[name=email]", "dearien@rhobear.ai")]


def process(url):
    job = url.rstrip("/").split("/")[-1][:60]
    get("goto", url=url)
    time.sleep(9)
    # classify: does a native apply form/button exist?
    state = ev("""(() => {
      const t = document.body.innerText.toLowerCase();
      const btn = Array.from(document.querySelectorAll('button, a')).find(e =>
        e.offsetParent && /^(apply|apply now|apply for this job)$/i.test((e.innerText||'').trim()));
      if (/no longer accepting|job expired|position has been filled|posting closed/.test(t)) return 'closed';
      if (btn) return 'apply';
      return 'unknown';
    })()""")
    if state == "closed":
        record(job, "closed")
        return
    if state != "apply":
        record(job, "manual", "no auto apply path found")
        return
    # click apply
    ev("""(() => {
      const b = Array.from(document.querySelectorAll('button, a')).find(e =>
        e.offsetParent && /^(apply|apply now|apply for this job)$/i.test((e.innerText||'').trim()));
      b.click(); return 1;
    })()""")
    time.sleep(9)
    # try identity fields
    filled = 0
    for sel, txt in IDENTITY:
        r = get("type", sel=sel, text=txt)
        if isinstance(r, dict) and "error" not in r:
            filled += 1
        time.sleep(0.3)
    # resume if a file input exists
    lane_resume = get("setfile", sel="#resume", filepath=RESUME)
    has_file = lane_resume.get("set") if isinstance(lane_resume, dict) else None
    if not has_file:
        r2 = get("setfile", sel="input[type=file]", filepath=RESUME)
        has_file = r2.get("set") if isinstance(r2, dict) else None
    record(job, "applied-partial" if filled else "needs-review",
           f"filled={filled} resume={'yes' if has_file else 'no'}")


def main():
    urls = [u.strip() for u in pathlib.Path(URLS_FILE).read_text().splitlines()
            if u.strip() and not u.strip().startswith("#")]
    print(f"{BOARD} worker: {len(urls)} urls", flush=True)
    for u in urls:
        try:
            process(u)
        except Exception as e:  # noqa: BLE001
            record(u, "error", str(e)[:150])
    print(f"{BOARD} worker done", flush=True)


if __name__ == "__main__":
    main()
