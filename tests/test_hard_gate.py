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
Entries proven: cron timer, condition, event source, stream.
Baseline diff vs v2026.12.19 per entry: no unexplained change.
Typecheck shard services-cron passed.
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
required_entries = ["cron-timer", "condition", "event-source", "stream"]
[[proof.scenario]]
id = "inline-literal"
expect = "ok, literal reaches model"
evidence = "record:live4"
[[proof.scenario]]
id = "disallowed"
expect = "error, no model request"
evidence = "record:live4"

[[proof.entry]]
name = "cron-timer"
expect = "saved reference expands on natural timer"
method = "built-gateway-natural-timer"
evidence = "record:live4"
[[proof.entry]]
name = "condition"
expect = "saved reference expands, trigger text literal"
method = "built-gateway-condition-trigger"
evidence = "record:live4"
[[proof.entry]]
name = "event-source"
expect = "saved reference expands, event data literal"
method = "built-gateway-detached-event"
evidence = "record:live4"
[[proof.entry]]
name = "stream"
expect = "saved reference expands, stream batch literal"
method = "built-gateway-stream-batch"
evidence = "record:live4"
[[proof.baseline]]
entry = "cron-timer"
input = "saved Run $example-only on natural timer"
baseline = "literal, no SKILL.md path (the bug)"
branch = "expands with SKILL.md path"
verdict = "intended-change"
reason = "the fix itself: detached jobs resolve explicit references"
evidence = "record:live4"
[[proof.baseline]]
entry = "condition"
input = "trigger text contains $hidden-skill"
baseline = "trigger text literal"
branch = "trigger text literal"
verdict = "unchanged"
evidence = "record:live4"
[[proof.baseline]]
entry = "event-source"
input = "event payload contains $hidden-skill"
baseline = "event data literal"
branch = "event data literal"
verdict = "unchanged"
evidence = "record:live4"
[[proof.baseline]]
entry = "stream"
input = "stream batch contains $hidden-skill"
baseline = "stream batch literal"
branch = "stream batch literal"
verdict = "unchanged"
evidence = "record:live4"
[[proof.typecheck]]
shard = "services-cron"
result = "pass"
covers = ["src/**"]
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
        for name in ("gate", "proof_spec", "entry_matrix",
                     "baseline_diff", "typecheck_shards",
                     "residual_anchor", "review_trigger",
                     "review_reread", "compat_decision"):
            status, detail = self.status(data, name)
            self.assertEqual(status, "PASS", "%s: %s" % (name, detail))
        self.assertEqual(data["gate"]["residuals"], ["mock-endpoint"])
        self.assertEqual(data["gate"]["entries"],
                         ["cron-timer", "condition", "event-source",
                          "stream"])
        self.assertEqual(data["gate"]["waivers"], [])
        self.assertEqual(
            [b["entry"] for b in data["gate"]["baseline"]],
            ["cron-timer", "condition", "event-source", "stream"])
        self.assertEqual(data["gate"]["typecheck"],
                         ["services-cron"])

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


