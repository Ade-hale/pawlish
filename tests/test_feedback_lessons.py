"""Feedback-loop lessons (2026-12-22/23, incl. memos #6866): historical PR failures fed
back into Pawlish -- external-PR policy, occupancy recheck,
coverage balance, AI trailer ban orthogonal to disclosure mode,
openclaw four-section template."""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pawlish.filechecks import check_path_rules, check_process_reminders  # noqa: E402
from pawlish.messages import check_ai_policy  # noqa: E402
from pawlish.presets import load_preset  # noqa: E402


def git(repo, *args):
    subprocess.run(["git", "-C", repo] + list(args), check=True,
                   capture_output=True, text=True)


class FeedbackLessonsTest(unittest.TestCase):
    def test_openai_java_external_pr_closed_reminder(self):
        preset = load_preset("openai-java")
        result = check_process_reminders(preset, [], 1)
        self.assertEqual(result.status, "WARN")
        self.assertIn("external PRs are collaborator only", result.detail)
        self.assertIn("occupancy recheck", result.detail)
        self.assertIn("closed_by_pull_requests", result.detail)

    def test_openclaw_template_sections_configured(self):
        preset = load_preset("openclaw")
        self.assertEqual(
            preset.section("pr_body")["required_sections"],
            ["What Problem This Solves", "User Impact",
             "Why This Change Was Made", "Evidence"])
        self.assertEqual(preset.warnings, [])

    def test_openclaw_review_trigger_reminder(self):
        # 2026-12-22 #205415/#206542: "Please re-review" did not
        # trigger the bot; ready/proof labels dropped.
        preset = load_preset("openclaw")
        self.assertEqual(preset.section("process")["review_trigger"],
                         "@clawsweeper re-review")
        result = check_process_reminders(preset, [], 1)
        self.assertEqual(result.status, "WARN")
        self.assertIn("@clawsweeper re-review", result.detail)
        self.assertIn("does not trigger", result.detail)

    def test_bad_review_trigger_rejected(self):
        from pawlish.presets import Preset
        with self.assertRaises(ValueError):
            Preset({"name": "x", "process": {"review_trigger": 1}},
                   "test")
        with self.assertRaises(ValueError):
            Preset({"name": "x", "process": {"review_trigger": "  "}},
                   "test")

    def test_new_presets_load_clean(self):
        for name in ("grpc-java", "druid", "requests", "openai-java"):
            preset = load_preset(name)
            self.assertEqual(preset.warnings, [], name)
            self.assertTrue(preset.last_verified, name)

    def test_requests_forbidden_trailer_despite_accountability(self):
        preset = load_preset("requests")
        commits = [{"body": "fix\n\nCo-Authored-By: Some LLM <x@y>"}]
        result = check_ai_policy(
            preset, "I reviewed every line and am accountable.", commits)
        self.assertEqual(result.status, "FAIL")
        self.assertIn("forbids", result.detail)

    def test_coverage_balance_required_gate_fails_on_thin_tests(self):
        with tempfile.TemporaryDirectory() as repo:
            git(repo, "init", "-q", "-b", "main")
            git(repo, "config", "user.email", "t@t")
            git(repo, "config", "user.name", "t")
            with open(os.path.join(repo, "a.py"), "w") as fh:
                fh.write("x = 1\n")
            git(repo, "add", ".")
            git(repo, "commit", "-qm", "base")
            git(repo, "checkout", "-qb", "feat")
            with open(os.path.join(repo, "a.py"), "a") as fh:
                fh.write("".join("x%d = %d\n" % (i, i) for i in range(60)))
            os.makedirs(os.path.join(repo, "tests"))
            with open(os.path.join(repo, "tests", "test_a.py"), "w") as fh:
                fh.write("def test_a():\n    assert True\n")
            git(repo, "add", ".")
            git(repo, "commit", "-qm", "feat")
            preset = load_preset("grpc-java")
            result = check_path_rules(
                preset, {"a.py": "M", "tests/test_a.py": "A"},
                repo, "main", "feat")
            self.assertEqual(result.status, "FAIL")
            self.assertIn("coverage balance", result.detail)
            self.assertIn("codecov/patch", result.detail)

    def test_memos_lessons_reminders(self):
        # 2026-12-23 memos #6866: sibling Go parser kept the bug,
        # global CJK-as-punctuation broke mixed adjacency (caught
        # by CodeRabbit), fix landed as a dependency patch.
        from pawlish.presets import Preset
        preset = Preset({"name": "x", "process": {
            "sibling_implementations": True,
            "negative_control_matrix": True}}, "test")
        result = check_process_reminders(
            preset, {"web/patches/@usememos__editor@1.patch": "A"}, 1)
        self.assertEqual(result.status, "WARN")
        self.assertIn("sibling implementations", result.detail)
        self.assertIn("negative-control matrix", result.detail)
        self.assertIn("mixed-length delimiter", result.detail)
        self.assertIn("rule of three", result.detail)
        self.assertIn("dependency patch in diff", result.detail)
        self.assertIn("upstream", result.detail)

    def test_no_patch_no_dependency_note(self):
        from pawlish.presets import Preset
        preset = Preset({"name": "x", "process": {
            "sibling_implementations": True}}, "test")
        result = check_process_reminders(preset, {"a.py": "M"}, 1)
        self.assertNotIn("dependency patch", result.detail)

    def test_bad_memos_lesson_fields_rejected(self):
        from pawlish.presets import Preset
        for field in ("sibling_implementations",
                      "negative_control_matrix"):
            with self.assertRaises(ValueError):
                Preset({"name": "x", "process": {field: "yes"}}, "test")


if __name__ == "__main__":
    unittest.main()
