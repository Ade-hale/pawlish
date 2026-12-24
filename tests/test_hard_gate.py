"""Hard gate phase 1 (2026-12-24): declaration checks FAIL, mock
shape shadow WARN. Fixtures replay the historical shapes that
motivated it: openclaw #229990 proof spec / edited review / compat
decision, memos #6866 patch narrowing dropping Bopomofo.
Run: python3 -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from pawlish.cli import main              # noqa: E402
from pawlish.presets import load_preset   # noqa: E402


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


BODY = """## What Problem This Solves
x. Fixes #1.
## User Impact
y.
## Why This Change Was Made
z. Compatibility: maintainer picks the bare-token contract.
## Evidence
Built package, natural-timer trigger, real v2026.12.19 state.
Residual: mock model endpoint only.
<!-- pawlish:residual mock-endpoint -->
"""

GATE_OK = """
head = "{head}"
[[residual]]
id = "mock-endpoint"
keywords = ["mock model"]
[proof]
package = "built"
state_source = "openclaw@2026.12.19 published"
trigger = "natural-timer"
endpoint = "mock"
required_scenarios = ["inline-literal", "disallowed"]
[[proof.scenario]]
id = "inline-literal"
expect = "ok, literal reaches model"
evidence = "record:live4"
[[proof.scenario]]
id = "disallowed"
expect = "error, no model request"
evidence = "record:live4"
[review_reread]
head = "{head}"
comment_id = "7935185474"
edited_at = "2026-12-24T15:10:53+08:00"
blocking_items = ["code-region literals", "compat decision"]
[compat_decision]
options = ["preserve saved-job literal semantics",
           "accept change, document literal marking"]
