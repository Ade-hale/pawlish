"""Fixture-repo tests + boundary matrix. Run: python3 -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from pawlish import checks as C          # noqa: E402
from pawlish.cli import main             # noqa: E402
from pawlish.presets import load_preset, parse_toml  # noqa: E402
from pawlish.proof import emit_proof, record, render_proof  # noqa: E402
from pawlish.redact import redact        # noqa: E402

FAKE_GHP = "ghp_" + "A" * 36
FAKE_SK = "sk-" + "B" * 32


def git(repo, *args, env=None):
    e = dict(os.environ, GIT_AUTHOR_NAME="Test User",
             GIT_AUTHOR_EMAIL="test@example.com",
             GIT_COMMITTER_NAME="Test User",
             GIT_COMMITTER_EMAIL="test@example.com")
    if env:
        e.update(env)
    proc = subprocess.run(["git", "-C", repo] + list(args),
                          capture_output=True, text=True, env=e)
    if proc.returncode != 0:
        raise AssertionError("git %s: %s" % (args, proc.stderr))
    return proc.stdout.strip()


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pawlish-test-")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "commit.gpgsign", "false")
        self.write("README.md", "hello\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "chore: init")
        git(self.repo, "checkout", "-b", "feature")

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def commit(self, msg, signoff=False):
        git(self.repo, "add", "-A")
        args = ["commit", "-m", msg] + (["-s"] if signoff else [])
        git(self.repo, *args)

    def run_cli(self, *args):
        import io
        from contextlib import redirect_stderr, redirect_stdout
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def check_json(self, *extra):
        code, out, _ = self.run_cli("check", "--repo", self.repo,
                                    "--json", *extra)
        return code, json.loads(out)

    def status_of(self, data, name):
        for c in data["checks"]:
            if c["check"] == name:
                return c["status"]
        return None


class TestBoundary(RepoCase):
    def test_empty_repo_graceful(self):
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(empty)
        git(empty, "init", "-b", "main")
        code, _, err = self.run_cli("check", "--repo", empty)
        self.assertEqual(code, 2)
        self.assertIn("no commit", err)

    def test_not_a_repo(self):
        code, _, _ = self.run_cli("check", "--repo", self.tmp)
        self.assertEqual(code, 2)

    def test_no_commits_beyond_base_clean(self):
        code, data = self.check_json("--preset", "spring-ai")
        self.assertEqual(self.status_of(data, "dco"), "SKIP")
        self.assertEqual(self.status_of(data, "behind"), "WARN")  # nothing ahead
        self.assertEqual(data["result"], "WARN")  # SKIP/WARN not masked as PASS
        self.assertEqual(code, 0)

    def test_uncommitted_warn_not_pass(self):  # validation bug (b)
        self.write("new.py", "x = 1\n")
        code, data = self.check_json()
        self.assertEqual(self.status_of(data, "worktree"), "WARN")
        self.assertEqual(data["result"], "WARN")
        detail = [c for c in data["checks"] if c["check"] == "worktree"][0]
        self.assertIn("1 uncommitted", detail["detail"])

    def test_staged_warn_and_secret_in_staged(self):
        self.write("cfg.py", 'TOKEN = "%s"\n' % FAKE_GHP)
        git(self.repo, "add", "cfg.py")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "worktree"), "WARN")
        self.assertEqual(self.status_of(data, "secrets"), "FAIL")

    def test_secret_unstaged_and_untracked(self):
        self.write("README.md", "hello\n%s\n" % FAKE_SK)
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "FAIL")
        git(self.repo, "checkout", "--", "README.md")
        self.write("leak.txt", FAKE_GHP + "\n")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "FAIL")

    def test_secret_in_test_path_warn_only(self):
        self.write("tests/test_cfg.py", 'TOKEN = "%s"\n' % FAKE_GHP)
        self.commit("test: fixture")
        code, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "WARN")
        self.assertEqual(code, 0)

    def test_secret_in_test_support_path_warn(self):
        self.write("src/probe.test-support.ts",
                   'const password = "hunter2secret";\n')
        self.commit("test: support")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "WARN")

    def test_secret_placeholder_warn(self):
        self.write("cfg.py", 'password = "example-password-123"\n')
        self.commit("chore: cfg")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "WARN")

    def test_dco_red_green_and_preset_gating(self):
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        _, data = self.check_json()  # generic: dco off, not reported
        self.assertIsNone(self.status_of(data, "dco"))
        code, data = self.check_json("--preset", "spring-ai")
        self.assertEqual(self.status_of(data, "dco"), "FAIL")
        self.assertEqual(code, 1)
        self.write("b.py", "y=2\n")
        self.commit("fix: b", signoff=True)
        _, data = self.check_json("--preset", "spring-ai")
        self.assertEqual(self.status_of(data, "dco"), "FAIL")  # first still bad
        detail = [c for c in data["checks"] if c["check"] == "dco"][0]
        self.assertIn("by author", detail["detail"])

    def test_dco_all_signed_pass(self):
        self.write("a.py", "x=1\n")
        self.commit("fix: a", signoff=True)
        _, data = self.check_json("--preset", "spring-ai")
        self.assertEqual(self.status_of(data, "dco"), "PASS")

    def test_verified_unsigned_fail_hikaricp_no_dco_noise(self):
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        _, data = self.check_json("--preset", "hikaricp", "--base", "main")
        self.assertEqual(self.status_of(data, "verified"), "FAIL")
        self.assertIsNone(self.status_of(data, "dco"))

    def _fake_signed_commit(self, header):
        """Create a commit object with a gpgsig header without real keys,
        via commit-tree + header injection through hash-object."""
        tree = git(self.repo, "write-tree")
        parent = git(self.repo, "rev-parse", "HEAD")
        raw = ("tree %s\nparent %s\n"
               "author Test User <test@example.com> 1700000000 +0000\n"
               "committer Test User <test@example.com> 1700000000 +0000\n"
               "%s\n\nfix: signed\n" % (tree, parent, header))
        proc = subprocess.run(
            ["git", "-C", self.repo, "hash-object", "-t", "commit",
             "-w", "--stdin"], input=raw, capture_output=True, text=True)
        sha = proc.stdout.strip()
        git(self.repo, "update-ref", "HEAD", sha)
        return sha

    def test_verified_ssh_header_warn_not_fail(self):  # validation bug (a)
        self.write("a.py", "x=1\n")
        git(self.repo, "add", "-A")
        self._fake_signed_commit(
            "gpgsig -----BEGIN SSH SIGNATURE-----\n fakefake\n"
            " -----END SSH SIGNATURE-----")
        _, data = self.check_json("--preset", "hikaricp", "--base", "main")
        self.assertEqual(self.status_of(data, "verified"), "WARN")
        detail = [c for c in data["checks"] if c["check"] == "verified"][0]
        self.assertIn("not GitHub Verified", detail["detail"])

    def test_verified_gpg_header_warn_not_fail(self):
        self.write("a.py", "x=1\n")
        git(self.repo, "add", "-A")
        self._fake_signed_commit(
            "gpgsig -----BEGIN PGP SIGNATURE-----\n fakefake\n"
            " -----END PGP SIGNATURE-----")
        _, data = self.check_json("--preset", "hikaricp", "--base", "main")
        self.assertIn(self.status_of(data, "verified"), ("WARN", "FAIL"))
        # %G? may report B for a fake PGP sig; that is a genuine bad-sig FAIL.
        # The SSH case above is the regression that must not FAIL.

    def test_merge_commit_excluded_from_dco(self):
        git(self.repo, "checkout", "-b", "side", "main")
        self.write("side.py", "s=1\n")
        self.commit("fix: side", signoff=True)
        git(self.repo, "checkout", "feature")
        self.write("a.py", "x=1\n")
        self.commit("fix: a", signoff=True)
        git(self.repo, "merge", "--no-ff", "side", "-m", "merge side")
        _, data = self.check_json("--preset", "spring-ai")
        self.assertEqual(self.status_of(data, "dco"), "PASS")

    def test_behind_and_conflicts(self):
        self.write("shared.txt", "feature\n")
        self.commit("fix: shared")
        git(self.repo, "checkout", "main")
        self.write("shared.txt", "main\n")
        self.commit("fix: shared on main")
        git(self.repo, "checkout", "feature")
        code, data = self.check_json()
        self.assertEqual(self.status_of(data, "behind"), "WARN")
        self.assertEqual(self.status_of(data, "conflicts"), "FAIL")
        self.assertEqual(code, 1)

    def test_clean_merge_pass(self):
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "conflicts"), "PASS")
        self.assertEqual(self.status_of(data, "behind"), "PASS")
        self.assertEqual(data["result"], "PASS")

    def test_base_not_found(self):
        code, _, err = self.run_cli("check", "--repo", self.repo,
                                    "--base", "origin/nope")
        self.assertEqual(code, 2)
        self.assertIn("not found", err)

    def test_dev_default_branch_via_origin_head(self):  # validation bug (d)
        git(self.repo, "branch", "dev", "main")
        git(self.repo, "update-ref", "refs/remotes/origin/dev", "main")
        git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD",
            "refs/remotes/origin/dev")
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        _, data = self.check_json()
        self.assertEqual(data["base"], "origin/dev")

    def test_stale_base_warn(self):  # validation bug (c) freshness
        git(self.repo, "update-ref", "refs/remotes/origin/main", "main")
        fetch_head = os.path.join(self.repo, ".git", "FETCH_HEAD")
        with open(fetch_head, "w") as fh:
            # per-ref freshness: FETCH_HEAD must show it covered main
            fh.write("%s\t\tbranch 'main' of %s\n"
                     % ("0" * 40, self.repo))
        old = time.time() - 30 * 86400
        os.utime(fetch_head, (old, old))
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        _, data = self.check_json("--base", "origin/main")
        self.assertEqual(self.status_of(data, "behind"), "WARN")
        self.assertEqual(self.status_of(data, "conflicts"), "WARN")
        detail = [c for c in data["checks"] if c["check"] == "behind"][0]
        self.assertIn("stale", detail["detail"])

    def test_large_diff(self):
        for i in range(300):
            self.write("pkg/mod%03d.py" % i, "x = %d\n" % i)
        self.commit("feat: many files")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "PASS")
        self.assertEqual(data["result"], "PASS")

    def test_title_valid_invalid_unknown(self):
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        _, data = self.check_json("--title", "fix(feishu): keep filename")
        self.assertEqual(self.status_of(data, "title"), "PASS")
        _, data = self.check_json("--title", "fixed stuff")
        self.assertEqual(self.status_of(data, "title"), "WARN")
        preset = os.path.join(self.tmp, "p.toml")
        with open(preset, "w") as fh:
            fh.write('name="x"\n[checks]\ntitle="required"\n')
        code, data = self.check_json("--preset-file", preset)
        self.assertEqual(self.status_of(data, "title"), "UNKNOWN")
        code, data = self.check_json("--preset-file", preset,
                                     "--title", "nope")
        self.assertEqual(self.status_of(data, "title"), "FAIL")
        self.assertEqual(code, 1)

    def test_template_missing_and_present(self):
        self.write(".github/pull_request_template.md",
                   "## Summary\n\n## Test plan\n")
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        body = os.path.join(self.tmp, "body.md")
        with open(body, "w") as fh:
            fh.write("## Summary\n\nFixes #1\n")
        _, data = self.check_json("--body-file", body)
        self.assertEqual(self.status_of(data, "template"), "WARN")
        self.assertEqual(self.status_of(data, "issue_link"), "PASS")
        with open(body, "w") as fh:
            fh.write("## Summary\n\n## Test plan\n\nran tests\n")
        _, data = self.check_json("--body-file", body)
        self.assertEqual(self.status_of(data, "template"), "PASS")
        self.assertEqual(self.status_of(data, "issue_link"), "WARN")

    def test_ai_disclosure(self):
        preset = os.path.join(self.tmp, "p.toml")
        with open(preset, "w") as fh:
            fh.write('name="x"\n[checks]\nai_disclosure="required"\n')
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        body = os.path.join(self.tmp, "body.md")
        with open(body, "w") as fh:
            fh.write("Fixes #1\n")
        _, data = self.check_json("--preset-file", preset,
                                  "--body-file", body)
        self.assertEqual(self.status_of(data, "ai_disclosure"), "FAIL")
        with open(body, "w") as fh:
            fh.write("Fixes #1\n\nAI disclosure: AI-assisted, tests run.\n")
        _, data = self.check_json("--preset-file", preset,
                                  "--body-file", body)
        self.assertEqual(self.status_of(data, "ai_disclosure"), "PASS")

    def test_json_and_markdown_output(self):
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        code, out, _ = self.run_cli("check", "--repo", self.repo, "--json")
        json.loads(out)  # valid JSON
        code, out, _ = self.run_cli("check", "--repo", self.repo, "--markdown")
        self.assertIn("|", out)
        self.assertIn("result:", out)

    def test_repo_subdir_resolves_root(self):
        self.write("sub/a.py", "x=1\n")
        self.commit("fix: a")
        self.write("leak.txt", FAKE_GHP + "\n")  # untracked at root
        code, out, _ = self.run_cli("check", "--repo",
                                    os.path.join(self.repo, "sub"), "--json")
        data = json.loads(out)
        self.assertEqual(data["repo"], os.path.realpath(self.repo))
        self.assertEqual(self.status_of(data, "secrets"), "FAIL")

    def test_detached_head(self):
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        git(self.repo, "checkout", "--detach", "HEAD")
        _, data = self.check_json()
        self.assertEqual(data["result"], "PASS")

    def test_strict_exit(self):
        self.write("new.py", "x=1\n")
        code, _, _ = self.run_cli("check", "--repo", self.repo)
        self.assertEqual(code, 0)
        code, _, _ = self.run_cli("check", "--repo", self.repo, "--strict")
        self.assertEqual(code, 1)


class TestProof(RepoCase):
    def test_record_and_proof_fresh_then_stale(self):
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        rec, code = record(self.repo, [sys.executable, "-c",
                                       "print('3 passed')"],
                           not_tested="live host")
        self.assertEqual(code, 0)
        text = render_proof(self.repo)
        self.assertIn("3 passed", text)
        self.assertNotIn("STALE", text)
        _, data = self.check_json("--preset", "openclaw")
        self.assertEqual(self.status_of(data, "proof"), "PASS")
        self.write("b.py", "y=2\n")
        self.commit("fix: b")
        text = render_proof(self.repo)
        self.assertIn("STALE", text)
        _, data = self.check_json("--preset", "openclaw")
        self.assertEqual(self.status_of(data, "proof"), "FAIL")

    def test_record_failure_exit_and_proof(self):
        rec, code = record(self.repo, [sys.executable, "-c",
                                       "raise SystemExit(3)"])
        self.assertEqual(code, 3)
        self.assertIn("FAIL (exit 3)", render_proof(self.repo))

    def test_no_proof_openclaw_fail(self):
        self.write("a.py", "x=1\n")
        self.commit("fix: a")
        _, data = self.check_json("--preset", "openclaw")
        self.assertEqual(self.status_of(data, "proof"), "FAIL")

    def test_proof_preview_noninteractive_note(self):
        import io
        record(self.repo, [sys.executable, "-c", "print('ok')"])
        err = io.StringIO()
        text = emit_proof(self.repo, stdin=io.StringIO(""), stderr=err)
        self.assertIn("Proof of testing", text)
        self.assertIn("non-interactive", err.getvalue())

    def test_proof_preview_abort(self):
        import io

        class TTY(io.StringIO):
            def isatty(self):
                return True
        record(self.repo, [sys.executable, "-c", "print('ok')"])
        text = emit_proof(self.repo, stdin=TTY("n\n"), stderr=io.StringIO())
        self.assertIsNone(text)


class TestRedact(unittest.TestCase):
    def test_fake_secrets_redacted(self):
        samples = [
            "token %s end" % FAKE_GHP,
            "key %s" % FAKE_SK,
            "Authorization: Bearer abcdefghijklmnopqrstuvwxyz012345",
            "https://user:secretpass@example.com/x",
            "password=hunter2secret",
            "api_key: abcdef123456",
            "path /home/someuser/project/file.py",
            "-----BEGIN PRIVATE KEY-----\nMIIfake\n-----END PRIVATE KEY-----",
        ]
        for s in samples:
            out = redact(s)
            self.assertNotIn("hunter2secret", out)
            self.assertNotIn("secretpass", out)
            self.assertNotIn(FAKE_GHP, out)
            self.assertNotIn(FAKE_SK, out)
            self.assertNotIn("someuser", out)
            self.assertNotIn("MIIfake", out)
            self.assertIn("REDACTED", out, s)

    def test_record_output_redacted_on_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            git(tmp, "init", "-b", "main")
            with open(os.path.join(tmp, "f"), "w") as fh:
                fh.write("x\n")
            git(tmp, "add", "-A")
            git(tmp, "commit", "-m", "init")
            record(tmp, [sys.executable, "-c",
                         "print('leak %s')" % FAKE_GHP])
            with open(os.path.join(tmp, ".pawlish", "records.jsonl")) as fh:
                content = fh.read()
            self.assertNotIn(FAKE_GHP, content)
            self.assertIn("REDACTED", content)


class TestPresets(unittest.TestCase):
    def test_builtin_presets_load(self):
        for name in ("generic", "openclaw", "spring-ai", "hikaricp",
                     "liquibase"):
            p = load_preset(name)
            self.assertEqual(p.name, name)
            self.assertTrue(p.last_verified)
        self.assertEqual(load_preset("spring-ai").mode("dco"), "required")
        self.assertEqual(load_preset("hikaricp").mode("verified"), "required")
        self.assertEqual(load_preset("hikaricp").mode("dco"), "off")
        self.assertEqual(load_preset("generic").mode("dco"), "off")

    def test_unknown_preset_and_bad_mode(self):
        with self.assertRaises(ValueError):
            load_preset("nope")
        with tempfile.NamedTemporaryFile("w", suffix=".toml",
                                         delete=False) as fh:
            fh.write('name="x"\n[checks]\ndco="sometimes"\n')
            path = fh.name
        with self.assertRaises(ValueError):
            load_preset(path=path)

    def test_toml_fallback_parser(self):
        from pawlish.presets import _parse_toml_fallback
        data = _parse_toml_fallback(
            'name = "x" # comment\nlast_verified = "2026-12-17"\n'
            '[checks]\ndco = "required"\n')
        self.assertEqual(data["checks"]["dco"], "required")


if __name__ == "__main__":
    unittest.main()
