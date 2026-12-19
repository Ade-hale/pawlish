"""M3+M4 schema-v2 tests: grammar engine, AI polarity, body semantics,
target branch, changelog forms, file obligations, preset robustness.
Boundary matrix is enumerated in the class docstrings / test names."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from pawlish import filechecks as F        # noqa: E402
from pawlish import messages as M          # noqa: E402
from pawlish.cli import main               # noqa: E402
from pawlish.presets import (Preset, _parse_toml_fallback,  # noqa: E402
                              load_preset, parse_toml)
from pawlish.proof import record           # noqa: E402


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


def preset(toml):
    return Preset(parse_toml(toml), "test")


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pawlish-m34-")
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

    def commit(self, msg):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", msg)

    def run_cli(self, *args):
        import io
        from contextlib import redirect_stderr, redirect_stdout
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def check_json(self, preset_toml, *extra):
        path = os.path.join(self.tmp, "preset.toml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(preset_toml)
        code, out, err = self.run_cli(
            "check", "--repo", self.repo, "--json",
            "--preset-file", path, *extra)
        return code, json.loads(out), err

    @staticmethod
    def status_of(data, name):
        for c in data["checks"]:
            if c["check"] == name:
                return c["status"]
        return None


class TestGrammar(unittest.TestCase):
    """Every grammar: legal + illegal subject."""

    def ok(self, subject, cfg, paths=None):
        self.assertEqual(M.validate_subject(subject, cfg, paths), [],
                         subject)

    def bad(self, subject, cfg, paths=None):
        self.assertTrue(M.validate_subject(subject, cfg, paths), subject)

    def test_all_grammars(self):
        self.ok("anything at all", {"grammar": "free"})
        self.ok("feat(api): add x", {"grammar": "conventional"})
        self.bad("added x", {"grammar": "conventional"})
        self.bad("feat: add x", {"grammar": "conventional_scoped"})
        self.ok("feat(api): add x", {"grammar": "conventional_scoped"})
        self.bad("bogus(api): add x",
                 {"grammar": "conventional", "types": ["feat"]})
        self.bad("feat(nope): add x",
                 {"grammar": "conventional", "scopes": ["api"]})
        self.ok("net/http: fix leak", {"grammar": "package_prefix"})
        self.bad("fix: leak", {"grammar": "package_prefix"})
        self.ok("tsdb: compact", {"grammar": "area_prefix"})
        self.ok("compiler: fix", {"grammar": "subsystem_prefix"})
        self.ok("api: change", {"grammar": "scoped"})
        self.ok("gh-123: fix", {"grammar": "gh_issue"})
        self.ok("[3.12] gh-123: fix", {"grammar": "gh_issue"})
        self.bad("fix gh-123", {"grammar": "gh_issue"})
        self.ok("KAFKA-123: fix", {"grammar": "jira_prefix"})
        self.ok("MINOR: cleanup",
                {"grammar": "jira_prefix", "types": ["minor"]})
        self.bad("fix stuff", {"grammar": "jira_prefix"})
        self.ok("[compiler] fix", {"grammar": "bracket_tag"})
        self.bad("compiler fix", {"grammar": "bracket_tag"})
        self.ok("Fix the leak", {"grammar": "imperative_no_prefix"})
        self.bad("fix: leak", {"grammar": "imperative_no_prefix"})
        self.ok("Fixed #1 -- done.",
                {"grammar": "regex", "regex": r"^Fixed #\d+ -- .+\.$"})
        self.bad("Fixed #1 done",
                 {"grammar": "regex", "regex": r"^Fixed #\d+ -- .+\.$"})

    def test_common_rules(self):
        self.bad("x" * 80, {"grammar": "free", "max_length": 72})
        self.bad("Feat: x", {"grammar": "free", "subject_lowercase": True})
        self.bad("fix thing.", {"grammar": "free",
                                "no_trailing_period": True})
        self.bad("feat: x", {"grammar": "free",
                             "forbidden_prefixes": ["feat:"]})
        # scope must match changed paths (monorepo)
        cfg = {"grammar": "conventional_scoped",
               "scope_must_match_changed_paths": True}
        self.ok("feat(core): x", cfg, ["libs/core/a.py"])
        self.bad("feat(core): x", cfg, ["libs/other/a.py"])
        self.ok("feat(core): x", cfg, [])  # no paths: cannot judge


class TestCommitMessage(RepoCase):
    def test_per_commit_and_trailers(self):
        self.write("a.py", "x=1\n")
        self.commit("feat(core): add a\n\nBody.\n\nSigned-off-by: Test "
                    "User <test@example.com>")
        p = preset('[title]\ngrammar="conventional_scoped"\n'
                   '[legal]\nmode="dco"\nrequired_trailers=["Signed-off-by"]')
        from pawlish.gitutil import git_out
        mb = git_out(self.repo, "merge-base", "main", "feature").strip()
        self.assertEqual(M.check_commit_message(
            self.repo, mb, "feature", p).status, "PASS")
        self.write("b.py", "y=2\n")
        self.commit("random subject\n\nCo-Authored-By: Claude <c@x>")
        p2 = preset('[commits]\ngrammar="conventional"\n'
                    'forbidden_trailers=["Co-Authored-By"]\n'
                    'severity="fail"')
        result = M.check_commit_message(self.repo, mb, "feature", p2)
        self.assertEqual(result.status, "FAIL")
        self.assertIn("forbidden trailer", result.detail)

    def test_merge_fixup_patterns_wrap(self):
        self.write("a.py", "x=1\n")
        self.commit("fixup! feat: x")
        p = preset('[commits]\nforbidden_patterns=["closing-keyword",'
                   '"mention"]\nbody_wrap=20')
        from pawlish.gitutil import git_out
        mb = git_out(self.repo, "merge-base", "main", "feature").strip()
        result = M.check_commit_message(self.repo, mb, "feature", p)
        self.assertIn("fixup", result.detail)
        # merge commit
        git(self.repo, "checkout", "main")
        self.write("m.py", "m=1\n")
        self.commit("main work")
        git(self.repo, "checkout", "feature")
        git(self.repo, "merge", "--no-ff", "main", "-m", "merge main")
        p2 = preset('[commits]\nmerge_commits="fail"')
        result = M.check_commit_message(self.repo, mb, "feature", p2)
        self.assertEqual(result.status, "FAIL")
        self.assertIn("merge commit", result.detail)

    def test_final_message_source_go_style(self):
        self.write("a.go", "package a\n")
        self.commit("whatever local message")
        p = preset('[title]\ngrammar="package_prefix"\n'
                   '[commits]\nfinal_message_source="pr_title_body"\n'
                   'body_wrap=72')
        from pawlish.gitutil import git_out
        mb = git_out(self.repo, "merge-base", "main", "feature").strip()
        good = M.check_commit_message(
            self.repo, mb, "feature", p, title="net/http: fix leak",
            body="Fixes #123\n")
        self.assertEqual(good.status, "PASS")
        bad = M.check_commit_message(
            self.repo, mb, "feature", p, title="fix: leak", body="")
        self.assertNotEqual(bad.status, "PASS")
        unknown = M.check_commit_message(self.repo, mb, "feature", p)
        self.assertEqual(unknown.status, "UNKNOWN")

    def test_no_commits_skip(self):
        p = preset('[commits]\ngrammar="conventional"')
        from pawlish.gitutil import git_out
        mb = git_out(self.repo, "merge-base", "main", "feature").strip()
        self.assertEqual(M.check_commit_message(
            self.repo, mb, "feature", p).status, "SKIP")


class TestAiPolarity(unittest.TestCase):
    COMMITS = [{"body": "feat: x\n\nCo-Authored-By: Claude <c@x>"}]
    HUMAN = [{"body": "feat: x"}]

    def test_forbidden_trailer_reverse_polarity(self):
        p = preset('[ai]\nmode="forbidden_trailer"\nseverity="fail"')
        self.assertEqual(M.check_ai_policy(
            p, "no disclosure here", self.COMMITS).status, "FAIL")
        # no disclosure is NOT an issue in reverse-polarity repos
        self.assertEqual(M.check_ai_policy(
            p, "plain body", self.HUMAN).status, "PASS")

    def test_none_unknown_and_optional_silent(self):
        for mode in ("none_unknown", "optional"):
            p = preset('[ai]\nmode="%s"' % mode)
            self.assertEqual(M.check_ai_policy(
                p, "", self.COMMITS).status, "SKIP")

    def test_required_modes(self):
        p = preset('[ai]\nmode="required_section"\n'
                   'section_name="Agent details"\nseverity="fail"')
        self.assertEqual(M.check_ai_policy(
            p, "## Agent details\nUsed AI, reviewed.", self.HUMAN).status,
            "PASS")
        self.assertEqual(M.check_ai_policy(
            p, "nothing", self.HUMAN).status, "FAIL")
        p = preset('[ai]\nmode="required_trailer"')
        self.assertEqual(M.check_ai_policy(
            p, "", self.COMMITS).status, "PASS")
        # human-only: warn at most, never fail
        self.assertEqual(M.check_ai_policy(
            p, "", self.HUMAN).status, "WARN")
        self.assertNotEqual(M.check_ai_policy(
            p, "AI disclosure: used AI", self.HUMAN).status, "PASS")
        p = preset('[ai]\nmode="should_disclose"')
        self.assertEqual(M.check_ai_policy(
            p, "", self.HUMAN).status, "WARN")
        p = preset('[ai]\nmode="human_accountability"')
        self.assertEqual(M.check_ai_policy(
            p, "I reviewed every line.", self.HUMAN).status, "PASS")


class TestBodySemantics(unittest.TestCase):
    BODY = """## Type of change