recommended = "preserve saved-job literal semantics"
awaiting = "maintainer"
"""


class GateCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pawlish-gate-")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "commit.gpgsign", "false")
        self.write("README.md", "hello\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "chore: init")
        git(self.repo, "checkout", "-b", "feature")
        self.write("src/fix.ts", "export const x = 1;\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "fix: thing")
        self.head = git(self.repo, "rev-parse", "HEAD")
        self.body = self.write_tmp("body.md", BODY)
        self.comment = self.write_tmp(
            "comment.md", "@clawsweeper re-review\n\nAddressed.\n")

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def write_tmp(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def write_gate(self, text):
        return self.write(".pawlish/gate.toml",
                          text.replace("{head}", self.head))

    def write_record(self, head=None, label="live4"):
        rec = {"command": "gateway run", "label": label,
               "kind": "test", "not_tested": None, "exit_code": 0,
               "duration_s": 1.0, "head": head or self.head,
               "recorded_at": "2026-12-24T10:00:00+00:00",
               "output_tail": "ok"}
        self.write(".pawlish/records.jsonl", json.dumps(rec) + "\n")

    def check(self, *extra):
        import io
        from contextlib import redirect_stderr, redirect_stdout
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["check", "--repo", self.repo, "--json",
                         *extra])
        return code, json.loads(out.getvalue())

    def status(self, data, name):
        for c in data["checks"]:
            if c["check"] == name:
                return c["status"], c["detail"]
        return None, ""

    def gate_check(self, preset="openclaw", body=None, comment=None):
        args = ["--preset", preset, "--gate",
                "--body-file", body or self.body]
        if comment is not False:
            args += ["--comment-file", comment or self.comment]
        return self.check(*args)


class TestGatePass(GateCase):
    def test_full_declaration_passes_no_false_positive(self):
        self.write_record()
        self.write_gate(GATE_OK)
        _, data = self.gate_check()
        for name in ("gate", "proof_spec", "residual_anchor",
                     "review_trigger", "review_reread",
                     "compat_decision"):
            status, detail = self.status(data, name)
            self.assertEqual(status, "PASS", "%s: %s" % (name, detail))
        self.assertEqual(data["gate"]["residuals"], ["mock-endpoint"])
        self.assertEqual(data["gate"]["waivers"], [])

    def test_generic_without_gate_stays_silent(self):
        _, data = self.check()
        self.assertIsNone(data["gate"])
        self.assertIsNone(self.status(data, "gate")[0])

    def test_generic_gate_without_file_fails(self):
        _, data = self.check("--gate")
        self.assertEqual(self.status(data, "gate")[0], "FAIL")

    def test_comment_trigger_checked_without_gate_flag(self):
        bad = self.write_tmp("bad-comment.md",
                             "Please re-review, thanks!\n")
        _, data = self.check("--preset", "openclaw",
                             "--comment-file", bad)
        self.assertEqual(self.status(data, "review_trigger")[0],
                         "FAIL")


class TestProofSpec(GateCase):
    def test_source_handbuilt_manual_proof_fails_spec(self):
        # #229990 round 2 shape: source run, hand-constructed state,
        # manual trigger presented against a built/natural spec.
        self.write_record()
        gate = GATE_OK.replace('package = "built"',
                               'package = "source"')
        gate = gate.replace(
            'state_source = "openclaw@2026.12.19 published"',
            'state_source = "hand-constructed legacy jobs.json"')
        gate = gate.replace('trigger = "natural-timer"',
                            'trigger = "manual"')
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "proof_spec")
        self.assertEqual(status, "FAIL")
        self.assertIn("does not meet preset spec", detail)
        self.assertIn("hand-constructed", detail)

    def test_spec_miss_carried_as_anchored_residual_warns(self):
        self.write_record()
        gate = GATE_OK.replace('package = "built"',
                               'package = "source"')
        gate += ('\n[[residual]]\nid = "proof-package"\n'
                 'keywords = ["source run"]\n')
        self.write_gate(gate)
        body = self.write_tmp("body2.md",
                              BODY + "\nProof was a source run.\n")
        _, data = self.gate_check(body=body)
        self.assertEqual(self.status(data, "proof_spec")[0], "WARN")
        self.assertEqual(self.status(data, "residual_anchor")[0],
                         "PASS")

    def test_missing_required_scenario_and_stale_evidence_fail(self):
        self.write_record(head="0" * 40)
        gate = GATE_OK.replace('id = "disallowed"',
                               'id = "something-else"')
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "proof_spec")
        self.assertEqual(status, "FAIL")
        self.assertIn("required proof scenario 'disallowed'", detail)
        self.assertIn("stale", detail)


class TestResidualAndTrigger(GateCase):
    def test_residual_not_in_body_fails(self):
        self.write_record()
        self.write_gate(GATE_OK)
        body = self.write_tmp("body3.md",
                              BODY.replace("mock model endpoint",
                                           "local recorder")
                              .replace("<!-- pawlish:residual "
                                       "mock-endpoint -->", ""))
        _, data = self.gate_check(body=body)
        status, detail = self.status(data, "residual_anchor")
        self.assertEqual(status, "FAIL")
        self.assertIn("mock-endpoint", detail)

    def test_trigger_missing_fails_exact_passes(self):
        self.write_record()
        self.write_gate(GATE_OK)
        bad = self.write_tmp("c2.md", "Please re-review\n")
        _, data = self.gate_check(comment=bad)
        self.assertEqual(self.status(data, "review_trigger")[0],
                         "FAIL")
        _, data = self.gate_check()
        self.assertEqual(self.status(data, "review_trigger")[0],
                         "PASS")


class TestPatchNarrowing(GateCase):
    def setUp(self):
        super().setUp()
        # Rebuild history: old patch on main, renamed narrower patch
        # on feature (memos editor 26.12.2 -> 26.12.3 shape).
        git(self.repo, "checkout", "main")
        self.write("web/patches/@usememos__editor@26.12.2.patch",
                    "diff --git a/x b/x\n"
                    "+const cls = /\\p{scx=Han}|\\p{scx=Bopomofo}/u;\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "chore: editor patch")
        git(self.repo, "checkout", "-B", "feature")
        os.remove(os.path.join(
            self.repo, "web/patches/@usememos__editor@26.12.2.patch"))
        self.write("web/patches/@usememos__editor@26.12.3.patch",
                    "diff --git a/x b/x\n"
                    "+const cls = /\\p{scx=Han}/u;\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "fix: narrow patch")
        self.head = git(self.repo, "rev-parse", "HEAD")

    def test_bopomofo_loss_fails(self):
        self.write_gate('head = "{head}"\n')
        body = self.write_tmp("mbody.md", "Fixes CJK emphasis.\n")
        _, data = self.check("--preset", "memos", "--gate",
                             "--body-file", body)
        status, detail = self.status(data, "patch_narrowing")
        self.assertEqual(status, "FAIL")
        self.assertIn("Bopomofo", detail)

    def test_bopomofo_loss_explained_in_body_passes(self):
        self.write_gate('head = "{head}"\n')
        body = self.write_tmp(
            "mbody2.md",
            "Bopomofo coverage dropped: upstream 26.12.3 omits it "
            "and the Go side covers snippets; tracked upstream.\n")
        _, data = self.check("--preset", "memos", "--gate",
                             "--body-file", body)
        self.assertEqual(self.status(data, "patch_narrowing")[0],
                         "PASS")


class TestWaiversAndHead(GateCase):
    def _gate_with_waiver(self, reason, expires):
        self.write_record()
        gate = GATE_OK.replace('package = "built"',
                               'package = "source"')
        gate += ('\n[[waiver]]\ncheck = "proof_spec"\n'
                 'reason = "%s"\nexpires = "%s"\n' % (reason, expires))
        self.write_gate(gate)

    def test_valid_waiver_warns_and_is_summarised(self):
        self._gate_with_waiver(
            "built package cannot run on this host; source proof "
            "plus CI built run covers it", "2999-01-01")
        _, data = self.gate_check()
        status, detail = self.status(data, "proof_spec")
        self.assertEqual(status, "WARN")
        self.assertIn("waived until 2999-01-01", detail)
        self.assertEqual(data["gate"]["waivers"][0]["check"],
                         "proof_spec")
        self.assertIn("waivers: proof_spec",
                      self.status(data, "gate")[1])

    def test_short_reason_and_expired_waiver_fail_gate(self):
        self._gate_with_waiver("not needed", "2999-01-01")
        _, data = self.gate_check()
        status, detail = self.status(data, "gate")
        self.assertEqual(status, "FAIL")
        self.assertIn("at least 20 characters", detail)
        self.assertEqual(self.status(data, "proof_spec")[0], "FAIL")
        self._gate_with_waiver(
            "a perfectly long reason for this waiver here",
            "2000-01-01")
        _, data = self.gate_check()
        status, detail = self.status(data, "gate")
        self.assertEqual(status, "FAIL")
        self.assertIn("expired", detail)

    def test_head_moved_requires_resign(self):
        self.write_record()
        self.write_gate(GATE_OK)
        self.write("src/more.ts", "export const y = 2;\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "fix: more")
        _, data = self.gate_check()
        status, detail = self.status(data, "gate")
        self.assertEqual(status, "FAIL")
        self.assertIn("does not match current head", detail)

    def test_bad_toml_fails_cleanly(self):
        self.write_gate("head = [unclosed\n")
        code, data = self.gate_check()
        self.assertEqual(code, 1)
        self.assertEqual(self.status(data, "gate")[0], "FAIL")


class TestDeclarations(GateCase):
    def test_incomplete_review_reread_and_compat_fail(self):
        self.write_record()
        gate = GATE_OK.replace('comment_id = "7935185474"\n', "")
        gate = gate.replace(
            'options = ["preserve saved-job literal semantics",\n'
            '           "accept change, document literal marking"]',
            'options = ["accept change"]')
        self.write_gate(gate)
        _, data = self.gate_check()
        self.assertEqual(self.status(data, "review_reread")[0],
                         "FAIL")
        status, detail = self.status(data, "compat_decision")
        self.assertEqual(status, "FAIL")
        self.assertIn("at least two options", detail)

    def test_not_applicable_with_reason_passes(self):
        self.write_record()
        gate = GATE_OK.split("[review_reread]")[0] + """
