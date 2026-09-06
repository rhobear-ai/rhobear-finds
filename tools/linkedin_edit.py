"""Drive the LinkedIn profile edit through zendriver on the logged-in temp profile.

Step-based: each run opens the browser on the SAME profile (login survives on disk),
performs one edit, verifies the DOM changed, and closes. Between runs the profile
keeps the session, so no re-login.

Usage: python tools/linkedin_edit.py <step>
Steps: headline | about | sunsponge | verify
"""
import asyncio
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import zendriver as zd

PROFILE = r"C:\Users\slang\AppData\Local\Temp\automatiq_chrome_fitualaa"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE_URL = "https://www.linkedin.com/in/me/"

# Content is data, not code: read the canonical drafts, never inline here.
CONTENT = (ROOT / "out" / "linkedin-content-v2.txt").read_text(encoding="utf-8")


def section(name: str) -> str:
    """Pull one labelled section out of the content file."""
    marker = f"{name.upper()}:"
    idx = CONTENT.find(marker)
    if idx < 0:
        raise SystemExit(f"section {name} not found in content file")
    rest = CONTENT[idx + len(marker):]
    lines = []
    for line in rest.splitlines():
        if line.strip() and not line.startswith(" ") and line.strip().endswith(":"):
            break
        lines.append(line)
    return "\n".join(lines).strip()


async def open_browser() -> zd.Browser:
    return await zd.start(
        user_data_dir=PROFILE,
        headless=False,
        browser_executable_path=CHROME,
    )


async def wait_editable(page, selector: str, timeout: int = 20):
    for _ in range(timeout * 2):
        el = await page.query_selector(selector)
        if el:
            return el
        await page.sleep(0.5)
    raise RuntimeError(f"element never appeared: {selector}")


async def step_headline() -> str:
    browser = await open_browser()
    try:
        page = await browser.get(PROFILE_URL, new_tab=True)
        await page.sleep(6)
        # The headline edit lives in the intro card: pencil button next to the name block.
        btn = await wait_editable(
            page, 'button[aria-label*="Edit intro"] , .pv-top-card button[aria-label^="Edit"]')
        await btn.click()
        await page.sleep(4)
        # Headline input in the intro modal.
        box = await wait_editable(page, 'input[name="textTopCardHeadline"]')
        await box.clear_input()
        text = section("headline").splitlines()[0].strip()
        await box.send_keys(text)
        await page.sleep(1)
        save = await wait_editable(page, 'button[aria-label="Save"] , button[data-control-name="save"]')
        await save.click()
        await page.sleep(3)
        return f"headline set to: {text[:60]}..."
    finally:
        await browser.stop()


async def step_about() -> str:
    browser = await open_browser()
    try:
        page = await browser.get(PROFILE_URL, new_tab=True)
        await page.sleep(6)
        # About lives in the About section: its edit pencil.
        btn = await wait_editable(
            page, 'button[aria-label*="Edit about"], section[data-view-name="profile-topcard"] ~ * button[aria-label^="Edit"]')
        await btn.click()
        await page.sleep(4)
        box = await wait_editable(page, 'textarea[name="about"] , div[role="textbox"][contenteditable="true"]')
        await box.clear_input()
        await box.send_keys(section("about"))
        await page.sleep(1)
        save = await wait_editable(page, 'button[aria-label="Save"] , button[data-control-name="save"]')
        await save.click()
        await page.sleep(3)
        return f"about set ({len(section('about'))} chars)"
    finally:
        await browser.stop()


async def step_sunsponge() -> str:
    browser = await open_browser()
    try:
        page = await browser.get(PROFILE_URL, new_tab=True)
        await page.sleep(6)
        # Sun Sponge experience entry: find its edit pencil by scanning aria-labels.
        pencils = await page.query_selector_all('button[aria-label^="Edit"][aria-label*="Sun Sponge"]')
        if not pencils:
            # Experience section may be collapsed: expand first.
            show_all = await page.query_selector('a[data-control-name="position_see_more"]')
            if show_all:
                await show_all.click()
                await page.sleep(4)
            pencils = await page.query_selector_all('button[aria-label^="Edit"][aria-label*="Sun Sponge"]')
        if not pencils:
            return "SUN SPONGE EDIT BUTTON NOT FOUND - needs manual positioning"
        await pencils[0].click()
        await page.sleep(4)
        box = await wait_editable(
            page, 'textarea[name="description"] , div[role="textbox"][contenteditable="true"]')
        await box.clear_input()
        await box.send_keys(section("sunsponge"))
        await page.sleep(1)
        save = await wait_editable(page, 'button[aria-label="Save"] , button[data-control-name="save"]')
        await save.click()
        await page.sleep(3)
        return "sun sponge description updated"
    finally:
        await browser.stop()


async def step_verify() -> str:
    browser = await open_browser()
    try:
        page = await browser.get("https://www.linkedin.com/in/dearien-campbell-85ba8240a/",
                                 new_tab=True)
        await page.sleep(7)
        out = []
        hl = await page.query_selector(".text-body-medium")
        if hl:
            out.append("headline now: " + (await hl.get_text())[:90])
        about_head = await page.query_selector('#about + div, section:has(#about)')
        if about_head:
            t = (await about_head.get_text())[:120]
            out.append("about preview: " + t.replace("\n", " ")[:110])
        return "\n".join(out) or "could not read profile back"
    finally:
        await browser.stop()


STEPS = {"headline": step_headline, "about": step_about,
         "sunsponge": step_sunsponge, "verify": step_verify}

if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "verify"
    print(asyncio.run(STEPS[step]()))
