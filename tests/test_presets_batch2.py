"""Batch-2 presets: angular, nextjs, elasticsearch.

Red + green fixture per preset, built to each repo's verified rules
(see the preset file headers for primary sources). Green means no
FAIL anywhere (CLA/process/proof WARNs are by design).
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from pawlish.cli import main                       # noqa: E402
from pawlish.presets import builtin_names, load_preset  # noqa: E402

NEW = ["angular", "elasticsearch", "nextjs"]


def git(repo, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="Test User",
               GIT_AUTHOR_EMAIL="test@example.com",
               GIT_COMMITTER_NAME="Test User",
               GIT_COMMITTER_EMAIL="test@example.com")
    proc = subprocess.run(["git", "-C", repo] + list(args),
                          capture_output=True, text=True, env=env)
    if proc.returncode != 0:
        raise AssertionError("git %s: %s" % (args, proc.stderr))
    return proc.stdout.strip()


class Batch2Case(unittest.TestCase):
    def run_case(self, preset, files, commit_msg, title, body,
                 base="main", signed=False):
        tmp = tempfile.mkdtemp(prefix="pawlish-batch2-")
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        git(repo, "init", "-b", "main")
        git(repo, "config", "commit.gpgsign", "false")
        self._write(repo, "README.md", "hello\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-m", "chore: init")
        for ref in ("canary", "trunk"):
            git(repo, "branch", ref, "main")
        git(repo, "checkout", "-b", "feature")
        for rel, text in files.items():
            self._write(repo, rel, text)
        git(repo, "add", "-A")
        if signed:
            self._fake_signed_commit(repo, commit_msg)
        else:
            git(repo, "commit", "-m", commit_msg)
        body_path = os.path.join(tmp, "body.md")
        with open(body_path, "w", encoding="utf-8") as fh:
            fh.write(body)
        argv = ["check", "--repo", repo, "--json", "--preset", preset,
                "--base", base, "--title", title,
                "--body-file", body_path]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, json.loads(out.getvalue())

    @staticmethod
    def _write(repo, rel, text):
        path = os.path.join(repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    @staticmethod
    def _fake_signed_commit(repo, message):
        """Commit object carrying an SSH signature header, like the
        verified-check fixture: presence is detectable locally, real
        GitHub Verified status is not claimed."""
        tree = git(repo, "write-tree")
        parent = git(repo, "rev-parse", "HEAD")
        raw = ("tree %s\nparent %s\n"
               "author Test User <test@example.com> 1700000000 +0000\n"
               "committer Test User <test@example.com> 1700000000 +0000\n"
               "gpgsig -----BEGIN SSH SIGNATURE-----\n fakefake\n"
               " -----END SSH SIGNATURE-----\n"
               "\n%s\n" % (tree, parent, message))
        proc = subprocess.run(
            ["git", "-C", repo, "hash-object", "-t", "commit",
             "-w", "--stdin"], input=raw, capture_output=True, text=True)
        git(repo, "update-ref", "HEAD", proc.stdout.strip())

    @staticmethod
    def status(data, name):
        for c in data["checks"]:
            if c["check"] == name:
                return c["status"]
        return None

    def assert_green(self, data):
        fails = [c for c in data["checks"] if c["status"] == "FAIL"]
        self.assertEqual(fails, [], data["checks"])


class TestBatch2Presets(Batch2Case):
    def test_builtins_include_batch2(self):
        for name in NEW:
            self.assertIn(name, builtin_names())
            preset = load_preset(name)
            self.assertEqual(preset.warnings, [], name)
            self.assertEqual(preset.last_verified, "2026-12-19", name)

    def test_angular(self):
        files = {"packages/core/src/a.ts": "export const a = 1;\n"}
        body = "Fixes the thing.\n\nFixes #1\n"
        # Red: chore is not an Angular type, scope not in whitelist.
        _, data = self.run_case(
            "angular", files,
            "chore(stuff): tidy things up.\n\nExplain the motivation here.",
            "chore(stuff): tidy things up.", body)
        self.assertEqual(self.status(data, "title"), "FAIL")
        # Green: whitelisted type+scope, lowercase summary, body present.
        _, data = self.run_case(
            "angular", files,
            "fix(core): handle empty input\n\n"
            "Guard against the empty case that used to throw.",
            "fix(core): handle empty input", body)
        self.assert_green(data)

    def test_nextjs(self):
        files = {"packages/next/src/a.ts": "export const a = 1;\n"}
        body = "Fixes the thing.\n\nFixes #1\n"
        # Red: unsigned commit; Next.js requires verified signatures.
        _, data = self.run_case(
            "nextjs", files, "fix: handle empty input",
            "fix: handle empty input", body, base="canary")
        self.assertEqual(self.status(data, "verified"), "FAIL")
        self.assertEqual(self.status(data, "target_branch"), "PASS")
        # Green: signature header present (WARN, not FAIL: local
        # presence is not GitHub Verified), based on canary.
        _, data = self.run_case(
            "nextjs", files, "fix: handle empty input",
            "fix: handle empty input", body, base="canary", signed=True)
        self.assertEqual(self.status(data, "verified"), "WARN")
        self.assert_green(data)

    def test_elasticsearch(self):
        body = "Fixes the thing.\n\nCloses #1\n"
        # Red: new Java file without the required license header.
        _, data = self.run_case(
            "elasticsearch",
            {"server/src/main/java/A.java": "class A {}\n"},
            "Fix empty input handling", "Fix empty input handling", body)
        self.assertEqual(self.status(data, "license_header"), "FAIL")
        # Red: x-pack file with the non-x-pack (tri-license) header.
        tri = ("/*\n * Copyright Elasticsearch B.V. and/or licensed to "
               "Elasticsearch B.V. under one\n * or more contributor "
               "license agreements. Licensed under the \"Elastic "
               "License\n * 2.0\", the \"GNU Affero General Public "
               "License v3.0 only\", and the \"Server Side\n * Public "
               "License v 1\".\n */\nclass B {}\n")
        _, data = self.run_case(
            "elasticsearch", {"x-pack/plugin/src/main/java/B.java": tri},
            "Fix empty input handling", "Fix empty input handling", body)
        self.assertEqual(self.status(data, "license_header"), "FAIL")
        # Green: correct headers in both trees, no hand-written
        # changelog entry (bot creates the yaml entry).
        xpack = ("/*\n * Copyright Elasticsearch B.V. and/or licensed "
                 "to Elasticsearch B.V. under one\n * or more "
                 "contributor license agreements. Licensed under the "
                 "Elastic License\n * 2.0; you may not use this file "
                 "except in compliance with the Elastic License\n"
                 " * 2.0.\n */\nclass B {}\n")
        _, data = self.run_case(
            "elasticsearch",
            {"server/src/main/java/A.java": tri.replace("class B", "class A"),
             "x-pack/plugin/src/main/java/B.java": xpack},
            "Fix empty input handling", "Fix empty input handling", body)
        self.assertEqual(self.status(data, "license_header"), "PASS")
        self.assertEqual(self.status(data, "changelog"), "PASS")
        self.assert_green(data)


if __name__ == "__main__":
    unittest.main()
