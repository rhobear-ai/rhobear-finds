"""Drive the RHOBEAR Finds dashboard like its owner would. Screenshots land in out/."""
import json, pathlib, sys, time, os
from playwright.sync_api import sync_playwright

def _chrome():
    if os.environ.get("FINDS_CHROME"):
        return os.environ["FINDS_CHROME"]
    import glob
    for pat in (pathlib.Path.home() / "AppData/Local/ms-playwright/chromium-*/chrome-win*/chrome.exe",
                "/ms-playwright/chromium-*/chrome-linux/chrome"):
        hits = sorted(glob.glob(str(pat)))
        if hits:
            return hits[-1]
    return None  # playwright's own bundled browser

BASE = "http://127.0.0.1:8797/"
OUT = pathlib.Path("out"); OUT.mkdir(exist_ok=True)
results = []

def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ((" - " + detail) if detail else ""))

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=_chrome())
    page = browser.new_page(viewport={"width": 1280, "height": 950})
    page.goto(BASE, wait_until="networkidle")
    time.sleep(1.5)

    check("title", "RHOBEAR Finds" in page.title(), page.title())
    body = page.inner_text("body")
    check("brand in header", "RHOBEAR FINDS" in body.upper())
    check("tracks present", all(t in body for t in ("Earn today", "Never stop", "Everything")))
    check("filters present", "Fair-chance employer" in body and "Apply today" in body)
    page.screenshot(path=str(OUT / "ux-01-earn-board.png"))

    # stats actually populated
    stats = page.locator(".stat").all_inner_texts()
    check("stats populated", len(stats) >= 4 and any(c.isdigit() for s in stats for c in s), " | ".join(s.replace("\n", ": ") for s in stats)[:200])

    # cards on earn track
    cards = page.locator("article.job")
    n_earn = cards.count()
    check("earn cards render", n_earn > 0, f"{n_earn} cards")
    first = cards.first
    check("card shows grade + axes", "GRADE" in first.inner_text() and "WANT IT" in first.inner_text() and "GET IT" in first.inner_text())
    check("card shows tags", ("fair chance" in first.inner_text()) or ("Remote" in first.inner_text() or "Local" in first.inner_text() or "prep" in first.inner_text()))

    # switch to chase track
    page.click("button.track[data-t='chase']")
    time.sleep(2.5)
    check("chase track loads", page.locator("article.job").count() > 0, f"{page.locator('article.job').count()} cards")
    page.screenshot(path=str(OUT / "ux-02-chase-board.png"))

    # open the first card: tailoring + resume button
    page.locator("article.job .jhead").first.click()
    time.sleep(3)  # detail fetch generates the tailored resume on first open
    detail = page.locator("article.job.open").inner_text()
    check("detail opens", len(detail) > 100)
    check("tailored link shown", "YOUR LINK FOR THIS EMPLOYER" in detail.upper(),
          detail[:120].replace("\n", " / "))
    check("dearien.rhobear.ai link", "dearien.rhobear.ai/?for=" in page.content())
    check("resume button shown", "Tailored resume" in detail or "Tailored résumé" in detail)
    page.screenshot(path=str(OUT / "ux-03-card-detail.png"))

    # chat with the onboard agent
    page.click("#fab")
    page.fill("#say", "Why does the top chase job score what it does? Answer in one sentence.")
    page.click("#compose button[type='submit']")
    # the greeting and the placeholder are also .msg.bot; wait for a real answer
    deadline = time.time() + 180
    reply = ""
    while time.time() < deadline:
        time.sleep(2)
        replies = [r for r in page.locator(".msg.bot").all_inner_texts()
                   if r.strip() and r.strip() != "\u2026"
                   and not r.startswith("I have your board up")]
        if replies:
            reply = replies[-1]
            break
    check("agent replied", len(reply.strip()) > 30, reply[:160].replace("\n", " / "))
    check("no accidental profile write", "Saved:" not in reply)
    page.screenshot(path=str(OUT / "ux-04-agent-chat.png"))

    # filters still work
    page.keyboard.press("Escape")
    page.click("button.chip[data-f='ready']") if page.locator("button.chip[data-f='ready']").count() else None
    time.sleep(0.8)
    shown = page.locator("#count").inner_text()
    check("filter chip applied", "shown" in shown, shown)

    browser.close()

fails = [r for r in results if not r[1]]
print(f"\n{len(results) - len(fails)}/{len(results)} checks passed")
sys.exit(1 if fails else 0)
