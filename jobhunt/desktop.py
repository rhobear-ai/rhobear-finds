"""Desktop launcher — the one-click entry (and the PyInstaller EXE target).

Opens RHOBEAR Finds as an actual desktop app window (pywebview, backed by the
OS's native webview — WebView2 on Windows, WebKit on macOS, GTK/WebKit on
Linux). No console window, no "here's a browser tab pointed at localhost" —
one titled, resizable window that opens like any other program, using the
same icon the installer and taskbar show.

This is an ALWAYS-ON agent: it scrapes and grades jobs on a schedule
(08:00/13:00/18:00) whether or not anyone is looking at the window. Clicking
the window's X does NOT stop that — it hides to the system tray, same as any
scheduled background service. Only "Quit" on the tray menu actually ends it.
"""
from __future__ import annotations

import os
import sys
import threading
import time


def _icon_path():
    """Find finds.ico whether running from source or as a frozen EXE."""
    import pathlib
    if getattr(sys, "frozen", False):
        base = pathlib.Path(getattr(sys, "_MEIPASS"))
    else:
        base = pathlib.Path(__file__).resolve().parent
    return base / "ui" / "assets" / "finds.ico"


def main() -> None:
    from . import server  # imported here so a frozen build resolves cleanly
    import webview
    import pystray
    from PIL import Image

    port = int(os.environ.get("FINDS_PORT", "8797"))
    os.environ.setdefault("FINDS_PORT", str(port))
    url = f"http://127.0.0.1:{port}/"

    t = threading.Thread(target=server.serve, daemon=True)
    t.start()

    # Wait for the local server to answer before pointing the window at it —
    # otherwise the window's first paint can be a connection-refused error.
    import urllib.request
    for _ in range(40):
        try:
            urllib.request.urlopen(f"{url}healthz", timeout=1)  # noqa: S310 loopback
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.25)

    window = webview.create_window("RHOBEAR Finds", url, width=1280, height=860,
                                   min_size=(1024, 700))

    def hide_not_close():
        """The scheduler keeps running whether or not the window is open —
        closing the window must not stop the agent. Returning False cancels
        the actual close; hide() sends it to the tray instead."""
        window.hide()
        return False

    window.events.closing += hide_not_close

    def show_window(icon=None, item=None):
        window.show()

    def quit_app(icon, item):
        icon.stop()
        window.destroy()
        os._exit(0)  # hard exit: guarantees the background threads end too

    def run_tray():
        image = Image.open(_icon_path())
        menu = pystray.Menu(
            pystray.MenuItem("Open RHOBEAR Finds", show_window, default=True),
            pystray.MenuItem("Quit", quit_app),
        )
        pystray.Icon("rhobear-finds", image, "RHOBEAR Finds", menu).run()

    threading.Thread(target=run_tray, daemon=True).start()

    webview.start()  # blocks; only reached again after quit_app's destroy()


if __name__ == "__main__":
    main()
