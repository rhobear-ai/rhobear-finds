"""Desktop launcher — the one-click entry (and the PyInstaller EXE target).

Starts the Finds board on loopback, opens the browser at it, and keeps running
until the window/console is closed. No accounts, no network exposure: this is a
local app that happens to render in your browser.
"""
from __future__ import annotations

import os
import threading
import time
import webbrowser


def main() -> None:
    from . import server  # imported here so a frozen build resolves cleanly

    port = int(os.environ.get("FINDS_PORT", "8797"))
    os.environ.setdefault("FINDS_PORT", str(port))
    url = f"http://127.0.0.1:{port}/"

    t = threading.Thread(target=server.serve, daemon=True)
    t.start()

    # wait for the server to answer, then open the browser
    import urllib.request
    for _ in range(40):
        try:
            urllib.request.urlopen(f"{url}healthz", timeout=1)  # noqa: S310 loopback
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.25)
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001
        pass

    print(f"RHOBEAR Finds is running at {url}")
    print("Close this window to stop.")
    try:
        while t.is_alive():
            t.join(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
