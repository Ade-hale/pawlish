import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pawlish import citriage as T
from pawlish.cli import main

RLS_CHANGED = [
    "rls/src/main/java/io/grpc/rls/CachingRlsLbClient.java",
    "rls/src/test/java/io/grpc/rls/CachingRlsLbClientTest.java",
]


class TriageTest(unittest.TestCase):
    def verdict(self, line, changed=RLS_CHANGED):
        return T.triage_failures([line], changed)["failures"][0]

    def test_grpc_xds_unrelated(self):
        r = self.verdict(
            ":grpc-xds:test ExternalProcessorClientInterceptorTest > "
            "drainingStartsBeforeResponseHeaders FAILED expected to be true")
        self.assertEqual(r["verdict"], "unrelated")
        self.assertTrue(r["evidence"])

    def test_grpc_alts_unrelated_flaky_signal(self):
        r = self.verdict(
            "io.grpc.testing.integration.AltsHandshakerTest > testAlts "
            "FAILED UNAVAILABLE: Network closed for unknown reason")
        self.assertEqual(r["verdict"], "unrelated")
        self.assertTrue(r["flaky_signal"])

    def test_related_by_class_stem(self):
        r = self.verdict("CachingRlsLbClientTest > backoff FAILED")
        self.assertEqual(r["verdict"], "related")

    def test_related_by_package(self):
        r = self.verdict("io.grpc.rls.SomeOtherTest > x FAILED")
        self.assertEqual(r["verdict"], "related")

    def test_related_by_path(self):
        r = self.verdict(
            "rls/src/test/java/io/grpc/rls/CachingRlsLbClientTest.java:42")
        self.assertEqual(r["verdict"], "related")

    def test_related_by_module_segment(self):
        r = self.verdict(":rls:test SomeTest FAILED")
        self.assertEqual(r["verdict"], "related")

    def test_unknown_no_scope(self):
        r = self.verdict("build failed")
        self.assertEqual(r["verdict"], "unknown")

    def test_unknown_no_changed(self):
        r = self.verdict("io.grpc.xds.FooTest FAILED", changed=[])
        self.assertEqual(r["verdict"], "unknown")

    def test_empty_lines_skipped(self):
        rep = T.triage_failures(["", "  "], RLS_CHANGED)
        self.assertEqual(rep["failures"], [])

    def test_python_path_unrelated_and_related(self):
        changed = ["src/pawlish/checks.py"]
        self.assertEqual(self.verdict(
            "tests/test_other.py::test_x FAILED", changed)["verdict"],
            "unrelated")
        self.assertEqual(self.verdict(
            "tests/test_checks.py::test_y FAILED", changed)["verdict"],
            "related")

    def test_check_statuses(self):
        self.assertEqual(T.check_ci_triage(
            [":grpc-xds:test FooTest FAILED"], RLS_CHANGED).status, "PASS")
        self.assertEqual(T.check_ci_triage(
            ["CachingRlsLbClientTest FAILED"], RLS_CHANGED).status, "WARN")
        self.assertEqual(T.check_ci_triage(
            ["build failed"], RLS_CHANGED).status, "UNKNOWN")
        self.assertEqual(T.check_ci_triage([], RLS_CHANGED).status,
                         "UNKNOWN")

    def test_comment_draft(self):
        rep = T.triage_failures(
            [":grpc-xds:test FooTest FAILED"], RLS_CHANGED)
        draft = T.comment_draft(rep)
        self.assertIn("unrelated to this change", draft)
        self.assertIn("CachingRlsLbClient.java", draft)
        rep2 = T.triage_failures(["CachingRlsLbClientTest FAILED"],
                                 RLS_CHANGED)
        self.assertIsNone(T.comment_draft(rep2))


class CliTest(unittest.TestCase):
    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_triage_ci_unrelated_exit0_json(self):
        code, out, _ = self.run_cli([
            "triage-ci", "--json",
            "--changed", RLS_CHANGED[0],
            "--failure", ":grpc-xds:test FooTest FAILED"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["summary"]["unrelated"], 1)
        self.assertIn("comment_draft", data)

    def test_triage_ci_related_exit1(self):
        code, out, _ = self.run_cli([
            "triage-ci", "--changed", RLS_CHANGED[0],
            "--failure", "CachingRlsLbClientTest FAILED"])
        self.assertEqual(code, 1)
        self.assertIn("[related]", out)

    def test_triage_ci_markdown_and_file(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".txt", delete=False) as fh:
            fh.write(":grpc-xds:test FooTest FAILED\n")
            path = fh.name
        try:
            code, out, _ = self.run_cli([
                "triage-ci", "--markdown", "--changed", RLS_CHANGED[0],
                "--failures-file", path])
        finally:
            os.unlink(path)
        self.assertEqual(code, 0)
        self.assertIn("PR comment draft", out)

    def test_triage_ci_errors(self):
        code, _, err = self.run_cli(
            ["triage-ci", "--failures-file", "/nonexistent/x.txt"])
        self.assertEqual(code, 2)
        code, _, err = self.run_cli(
            ["triage-ci", "--repo", "/nonexistent",
             "--failure", "FooTest FAILED"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
