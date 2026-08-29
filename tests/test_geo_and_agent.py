"""Regression tests for the 2026-08-29 geo and onboard-agent defects.

Every case here is a real posting that graded wrong before the fix:
  - a Bahamas resort club graded US-remote on benefits language
  - bare "Hybrid" location fields got read as a foreign city
  - RemoteOK's region-stripped locations ("Hammersmith,") graded earn-now
  - yaml.safe_dump deleted the owner's dictated comments on a chat edit
"""
import shutil
import tempfile
import pathlib
import unittest

from jobhunt import agent, geo


class GeoResolveTests(unittest.TestCase):
    def resolve(self, title, location, desc="", remote=True, company=""):
        return geo.resolve(f"{title} {company}".strip(), location, desc, remote)

    def test_bahamas_resort_is_foreign(self):
        place = self.resolve("Residential Technician", "Marsh Harbour, ",
                             "401(k), W-2, E-Verify", True)
        self.assertEqual(place.scope, "foreign")

    def test_named_country_in_location(self):
        self.assertEqual(self.resolve("Support I", "Bulgaria", "401(k)").scope,
                         "foreign")
        self.assertEqual(self.resolve("Account Manager", "Europe", "").scope,
                         "foreign")

    def test_unplaceable_named_location_is_not_us_remote(self):
        # RemoteOK strips the region: "Hammersmith," graded earn-now on an
        # invented US salary before this fix.
        place = self.resolve("Maintenance Operative", "Hammersmith, ", "")
        self.assertEqual(place.scope, "foreign")
        self.assertFalse(place.eligible)

    def test_work_mode_labels_are_not_places(self):
        for loc in ("Hybrid", "In-Office", "Hybrid; In-Office", "Homeoffice",
                    "LOCATION"):
            self.assertIn(self.resolve("Engineer", loc, "401(k)").scope,
                          ("remote_unclear", "remote_us"), loc)

    def test_region_labels_are_not_foreign_cities(self):
        # Linear posts "North America" for US-eligible remote roles.
        place = self.resolve("Designer", "North America", "401(k)")
        self.assertNotEqual(place.scope, "foreign")

    def test_bare_us_names_stay_us(self):
        self.assertEqual(self.resolve("HV PM", "United States", "401(k)").scope,
                         "remote_us")
        self.assertEqual(self.resolve("X", "Remote, United States", "401(k)").scope,
                         "remote_us")
        self.assertEqual(self.resolve("X", "", "401(k)").scope, "remote_us")

    def test_vague_remote_without_us_language_stays_unclear(self):
        self.assertEqual(self.resolve("X", "Remote", "").scope, "remote_unclear")


class AgentConfigEditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.saved = agent.THRESHOLDS
        shutil.copy(agent.THRESHOLDS, self.tmp / "thresholds.yaml")
        agent.THRESHOLDS.write_text(
            agent.THRESHOLDS.read_text(encoding="utf-8"), encoding="utf-8")

    def tearDown(self):
        shutil.copy(self.tmp / "thresholds.yaml", self.saved)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _comments(self):
        return sum(1 for line in agent.THRESHOLDS.read_text(encoding="utf-8")
                   .splitlines() if line.lstrip().startswith("#"))

    def test_dial_edit_preserves_comments(self):
        before = self._comments()
        agent.apply_change({"kind": "dial",
                            "path": "willingness.pay_floor_usd", "value": 51000})
        text = agent.THRESHOLDS.read_text(encoding="utf-8")
        self.assertIn("pay_floor_usd: 51000", text)
        self.assertGreaterEqual(self._comments(), before)

    def test_inline_comment_survives(self):
        agent.apply_change({"kind": "dial", "path": "readiness.prep_budget_hours_per_week",
                            "value": 9})
        text = agent.THRESHOLDS.read_text(encoding="utf-8")
        self.assertIn("prep_budget_hours_per_week: 9", text)
        self.assertIn("# his own stated number, kept honest", text)

    def test_background_is_not_editable_from_chat(self):
        with self.assertRaises(ValueError):
            agent.apply_change({"kind": "dial",
                                "path": "background.policy.put_on_resume",
                                "value": True})

    def test_bad_path_is_rejected_not_created(self):
        with self.assertRaises(ValueError):
            agent.apply_change({"kind": "dial", "path": "willingness.no_such_dial",
                                "value": 1})


if __name__ == "__main__":
    unittest.main()
