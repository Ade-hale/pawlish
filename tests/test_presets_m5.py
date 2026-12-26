"""M5 preset library: built-ins load clean, --list-presets, and a
red + green fixture per new preset (kubernetes, rust, go, cpython,
node, react, vue, django, pytorch, spring-framework). Green means no
FAIL anywhere (CLA/process/command-coverage WARNs are by design)."""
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
from pawlish.presets import (builtin_names,       # noqa: E402
                              builtin_presets, load_preset,
                              preset_summary)

NEW = ["kubernetes", "rust", "go", "cpython", "node", "react", "vue",
       "django", "pytorch", "spring-framework"]
ALL = sorted(NEW + ["generic", "openclaw", "spring-ai", "hikaricp",
                    "liquibase", "open-code-review", "angular",
                    "nextjs", "elasticsearch", "grpc-java",
                    "druid", "requests", "openai-java", "memos",
                    # Sampling 2026-12-26 round.
                    "terraform", "svelte", "kafka", "rails"])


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


class TestPresetLibrary(unittest.TestCase):
    def test_builtins_load_clean(self):
        self.assertEqual(builtin_names(), ALL)
        for preset in builtin_presets():
            self.assertEqual(preset.warnings, [], preset.name)
            self.assertTrue(preset.last_verified, preset.name)
            summary = preset_summary(preset)
            for key in ("name", "legal", "title_grammar", "ai_mode",
                        "changelog", "last_verified"):
                self.assertTrue(summary[key], (preset.name, key))
        for name in NEW:
            self.assertEqual(load_preset(name).last_verified,
                             "2026-12-18", name)

    def test_list_presets_cli(self):
        for argv in (["--list-presets"], ["presets"], ["list-presets"]):
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(argv)
            self.assertEqual(code, 0, argv)
            self.assertIn("built-in presets (%d)" % len(ALL), out.getvalue())
            self.assertIn("kubernetes", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["presets", "--json"])
        rows = json.loads(out.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual([r["name"] for r in rows], ALL)
        by_name = {r["name"]: r for r in rows}
        self.assertEqual(by_name["go"]["ai_mode"], "forbidden_trailer")
        self.assertEqual(by_name["pytorch"]["legal"], "cla")
        self.assertEqual(by_name["django"]["legal"], "cla-optional")
        self.assertEqual(by_name["cpython"]["changelog"], "fragment")

    def test_unknown_preset_clear_error(self):
        with self.assertRaises(ValueError) as ctx:
            load_preset("no-such-repo")
        self.assertIn("built-in:", str(ctx.exception))
        self.assertIn("kubernetes", str(ctx.exception))


class PresetCase(unittest.TestCase):
    def run_case(self, preset, files, commit_msg, title, body,
                 base="main", labels=None, extra_commits=None):
        tmp = tempfile.mkdtemp(prefix="pawlish-m5-")
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        git(repo, "init", "-b", "main")
        git(repo, "config", "commit.gpgsign", "false")
        self._write(repo, "README.md", "hello\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-m", "chore: init")
        for ref in ("master", "minor"):
            git(repo, "branch", ref, "main")
        git(repo, "checkout", "-b", "feature")
        for rel, text in files.items():
            self._write(repo, rel, text)
        git(repo, "add", "-A")
        git(repo, "commit", "-m", commit_msg)
        for rel, text, msg in extra_commits or []:
            self._write(repo, rel, text)
            git(repo, "add", "-A")
            git(repo, "commit", "-m", msg)
        body_path = os.path.join(tmp, "body.md")
        with open(body_path, "w", encoding="utf-8") as fh:
            fh.write(body)
        argv = ["check", "--repo", repo, "--json", "--preset", preset,
                "--base", base, "--title", title,
                "--body-file", body_path]
        if labels is not None:
            argv += ["--labels", labels]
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
    def status(data, name):
        for c in data["checks"]:
            if c["check"] == name:
                return c["status"]
        return None

    def assert_green(self, data):
        fails = [c for c in data["checks"] if c["status"] == "FAIL"]
        self.assertEqual(fails, [], data["checks"])


K8S_BODY = """## What type of PR is this?
/kind feature

## What this PR does
Adds feature a.

## Which issue(s) this PR is related to
Fixes #1

## Special notes for your reviewer
None.

## Does this PR introduce a user-facing change?
```release-note
Added feature a.
```

## AI usage disclosure
YES, assisted; human reviewed every line.
"""


class TestNewPresets(PresetCase):
    def test_kubernetes(self):
        files = {"pkg/a.go":
                 "// Copyright The Kubernetes Authors.\npackage a\n"}
        _, data = self.run_case("kubernetes", files, "Add feature a",
                                "Add feature a", K8S_BODY, base="master")
        self.assert_green(data)
        self.assertEqual(self.status(data, "changelog"), "PASS")
        red = K8S_BODY.replace("```release-note\nAdded feature a.\n```\n",
                               "")
        _, data = self.run_case("kubernetes", files, "Add feature a",
                                "Add feature a", red, base="master")
        self.assertEqual(self.status(data, "changelog"), "FAIL")

    def test_rust(self):
        files = {"src/lib.rs": "pub fn f() {}\n"}
        body = "Closes #1\n\nAI disclosure: assisted, human reviewed.\n"
        _, data = self.run_case("rust", files, "Fix leak", "Fix leak",
                                body)
        self.assert_green(data)
        self.assertEqual(self.status(data, "cla"), None)  # legal none
        # red: merge commit in branch
        tmp = tempfile.mkdtemp(prefix="pawlish-m5-rust-")
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        git(repo, "init", "-b", "main")
        git(repo, "config", "commit.gpgsign", "false")
        self._write(repo, "README.md", "hi\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-m", "init")
        git(repo, "checkout", "-b", "side")
        self._write(repo, "s.rs", "x\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-m", "side")
        git(repo, "checkout", "-b", "feature", "main")
        self._write(repo, "f.rs", "y\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-m", "feature")
        git(repo, "merge", "--no-edit", "side")
        body_path = os.path.join(tmp, "body.md")
        with open(body_path, "w") as fh:
            fh.write(body)
        out = io.StringIO()
        with redirect_stdout(out):
            main(["check", "--repo", repo, "--json", "--preset", "rust",
                  "--base", "main", "--title", "Fix leak",
                  "--body-file", body_path])
        data = json.loads(out.getvalue())
        self.assertEqual(self.status(data, "commit_message"), "FAIL")

    def test_go(self):
        files = {"fmt/a.go":
                 "// Copyright 2026 The Go Authors. All rights "
                 "reserved.\npackage fmt\n"}
        _, data = self.run_case("go", files, "fmt: fix leak",
                                "fmt: fix leak", "Fixes #1\n",
                                base="master")
        self.assert_green(data)
        _, data = self.run_case(
            "go", files,
            "fmt: fix leak\n\nCo-Authored-By: Claude <c@example.com>",
            "fmt: fix leak", "Fixes #1\n", base="master")
        self.assertEqual(self.status(data, "ai_disclosure"), "FAIL")

    def test_cpython(self):
        frag = ("Misc/NEWS.d/next/Library/"
                "2026-12-18-10-00-00.gh-issue-123.abc.rst")
        files = {"Lib/foo.py": "x = 1\n", frag: "Fix a leak in foo.\n"}
        _, data = self.run_case("cpython", files, "Fix leak",
                                "gh-123: Fix leak", "#123\n")
        self.assert_green(data)
        self.assertEqual(self.status(data, "changelog"), "PASS")
        bad = {"Lib/foo.py": "x = 1\n",
               "Misc/NEWS.d/next/Library/bad.rst": "Fix a leak.\n"}
        _, data = self.run_case("cpython", bad, "Fix leak",
                                "gh-123: Fix leak", "#123\n")
        self.assertEqual(self.status(data, "changelog"), "FAIL")

    def test_node(self):
        files = {"lib/a.js": "x\n", "test/a.js": "y\n"}
        msg = ("lib: fix leak\n\nSigned-off-by: Test User "
               "<test@example.com>")
        body = ("Fixes: https://github.com/nodejs/node/issues/1\n\n"
                "AI disclosure: assisted, verified by running tests.\n")
        _, data = self.run_case("node", files, msg, "lib: fix leak", body)
        self.assert_green(data)
        _, data = self.run_case("node", files, "fix leak", "fix leak",
                                body)
        self.assertEqual(self.status(data, "dco"), "FAIL")

    def test_react(self):
        files = {"packages/react/src/a.js": "x\n",
                 "packages/react/src/__tests__/a.js": "y\n"}
        body = ("## Summary\nFixes the leak.\n\n"
                "## How did you test this change?\n"
                "yarn test passed. ![shot](https://x.test/s.png)\n")
        _, data = self.run_case("react", files, "Fix leak", "Fix leak",
                                body)
        self.assert_green(data)
        _, data = self.run_case("react", files, "Fix leak", "Fix leak",
                                "## Summary\nFixes the leak.\n")
        self.assertEqual(self.status(data, "body_semantics"), "FAIL")

    def test_vue(self):
        files = {"packages/core/src/a.ts": "x\n",
                 "packages/core/__tests__/a.spec.ts": "y\n"}
        _, data = self.run_case("vue", files, "feat(core): add x",
                                "feat: add x (fix #1)", "Fixes #1\n")
        self.assert_green(data)
        _, data = self.run_case("vue", files, "feat(core): add x",
                                "feat: add x (fix #1)", "Fixes #1\n",
                                labels="new-api")
        self.assertEqual(self.status(data, "target_branch"), "WARN")

    def test_django(self):
        files = {"django/db/a.py": "x = 1\n"}
        body = """#### Trac ticket number
ticket-123

#### Branch description
This branch fixes the reported leak in the query compiler.

#### AI Assistance Disclosure (REQUIRED)
- [x] **No AI tools were used** in preparing this PR.
- [ ] If AI tools were used, I have disclosed which ones, and fully reviewed and verified their output.

#### Checklist
- [x] guidelines
- [x] no security disclosure
- [x] targets main
- [x] commit format
- [x] no automated AI review requested
- [ ] Has patch flag
- [ ] tests
- [ ] docs and release notes
- [ ] UI screenshots light and dark
"""
        msg = "Fixed #123 -- Fixed the leak."
        _, data = self.run_case("django", files, msg, msg, body)
        self.assert_green(data)
        red = body.replace("- [ ] If AI tools", "- [x] If AI tools")
        _, data = self.run_case("django", files, msg, msg, red)
        self.assertEqual(self.status(data, "body_semantics"), "FAIL")

    def test_pytorch(self):
        files = {"torch/a.py": "x = 1\n"}
        body = """## Linked issue or supporting maintainer
Fixes #1

## BC-breaking?
No

## Summary (human written only)
I reviewed every line and am accountable for this change.

## Agent details (if applicable)
None.
"""
        _, data = self.run_case("pytorch", files, "Fix leak", "Fix leak",
                                body, labels="release notes: core")
        self.assert_green(data)
        self.assertEqual(self.status(data, "changelog"), "PASS")
        _, data = self.run_case("pytorch", files, "Fix leak", "Fix leak",
                                body, labels="bug")
        self.assertEqual(self.status(data, "changelog"), "FAIL")

    def test_spring_framework(self):
        header = ("/*\n * Copyright and licensing information for this "
                  "source code can be found in the NOTICE and LICENSE "
                  "files distributed with this project.\n */\n")
        files = {"spring-core/src/main/java/A.java": header + "class A {}\n"}
        msg = ("Fix leak\n\nPrior to this commit, it leaked.\n\n"
               "Closes gh-123\n"
               "Signed-off-by: Test User <test@example.com>")
        body = "I reviewed every line and am accountable.\n"
        _, data = self.run_case("spring-framework", files, msg,
                                "Fix leak", body)
        self.assert_green(data)
        _, data = self.run_case("spring-framework", files, "fix: leak",
                                "fix: leak", body)
        self.assertEqual(self.status(data, "dco"), "FAIL")


if __name__ == "__main__":
    unittest.main()