class TestEntryMatrix(GateCase):
    """#229990 rounds 3-5 replay: proof kept missing the entry
    review named next (condition proven, event/stream not).
    House rule 2026-12-25: every entry really run -- unit-test
    evidence and residual anchors do not count; only a reasoned,
    expiring waiver passes an unrun entry (as WARN)."""

    def _only_condition(self):
        # Drop event-source/stream/cron-timer rows, keep condition.
        gate = GATE_OK
        for name in ("cron-timer", "event-source", "stream"):
            start = gate.index('[[proof.entry]]\nname = "%s"' % name)
            end = gate.index("[[proof.entry]]", start + 1) \
                if "[[proof.entry]]" in gate[start + 1:] else \
                gate.index("[review_reread]", start)
            gate = gate[:start] + gate[end:]
        return gate

    def test_only_condition_vs_required_event_stream_fails(self):
        self.write_record()
        self.write_gate(self._only_condition())
        _, data = self.gate_check()
        status, detail = self.status(data, "entry_matrix")
        self.assertEqual(status, "FAIL")
        self.assertIn("required proof entry 'event-source'", detail)
        self.assertIn("required proof entry 'stream'", detail)

    def test_no_entry_matrix_fails_when_preset_requires(self):
        self.write_record()
        gate = GATE_OK.split("[[proof.entry]]")[0] + \
            "[review_reread]" + GATE_OK.split("[review_reread]", 1)[1]
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "entry_matrix")
        self.assertEqual(status, "FAIL")
        self.assertIn("no [[proof.entry]]", detail)

    def test_preset_entry_vocabulary_fails_missing(self):
        preset = self.write_tmp("preset.toml", """
name = "entryvocab"
[gate]
mode = "opt-in"
entries_required = true
proof_required_entries = ["condition", "event-source", "stream"]
""")
        self.write_record()
        gate = """
head = "{head}"
[proof]
package = "built"
state_source = "published old version"
trigger = "natural-timer"
endpoint = "mock"
[[proof.entry]]
name = "condition"
expect = "saved reference expands, trigger text literal"
method = "built-gateway-condition-trigger"
evidence = "record:live4"
"""
        self.write_gate(gate)
        _, data = self.check("--preset-file", preset, "--gate",
                             "--body-file", self.body)
        status, detail = self.status(data, "entry_matrix")
        self.assertEqual(status, "FAIL")
        self.assertIn("'event-source'", detail)
        self.assertIn("'stream'", detail)

    def test_unit_method_evidence_fails_real_run_passes(self):
        self.write_record()
        gate = GATE_OK.replace(
            'method = "built-gateway-detached-event"',
            'method = "unit-vitest"')
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "entry_matrix")
        self.assertEqual(status, "FAIL")
        self.assertIn("not a real-run class", detail)
        self.write_gate(GATE_OK)  # built-* methods throughout
        _, data = self.gate_check()
        self.assertEqual(self.status(data, "entry_matrix")[0],
                         "PASS")

    def test_unit_record_dressed_as_built_fails(self):
        # Method claims built, evidence record is a vitest run.
        rec = {"command": "pnpm vitest run run-automation-context",
               "label": "unit1", "kind": "test", "not_tested": None,
               "exit_code": 0, "duration_s": 1.0, "head": self.head,
               "recorded_at": "2026-12-25T00:00:00+00:00",
               "output_tail": "ok"}
        self.write_record()
        with open(os.path.join(self.repo, ".pawlish/records.jsonl"),
                  "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        gate = GATE_OK.replace(
            'method = "built-gateway-stream-batch"\n'
            'evidence = "record:live4"',
            'method = "built-gateway-stream-batch"\n'
            'evidence = "record:unit1"')
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "entry_matrix")
        self.assertEqual(status, "FAIL")
        self.assertIn("unit-test run", detail)

    def test_residual_only_entry_fails_waiver_warns(self):
        self.write_record()
        gate = GATE_OK.replace(
            'method = "built-gateway-stream-batch"\n'
            'evidence = "record:live4"',
            'residual = "entry-stream-unproven"')
        gate += ('\n[[residual]]\nid = "entry-stream-unproven"\n'
                 'keywords = ["stream entry not proven"]\n')
        self.write_gate(gate)
        body = self.write_tmp(
            "body-stream.md",
            BODY + "\nStream entry not proven on this host.\n"
            "<!-- pawlish:residual entry-stream-unproven -->\n")
        _, data = self.gate_check(body=body)
        # Anchored residual is honest but is not a real run: FAIL.
        self.assertEqual(self.status(data, "residual_anchor")[0],
                         "PASS")
        status, detail = self.status(data, "entry_matrix")
        self.assertEqual(status, "FAIL")
        self.assertIn("does not count as tested", detail)
        # Reasoned, expiring waiver is the only way past: WARN.
        gate += ('\n[[waiver]]\ncheck = "entry_matrix"\n'
                 'reason = "stream source needs a live feed this '
                 'host cannot reach; condition+event built runs '
                 'cover the shared path"\n'
                 'expires = "2999-01-01"\n')
        self.write_gate(gate)
        _, data = self.gate_check(body=body)
        status, detail = self.status(data, "entry_matrix")
        self.assertEqual(status, "WARN")
        self.assertIn("waived until 2999-01-01", detail)

    def test_entry_without_evidence_or_residual_fails(self):
        self.write_record()
        gate = GATE_OK.replace(
            'method = "built-gateway-stream-batch"\n'
            'evidence = "record:live4"\n', "")
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "entry_matrix")
        self.assertEqual(status, "FAIL")
        self.assertIn("entry stream: no evidence", detail)

    def test_body_never_mentions_entry_warns(self):
        self.write_record()
        self.write_gate(GATE_OK)
        body = self.write_tmp(
            "body-noentries.md",
            BODY.replace("Entries proven: cron timer, condition, "
                         "event source, stream.",
                         "Entries proven in the gate declaration."))
        _, data = self.gate_check(body=body)
        status, detail = self.status(data, "entry_matrix")
        self.assertEqual(status, "WARN")
        self.assertIn("never mentions", detail)

    def test_no_entries_required_preset_skips(self):
        self.write_gate('head = "{head}"\n')
        body = self.write_tmp("mbody3.md", "Fixes emphasis.\n")
        _, data = self.check("--preset", "memos", "--gate",
                             "--body-file", body)
        self.assertEqual(self.status(data, "entry_matrix")[0],
                         "SKIP")


