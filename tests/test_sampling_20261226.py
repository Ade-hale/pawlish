"""Daily sampling 2026-12-26: terraform #39578 (changie change file
under .changes/v1.18/, no-changelog-needed label otherwise, HashiCorp
CLA, AI disclosure + robot-emoji title marker for agent submissions),
svelte #19957 (changeset frontmatter 'svelte': patch + summary),
kafka #24819 (PR linter: title 15-120 chars starting KAFKA-/MINOR/
HOTFIX, title+body become the squashed commit message), rails #61031
(feature CHANGELOG entry at the top of the framework CHANGELOG,
ending with the author name; bug fixes need none). Sources cited in
preset headers; reminders WARN only, label state never guessed."""
import os
import tempfile
import unittest

from pawlish import filechecks as F
from pawlish import messages as M
from pawlish.presets import Preset, load_preset


class Sampling20261226(unittest.TestCase):
    def test_ai_title_marker_reminder(self):
        preset = Preset({"name": "x", "process": {
            "ai_title_marker": "\U0001F916\U0001F916\U0001F916"}}, "test")
        c = F.check_process_reminders(preset, [], 1,
                                      title="fix the thing")
        self.assertEqual(c.status, "WARN")
        self.assertIn("\U0001F916\U0001F916\U0001F916", c.detail)
        self.assertIn("human-crafted", c.detail)
        c = F.check_process_reminders(
            preset, [], 1,
            title="\U0001F916\U0001F916\U0001F916 fix the thing")
        self.assertIn("marker present", c.detail)

    def test_bad_types_rejected(self):
        for proc in ({"ai_title_marker": ""},
                     {"ai_title_marker": "   "},
                     {"ai_title_marker": 3}):
            with self.assertRaises(ValueError, msg=str(proc)):
                Preset({"name": "x", "process": proc}, "test")
        for title in ({"min_length": "15"}, {"min_length": True},
                      {"min_length": 0}, {"min_length": -1}):
            with self.assertRaises(ValueError, msg=str(title)):
                Preset({"name": "x", "title": title}, "test")

    def test_kafka_title_grammar(self):
        preset = load_preset("kafka")
        good = M.check_title_v2(
            "KAFKA-21724: kafka-streams-groups.sh: unclear handling",
            preset)
        self.assertEqual(good.status, "PASS")
        self.assertEqual(M.check_title_v2(
            "MINOR: Clarify when withPluginMetrics is called",
            preset).status, "PASS")
        bad = M.check_title_v2("fix the streams group tool", preset)
        self.assertNotEqual(bad.status, "PASS")
        short = M.check_title_v2("MINOR: fix", preset)
        self.assertIn("min", short.detail)
        long = M.check_title_v2("MINOR: " + "x" * 130, preset)
        self.assertNotEqual(long.status, "PASS")

    def test_changeset_frontmatter_validated(self):
        preset = load_preset("svelte")
        with tempfile.TemporaryDirectory() as repo:
            os.makedirs(os.path.join(repo, ".changeset"))
            path = os.path.join(repo, ".changeset", "tidy-fox.md")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("---\n'svelte': patch\n---\n\n"
                         "fix: drop removed listeners\n")
            c = M.check_changelog(
                preset, repo, {".changeset/tidy-fox.md": "A",
                               "packages/svelte/src/x.js": "M"})
            self.assertEqual(c.status, "PASS")
            with open(path, "wb") as fh:
                fh.write(b"---\r\n'svelte': minor\r\n"
                         b"'@sveltejs/kit': patch\r\n---\r\n\r\n"
                         b"feat: x\r\n")
            c = M.check_changelog(
                preset, repo, {".changeset/tidy-fox.md": "A"})
            self.assertEqual(c.status, "PASS")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("---\n'svelte': huge\n---\n\nfix: x\n")
            c = M.check_changelog(
                preset, repo, {".changeset/tidy-fox.md": "A"})
            self.assertNotEqual(c.status, "PASS")
            self.assertIn("patch", c.detail)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("fix: no frontmatter at all\n")
            c = M.check_changelog(
                preset, repo, {".changeset/tidy-fox.md": "A"})
            self.assertNotEqual(c.status, "PASS")
            self.assertIn("frontmatter", c.detail)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("---\n'svelte': patch\n---\n")
            c = M.check_changelog(
                preset, repo, {".changeset/tidy-fox.md": "A"})
            self.assertNotEqual(c.status, "PASS")
            self.assertIn("summary", c.detail)

    def test_presets_wired(self):
        terraform = load_preset("terraform")
        self.assertEqual(terraform.section("pr_body")["release_note"],
                         "changie")
        self.assertIn("no-changelog-needed",
                      terraform.section("pr_body")
                      ["fragment_exempt_labels"])
        self.assertIn("\U0001F916", terraform.section("process")
                      ["ai_title_marker"])
        # Exemption label supplied: no fragment demanded.
        c = M.check_changelog(terraform, ".", ["internal/x.go"],
                              labels=["no-changelog-needed"])
        self.assertEqual(c.status, "PASS")
        # No label, no change file: flagged, not guessed away.
        c = M.check_changelog(terraform, ".", ["internal/x.go"],
                              labels=[])
        self.assertNotEqual(c.status, "PASS")
        c = M.check_changelog(
            terraform, ".",
            [".changes/v1.18/BUG FIXES-20261123-180625.yaml",
             "internal/x.go"], labels=[])
        self.assertEqual(c.status, "PASS")

        kafka = load_preset("kafka")
        self.assertEqual(kafka.section("process")["design_gate"],
                         "kip")
        self.assertEqual(kafka.section("commits")
                         ["final_message_source"], "pr_title_body")

        rails = load_preset("rails")
        hint = rails.section("process")["pr_body_hint"]
        self.assertIn("CHANGELOG", hint)
        self.assertIn("author", hint)

        svelte = load_preset("svelte")
        self.assertEqual(svelte.section("pr_body")["release_note"],
                         "changeset")
        self.assertEqual(svelte.section("branch")["target"], "main")

    def test_no_fields_no_new_notes(self):
        preset = Preset({"name": "x", "process": {
            "design_gate": "none"}}, "test")
        c = F.check_process_reminders(preset, [], 1, title="fix x")
        self.assertEqual(c.status, "SKIP")
        self.assertNotIn("marker", c.detail)


if __name__ == "__main__":
    unittest.main()
