"""Finisher worker: completes and SUBMITS applications that were staged by the first pass.

For each staged job: open posting, click apply, fill identity, attach resume,
answer every visible required select via keyboard (verify-before-commit), submit,
verify the confirmation, record the outcome.

Usage: python tools/finisher_worker.py <port> <finish_json> <board_name>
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
FINISH_JSON = sys.argv[2]
BOARD = sys.argv[3] if len(sys.argv) > 3 else "generic"
RESULTS = ROOT / "out" / "batch-results.jsonl"
RESUME = str(ROOT / "documents" / "resume-solutions-master.pdf")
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


def fill_identity():
    n = 0
    for sel, txt in [("#first_name", "Dearien"), ("#last_name", "Campbell"),
                     ("#email", "dearien@rhobear.ai"), ("#phone", "(214) 813-9420")]:
        r = get("type", sel=sel, text=txt)
        if isinstance(r, dict) and "error" not in r:
            n += 1
        time.sleep(0.3)
    return n


def attach_resume():
    for fsel in ("#resume", "input[type=file]"):
        r = get("setfile", sel=fsel, filepath=RESUME)
        if isinstance(r, dict) and r.get("set"):
            return True
    return False


def dropdowns_inventory():
    return ev("""(() => {
      const shells = Array.from(document.querySelectorAll('.select-shell')).filter(s => !s.querySelector('.iti'));
      return shells.map((s, i) => {
        const inp = s.querySelector('input');
        const lb = inp ? inp.getAttribute('aria-labelledby') : null;
        const lbl = lb ? document.getElementById(lb.split(' ')[0]) : null;
        const v = s.querySelector('.select__single-value');
        return {i, label: lbl ? lbl.innerText.trim().slice(0,60) : '', val: v ? v.innerText : '', req: lbl ? lbl.innerText.includes('*') : false};
      });
    })()""")


def answer_select(idx, want):
    """Keyboard-verify-commit a react-select."""
    ev(f"""(() => {{
      document.querySelectorAll('[data-lane-t]').forEach(e => e.removeAttribute('data-lane-t'));
      const shells = Array.from(document.querySelectorAll('.select-shell')).filter(s => !s.querySelector('.iti'));
      const s = shells[{idx}];
      s.setAttribute('data-lane-t', 'x');
      s.scrollIntoView({{block: 'center'}});
      const inp = s.querySelector('input');
      inp.focus();
      inp.click();
      return 1;
    }})()""")
    time.sleep(1.3)
    get("press", key="ArrowDown", count=1)
    time.sleep(1.6)
    if want:
        for ch in want:
            get("presschar", char=ch)
            time.sleep(0.12)
        time.sleep(2)
    for _ in range(10):
        f = ev("""(() => {
          const s = document.querySelector('[data-lane-t]');
          const m = s.querySelector('.select__menu');
          const fo = m && m.querySelector('[class*=option--is-focused]');
          return fo ? fo.innerText.trim() : (m ? 'menu-no-focus' : 'no-menu');
        })()""")
        if f == want or (want.startswith("United States") and f.startswith("United States")):
            break
        if f == 'no-menu':
            get("press", key="ArrowDown", count=1)
            time.sleep(1.6)
            continue
        get("press", key="ArrowDown", count=1)
        time.sleep(0.55)
    get("press", key="Enter")
    time.sleep(1.3)
    return ev("""(() => {
      const s = document.querySelector('[data-lane-t]');
      if (!s) return 'no-tag';
      const v = s.querySelector('.select__single-value');
      s.removeAttribute('data-lane-t');
      return v ? v.innerText : '(empty)';
    })()""")


YES_NO = {"ai policy": "Yes", "legally authorized": "Yes",
          "authorized to work": "Yes", "work authorization": "Yes",
          "employment agreements": "No", "sponsorship for a visa": "No", "visa to remain": "No", "require sponsorship": "No",
          "worked at or consulted": "No", "currently located": "Yes",
          "open to working in-person": "Yes", "based in the United States": "Yes",
          "based in the US, in the Pacific": "Yes",
          "currently hold an active U.S. security": "No",
          "United States Citizen": "Yes"}

RATINGS = {"Linux system administration": "Good",
           "Git version control": "Good",
           "MVC frameworks": "Fair"}

COUNTRIES = {"country of residence": "United States of America",
             "country in which you are located": "United States of America"}

# Work-history fields (My Experience steps): from verified candidate.yaml history only.
HISTORY_TEXT = {
    "location (city)": "Anaheim",
    "preferred first name": "Dearien",
    "preferred last name": "Campbell",
    "first name": "Dearien",
    "last name": "Campbell",
    "city": "Anaheim",
    "title": "Founder and CEO",
    "company": "Sun Sponge",
}
HISTORY_DATES = {"start date month": "April", "end date month": "Present",
                 "start date year": "2024", "end date year": ""}


def plan_answer(label):
    low = label.lower()
    if "country" in low:
        return COUNTRIES.get("country of residence" if "residence" in low
                             else "country in which you are located", None)
    for k, v in YES_NO.items():
        if k in low:
            return v
    for k, v in RATINGS.items():
        if k.lower() in low:
            return v
    return None


def fill_history_texts():
    """Answer work-history text fields from verified history (Anaheim, Sun Sponge, dates)."""
    n = 0
    r = ev("""(() => {
      const inputs = Array.from(document.querySelectorAll('input, textarea')).filter(i => i.offsetParent);
      const out = [];
      inputs.forEach(i => {
        const lb = i.labels && i.labels[0] ? i.labels[0].innerText.trim().toLowerCase() : '';
        const aria = (i.getAttribute('aria-label') || '').trim().toLowerCase();
        const label = lb || aria;
        if (label) out.push({id: i.id, label: label, type: i.type});
      });
      return JSON.stringify(out);
    })()""")
    try:
        fields = json.loads(r) if isinstance(r, str) else []
    except Exception:
        return 0
    for f in fields:
        target = None
        for k, v in HISTORY_TEXT.items():
            if k in f["label"]:
                target = v
        if target is None:
            for k, v in HISTORY_DATES.items():
                if k in f["label"] and v:
                    target = v
        if target and f.get("id"):
            rr = get("type", sel="#" + f["id"], text=target)
            if isinstance(rr, dict) and "error" not in rr:
                n += 1
            time.sleep(0.3)
    return n


def main():
    jobs = json.loads(pathlib.Path(FINISH_JSON).read_text())
    mine = [j for j in jobs if j["board"] == BOARD]
    print(f"{BOARD} finisher: {len(mine)} jobs", flush=True)
    for j in mine:
        url = j["url"]
        job = url.rstrip("/").split("/")[-1][:60]
        try:
            get("goto", url=url)
            time.sleep(9)
            state = ev("""(() => {
              const t = document.body.innerText.toLowerCase();
              const btn = Array.from(document.querySelectorAll('button, a')).find(e =>
                e.offsetParent && /^(apply|apply now|apply for this job)$/i.test((e.innerText||'').trim()));
              if (/no longer accepting|job expired|position has been filled|posting closed/.test(t)) return 'closed';
              return btn ? 'apply' : 'unknown';
            })()""")
            if state != "apply":
                record(job, "closed" if state == "closed" else "manual", "no apply path")
                continue
            ev("""(() => {
              const b = Array.from(document.querySelectorAll('button, a')).find(e =>
                e.offsetParent && /^(apply|apply now|apply for this job)$/i.test((e.innerText||'').trim()));
              b.click(); return 1;
            })()""")
            time.sleep(9)
            # walk multi-step pages FIRST (so all fields are on-screen), then fill everything
            for _ in range(6):
                r = ev("""(() => {
                  const b = Array.from(document.querySelectorAll('button')).filter(x =>
                    x.offsetParent && /^(next|save and continue|continue)$/i.test(x.innerText.trim()));
                  if (!b.length) return 'none';
                  b[0].click(); return 'advanced';
                })()""")
                if r == 'none':
                    break
                time.sleep(6)
            fill_identity()
            attach_resume()
            time.sleep(1)
            inv = dropdowns_inventory()
            if not isinstance(inv, list):
                record(job, "needs-review", "no dropdowns inventory")
                continue
            answered = 0
            # answer ALL required dropdowns right now, in one pass, no page navigation between
            for d in inv:
                if not d["req"] or d["val"]:
                    continue
                want = plan_answer(d["label"])
                if want:
                    got = answer_select(d["i"], want)
                    if got == want or (want.startswith("United States") and got.startswith("United States")):
                        answered += 1
            # advance through multi-step form pages (Next / Save and Continue)
            for _ in range(6):
                r = ev("""(() => {
                  const b = Array.from(document.querySelectorAll('button')).filter(x =>
                    x.offsetParent && /^(next|save and continue|continue)$/i.test(x.innerText.trim()));
                  if (!b.length) return 'none';
                  b[0].click(); return 'advanced';
                })()""")
                if r == 'none':
                    break
                time.sleep(6)
            fill_identity()
            attach_resume()
            # submit (up to 3 rounds: submit, read validation errors, fix, resubmit)
            hf = fill_history_texts()
            thanks = False
            note_extra = []
            for attempt in range(3):
                ev("""(() => {
                  const b = Array.from(document.querySelectorAll('button')).find(b =>
                    b.offsetParent && /submit application/i.test(b.innerText.trim()));
                  if (b) b.click(); return 1;
                })()""")
                time.sleep(10)
                thanks = ev("""(() => /thank you|application has been received|application submitted/i.test(document.body.innerText))()""")
                if thanks:
                    break
                # harvest missing required selects and try to answer them
                inv2 = dropdowns_inventory()
                if not isinstance(inv2, list):
                    break
                missing = [d for d in inv2 if d["req"] and not d["val"]]
                fixed = 0
                for d in missing:
                    want = plan_answer(d["label"])
                    if want:
                        got = answer_select(d["i"], want)
                        if got == want or (want.startswith("United States") and got.startswith("United States")):
                            fixed += 1
                    else:
                        # generic Yes/No guess: skip - do not invent answers
                        note_extra.append(d["label"][:30])
                if fixed == 0:
                    break
            record(job, "submitted" if thanks else "blocked",
                   f"dropdowns answered={answered}, hist={hf}, thanks={thanks}" + (", missing=" + "|".join(note_extra[:3]) if note_extra else ""))
        except Exception as e:  # noqa: BLE001
            record(job, "error", str(e)[:150])
    print(f"{BOARD} finisher done", flush=True)


if __name__ == "__main__":
    main()
