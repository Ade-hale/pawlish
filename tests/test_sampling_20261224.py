"""Daily sampling 2026-12-24: vue perf/size evidence, angular fixup
commits, pytorch [no-ci] title prefix + PR-stack cap, cpython backport
title form. Sources cited in preset headers; reminders WARN only,
platform state (target/action labels) never guessed."""
import unittest

from pawlish import filechecks as F
from pawlish.messages import _message_issues
from pawlish.presets import Preset, load_preset


class Sampling20261224(unittest.TestCase):
    def test_all_four_reminders(self):
        preset = Preset({"name": "x", "process": {
            "perf_size_evidence": True,
            "fixup_commits": True,
            "ci_skip_title_prefix": "[no-ci]",
            "pr_stack_max": 9,
            "backport_title": "[X.Y] <original title> (GH-NNNNNN)"}},
            "test")
        c = F.check_process_reminders(preset, [], 1)
        self.assertEqual(c.status, "WARN")
        self.assertIn("bundle", c.detail)
        self.assertIn("benchmark", c.detail)
        self.assertIn("fixup!", c.detail)
        self.assertIn("[no-ci]", c.detail)
        self.assertIn("9", c.detail)
        self.assertIn("[X.Y]", c.detail)

    def test_no_ci_title_present_warns_ci_disabled(self):
        preset = Preset({"name": "x", "process": {
            "ci_skip_title_prefix": "[no-ci]"}}, "test")
        c = F.check_process_reminders(
            preset, [], 1, title="[no-ci] Add a new operator")
        self.assertIn("CI is disabled", c.detail)
        self.assertIn("remove", c.detail.lower())
        # Prefix not at the start does not disable CI upstream.
        c2 = F.check_process_reminders(
            preset, [], 1, title="Add [no-ci] handling")
        self.assertNotIn("CI is disabled", c2.detail)

    def test_fixup_allowed_validates_inner_subject(self):
        cfg = {"grammar": "conventional",
               "types": ["feat", "fix"], "scopes": ["core"],
               "forbid_fixup": False}
        self.assertEqual(_message_issues(
            "fixup! fix(core): handle null\n\nbody", cfg, {}), [])
        bad = _message_issues(
            "fixup! chore(core): handle null\n\nbody", cfg, {})
        self.assertTrue(any("chore" in i for i in bad), bad)
        # wip/squash are not fixup: still flagged when fixup allowed.
        for subject in ("wip! fix(core): x", "squash! fix(core): x",
                        "wip: fix(core): x"):
            issues = _message_issues(subject + "\n\nbody", cfg, {})
            self.assertTrue(issues, subject)

    def test_fixup_forbidden_by_default(self):
        cfg = {"grammar": "conventional", "types": ["fix"]}
        issues = _message_issues("fixup! fix: x\n\nbody", cfg, {})
        self.assertTrue(any("fixup" in i for i in issues), issues)

    def test_bad_types_rejected(self):
        for proc in ({"perf_size_evidence": "yes"},
                     {"fixup_commits": 1},
                     {"ci_skip_title_prefix": ""},
                     {"ci_skip_title_prefix": 3},
                     {"backport_title": "  "},
                     {"pr_stack_max": "9"},
                     {"pr_stack_max": 0},
                     {"pr_stack_max": True}):
            with self.assertRaises(ValueError, msg=str(proc)):
                Preset({"name": "x", "process": proc}, "test")

    def test_presets_wired(self):
        self.assertTrue(load_preset("vue").section("process")
                        ["perf_size_evidence"])
        angular = load_preset("angular")
        self.assertTrue(angular.section("process")["fixup_commits"])
        self.assertFalse(angular.section("commits")["forbid_fixup"])
        pytorch = load_preset("pytorch").section("process")
        self.assertEqual(pytorch["ci_skip_title_prefix"], "[no-ci]")
        self.assertEqual(pytorch["pr_stack_max"], 9)
        self.assertIn("[X.Y]", load_preset("cpython")
                      .section("process")["backport_title"])

    def test_no_fields_no_new_notes(self):
        preset = Preset({"name": "x", "process": {
            "design_gate": "none"}}, "test")
        c = F.check_process_reminders(preset, [], 1)
        self.assertEqual(c.status, "SKIP")


if __name__ == "__main__":
    unittest.main()
