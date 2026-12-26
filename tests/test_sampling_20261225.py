"""Daily sampling 2026-12-25: elasticsearch #171542 + spring-framework
#37552 (backports are maintainer-side; PRs target the default branch
only), next.js #102507 (What?/Why?/How? body sections from the PR
template), liquibase #7708/#8260 (mandatory release-note label gate +
Release note section). Sources cited in preset headers; reminders
WARN only, label state never guessed."""
import unittest

from pawlish import filechecks as F
from pawlish import messages as M
from pawlish.presets import Preset, load_preset


class Sampling20261225(unittest.TestCase):
    def test_backport_and_body_hint_reminders(self):
        preset = Preset({"name": "x", "process": {
            "backport_by_maintainer": True,
            "pr_body_hint": "structure the body as What? / Why? / How?"}},
            "test")
        c = F.check_process_reminders(preset, [], 1)
        self.assertEqual(c.status, "WARN")
        self.assertIn("backport", c.detail)
        self.assertIn("default branch", c.detail)
        self.assertIn("What? / Why? / How?", c.detail)

    def test_bad_types_rejected(self):
        for proc in ({"backport_by_maintainer": "yes"},
                     {"backport_by_maintainer": 1},
                     {"pr_body_hint": ""},
                     {"pr_body_hint": "   "},
                     {"pr_body_hint": 3}):
            with self.assertRaises(ValueError, msg=str(proc)):
                Preset({"name": "x", "process": proc}, "test")

    def test_presets_wired(self):
        self.assertTrue(load_preset("elasticsearch")
                        .section("process")["backport_by_maintainer"])
        self.assertTrue(load_preset("spring-framework")
                        .section("process")["backport_by_maintainer"])
        self.assertIn("What?", load_preset("nextjs")
                      .section("process")["pr_body_hint"])
        liquibase = load_preset("liquibase")
        self.assertIn("skipReleaseNotes",
                      liquibase.section("process")["pr_body_hint"])
        labels = liquibase.section("pr_body")[
            "release_note_labels_one_of"]
        self.assertIn("TypeBug", labels)
        self.assertIn("skipReleaseNotes", labels)

    def test_liquibase_label_gate(self):
        preset = load_preset("liquibase")
        # No labels supplied: platform state, UNKNOWN not a guess.
        c = M.check_changelog(preset, ".", [], labels=None)
        self.assertEqual(c.status, "UNKNOWN")
        # Wrong label set: gate not satisfied.
        c = M.check_changelog(preset, ".", [], labels=["enhancement"])
        self.assertNotEqual(c.status, "PASS")
        self.assertIn("TypeBug", c.detail)
        # One mandatory label present: gate satisfied.
        c = M.check_changelog(preset, ".", [], labels=["TypeBug"])
        self.assertEqual(c.status, "PASS")
        c = M.check_changelog(preset, ".", [],
                              labels=["skipReleaseNotes"])
        self.assertEqual(c.status, "PASS")

    def test_no_fields_no_new_notes(self):
        preset = Preset({"name": "x", "process": {
            "design_gate": "none"}}, "test")
        c = F.check_process_reminders(preset, [], 1)
        self.assertEqual(c.status, "SKIP")
        self.assertNotIn("backport", c.detail)


if __name__ == "__main__":
    unittest.main()
