"""Sampling queue 2026-12-23: homu-ignore markers (rust template)
and lockfile scope (react #37191 root-lockfile no-op)."""
import os
import subprocess
import tempfile
import unittest

from pawlish import scopechecks as S
from pawlish.presets import Preset, load_preset

RUST = Preset({"name": "rust",
               "pr_body": {"homu_ignore": True, "severity": "warn"}},
              "test")
REACT = Preset({"name": "react",
                "path_rules": {"lockfile_scope": "warn"}}, "test")

YARN_BASE = 'lodash@^4.0.0:\n  version "4.17.21"\n'
YARN_COMPILER = 'basic-ftp@^5.0.5:\n  version "5.0.5"\n'


def lock(changed, base, new, preset=REACT):
    return S.check_lockfile_scope(preset, None, changed,
                                  contents={"base": base, "new": new})


class HomuIgnore(unittest.TestCase):
    def test_disclosure_inside_block_passes(self):
        body = ("Fix the parser.\n<!-- homu-ignore:start -->\n"
                "I used an LLM to draft this.\n"
                "<!-- homu-ignore:end -->\n")
        c = S.check_homu_ignore(RUST, body)
        self.assertEqual(c.status, "PASS", c.detail)

    def test_template_shape_passes(self):
        # The real rust template: whole instruction comment wrapped.
        body = ("<!-- homu-ignore:start -->\n<!--\nPlease read our "
                "[LLM policy] before opening a PR\n-->\n"
                "<!-- homu-ignore:end -->\nMy change.\n")
        self.assertEqual(S.check_homu_ignore(RUST, body).status,
                         "PASS")

    def test_disclosure_outside_block_warns(self):
        body = "Fix.\n\nLLM disclosure: generated with an LLM.\n"
        c = S.check_homu_ignore(RUST, body)
        self.assertEqual(c.status, "WARN")
        self.assertIn("permanent git history", c.detail)

    def test_no_disclosure_no_markers_passes(self):
        self.assertEqual(
            S.check_homu_ignore(RUST, "Plain human PR.").status,
            "PASS")

    def test_unclosed_start_warns(self):
        c = S.check_homu_ignore(
            RUST, "<!-- homu-ignore:start -->\nsecret notes\n")
        self.assertEqual(c.status, "WARN")
        self.assertIn("without a closing", c.detail)

    def test_orphan_end_warns(self):
        c = S.check_homu_ignore(RUST, "text\n<!-- homu-ignore:end -->")
        self.assertIn("without a preceding", c.detail)

    def test_nested_start_warns(self):
        body = ("<!-- homu-ignore:start -->\na\n"
                "<!-- homu-ignore:start -->\nb\n"
                "<!-- homu-ignore:end -->\n")
        self.assertIn("nested", S.check_homu_ignore(RUST, body).detail)

    def test_two_sequential_blocks_pass(self):
        body = ("<!-- homu-ignore:start -->\nused an LLM\n"
                "<!-- homu-ignore:end -->\nchange\n"
                "<!-- homu-ignore:start -->\nr? reviewer\n"
                "<!-- homu-ignore:end -->\n")
        self.assertEqual(S.check_homu_ignore(RUST, body).status,
                         "PASS")

    def test_bare_marker_warns(self):
        c = S.check_homu_ignore(
            RUST, "homu-ignore:start\nused an LLM\nhomu-ignore:end\n")
        self.assertIn("not inside an HTML comment", c.detail)

    def test_near_miss_marker_warns(self):
        c = S.check_homu_ignore(
            RUST, "<!-- homu-ignore:begin -->\nx\n"
                  "<!-- homu-ignore:end -->\n")
        self.assertIn("malformed marker", c.detail)

    def test_empty_block_warns(self):
        c = S.check_homu_ignore(
            RUST, "<!-- homu-ignore:start -->\n\n"
                  "<!-- homu-ignore:end -->\n")
        self.assertIn("empty homu-ignore block", c.detail)

    def test_marker_in_code_fence_ignored(self):
        body = ("Docs about markers:\n```\n"
                "<!-- homu-ignore:start -->\n```\n")
        self.assertEqual(S.check_homu_ignore(RUST, body).status,
                         "PASS")

    def test_no_body_unknown_and_unconfigured_skip(self):
        self.assertEqual(S.check_homu_ignore(RUST, None).status,
                         "UNKNOWN")
        plain = Preset({"name": "x"}, "test")
        self.assertEqual(S.check_homu_ignore(plain, "x").status,
                         "SKIP")

    def test_bad_preset_type_rejected(self):
        with self.assertRaises(ValueError):
            Preset({"name": "x", "pr_body": {"homu_ignore": "yes"}},
                   "test")

    def test_rust_preset_wired(self):
        self.assertTrue(load_preset("rust")
                        .section("pr_body")["homu_ignore"])


