"""Browser lane: one long-lived zendriver browser controlled over a local HTTP API.

The problem it solves: every script opening and closing Chrome is itself a
fingerprint signal (fresh launches, no dwell time) and makes multi-step flows
clumsy. This keeps ONE browser alive as a service; edits drive it via HTTP
calls on localhost, so the window stays open and navigation history looks human.

Endpoints:
  GET  /status            -> is the browser alive, current pages
  GET  /goto?url=...      -> navigate the active tab
  GET  /eval&js=...       -> run JS in the active tab (GET body for simplicity)
  GET  /type&sel=...&text=... -> focus selector, type text
  GET  /click&sel=...     -> click selector
  GET  /stop              -> close the lane

Usage:  python tools/browser_lane.py serve   (keep running; the lane is open)
        python tools/browser_lane.py status
"""
import asyncio
import json
import pathlib
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import os as _os
PROFILE = _os.environ.get("LANE_PROFILE", 'C:\\Users\\slang\\AppData\\Local\\Temp\\automatiq_chrome_fitualaa')
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PORT = int(_os.environ.get("LANE_PORT", "8777"))

_browser: "zd.Browser | None" = None
_loop = None          # one loop, lives as long as the server
_lock = threading.Lock()


def _loop_thread():
    global _loop
    _loop = asyncio.new_event_loop()
    asyncio.set_event_loop(_loop)
    _loop.run_forever()


threading.Thread(target=_loop_thread, daemon=True, name="lane-loop").start()


def run_async(coro):
    """Run coroutines on the lane's persistent loop - the browser survives calls."""
    import concurrent.futures
    fut = asyncio.run_coroutine_threadsafe(coro, _loop)
    return fut.result(timeout=120)


async def ensure_browser():
    global _browser
    import zendriver as zd
    if _browser is None:
        _browser = await zd.start(
            user_data_dir=PROFILE, headless=False,
            browser_executable_path=CHROME)
    return _browser


async def active_page():
    browser = await ensure_browser()
    return browser.tabs[-1] if browser.tabs else await browser.get("about:blank")


