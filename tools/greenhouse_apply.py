"""Greenhouse application driver over the browser lane.

Opens a posting, clicks Apply, fills identity + resume, then prints the
dropdown inventory so the caller can answer the per-posting questions and
submit. Reused across every Greenhouse application.

Usage: python tools/greenhouse_apply.py <posting_url>
"""
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

LANE = "http://127.0.0.1:8777"
ROOT = pathlib.Path(__file__).resolve().parents[1]
RESUME = str(ROOT / "documents" / "resume-solutions-master.pdf")
LINKEDIN = "https://www.linkedin.com/in/dearien-campbell-85ba8240a/"

IDENTITY = [
    ("#first_name", "Dearien"),
    ("#last_name", "Campbell"),
    ("#email", "dearien@rhobear.ai"),
    ("#phone", "(214) 813-9420"),
]


def lane_get(endpoint, **params):
    q = urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(f"{LANE}/{endpoint}?{q}", timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"error": e.read().decode()[:200]}


def ev(js):
    r = lane_get("eval", js=js)
    return r.get("result", r.get("error"))


def type_in(sel, text):
    r = lane_get("type", sel=sel, text=text)
    time.sleep(0.4)
    return r


def fill_dropdown(shell_idx, want, extra_arrows=0):
    """Open shell_idx menu, filter/arrow to `want`, commit."""
    ev(f"""(() => {{
      document.querySelectorAll('[data-lane-t]').forEach(e => e.removeAttribute('data-lane-t'));
      const shells = Array.from(document.querySelectorAll('.select-shell')).filter(s => !s.querySelector('.iti'));
      const s = shells[{shell_idx}];
      s.setAttribute('data-lane-t', 'x');
      s.scrollIntoView({{block: 'center'}});
      s.querySelector('input').focus();
      return 'ok';
    }})()""")
    time.sleep(1)
    lane_get("press", key="ArrowDown", count=1)
    time.sleep(1.6)
    if want:
        for ch in want:
            lane_get("presschar", char=urllib.parse.quote(ch))
            time.sleep(0.12)
        time.sleep(2)
        if extra_arrows:
            lane_get("press", key="ArrowDown", count=extra_arrows)
            time.sleep(0.8)
    else:
        r = ev("""(() => {
          const s = document.querySelector('[data-lane-t]');
          const m = s.querySelector('.select__menu');
          const f = m && m.querySelector('[class*=option--is-focused]');
          return f ? f.innerText.trim() : 'none';
        })()""")
        if r == "Yes" and want == "No":
            lane_get("press", key="ArrowDown", count=1)
            time.sleep(0.6)
    lane_get("press", key="Enter")
    time.sleep(1.2)
    r = ev("""(() => {
      const s = document.querySelector('[data-lane-t]');
      if (!s) return 'no-tag';
      const v = s.querySelector('.select__single-value');
      const out = v ? v.innerText : '(empty)';
      s.removeAttribute('data-lane-t');
      return out;
    })()""")
    return r


def dropdown_inventory():
    return ev("""(() => {
      const shells = Array.from(document.querySelectorAll('.select-shell')).filter(s => !s.querySelector('.iti'));
      return shells.map((s, i) => {
        const inp = s.querySelector('input');
        const labelledby = inp ? inp.getAttribute('aria-labelledby') : null;
        const lbl = labelledby ? document.getElementById(labelledby.split(' ')[0]) : null;
        const v = s.querySelector('.select__single-value');
        return {i, label: lbl ? lbl.innerText.trim().slice(0,45) : '', v: v ? v.innerText : ''};
      });
    })()""")


def attach_resume():
    lane_get("setfile", **{"sel": "#resume", "path": RESUME})
    time.sleep(2)
    return ev("""(() => document.body.innerText.includes('resume-solutions-master.pdf'))()""")


def fill_linkedin_and_name():
    # ids vary per posting; try the two known patterns, ignore misses
    for sel, txt in [("#question_37776556002", LINKEDIN), ("#question_37948847002", LINKEDIN)]:
        type_in(sel, txt)
    for sel, txt in [("#question_37776557002", "Dearien"), ("#question_37948848002", "Dearien")]:
        type_in(sel, txt)


def main():
    posting_url = sys.argv[1]
    print("opening", posting_url)
    lane_get("goto", url=posting_url)
    time.sleep(8)
    r = ev("""(() => {
      const b = Array.from(document.querySelectorAll('a, button')).find(e => /^apply$/i.test(e.innerText.trim()));
      if (b) { b.click(); return 'applied'; }
      return 'NO APPLY BUTTON - posting may be closed';
    })()""")
    print(r)
    if "NO APPLY" in str(r):
        sys.exit(1)
    time.sleep(8)
    for sel, txt in IDENTITY:
        type_in(sel, txt)
    fill_linkedin_and_name()
    print("resume staged:", attach_resume())
    inv = dropdown_inventory()
    print("dropdowns:", json.dumps(inv, indent=1) if not isinstance(inv, str) else inv)


if __name__ == "__main__":
    main()
