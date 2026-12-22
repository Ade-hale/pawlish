"""Queued feedback-loop items (2026-12-22 sampling): proof
completeness, coverage warn-vs-required, PR-cap / ok-to-test
reminders, citriage skipped aggregation."""
import json
import os
import subprocess
import tempfile
import unittest

from pawlish import citriage as T
from pawlish import filechecks as F
from pawlish.checks import check_proof
from pawlish.presets import Preset, load_preset
from pawlish.proof import record, render_proof


def git(repo, *args):
    subprocess.run(["git", "-C", repo] + list(args), check=True,
                   capture_output=True)


def make_repo():
    repo = tempfile.mkdtemp()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    with open(os.path.join(repo, "a.txt"), "w") as fh:
        fh.write("x\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "init")
    return repo


class ProofCompleteness(unittest.TestCase):
    def preset(self):
        return Preset({"name": "x", "pr_body": {
            "require_negative_control": True,
            "require_not_tested_declaration": True}}, "test")

    def test_missing_both_warns(self):
        repo = make_repo()
        record(repo, ["true"])
        c = check_proof(repo, "HEAD", "warn", preset=self.preset())
        self.assertEqual(c.status, "WARN")
        self.assertIn("negative-control", c.detail)
        self.assertIn("not-tested", c.detail)

    def test_complete_passes_and_negative_exit_ok(self):
        repo = make_repo()
        record(repo, ["false"], kind="negative_control")
        record(repo, ["true"], not_tested="real Windows host")
        c = check_proof(repo, "HEAD", "warn", preset=self.preset())
        self.assertEqual(c.status, "PASS")
        proof = render_proof(repo)
        self.assertIn("negative control", proof)
        self.assertIn("What was not tested:** real Windows host", proof)

    def test_body_declaration_counts(self):
        repo = make_repo()
        record(repo, ["false"], kind="negative_control")
        record(repo, ["true"])
        body = "## What was not tested\n\nLive channel delivery.\n"
        c = check_proof(repo, "HEAD", "warn", preset=self.preset(),
                        body=body)
        self.assertEqual(c.status, "PASS")

    def test_only_negative_control_not_pass(self):
        repo = make_repo()
        record(repo, ["false"], kind="negative_control")
        c = check_proof(repo, "HEAD", "warn")
        self.assertEqual(c.status, "WARN")
        self.assertIn("only negative-control", c.detail)

    def test_bad_kind_rejected(self):
        repo = make_repo()
        with self.assertRaises(ValueError):
            record(repo, ["true"], kind="bogus")


class CoverageGate(unittest.TestCase):
    def run_gate(self, gate):
        repo = make_repo()
        base = subprocess.check_output(
            ["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
        with open(os.path.join(repo, "mod.py"), "w") as fh:
            fh.write("\n".join("x%d = %d" % (i, i) for i in range(40)))
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "prod only")
        preset = Preset({"name": "x", "path_rules": {
            "test_line_ratio_min": 0.5, "coverage_gate": gate,
            "severity": "warn"}}, "test")
        return F.check_path_rules(preset, ["mod.py"], repo, base, "HEAD")

    def test_required_fails(self):
        c = self.run_gate("required")
        self.assertEqual(c.status, "FAIL")
        self.assertIn("coverage gate here is required", c.detail)

    def test_warn_stays_warn(self):
        c = self.run_gate("warn")
        self.assertEqual(c.status, "WARN")
        self.assertIn("warning-only", c.detail)

    def test_off_silent(self):
        c = self.run_gate("off")
        self.assertNotIn("coverage balance", c.detail)

    def test_bad_gate_rejected(self):
        with self.assertRaises(ValueError):
            Preset({"name": "x", "path_rules": {
                "coverage_gate": "maybe"}}, "test")


class ProcessReminders(unittest.TestCase):
    def test_cap_oktotest_cla(self):
        preset = Preset({"name": "x", "process": {
            "new_contributor_pr_cap": 2, "ok_to_test_gate": True,
            "cla_label_may_conflict": True}}, "test")
        c = F.check_process_reminders(preset, [], 1)
        self.assertEqual(c.status, "WARN")
        self.assertIn("max 2", c.detail)
        self.assertIn("/ok-to-test", c.detail)
        self.assertIn("trust the bot", c.detail)

    def test_bool_cap_no_number(self):
        preset = Preset({"name": "x", "process": {
            "new_contributor_pr_cap": True}}, "test")
        c = F.check_process_reminders(preset, [], 1)
        self.assertIn("PR cap applies;", c.detail)

    def test_presets_wired(self):
        self.assertTrue(load_preset("django").section("process")
                        .get("new_contributor_pr_cap"))
        self.assertEqual(load_preset("django").section("path_rules")
                         .get("coverage_gate"), "warn")
        self.assertTrue(load_preset("kubernetes").section("process")
                        .get("ok_to_test_gate"))
        self.assertEqual(load_preset("grpc-java").section("path_rules")
                         .get("coverage_gate"), "required")
        self.assertTrue(load_preset("openclaw").section("pr_body")
                        .get("require_not_tested_declaration"))


class SkippedAggregation(unittest.TestCase):
    def test_skipped_not_failure(self):
        report = T.triage_failures(
            ["check ci-gate skipped", "tests (8) cancelled",
             "io.grpc.xds.FooTest FAILED"],
            ["rls/src/main/java/io/grpc/rls/Client.java"])
        self.assertEqual(report["summary"]["skipped"], 2)
        self.assertEqual(report["summary"]["unrelated"], 1)
        self.assertIsNotNone(T.comment_draft(report))
        self.assertNotIn("skipped", T.comment_draft(report))

    def test_only_skipped_passes_check(self):
        c = T.check_ci_triage(["workflow awaiting approval"],
                              ["a/b.py"])
        self.assertEqual(c.status, "PASS")
        self.assertIn("not failures", c.detail)

    def test_related_still_warns(self):
        c = T.check_ci_triage(
            ["check skipped", "io.grpc.rls.ClientTest FAILED"],
            ["rls/src/main/java/io/grpc/rls/Client.java"])
        self.assertEqual(c.status, "WARN")


if __name__ == "__main__":
    unittest.main()