class Handler(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        body = json.dumps(obj, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):  # quiet
        pass

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(parsed.query)
        path = parsed.path

        if path == "/status":
            async def st():
                browser = await ensure_browser()
                return {"alive": True, "pages": [p.url for p in browser.tabs]}
            try:
                return self._json(run_async(st()))
            except Exception as e:  # noqa: BLE001
                return self._json({"alive": False, "error": str(e)[:200]}, 500)

        if path == "/goto":
            url = q["url"][0]
            async def go():
                page = await active_page()
                await page.get(url)
                await page.sleep(4)
                return {"url": page.url}
            try:
                return self._json(run_async(go()))
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:200]}, 500)

        if path == "/eval":
            js = q["js"][0]
            async def ev():
                page = await active_page()
                await page.sleep(1)
                return {"result": await page.evaluate(js)}
            try:
                return self._json(run_async(ev()))
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:300]}, 500)

        if path == "/stop":
            async def down():
                global _browser
                if _browser:
                    await _browser.stop()
                    _browser = None
                return {"stopped": True}
            try:
                return self._json(run_async(down()))
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:200]}, 500)


        if path == "/type":
            selector = q["sel"][0]
            text = q.get("text", [""])[0]
            async def tp():
                page = await active_page()
                el = await page.query_selector(selector)
                if el is None:
                    return {"error": "no such element"}
                await el.click()
                await page.sleep(0.3)
                await el.clear_input()
                await el.send_keys(text)
                await page.sleep(0.5)
                return {"typed": text[:40], "value": await page.evaluate(f"document.querySelector({selector!r}) ? document.querySelector({selector!r}).value : null")}
            try:
                return self._json(run_async(tp()))
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:300]}, 500)

        if path == "/presschar":
            char = q["char"][0]
            async def pc():
                page = await active_page()
                from zendriver.cdp import input_ as cdp_input
                vk = ord(char.upper())
                await page.send(cdp_input.dispatch_key_event(
                    type_="keyDown", key=char, code=f"Key{char.upper()}",
                    text=char, unmodified_text=char,
                    windows_virtual_key_code=vk))
                await page.send(cdp_input.dispatch_key_event(
                    type_="keyUp", key=char, code=f"Key{char.upper()}",
                    windows_virtual_key_code=vk))
                await page.sleep(0.05)
                return {"typed": char}
            try:
                return self._json(run_async(pc()))
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:200]}, 500)

        if path == "/clickxy":
            x, y = int(q["x"][0]), int(q["y"][0])
            async def cx():
                page = await active_page()
                from zendriver.cdp import input_ as cdp_input
                btn = cdp_input.MouseButton.LEFT
                await page.send(cdp_input.dispatch_mouse_event(
                    type_="mousePressed", x=x, y=y, button=btn, click_count=1))
                await page.send(cdp_input.dispatch_mouse_event(
                    type_="mouseReleased", x=x, y=y, button=btn, click_count=1))
                await page.sleep(0.8)
                return {"clicked": [x, y]}
            try:
                return self._json(run_async(cx()))
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:300]}, 500)

        if path == "/press":
            key = q["key"][0]
            count = int(q.get("count", ["1"])[0])
            async def pr():
                page = await active_page()
                from zendriver.cdp import input_ as cdp_input
                mapping = {"ArrowDown": 40, "ArrowUp": 38, "Enter": 13, "Escape": 27, "Tab": 9}
                code = mapping.get(key)
                for _ in range(count):
                    await page.send(cdp_input.dispatch_key_event(
                        type_="rawKeyDown", key=key, code=key,
                        windows_virtual_key_code=code))
                    await page.send(cdp_input.dispatch_key_event(
                        type_="keyUp", key=key, code=key,
                        windows_virtual_key_code=code))
                    await page.sleep(0.15)
                return {"pressed": key, "count": count}
            try:
                return self._json(run_async(pr()))
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:300]}, 500)

        if path == "/clearcookies":
            async def cc():
                page = await active_page()
                import zendriver as zd
                await page.send(zd.cdp.network.clear_browser_cookies())
                return {"cleared": True}
            try:
                return self._json(run_async(cc()))
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:200]}, 500)

        if path == "/tabs":
            async def tb():
                browser = await ensure_browser()
                return {"tabs": [{"i": i, "url": tab.url} for i, tab in enumerate(browser.tabs)]}
            return self._json(run_async(tb()))

        if path == "/switch":
            idx = int(q["i"][0])
            async def sw():
                browser = await ensure_browser()
                tab = browser.tabs[idx]
                await tab.bring_to_front()
                return {"active": idx, "url": tab.url}
            return self._json(run_async(sw()))

        if path == "/cookies":
            async def ck():
                import zendriver as zd
                page = await active_page()
                cookies = await page.send(zd.cdp.network.get_cookies())
                return {"cookies": [{"name": c.name, "value": c.value, "domain": c.domain,
                                     "path": c.path, "secure": c.secure,
                                     "httpOnly": c.http_only,
                                     "expires": c.expires} for c in cookies]}
            return self._json(run_async(ck()))

        if path == "/setcookie":
            payload = json.loads(q["cookie"][0])
            async def sc():
                import zendriver as zd
                page = await active_page()
                kwargs = dict(
                    name=payload["name"], value=payload["value"],
                    domain=payload.get("domain", ""), path=payload.get("path", "/"),
                    secure=bool(payload.get("secure", False)))
                if payload.get("expires"):
                    kwargs["expires"] = payload["expires"]
                try:
                    await page.send(zd.cdp.network.set_cookie(**kwargs))
                except Exception:
                    # fallback: cdp set_cookie override object
                    import time as _t
                    ck = zd.cdp.network.CookieParam(
                        name=payload["name"], value=payload["value"],
                        domain=payload.get("domain", ""), path=payload.get("path", "/"),
                        secure=bool(payload.get("secure", False)))
                    await page.send(zd.cdp.network.set_cookie(ck))
                return {"set": payload["name"]}
            return self._json(run_async(sc()))

        if path == "/setfile":
            selector = q["sel"][0]
            filepath = q["path"][0]
            async def sf():
                import zendriver as zd
                page = await active_page()
                inp = await page.query_selector(selector)
                if inp is None:
                    return {"error": "no such element"}
                # CDP: resolve the node, then hand it the file (no OS picker needed)
                doc = await page.send(zd.cdp.dom.get_document())
                root_node_id = doc.node_id  # get_document returns the root Node itself
                node_id = await page.send(zd.cdp.dom.query_selector(
                    root_node_id, selector))
                if node_id is None:
                    return {"error": "cdp node not found"}
                await page.send(zd.cdp.dom.set_file_input_files(
                    files=[filepath], node_id=node_id))
                return {"set": filepath}
            try:
                return self._json(run_async(sf()))
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:300]}, 500)

        self._json({"error": "unknown endpoint"}, 404)


def serve():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"browser lane on 127.0.0.1:{PORT} - window stays open; "
          f"profile: {PROFILE}")
    server.serve_forever()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if cmd == "serve":
        serve()
    elif cmd == "status":
        import urllib.request
        print(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/status", timeout=10).read().decode())
    else:
        print("unknown command")
