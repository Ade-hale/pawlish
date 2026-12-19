"""Schema v3: checklist first-N, author exemptions, conditional
sections, open-code-review preset. Backward compatible: old presets
without the new fields behave exactly as before."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from pawlish import checks as C                    # noqa: E402
from pawlish import messages as M                  # noqa: E402
from pawlish.presets import Preset, load_preset    # noqa: E402


def preset(data):
    return Preset(data, "test")


DJANGO_BODY = """#### Trac ticket number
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


class TestChecklistFirstN(unittest.TestCase):
    def test_django_first_five_green_rest_unchecked(self):
        result = M.check_body_semantics(load_preset("django"), DJANGO_BODY)
        self.assertEqual(result.status, "PASS", result.detail)

    def test_django_first_five_unchecked_fails(self):
        body = DJANGO_BODY.replace("- [x] commit format",
                                   "- [ ] commit format")
        result = M.check_body_semantics(load_preset("django"), body)
        self.assertEqual(result.status, "FAIL")
        self.assertIn("first 5", result.detail)

    def test_n_zero_disables_and_n_over_total(self):
        p = preset({"pr_body": {"checklist_required_first_n": 0,
                                "severity": "fail"}})
        self.assertEqual(M.check_body_semantics(
            p, "## Checklist\n- [ ] a\n").status, "PASS")
        p = preset({"pr_body": {"checklist_required_first_n": 5,
                                "checklist_section": "Checklist",
                                "severity": "fail"}})
        result = M.check_body_semantics(
            p, "## Checklist\n- [x] a\n- [x] b\n")
        self.assertEqual(result.status, "FAIL")
        self.assertIn("has 2 item", result.detail)

    def test_missing_checklist_section(self):
        p = preset({"pr_body": {"checklist_required_first_n": 2,
                                "checklist_section": "Checklist",
                                "severity": "fail"}})
        result = M.check_body_semantics(p, "## Summary\nhello\n")
        self.assertEqual(result.status, "FAIL")
        self.assertIn("missing", result.detail)

    def test_bad_n_rejected(self):
        for bad in (-1, "5", True):
            with self.assertRaises(ValueError):
                preset({"pr_body": {"checklist_required_first_n": bad}})


class TestConditionalSections(unittest.TestCase):
    def test_django_ai_used_without_description_fails(self):
        body = DJANGO_BODY.replace(
            "- [x] **No AI tools were used**",
            "- [ ] **No AI tools were used**").replace(
            "- [ ] If AI tools", "- [x] If AI tools")
        result = M.check_body_semantics(load_preset("django"), body)
        self.assertEqual(result.status, "FAIL")
        self.assertIn("word", result.detail)

    def test_django_ai_used_with_description_passes(self):
        body = DJANGO_BODY.replace(
            "- [x] **No AI tools were used**",
            "- [ ] **No AI tools were used**").replace(
            "- [ ] If AI tools", "- [x] If AI tools")
        body = body.replace(
            "#### Checklist",
            "Used a coding assistant for the first draft; reviewed "
            "every line myself.\n\n#### Checklist")
        result = M.check_body_semantics(load_preset("django"), body)
        self.assertEqual(result.status, "PASS", result.detail)

    def test_words_counted_per_section_not_whole_body(self):
        p = preset({
            "pr_body": {"severity": "fail"},
            "conditional_sections": [{
                "when_section": "AI", "when_checked_contains": "used AI",
                "require_section": "AI", "min_words": 5}]})
        body = ("## Summary\n" + "many words here to dilute the count "
                "across the whole body text\n\n"
                "## AI\n- [x] used AI\nshort\n")
        self.assertEqual(M.check_body_semantics(p, body).status, "FAIL")
        body = body.replace("- [x] used AI", "- [ ] used AI")
        self.assertEqual(M.check_body_semantics(p, body).status, "PASS")

    def test_trigger_section_absent_no_crash(self):
        p = preset({
            "pr_body": {"severity": "fail"},
            "conditional_sections": [{
                "when_section": "Nope", "require_section": "Also nope",
                "min_words": 5}]})
        self.assertEqual(M.check_body_semantics(p, "## Summary\nx\n").status,
                         "PASS")

    def test_bad_conditional_rejected(self):
        with self.assertRaises(ValueError):
            preset({"conditional_sections": [{"when_section": "AI"}]})
        with self.assertRaises(ValueError):
            preset({"conditional_sections": [{
                "when_section": "AI", "require_section": "AI",
                "min_words": -1}]})