class LockfileScope(unittest.TestCase):
    def test_react_incident_root_lockfile_noop(self):
        base = {"yarn.lock": YARN_BASE,
                "compiler/yarn.lock": YARN_COMPILER}
        new = dict(base)
        new["yarn.lock"] = YARN_BASE + \
            'basic-ftp@^5.2.0:\n  version "5.2.0"\n'
        c = lock({"yarn.lock": "M"}, base, new)
        self.assertEqual(c.status, "WARN")
        self.assertIn("compiler/yarn.lock", c.detail)
        self.assertIn("no-op", c.detail)

    def test_fix_in_containing_lockfile_passes(self):
        base = {"yarn.lock": YARN_BASE,
                "compiler/yarn.lock": YARN_COMPILER}
        new = dict(base)
        new["compiler/yarn.lock"] = \
            'basic-ftp@^5.2.0:\n  version "5.2.0"\n'
        # version bump of an existing package: nothing introduced
        c = lock({"compiler/yarn.lock": "M"}, base, new)
        self.assertEqual(c.status, "PASS", c.detail)

    def test_new_dependency_with_manifest_passes(self):
        base = {"yarn.lock": YARN_BASE, "package.json": "{}"}
        new = {"yarn.lock": YARN_BASE +
               'left-pad@^1.0.0:\n  version "1.3.0"\n',
               "package.json": '{"dependencies": {"left-pad": "1"}}'}
        c = lock({"yarn.lock": "M", "package.json": "M"}, base, new)
        self.assertEqual(c.status, "PASS", c.detail)

    def test_hand_added_entry_without_manifest_warns(self):
        base = {"yarn.lock": YARN_BASE}
        new = {"yarn.lock": YARN_BASE +
               'left-pad@^1.0.0:\n  version "1.3.0"\n'}
        c = lock({"yarn.lock": "M"}, base, new)
        self.assertIn("hand-edited", c.detail)

    def test_similar_name_is_not_a_match(self):
        base = {"yarn.lock": YARN_BASE,
                "compiler/yarn.lock":
                    'basic-ftp-extra@^1.0.0:\n  version "1.0.0"\n',
                "package.json": "{}"}
        new = dict(base)
        new["yarn.lock"] = YARN_BASE + \
            'basic-ftp@^5.2.0:\n  version "5.2.0"\n'
        new["package.json"] = '{"dependencies": {"basic-ftp": "5"}}'
        c = lock({"yarn.lock": "M", "package.json": "M"}, base, new)
        self.assertEqual(c.status, "PASS", c.detail)

    def test_scoped_package(self):
        base = {"yarn.lock": YARN_BASE,
                "sub/yarn.lock":
                    '"@babel/core@^7.0.0":\n  version "7.0.0"\n'}
        new = dict(base)
        new["yarn.lock"] = YARN_BASE + \
            '"@babel/core@^7.1.0":\n  version "7.1.0"\n'
        c = lock({"yarn.lock": "M"}, base, new)
        self.assertIn("@babel/core", c.detail)
        self.assertIn("sub/yarn.lock", c.detail)

    def test_resolution_in_wrong_manifest_warns(self):
        base = {"yarn.lock": YARN_BASE, "package.json": "{}",
                "compiler/yarn.lock": YARN_COMPILER}
        new = dict(base)
        new["package.json"] = \
            '{"resolutions": {"basic-ftp": "5.2.0"}}'
        c = lock({"package.json": "M"}, base, new)
        self.assertEqual(c.status, "WARN")
        self.assertIn("compiler/yarn.lock", c.detail)

    def test_resolution_in_right_manifest_passes(self):
        base = {"compiler/yarn.lock": YARN_COMPILER,
                "compiler/package.json": "{}"}
        new = dict(base)
        new["compiler/package.json"] = \
            '{"resolutions": {"**/basic-ftp": "5.2.0"}}'
        c = lock({"compiler/package.json": "M"}, base, new)
        self.assertEqual(c.status, "PASS", c.detail)

    def test_package_lock_and_pnpm_formats(self):
        pl_base = '{"packages": {"node_modules/lodash": {}}}'
        pl_new = ('{"packages": {"node_modules/lodash": {},'
                  ' "node_modules/basic-ftp": {}}}')
        pnpm = "packages:\n  /basic-ftp@5.0.5:\n    resolution: {}\n"
        base = {"package-lock.json": pl_base,
                "sub/pnpm-lock.yaml": pnpm}
        new = {"package-lock.json": pl_new,
               "sub/pnpm-lock.yaml": pnpm}
        c = lock({"package-lock.json": "M"}, base, new)
        self.assertIn("sub/pnpm-lock.yaml", c.detail)

    def test_malformed_lockfile_reported_not_crash(self):
        base = {"package-lock.json": "{not json"}
        new = {"package-lock.json": "{}"}
        c = lock({"package-lock.json": "M"}, base, new)
        self.assertEqual(c.status, "WARN")
        self.assertIn("cannot parse", c.detail)

    def test_added_or_deleted_lockfile_skipped(self):
        c = lock({"yarn.lock": "A"}, {},
                 {"yarn.lock": YARN_COMPILER})
        self.assertEqual(c.status, "PASS", c.detail)
        c = lock({"yarn.lock": "D"}, {"yarn.lock": YARN_BASE}, {})
        self.assertEqual(c.status, "PASS", c.detail)

    def test_no_lockfile_changed_skips(self):
        c = lock({"src/a.js": "M"}, {}, {})
        self.assertEqual(c.status, "SKIP")

    def test_unconfigured_preset_skips(self):
        plain = Preset({"name": "x"}, "test")
        c = lock({"yarn.lock": "M"}, {}, {}, preset=plain)
        self.assertEqual(c.status, "SKIP")

    def test_bad_enum_rejected(self):
        with self.assertRaises(ValueError):
            Preset({"name": "x",
                    "path_rules": {"lockfile_scope": "required"}},
                   "test")

    def test_react_preset_wired(self):
        self.assertEqual(load_preset("react")
                         .section("path_rules")["lockfile_scope"],
                         "warn")

    def test_real_git_repo(self):
        with tempfile.TemporaryDirectory() as repo:
            def git(*args):
                subprocess.run(["git", "-C", repo] + list(args),
                               check=True, capture_output=True)
            git("init", "-q", "-b", "main")
            git("config", "user.email", "t@example.com")
            git("config", "user.name", "t")
            os.makedirs(os.path.join(repo, "compiler"))
            with open(os.path.join(repo, "yarn.lock"), "w") as fh:
                fh.write(YARN_BASE)
            with open(os.path.join(repo, "compiler/yarn.lock"),
                      "w") as fh:
                fh.write(YARN_COMPILER)
            git("add", "-A")
            git("commit", "-qm", "base")
            base = subprocess.run(
                ["git", "-C", repo, "rev-parse", "HEAD"],
                capture_output=True, text=True).stdout.strip()
            git("checkout", "-qb", "fix")
            with open(os.path.join(repo, "yarn.lock"), "a") as fh:
                fh.write('basic-ftp@^5.2.0:\n  version "5.2.0"\n')
            git("commit", "-qam", "wrong-scope fix")
            c = S.check_lockfile_scope(REACT, repo,
                                       {"yarn.lock": "M"},
                                       base, "fix")
            self.assertEqual(c.status, "WARN", c.detail)
            self.assertIn("compiler/yarn.lock", c.detail)

    def test_disabled_via_checks_off(self):
        preset = Preset({"name": "x",
                         "checks": {"homu_ignore": "off",
                                    "lockfile_scope": "off"},
                         "pr_body": {"homu_ignore": True},
                         "path_rules": {"lockfile_scope": "warn"}},
                        "test")
        self.assertEqual(S.check_homu_ignore(preset, "x").status,
                         "SKIP")
        c = lock({"yarn.lock": "M"}, {}, {}, preset=preset)
        self.assertEqual(c.status, "SKIP")

    def test_no_merge_base_unknown(self):
        c = S.check_lockfile_scope(REACT, "/nonexistent",
                                   {"yarn.lock": "M"})
        self.assertEqual(c.status, "UNKNOWN")

    def test_malformed_new_files_reported(self):
        base = {"package-lock.json": "{}", "package.json": "{}"}
        new = {"package-lock.json": "{bad", "package.json": "{bad"}
        c = lock({"package-lock.json": "M", "package.json": "M"},
                 base, new)
        self.assertEqual(c.detail.count("cannot parse"), 2)

    def test_resolution_for_absent_package_warns(self):
        base = {"yarn.lock": YARN_BASE, "package.json": "{}"}
        new = dict(base)
        new["package.json"] = \
            '{"overrides": {"@scope/pkg": "1.0.0"}}'
        c = lock({"package.json": "M"}, base, new)
        self.assertIn("in no lockfile at base", c.detail)

    def test_parser_edge_lines(self):
        yarn = ("# comment\n\nnot-an-entry\n"
                "lodash@^4:\n  version \"4\"\n")
        self.assertEqual(S.lockfile_packages("yarn.lock", yarn),
                         {"lodash"})
        pl = ('{"dependencies": {"a": {"dependencies":'
              ' {"b": {}}}}}')
        self.assertEqual(
            S.lockfile_packages("package-lock.json", pl),
            {"a", "b"})


if __name__ == "__main__":
    unittest.main()
