"""M2 tests: GitHub Action YAML, SKILL.md, pre-commit hook, streaming
secrets scan, per-ref base freshness, template heading tolerance.
Run: python3 -m unittest discover tests"""
import json
import os
import re
import subprocess
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pawlish import checks as C                       # noqa: E402
from pawlish.gitutil import base_age_days             # noqa: E402
from test_pawlish import FAKE_GHP, RepoCase, git      # noqa: E402


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def maybe_yaml(rel):
    try:
        import yaml
    except ImportError:
        return None
    return yaml.safe_load(read(rel))


class TestActionYaml(unittest.TestCase):
    def test_action_structure_and_security(self):
        text = read("action.yml")
        data = maybe_yaml("action.yml")
        if data is not None:
            self.assertEqual(data["runs"]["using"], "composite")
            for name in ("preset", "base", "strict", "title", "body-file"):
                self.assertIn(name, data["inputs"])
            for name in ("result", "exit-code", "summary"):
                self.assertIn(name, data["outputs"])
        # never the privileged event, never write permissions
        self.assertNotIn("pull_request_target", text.replace(
            "privileged pull_request_target event", ""))
        self.assertNotRegex(text, r"permissions:[\s\S]*?:\s*write")
        self.assertNotIn(": write", text)
        # inputs must reach the shell via env, not ${{ }} interpolation
        # inside run: (script injection via hostile PR title/body)
        run_blocks = re.findall(r"run: \|(.*?)(?=\n    - name:|\Z)",
                                text, re.S)
        self.assertTrue(run_blocks)
        for block in run_blocks:
            self.assertNotIn("${{", block)
        self.assertIn("INPUT_TITLE: ${{ inputs.title }}", text)
        self.assertIn("GITHUB_STEP_SUMMARY", text)
        self.assertIn("GITHUB_OUTPUT", text)

    def test_example_workflow_readonly_pull_request(self):
        text = read("examples/pawlish.yml")
        data = maybe_yaml("examples/pawlish.yml")
        if data is not None:
            # PyYAML parses bare `on:` as boolean True (YAML 1.1)
            trigger = data.get("on", data.get(True))
            self.assertIn("pull_request", trigger)
            self.assertEqual(data["permissions"], {"contents": "read"})
        self.assertNotRegex(text, r"(?m)^\s*pull_request_target:")
        self.assertNotIn(": write", text)
        self.assertIn("fetch-depth: 0", text)
        self.assertIn("<full-commit-sha>", text)  # pin-by-SHA guidance


class TestSkillAndHook(unittest.TestCase):
    def test_skill_frontmatter(self):
        text = read("SKILL.md")
        m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        self.assertIsNotNone(m, "SKILL.md needs YAML frontmatter")
        front = m.group(1)
        self.assertRegex(front, r"(?m)^name: pawlish$")
        self.assertIn("description:", front)
        # bilingual triggers + brand identification
        self.assertIn("开 PR 前", front)
        self.assertIn("一把过", front)
        self.assertIn("preset", front)
        body = text[m.end():]
        for needle in ("pawlish check", "pawlish record",
                       "pawlish proof", "STALE", "Never fabricate proof",
                       "GitHub Verified"):
            self.assertIn(needle, body)
        self.assertTrue(os.path.isfile(
            os.path.join(ROOT, "references", "checks.md")))

    def test_precommit_hook_config(self):
        text = read(".pre-commit-hooks.yaml")
        data = maybe_yaml(".pre-commit-hooks.yaml")
        if data is not None:
            self.assertEqual(len(data), 1)
            hook = data[0]
            self.assertEqual(hook["id"], "pawlish")
            self.assertEqual(hook["entry"], "pawlish check")
            self.assertEqual(hook["language"], "python")
            self.assertFalse(hook["pass_filenames"])
            self.assertIn("pre-push", hook["stages"])
        self.assertIn("pass_filenames: false", text)


