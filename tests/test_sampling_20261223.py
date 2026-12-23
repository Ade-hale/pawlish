"""Daily sampling 2026-12-23: rust perf gate, go Gerrit review,
node external CI, react stale auto-close. Sources cited in preset
headers; reminders are WARN, platform state never guessed."""
import unittest

from pawlish import filechecks as F
from pawlish.presets import Preset, load_preset


class Sampling20261223(unittest.TestCase):
    def test_all_four_reminders(self):
        preset = Preset({"name": "x", "process": {
            "perf_benchmark_trigger": "@bors try @rust-timer queue",
            "review_platform": "Gerrit",
            "external_ci": "Jenkins at ci.nodejs.org",
            "stale_after_days": 90, "stale_close_days": 7}}, "test")
        c = F.check_process_reminders(preset, [], 1)
        self.assertEqual(c.status, "WARN")
        self.assertIn("@rust-timer", c.detail)
        self.assertIn("justified", c.detail)
        self.assertIn("Gerrit", c.detail)
        self.assertIn("closed", c.detail)
        self.assertIn("ci.nodejs.org", c.detail)
        self.assertIn("90", c.detail)
        self.assertIn("stale", c.detail)

    def test_stale_without_close_days(self):
        preset = Preset({"name": "x", "process": {
            "stale_after_days": 60}}, "test")
        c = F.check_process_reminders(preset, [], 1)
        self.assertIn("60 days", c.detail)

    def test_bad_types_rejected(self):
        for proc in ({"stale_after_days": "90"},
                     {"stale_after_days": 0},
                     {"stale_close_days": -1},
                     {"external_ci": ""},
                     {"review_platform": 3},
                     {"perf_benchmark_trigger": "  "}):
            with self.assertRaises(ValueError, msg=str(proc)):
                Preset({"name": "x", "process": proc}, "test")

    def test_presets_wired(self):
        self.assertIn("rust-timer", load_preset("rust")
                      .section("process")["perf_benchmark_trigger"])
        self.assertEqual(load_preset("go").section("process")
                         ["review_platform"], "Gerrit")
        self.assertIn("ci.nodejs.org", load_preset("node")
                      .section("process")["external_ci"])
        react = load_preset("react").section("process")
        self.assertEqual(react["stale_after_days"], 90)
        self.assertEqual(react["stale_close_days"], 7)

    def test_no_fields_no_new_notes(self):
        preset = Preset({"name": "x", "process": {
            "design_gate": "none"}}, "test")
        c = F.check_process_reminders(preset, [], 1)
        self.assertEqual(c.status, "SKIP")


if __name__ == "__main__":
    unittest.main()