class TestBaselineDiff(GateCase):
    """#229990 P1 replay (2026-12-25): every entry really run,
    suite green, yet interactive `Run the `$example-only` skill.`
    expanded on the base and went literal on the branch -- the
    tests encoded the new expectation. Baseline diff is the
    oracle: same input, old behaviour vs branch, per entry."""

    def _with_interactive(self, verdict_line, reason_line=""):
        gate = GATE_OK.replace(
            'required_entries = ["cron-timer", "condition", '
            '"event-source", "stream"]',
            'required_entries = ["cron-timer", "condition", '
            '"event-source", "stream", "interactive"]')
        gate = gate.replace("[review_reread]", """
[[proof.entry]]
name = "interactive"
expect = "explicit reference expands in agent turn"
method = "built-gateway-agent-turn"
evidence = "record:live4"
[[proof.baseline]]
entry = "interactive"
input = "Run the `$example-only` skill."
baseline = "expands, SKILL.md path in request"
branch = "literal, no SKILL.md path"
%sevidence = "record:live4"
[review_reread]""" % (verdict_line + reason_line), 1)
        return gate

    def test_interactive_backtick_regression_fails(self):
        self.write_record()
        # Verdict claims unchanged while behaviour changed.
        self.write_gate(self._with_interactive(
            'verdict = "unchanged"\n'))
        _, data = self.gate_check()
        status, detail = self.status(data, "baseline_diff")
        self.assertEqual(status, "FAIL")
        self.assertIn("unexplained", detail)
        self.assertIn("interactive", detail)
        # Verdict missing entirely also FAILs.
        self.write_gate(self._with_interactive(""))
        _, data = self.gate_check()
        status, detail = self.status(data, "baseline_diff")
        self.assertEqual(status, "FAIL")
        self.assertIn("verdict missing", detail)

    def test_intended_change_needs_reason_then_passes(self):
        self.write_record()
        self.write_gate(self._with_interactive(
            'verdict = "intended-change"\n'))
        _, data = self.gate_check()
        status, detail = self.status(data, "baseline_diff")
        self.assertEqual(status, "FAIL")
        self.assertIn("needs a reason", detail)
        self.write_gate(self._with_interactive(
            'verdict = "intended-change"\n',
            'reason = "maintainer chose code-span literal '
            'everywhere, documented in body"\n'))
        _, data = self.gate_check()
        self.assertEqual(self.status(data, "baseline_diff")[0],
                         "PASS")

    def test_missing_rows_and_misaligned_entries_fail(self):
        self.write_record()
        gate = GATE_OK.split("[[proof.baseline]]")[0] + \
            "[[proof.typecheck]]" + \
            GATE_OK.split("[[proof.typecheck]]", 1)[1]
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "baseline_diff")
        self.assertEqual(status, "FAIL")
        self.assertIn("no [[proof.baseline]]", detail)
        # Entry in matrix with no baseline row.
        gate = GATE_OK.replace('entry = "stream"',
                               'entry = "condition"')
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "baseline_diff")
        self.assertEqual(status, "FAIL")
        self.assertIn("entry 'stream' has no baseline row",
                      detail)
        # Baseline row naming an entry outside the matrix.
        gate = GATE_OK.replace('entry = "stream"',
                               'entry = "webhook"')
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "baseline_diff")
        self.assertEqual(status, "FAIL")
        self.assertIn("not in the entry matrix", detail)

    def test_unit_record_evidence_fails(self):
        rec = {"command": "pnpm vitest run chat-commands",
               "label": "unit1", "kind": "test", "not_tested": None,
               "exit_code": 0, "duration_s": 1.0, "head": self.head,
               "recorded_at": "2026-12-25T00:00:00+00:00",
               "output_tail": "ok"}
        self.write_record()
        with open(os.path.join(self.repo, ".pawlish/records.jsonl"),
                  "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        gate = GATE_OK.replace(
            'entry = "condition"', 'entry = "condition"').replace(
            'verdict = "unchanged"\nevidence = "record:live4"',
            'verdict = "unchanged"\nevidence = "record:unit1"', 1)
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "baseline_diff")
        self.assertEqual(status, "FAIL")
        self.assertIn("unit-test run", detail)

    def test_waiver_warns_and_memos_skips(self):
        self.write_record()
        gate = GATE_OK.split("[[proof.baseline]]")[0] + \
            "[[proof.typecheck]]" + \
            GATE_OK.split("[[proof.typecheck]]", 1)[1]
        gate += ('\n[[waiver]]\ncheck = "baseline_diff"\n'
                 'reason = "old version cannot run on this host; '
                 'baseline captured in CI job 123 instead"\n'
                 'expires = "2999-01-01"\n')
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "baseline_diff")
        self.assertEqual(status, "WARN")
        self.assertIn("waived until 2999-01-01", detail)
        # Preset without the switch stays silent.
        self.write_gate('head = "{head}"\n')
        body = self.write_tmp("mbody4.md", "Fixes emphasis.\n")
        _, data = self.check("--preset", "memos", "--gate",
                             "--body-file", body)
        self.assertEqual(self.status(data, "baseline_diff")[0],
                         "SKIP")
        self.assertEqual(self.status(data, "typecheck_shards")[0],
                         "SKIP")


