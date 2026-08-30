"""Gateway tests: token auth, metering, exhaustion, model allowlist, stub upstream.

The upstream is a local stub returning fixed OpenAI-shaped usage — no real key,
no network. The gateway must never leak the upstream key in any response.
"""
import json
import math
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import os
os.environ["FINDS_GATEWAY_DB"] = tempfile.mkdtemp() + "/gw.db"
os.environ["FINDS_UPSTREAM_KEY"] = "test-upstream-key-never-leaks"
os.environ["FINDS_UPSTREAM_BASE"] = "http://127.0.0.1:8890"

import gateway.gateway as gateway  # noqa: E402


class StubUpstream(BaseHTTPRequestHandler):
    def do_POST(self):                                 # noqa: N802
        n = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(n) or b"{}")
        out = {"choices": [{"message": {"content": "ok"}}],
               "usage": {"prompt_tokens": 1000, "completion_tokens": 500}}
        payload = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *a):                         # noqa: A003
        pass


def _req(method, path, token=None, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{GATE_PORT}{path}", method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data=data, timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


GATE_PORT = 8891


class GatewayTests(unittest.TestCase):
    up = None
    gw = None

    @classmethod
    def setUpClass(cls):
        cls.up = ThreadingHTTPServer(("127.0.0.1", 8890), StubUpstream)
        threading.Thread(target=cls.up.serve_forever, daemon=True).start()
        cls.gw = ThreadingHTTPServer(("127.0.0.1", GATE_PORT), gateway.Handler)
        threading.Thread(target=cls.gw.serve_forever, daemon=True).start()
        time.sleep(0.4)

    @classmethod
    def tearDownClass(cls):
        cls.gw.shutdown()
        cls.up.shutdown()

    def test_full_lifecycle(self):
        token = gateway.issue(20, "test")              # 20 credits
        # auth
        st, _ = _req("POST", "/v1/chat/completions", token="fk_wrong",
                     body={"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "hi"}]})
        self.assertEqual(st, 401)
        # allowlist
        st, _ = _req("POST", "/v1/chat/completions", token=token,
                     body={"model": "gpt-4o", "messages": []})
        self.assertEqual(st, 400)
        # metered call: 1000 in * 2 + 500 out * 6 = 2 + 3 = 5 credits
        st, body = _req("POST", "/v1/chat/completions", token=token,
                        body={"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "hi"}]})
        self.assertEqual(st, 200)
        self.assertEqual(body["credits_balance"], 15)
        self.assertNotIn(os.environ["FINDS_UPSTREAM_KEY"], json.dumps(body))
        # balance endpoint
        st, body = _req("GET", "/v1/balance", token=token)
        self.assertEqual((st, body["balance"]), (200, 15))
        self.assertEqual(body["spent"], 5)
        # exhaustion: 3 more calls at 5 credits each -> 0, then 402
        for _ in range(3):
            _req("POST", "/v1/chat/completions", token=token,
                 body={"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "x"}]})
        st, body = _req("POST", "/v1/chat/completions", token=token,
                        body={"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "x"}]})
        self.assertEqual(st, 402)
        self.assertIn("exhausted", body["error"])


if __name__ == "__main__":
    unittest.main()