[review_reread]
applies = false
reason = "first submission, no bot review yet"
[compat_decision]
applies = false
reason = "no saved data or stored jobs touched"
"""
        self.write_gate(gate)
        _, data = self.gate_check()
        self.assertEqual(self.status(data, "review_reread")[0],
                         "PASS")
        self.assertEqual(self.status(data, "compat_decision")[0],
                         "PASS")


class TestMockShadow(GateCase):
    def _commit_test(self, text):
        self.write("src/run.test.ts", text)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "test: mock shape")
        self.head = git(self.repo, "rev-parse", "HEAD")
        self.write_gate('head = "{head}"\n')

    def test_reimplementing_factory_warns_shadow_not_fail(self):
        # #229990 shape: factory re-derives candidate/allowlist logic.
        self._commit_test(
            "vi.mock('./chat-commands.runtime', () => ({\n"
            "  expand: (msg, allow) => {\n"
            "    if (msg.includes('$hidden')) {\n"
            "      return allow.filter((s) => s !== 'hidden');\n"
            "    }\n"
            "    return msg;\n"
            "  },\n"
            "}));\n")
        _, data = self.check("--preset", "memos", "--gate")
        status, detail = self.status(data, "mock_shape")
        self.assertEqual(status, "WARN")
        self.assertIn("shadow", detail)
        self.assertIn("run.test.ts", detail)

    def test_constant_factory_passes(self):
        self._commit_test(
            "vi.mock('./catalog', () => ({\n"
            "  loadCatalog: vi.fn(async () => ['example-only']),\n"
            "}));\n")
        _, data = self.check("--preset", "memos", "--gate")
        self.assertEqual(self.status(data, "mock_shape")[0], "PASS")


class TestPresetBoundary(unittest.TestCase):
    def test_gate_spec_only_in_first_hand_presets(self):
        self.assertEqual(
            load_preset("openclaw").section("gate")["proof_package"],
            "built")
        self.assertFalse(
            load_preset("memos").section("gate")["proof_required"])
        # One repo's spec never becomes generic policy.
        self.assertEqual(load_preset("generic").section("gate"), {})

    def test_bad_gate_enum_rejected(self):
        from pawlish.presets import Preset
        with self.assertRaises(ValueError):
            Preset({"name": "x", "gate": {"mode": "sometimes"}},
                   "test")


if __name__ == "__main__":
    unittest.main()