- [x] Bug fix
- [ ] Feature

## Checklist
- [x] Tests added
- [ ] Docs updated

/kind bug
Risk Level: Low
Some substantive description words here for the change.
"""

    def test_exactly_one_and_checklist(self):
        p = preset('[pr_body]\nchecklist_must_check=true\n'
                   'exactly_one_groups=["Type of change"]\n'
                   'required_commands=["/kind"]\n'
                   'command_values_kind=["bug","feature"]\n'
                   'field_enums_risk_level=["Low","High"]\n'
                   'severity="fail"')
        result = M.check_body_semantics(p, self.BODY)
        self.assertEqual(result.status, "FAIL")  # docs unchecked
        self.assertIn("Docs updated", result.detail)
        good = self.BODY.replace("- [ ] Docs", "- [x] Docs")
        self.assertEqual(M.check_body_semantics(p, good).status, "PASS")
        multi = good.replace("- [ ] Feature", "- [x] Feature")
        self.assertIn("exactly one",
                      M.check_body_semantics(p, multi).detail)
        zero = good.replace("- [x] Bug fix", "- [ ] Bug fix")
        self.assertIn("exactly one",
                      M.check_body_semantics(p, zero).detail)
        bad_kind = good.replace("/kind bug", "/kind bogus")
        self.assertIn("not in", M.check_body_semantics(p, bad_kind).detail)
        bad_enum = good.replace("Risk Level: Low", "Risk Level: Extreme")
        self.assertIn("enum field",
                      M.check_body_semantics(p, bad_enum).detail)

    def test_placeholders_forbidden_min_words_empty(self):
        p = preset('[pr_body]\nplaceholders=["[REPLACE ME]"]\n'
                   'forbidden_sections=["Summary"]\n'
                   'min_description_words=10')
        result = M.check_body_semantics(
            p, "## Summary\n[REPLACE ME]\n")
        self.assertIn("placeholder", result.detail)
        self.assertIn("forbidden section", result.detail)
        self.assertIn("words", result.detail)
        self.assertEqual(M.check_body_semantics(p, None).status,
                         "UNKNOWN")
        self.assertNotEqual(M.check_body_semantics(p, "").status, "PASS")


class TestTargetBranch(unittest.TestCase):
    def test_target_and_routing(self):
        p = preset('[branch]\ntarget="main"\nseverity="fail"\n'
                   '[branch_routing]\nfeat="minor"')
        self.assertEqual(M.check_target_branch(p, "origin/main").status,
                         "PASS")
        self.assertEqual(M.check_target_branch(p, "origin/dev").status,
                         "FAIL")
        self.assertEqual(M.check_target_branch(
            p, "origin/minor", title="feat: x").status, "PASS")
        self.assertEqual(M.check_target_branch(
            p, "origin/main", title="feat: x").status, "FAIL")
        p2 = preset('[[branch_routing_rules]]\nwhen_globs=["src/api/**"]\n'
                    'target="minor"\n[branch]\ntarget="main"\nseverity="fail"')
        self.assertEqual(M.check_target_branch(
            p2, "main", changed_paths=["src/api/x.py"]).status, "FAIL")
        self.assertEqual(M.check_target_branch(
            p2, "minor", changed_paths=["src/api/x.py"]).status, "PASS")


class TestChangelog(RepoCase):
    def test_fenced_block_none_and_types(self):
        p = preset('[pr_body]\nrelease_note="fenced_block"\n'
                   'release_note_types=["FEATURE","BUGFIX"]\n'
                   'severity="fail"')
        ok = "```release-note\nNONE\n```"
        self.assertEqual(M.check_changelog(
            p, self.repo, {}, body=ok).status, "PASS")
        ok2 = "```release-note\n[FEATURE] Added thing.\n```"
        self.assertEqual(M.check_changelog(
            p, self.repo, {}, body=ok2).status, "PASS")
        bad = "```release-note\nAdded thing without type.\n```"
        self.assertEqual(M.check_changelog(
            p, self.repo, {}, body=bad).status, "FAIL")
        self.assertEqual(M.check_changelog(
            p, self.repo, {}, body="nothing").status, "FAIL")
        direct = M.check_changelog(p, self.repo,
                                   {"CHANGELOG.md": "M"}, body=ok)
        self.assertIn("direct edit", direct.detail)

    def test_fragment_pattern_issue_match(self):
        p = preset('[pr_body]\nrelease_note="fragment"\n'
                   '[[fragments]]\ndir="Misc/NEWS.d/next"\n'
                   "pattern='^Library/(\\d+)\\.rst$'\n"
                   'issue_must_match=true')
        good = {"Misc/NEWS.d/next/Library/123.rst": "A"}
        self.assertEqual(M.check_changelog(
            p, self.repo, good, title="gh-123: fix").status, "PASS")
        mismatch = M.check_changelog(
            p, self.repo, good, title="gh-999: fix")
        self.assertIn("names issue", mismatch.detail)
        missing = M.check_changelog(p, self.repo, {"a.py": "M"})
        self.assertIn("no changelog fragment", missing.detail)

    def test_bot_generated_never_missing(self):
        p = preset('[pr_body]\nrelease_note="bot_generated_do_not_write"')
        self.assertEqual(M.check_changelog(
            p, self.repo, {"a.py": "M"}, body="").status, "PASS")
        edited = M.check_changelog(
            p, self.repo, {"CHANGELOG.md": "M"}, body="")
        self.assertIn("direct edit", edited.detail)

    def test_changeset_and_label_modes(self):
        p = preset('[pr_body]\nrelease_note="changeset"')
        self.assertEqual(M.check_changelog(
            p, self.repo, {".changeset/abc.md": "A"}).status, "PASS")
        self.assertNotEqual(M.check_changelog(
            p, self.repo, {".changeset/README.md": "M"}).status, "PASS")
        p = preset('[pr_body]\nrelease_note="label"\n'
                   'release_note_labels_one_of=["release notes: *",'
                   '"topic: not user facing"]')
        self.assertEqual(M.check_changelog(
            p, self.repo, {}, labels=None).status, "UNKNOWN")
        self.assertEqual(M.check_changelog(
            p, self.repo, {},
            labels=["release notes: core"]).status, "PASS")
        self.assertNotEqual(M.check_changelog(
            p, self.repo, {}, labels=["bug"]).status, "PASS")

    def test_section_mode(self):
        p = preset('[pr_body]\nrelease_note="section"')
        self.assertEqual(M.check_changelog(
            p, self.repo, {},
            body="## Release notes\nAdded a thing.").status, "PASS")
        self.assertNotEqual(M.check_changelog(
            p, self.repo, {}, body="## Summary\nx").status, "PASS")


class TestFileObligations(RepoCase):
    def test_companion_and_body_link_exemption(self):
        p = preset('[[companion]]\nlabel="goldens"\n'
                   'when_globs=["src/api/**"]\n'
                   'require_globs=["tests/goldens/**"]\n'
                   'require_body_link="goldens"')
        self.assertNotEqual(F.check_companion(
            p, {"src/api/x.py": "M"}, body="").status, "PASS")
        self.assertEqual(F.check_companion(
            p, {"src/api/x.py": "M",
                "tests/goldens/x.txt": "M"}).status, "PASS")
        self.assertEqual(F.check_companion(
            p, {"src/api/x.py": "M"},
            body="see goldens update PR").status, "PASS")
        self.assertEqual(F.check_companion(
            p, {"docs/x.md": "M"}).status, "PASS")

    def test_generated_pairs(self):
        p = preset('[[generated]]\nsource_globs=["src/modular_*.py"]\n'
                   'generated_globs=["src/modeling_*.py"]\n'
                   'regen_command="make fix"')
        self.assertIn("generated output",
                      F.check_generated(p, {"src/modular_a.py": "M"}).detail)
        self.assertIn("edited directly",
                      F.check_generated(p, {"src/modeling_a.py": "M"}).detail)
        self.assertEqual(F.check_generated(
            p, {"src/modular_a.py": "M",
                "src/modeling_a.py": "M"}).status, "PASS")

    def test_path_rules_lockfile_test_pairing(self):
        p = preset('[path_rules]\nforbidden_paths=["CHANGELOG.md"]\n'
                   'frozen_paths=["api/go1*.txt"]\n'
                   'lockfile_pairs=[["go.mod","go.sum"]]\n'
                   'test_pairing="warn"')
        result = F.check_path_rules(
            p, {"CHANGELOG.md": "M", "api/go1.txt": "M",
                "go.mod": "M", "src/a.py": "M"})
        for needle in ("forbidden", "frozen", "lockfile", "no test"):
            self.assertIn(needle, result.detail)
        self.assertEqual(F.check_path_rules(
            p, {"src/a.py": "M", "tests/test_a.py": "M",
                "go.mod": "M", "go.sum": "M"}).status, "PASS")

    def test_license_header_new_files_only(self):
        self.write("src/new.go", "package a\n")
        self.write("src/ok.go",
                   "// Copyright 2026 The Example Authors\npackage a\n")
        self.write("src/old.go", "package a\n")
        p = preset('[legal]\nlicense_header="warn"\n'
                   'license_header_extensions=[".go"]\n'
                   'license_header_template="Copyright {year} The '
                   'Example Authors"')
        changed = {"src/new.go": "A", "src/ok.go": "A",
                   "src/old.go": "M"}
        result = F.check_license_header(p, self.repo, changed)
        self.assertIn("src/new.go", result.detail)
        self.assertNotIn("src/old.go", result.detail)
        self.assertEqual(F.check_license_header(
            p, self.repo, {"src/ok.go": "A"}).status, "PASS")

    def test_command_coverage_never_executes(self):
        marker = os.path.join(self.tmp, "pwned")
        p = preset('[[commands]]\nname="evil"\n'
                   'command="touch %s"' % marker)
        self.write("a.py", "x=1\n")
        self.commit("feat: a")
        result = F.check_command_coverage(p, self.repo, "feature",
                                          {"a.py": "A"})
        self.assertNotEqual(result.status, "PASS")
        self.assertFalse(os.path.exists(marker),
                         "preset command must never be executed")
        record(self.repo, ["python3", "-c", "pass"], label="unit")
        p2 = preset('[[commands]]\nname="unit"\n'
                    'command="python3 -c pass"')
        # label match counts; command string differs but label binds it
        self.assertEqual(F.check_command_coverage(
            p2, self.repo, "feature", {"a.py": "A"}).status, "PASS")
        self.write("b.py", "y=2\n")
        self.commit("feat: b")  # HEAD moves -> stale
        self.assertIn("stale", F.check_command_coverage(
            p2, self.repo, "feature", {"b.py": "A"}).detail)

    def test_size_trivial_stack(self):
        self.write("a.py", "\n".join("x%d=1" % i for i in range(30)))
        self.commit("feat: a")
        from pawlish.gitutil import git_out
        mb = git_out(self.repo, "merge-base", "main", "feature").strip()
        p = preset('[process]\nsize_warn_lines=10\nstack_max=0\n'
                   'trivial_pr="discouraged"\ntrivial_max_lines=5')
        result = F.check_pr_size(p, self.repo, mb, "feature",
                                 {"a.py": "A"}, commit_count=1)
        self.assertIn("changed lines", result.detail)
        self.assertIn("stack", result.detail)

    def test_media_and_breaking(self):
        p = preset('[pr_body]\nscreenshots_when_globs=["ui/**"]\n'
                   'screenshot_variants=["light","dark"]\n'
                   'api_globs=["src/api/**"]\n'
                   'breaking_section_required_when_api_changed=true')
        changed = {"ui/a.tsx": "M", "src/api/x.py": "M"}
        self.assertNotEqual(F.check_media_evidence(
            p, changed, "no pics").status, "PASS")
        good = "light ![a](x.png) dark ![b](y.png)"
        self.assertEqual(F.check_media_evidence(
            p, changed, good).status, "PASS")
        self.assertNotEqual(F.check_breaking_change(
            p, changed, "feat!: x", "", []).status, "PASS")
        self.assertEqual(F.check_breaking_change(
            p, changed, "feat!: x", "## Breaking changes\nRemoved y.",
            []).status, "PASS")


class TestPresetRobustness(RepoCase):
    def test_fallback_parser_matches_tomllib_on_builtins(self):
        from pawlish.presets import builtin_names
        for name in builtin_names():
            path = os.path.join(ROOT, "src", "pawlish", "preset_data",
                                name + ".toml")
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            self.assertEqual(_parse_toml_fallback(text), parse_toml(text),
                             name)
            p = Preset(parse_toml(text), path)
            self.assertEqual(p.warnings, [], (name, p.warnings))

    def test_unknown_field_warns_bad_enum_errors(self):
        p = preset('name="x"\nbogus_field=1\n[title]\ngrammar="free"\n'
                   'bogus=2')
        self.assertTrue(any("bogus" in w for w in p.warnings))
        with self.assertRaises(ValueError):
            preset('[title]\ngrammar="klingon"')
        with self.assertRaises(ValueError):
            preset('[ai]\nmode="sometimes"')
        with self.assertRaises(ValueError):
            preset('[checks]\ndco="sometimes"')
        # CLI: bad preset is exit 2 with a message, not a traceback
        self.write("a.py", "x=1\n")
        self.commit("feat: a")
        code, _, err = self.check_json('[title]\ngrammar="klingon"') \
            if False else (None, None, None)
        path = os.path.join(self.tmp, "bad.toml")
        with open(path, "w") as fh:
            fh.write('[title]\ngrammar="klingon"\n')
        code, out, err = self.run_cli(
            "check", "--repo", self.repo, "--preset-file", path)
        self.assertEqual(code, 2)
        self.assertIn("klingon", err)
        self.assertNotIn("Traceback", err)

    def test_old_preset_compat_and_generic_silence(self):
        self.write("a.py", "x=1\n")
        self.commit("random message with no policy")
        _, data, _ = self.check_json(
            'name="old"\n[checks]\ndco="off"\nsecrets="required"\n')
        names = [c["check"] for c in data["checks"]]
        for new in ("commit_message", "changelog", "companion",
                    "body_semantics", "target_branch"):
            self.assertNotIn(new, names)
        # generic built-in: no v2 noise at all
        code, out, _ = self.run_cli("check", "--repo", self.repo,
                                    "--json")
        data = json.loads(out)
        names = [c["check"] for c in data["checks"]]
        for new in ("commit_message", "changelog", "companion",
                    "generated", "license_header", "pr_size"):
            self.assertNotIn(new, names)

    def test_builtin_kubernetes_go_end_to_end(self):
        # kubernetes-style: /kind + release-note block + CLA reminder
        self.write("pkg/a.go",
                   "// Copyright 2026 The Kubernetes Authors\npackage a\n")
        self.commit("Add feature a")
        body = os.path.join(self.tmp, "body.md")
        with open(body, "w") as fh:
            fh.write("## What type of PR is this?\n/kind feature\n\n"
                     "## What this PR does\nAdds a.\n\n"
                     "## Which issue(s) this PR is related to\nFixes #1\n\n"
                     "## Special notes for your reviewer\nNone.\n\n"
                     "## Does this PR introduce a user-facing change?\n"
                     "```release-note\nAdded feature a.\n```\n\n"
                     "## AI usage disclosure\nYES, assisted; human "
                     "reviewed every line.\n")
        code, out, _ = self.run_cli(
            "check", "--repo", self.repo, "--json",
            "--preset", "kubernetes",
            "--base", "main", "--body-file", body,
            "--title", "Add feature a")
        data = json.loads(out)
        self.assertEqual(self.status_of(data, "changelog"), "PASS")
        self.assertEqual(self.status_of(data, "body_semantics"), "PASS")
        self.assertEqual(self.status_of(data, "cla"), "WARN")
        # go-style: forbidden trailer is the AI gate
        self.write("b.go", "// Copyright 2026 The Go Authors\npackage b\n")
        self.commit("net/http: fix leak\n\n"
                    "Co-Authored-By: Claude <c@x>")
        code, out, _ = self.run_cli(
            "check", "--repo", self.repo, "--json",
            "--preset", "go",
            "--base", "main", "--title", "net/http: fix leak",
            "--body-file", body)
        data = json.loads(out)
        self.assertEqual(self.status_of(data, "ai_disclosure"), "FAIL")


if __name__ == "__main__":
    unittest.main()
