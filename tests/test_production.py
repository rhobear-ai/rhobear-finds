"""Production-layer tests: credits metering, onboarding config generation, portfolio.

The onboarding test runs in a SANDBOX — candidate paths are patched to a temp
dir, so the owner's real config is never touched by a test.
"""
import json
import pathlib
import shutil
import tempfile
import unittest
from unittest import mock

from jobhunt import credits, onboard, portfolio_page


class CreditsTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from jobhunt import db
        self.tmpdb = pathlib.Path(tempfile.mkdtemp()) / "credits-test.db"

        def sandbox_con():
            return credits.ensure_tables(db.connect(self.tmpdb))
        patcher = mock.patch.object(credits, "_con", sandbox_con)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(lambda: shutil.rmtree(self.tmpdb.parent, ignore_errors=True)
                        if False else None)

    def test_grant_redeem_spend_cycle(self):
        code = credits.issue(10000, note="test")
        bal0 = credits.balance()
        bal1 = credits.redeem(code)
        self.assertGreater(bal1, bal0)
        self.assertIsNone(credits.redeem(code))            # single-use
        bal2 = credits.record_usage("test-model", 1000, 1000, "unittest")
        self.assertEqual(bal2, bal1 - (2 + 6))             # 1k in * 2 + 1k out * 6
        s = credits.spent_summary()
        self.assertGreaterEqual(s["spent"], 8)
        self.assertIn("unittest", s["by_purpose"])

    def test_gate_blocks_when_empty_and_metering(self):
        with mock.patch.object(credits, "metering_active", return_value=True), \
             mock.patch.object(credits, "balance", return_value=0):
            with self.assertRaises(PermissionError):
                credits.require("anything")

    def test_gate_open_for_byo(self):
        with mock.patch.object(credits, "metering_active", return_value=False):
            credits.require("anything")                    # must not raise

    def test_sticky_proxy_per_domain(self):
        import os
        os.environ["FINDS_PROXY_URL"] = ("http://brd-customer-X-zone-isp_proxy1-{session}"
                                         ":pw@brd.superproxy.io:33335")
        try:
            a = credits  # noqa: F841
            from jobhunt import proxy_provider
            u1 = proxy_provider.sticky_for("https://boards.greenhouse.io/x")
            u2 = proxy_provider.sticky_for("https://boards.greenhouse.io/y")
            u3 = proxy_provider.sticky_for("https://workday.com/z")
            self.assertEqual(u1, u2, "same domain must stick to one session")
            self.assertNotEqual(u1, u3)
            self.assertIn("greenhouseio-", u1)      # per-domain session token present
        finally:
            del os.environ["FINDS_PROXY_URL"]


class OnboardSandboxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.patches = [
            mock.patch.object(onboard.candidate, "PROFILE_PATH", self.tmp / "candidate.yaml"),
            mock.patch.object(onboard.candidate, "THRESHOLDS_PATH", self.tmp / "thresholds.yaml"),
            mock.patch.object(onboard.candidate, "CLAIMS_PATH", self.tmp / "claims.yaml"),
            mock.patch.object(onboard.portfolio_page, "OUT", self.tmp / "portfolio"),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        # seed the sandbox so cached config readers see a consistent world
        for f, body in (("candidate.yaml", "identity: {name: Seed}"),
                        ("thresholds.yaml", "willingness: {}"),
                        ("claims.yaml", "claims: []")):
            (self.tmp / f).write_text(body, encoding="utf-8")
        onboard.candidate.reload()
        # keep the board build from actually harvesting
        self.build = mock.patch("threading.Thread", lambda **kw: type(
            "T", (), {"start": lambda self: None})())
        self.build.start()
        self.addCleanup(self.build.stop)
        import shutil as _sh
        self.addCleanup(lambda: _sh.rmtree(self.tmp, ignore_errors=True))

    def _answer_all(self, overrides=None):
        overrides = overrides or {}
        onboard.begin("guided")
        for _ in range(50):
            q = onboard.question()
            if q.get("done") or q.get("finished_questions"):
                break
            if q["type"] == "number":
                val = int(overrides.get(q["into"], 50000))
            elif q["type"] == "textarea":
                val = overrides.get(q["into"], "built a RAG pipeline\nran a $1M P&L")
            elif q["type"] == "list":
                val = overrides.get(q["into"], q.get("default"))
            elif q["type"] == "choice":
                val = overrides.get(q["into"], q.get("choices", ["x"])[0])
            else:
                val = overrides.get(q["into"], q.get("default") or "test value")
            onboard.answer(val)

    def test_guided_flow_writes_config(self):
        self._answer_all({"identity.name": "Test User", "identity.location": "Anaheim, CA",
                          "chase_direction": "AI solutions engineering", "background_note": ""})
        out = onboard.finish()
        self.assertTrue(out["done"])
        prof = yaml_load(self.tmp / "candidate.yaml")
        self.assertEqual(prof["identity"]["name"], "Test User")
        self.assertEqual(prof["constraints"]["compensation_policy"]["fallback_floor_usd"], 50000)
        th = yaml_load(self.tmp / "thresholds.yaml")
        self.assertIn("door-to-door sales", th["willingness"]["never"])
        claims = yaml_load(self.tmp / "claims.yaml")
        self.assertTrue(any("RAG" in c["claim"] for c in claims["claims"]))
        self.assertNotIn("background", th)                 # skipped stays absent
        self.assertTrue((self.tmp / "portfolio").exists() or
                        pathlib.Path(onboard.portfolio_page.OUT).exists())

    def test_background_answer_becomes_policy(self):
        self._answer_all({"background_note": "possession 2018, resolved"})
        onboard.finish()
        th = yaml_load(self.tmp / "thresholds.yaml")
        self.assertIn("background", th)
        self.assertFalse(th["background"]["policy"]["put_on_resume"])
        self.assertIn("flag_but_do_not_reject", th["background"]["search_impact"])

    def test_portfolio_renders_and_reorders(self):
        self._answer_all()
        onboard.finish()
        html_a, aud_a = portfolio_page.render("sales")
        html_b, aud_b = portfolio_page.render("ai")
        self.assertEqual(aud_a, "sales")
        self.assertIn("Evidence over pedigree", html_a)
        self.assertIn("Built with RHOBEAR Finds", html_a)
        self.assertNotEqual(html_a.index("<h2>"), html_b.index("<h2>"),
                            "different audiences must reorder sections")

    def test_existing_profile_skips_first_run_overlay(self):
        existing = {"identity": {"name": "Owner", "email": "owner@example.com",
                                  "location": "Anaheim, CA"}}
        with mock.patch.object(onboard, "done", return_value=False), \
             mock.patch.object(onboard, "started", return_value=False), \
             mock.patch.object(onboard.candidate, "load", return_value=existing), \
             mock.patch.object(onboard.candidate, "claims", return_value={"claims": [{"claim": "built it"}]}):
            self.assertFalse(onboard.needs_onboarding())


def yaml_load(path):
    import yaml
    return yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