class TestStreamingSecrets(RepoCase):
    def test_secret_beyond_old_200k_cap_found(self):
        # 210k added lines with the secret at the very end: the old
        # 200k cap stopped before it (and then crashed joining None).
        lines = ["line %d filler text" % i for i in range(210000)]
        lines.append('TOKEN = "%s"' % FAKE_GHP)
        self.write("big.txt", "\n".join(lines) + "\n")
        self.commit("feat: big file")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "FAIL")

    def test_truncation_is_warn_not_crash_not_pass(self):
        old = C.MAX_SCAN_LINES
        C.MAX_SCAN_LINES = 50
        try:
            self.write("big.txt", "\n".join(
                "filler %d" % i for i in range(500)) + "\n")
            self.commit("feat: big")
            code, data = self.check_json()
        finally:
            C.MAX_SCAN_LINES = old
        self.assertEqual(self.status_of(data, "secrets"), "WARN")
        detail = [c for c in data["checks"]
                  if c["check"] == "secrets"][0]["detail"]
        self.assertIn("truncated", detail)
        self.assertEqual(code, 0)

    def test_binary_untracked_secret_found(self):
        path = os.path.join(self.repo, "blob.bin")
        with open(path, "wb") as fh:
            fh.write(b"\x00\x01\x02" + FAKE_GHP.encode() + b"\x00\xff\n")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "FAIL")

    def test_binary_committed_no_crash(self):
        path = os.path.join(self.repo, "blob.bin")
        with open(path, "wb") as fh:
            fh.write(bytes(range(256)) * 64)
        self.commit("feat: binary")
        _, data = self.check_json()
        # git diff does not emit binary content; must not crash or FAIL
        self.assertIn(self.status_of(data, "secrets"), ("PASS", "WARN"))

    def test_long_line_secret_at_end(self):
        self.write("min.js", "a" * 200000 + ';"%s";\n' % FAKE_GHP)
        self.commit("feat: minified")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "FAIL")

    def test_scan_result_counts_and_cap(self):
        diff = "+++ b/a.py\n@@ -0,0 +1,3 @@\n" + "".join(
            '+k = "%s"\n' % FAKE_GHP for _ in range(3))
        res = C._scan_diff(diff, "committed")
        self.assertEqual(res.fail_count, 3)
        self.assertFalse(res.truncated)


class TestBaseFreshnessPerRef(RepoCase):
    def _fetch_head(self, branch, age_days):
        path = os.path.join(self.repo, ".git", "FETCH_HEAD")
        with open(path, "w") as fh:
            fh.write("%s\t\tbranch '%s' of %s\n"
                     % ("0" * 40, branch, self.repo))
        old = time.time() - age_days * 86400
        os.utime(path, (old, old))

    def test_fetch_of_other_branch_does_not_freshen_base(self):
        git(self.repo, "update-ref", "refs/remotes/origin/main", "main")
        # FETCH_HEAD is brand new but covered dev, not main; reflog for
        # origin/main was just written by update-ref, so delete it to
        # simulate "never fetched main" -> freshness unknown, not fresh.
        subprocess.run(["git", "-C", self.repo, "reflog", "delete",
                        "--rewrite", "refs/remotes/origin/main"],
                       capture_output=True)
        log = os.path.join(self.repo, ".git", "logs", "refs", "remotes",
                           "origin", "main")
        if os.path.exists(log):
            os.remove(log)
        self._fetch_head("dev", 0)
        age = base_age_days(self.repo, "origin/main")
        self.assertIsNone(age)

    def test_fetch_covering_base_reports_age(self):
        git(self.repo, "update-ref", "refs/remotes/origin/main", "main")
        self._fetch_head("main", 30)
        age = base_age_days(self.repo, "origin/main")
        self.assertIsNotNone(age)
        self.assertGreater(age, 29)

    def test_reflog_fallback_when_no_fetch_head(self):
        git(self.repo, "update-ref", "refs/remotes/origin/main", "main")
        age = base_age_days(self.repo, "origin/main")
        self.assertIsNotNone(age)
        self.assertLess(age, 1)


class TestTemplateTolerance(RepoCase):
    def _body(self, text):
        path = os.path.join(self.tmp, "body.md")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def test_synonym_case_emoji_numbering(self):
        self.write(".github/pull_request_template.md",
                   "## Summary\n\n## Test plan\n\n## Related issue\n")
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        body = self._body("## 📝 description\n\nstuff\n\n"
                          "## 2. TESTING\n\nran it\n\n"
                          "**Related Issues**\n\nFixes #1\n")
        _, data = self.check_json("--body-file", body)
        self.assertEqual(self.status_of(data, "template"), "PASS")

    def test_chinese_headings_match_english_template(self):
        self.write(".github/pull_request_template.md",
                   "## Summary\n\n## Test plan\n")
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        body = self._body("## 变更说明\n\nx\n\n## 测试报告\n\ny\n")
        _, data = self.check_json("--body-file", body)
        self.assertEqual(self.status_of(data, "template"), "PASS")

    def test_genuinely_missing_still_warns(self):
        self.write(".github/pull_request_template.md",
                   "## Summary\n\n## Screenshots\n")
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        body = self._body("## Summary\n\nno shots here\n")
        _, data = self.check_json("--body-file", body)
        self.assertEqual(self.status_of(data, "template"), "WARN")
        detail = [c for c in data["checks"]
                  if c["check"] == "template"][0]["detail"]
        self.assertIn("Screenshots", detail)

    def test_normalize_heading_units(self):
        n = C._normalize_heading
        self.assertEqual(n("🧪 How to test"), "test plan")
        self.assertEqual(n("1) Summary:"), "summary")
        self.assertEqual(n("Screenshots / Videos"), "screenshots")
        self.assertEqual(n("Custom Section"), "custom section")


if __name__ == "__main__":
    unittest.main()