def commit(author, email, body):
    return {"sha": "a" * 40, "author": author, "email": email,
            "sig": "N", "body": body}


class TestAuthorExemptions(unittest.TestCase):
    EXEMPT = [{"checks": ["dco"], "names": ["*[bot]"],
               "domains": ["example.com"],
               "subject_prefixes": ["deps:"],
               "body_contains": ["Backport-PR-URL:"]}]

    def test_bot_exempt_human_not(self):
        bot = commit("dependabot[bot]", "bot@github.com", "deps: bump x")
        human = commit("Real Person", "real@other.org", "lib: fix thing")
        result = C.check_dco([bot], "required", self.EXEMPT)
        self.assertEqual(result.status, "PASS")
        result = C.check_dco([bot, human], "required", self.EXEMPT)
        self.assertEqual(result.status, "FAIL")
        self.assertIn("1 of 1", result.detail)

    def test_domain_subject_and_backport(self):
        for c in (commit("A", "a@example.com", "lib: x"),
                  commit("B", "b@other.org", "deps: update v8"),
                  commit("C", "c@other.org",
                         "lib: backport\n\nBackport-PR-URL: https://x/1")):
            self.assertEqual(
                C.check_dco([c], "required", self.EXEMPT).status, "PASS", c)

    def test_no_exemptions_old_behaviour(self):
        bot = commit("dependabot[bot]", "bot@github.com", "deps: bump")
        self.assertEqual(C.check_dco([bot], "required").status, "FAIL")

    def test_node_preset_exemptions_loaded(self):
        node = load_preset("node")
        entries = node.table_array("author_exemptions")
        self.assertEqual(len(entries), 1)
        bot = commit("github-actions[bot]", "ga@github.com", "deps: bump")
        self.assertEqual(
            C.check_dco([bot], "required", entries).status, "PASS")

    def test_bad_exemption_rejected(self):
        with self.assertRaises(ValueError):
            preset({"author_exemptions": [{"checks": ["nope"]}]})
        with self.assertRaises(ValueError):
            preset({"author_exemptions": [{"checks": ["dco"],
                                           "names": "bot"}]})


class TestOpenCodeReviewPreset(unittest.TestCase):
    def test_loads_clean(self):
        p = load_preset("open-code-review")
        self.assertEqual(p.warnings, [])
        self.assertEqual(p.last_verified, "2026-12-19")

    def test_skip_ci_marker_flagged(self):
        from pawlish.messages import _message_issues
        p = load_preset("open-code-review")
        cfg = dict(p.section("commits"))
        issues = _message_issues(
            "feat(viewer): add search [skip ci]", cfg, {})
        self.assertTrue(any("skip-ci" in i for i in issues), issues)
        issues = _message_issues(
            "feat(viewer): add session search", cfg, {})
        self.assertEqual(issues, [])

    def test_body_template_sections(self):
        body = ("## Description\nAdds search.\n\n## Type of Change\n"
                "- [ ] Bug fix\n- [x] New feature\n\n"
                "## How Has This Been Tested?\nmake test\n\n"
                "## Checklist\n- [x] signed the CLA\n\n"
                "## Related Issues\ncloses #1\n")
        result = M.check_body_semantics(load_preset("open-code-review"),
                                        body)
        self.assertEqual(result.status, "PASS", result.detail)
        result = M.check_body_semantics(load_preset("open-code-review"),
                                        "## Description\nx\n")
        self.assertEqual(result.status, "WARN")
        self.assertIn("missing required section", result.detail)


if __name__ == "__main__":
    unittest.main()
