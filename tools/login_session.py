"""Open a real, visible browser on a login page and wait until the owner is signed in.

The persistent profile under data/sessions/profiles/<site>.com keeps the session, so
this is a one-time login per site. After login the storage state is saved through
sessions.save_from_storage_state so the board can report session health.

Usage: python tools/login_session.py linkedin|indeed
"""
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from playwright.sync_api import sync_playwright

from jobhunt import sessions

SITES = {
    "linkedin": "https://www.linkedin.com/login",
    "indeed": "https://secure.indeed.com/account/login",
}
# URL fragments that mean we are IN, not on a login page.
LOGGED_HINTS = {
    "linkedin": ("/feed", "/in/me", "mwlite"),
    "indeed": ("/account/secure", "employer/profile", "/profile", "myjobs"),
}
LOGIN_MARKS = ("login", "signin", "sign-in", "auth")


def is_logged(site: str, url: str) -> bool:
    low = url.lower()
    if any(m in low for m in LOGIN_MARKS):
        return False
    return any(h in low for h in LOGGED_HINTS[site])


def main() -> None:
    site = sys.argv[1] if len(sys.argv) > 1 else "linkedin"
    if site not in SITES:
        raise SystemExit(f"unknown site {site}; use one of {list(SITES)}")
    prof = pathlib.Path("data/sessions/profiles") / f"{site}.com"
    prof.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(prof), headless=False,
            viewport={"width": 1380, "height": 940},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(SITES[site], timeout=45000, wait_until="domcontentloaded")
        print(f"{site}: login window is open - sign in there. Waiting up to 8 minutes...",
              flush=True)
        deadline = time.time() + 480
        logged = False
        while time.time() < deadline:
            time.sleep(4)
            try:
                cur = ctx.pages[0].url if ctx.pages else page.url
            except Exception:  # noqa: BLE001 - page mid-navigation
                continue
            if is_logged(site, cur):
                logged = True
                break
        if not logged:
            print(f"{site}: no login detected before timeout - leaving the window open "
                  "state unsaved.", flush=True)
            ctx.close()
            raise SystemExit(1)
        time.sleep(4)  # let cookies settle
        state = ctx.storage_state()
        status = sessions.save_from_storage_state(f"{site}.com", state)
        print(f"{site}: LOGGED IN - session saved "
              f"(auth cookies kept: {status['auth_cookies']}, expires: {status['expires_at']})",
              flush=True)
        # leave the window open for a few seconds so he sees the feed, then close
        time.sleep(6)
        ctx.close()


if __name__ == "__main__":
    main()