class TestTypecheckShards(GateCase):
    """#229990 shard lesson: services-cron tsgo timed out, was
    carried as residual, fixture type error reached review."""

    def test_timeout_or_residual_result_fails(self):
        self.write_record()
        for result in ("timeout", "residual", "skipped", "fail"):
            gate = GATE_OK.replace('result = "pass"',
                                   'result = "%s"' % result)
            self.write_gate(gate)
            _, data = self.gate_check()
            status, detail = self.status(data, "typecheck_shards")
            self.assertEqual(status, "FAIL", result)
            self.assertIn("is not \"pass\"", detail)

    def test_missing_rows_fail_waiver_warns(self):
        self.write_record()
        gate = GATE_OK.split("[[proof.typecheck]]")[0] + \
            "[review_reread]" + GATE_OK.split("[review_reread]", 1)[1]
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "typecheck_shards")
        self.assertEqual(status, "FAIL")
        self.assertIn("no [[proof.typecheck]]", detail)
        gate += ('\n[[waiver]]\ncheck = "typecheck_shards"\n'
                 'reason = "shard needs the full monorepo graph '
                 'this host cannot build; CI shard job linked"\n'
                 'expires = "2999-01-01"\n')
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "typecheck_shards")
        self.assertEqual(status, "WARN")
        self.assertIn("waived until 2999-01-01", detail)

    def test_covers_must_cover_changed_code(self):
        self.write_record()
        gate = GATE_OK.replace('covers = ["src/**"]',
                               'covers = ["docs/**"]')
        self.write_gate(gate)
        _, data = self.gate_check()
        status, detail = self.status(data, "typecheck_shards")
        self.assertEqual(status, "FAIL")
        self.assertIn("src/fix.ts", detail)


class TestPresetBoundary(unittest.TestCase):
    def test_gate_spec_only_in_first_hand_presets(self):
        self.assertEqual(
            load_preset("openclaw").section("gate")["proof_package"],
            "built")
        self.assertFalse(
            load_preset("memos").section("gate")["proof_required"])
        # Entry dimension required for openclaw, but no entry
        # names hardcoded: which entries exist is change-specific.
        oc_gate = load_preset("openclaw").section("gate")
        self.assertTrue(oc_gate["entries_required"])
        self.assertNotIn("proof_required_entries", oc_gate)
        # Baseline diff + typecheck shards required for openclaw
        # (2026-12-25 #229990 P1 / shard-timeout lessons).
        self.assertTrue(oc_gate["baseline_required"])
        self.assertTrue(oc_gate["typecheck_required"])
        # One repo's spec never becomes generic policy.
        self.assertEqual(load_preset("generic").section("gate"), {})

    def test_bad_gate_enum_rejected(self):
        from pawlish.presets import Preset
        with self.assertRaises(ValueError):
            Preset({"name": "x", "gate": {"mode": "sometimes"}},
                   "test")
        with self.assertRaises(ValueError):
            Preset({"name": "x", "gate": {
                "proof_required_entries": "stream"}}, "test")
        with self.assertRaises(ValueError):
            Preset({"name": "x", "gate": {
                "entries_required": "yes"}}, "test")
        with self.assertRaises(ValueError):
            Preset({"name": "x", "gate": {
                "baseline_required": "yes"}}, "test")
        with self.assertRaises(ValueError):
            Preset({"name": "x", "gate": {
                "typecheck_required": 1}}, "test")


if __name__ == "__main__":
    unittest.main()
