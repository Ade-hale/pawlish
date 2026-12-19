"""Secrets false-positive governance, large-branch hint, scan skips.
Boundary matrix: real key vs header-only, docs/example downgrade,
fixture placeholders, lockfile/generated skip, block prefilter."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pawlish import checks as C                       # noqa: E402
from test_pawlish import FAKE_GHP, RepoCase, git      # noqa: E402

KEY_BODY = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC" + "A" * 32
HEADER = "-----BEGIN RSA PRIVATE KEY-----"
END = "-----END RSA PRIVATE KEY-----"


def diff_for(path, added):
    lines = ["+++ b/%s" % path, "@@ -0,0 +1,%d @@" % len(added)]
    lines += ["+" + ln for ln in added]
    return "\n".join(lines) + "\n"


class TestPrivateKeyBody(unittest.TestCase):
    def scan(self, path, added):
        return C._scan_diff(diff_for(path, added), "committed")

    def test_header_plus_body_fails(self):
        res = self.scan("key.pem", [HEADER, KEY_BODY, END])
        self.assertEqual(res.fail_count, 1)
        self.assertEqual(res.warn_count, 0)

    def test_header_only_warns_not_fails(self):
        # Docs explaining to paste the .pem (incl. BEGIN/END lines)
        # into CI secrets: header literal, no key body.
        res = self.scan("pages/tr/integrations/ci.md",
                        ["`.pem` dosyasinin tamamini (-----BEGIN RSA "
                         "PRIVATE KEY----- satiri dahil) yapistirin"])
        self.assertEqual(res.fail_count, 0)
        self.assertEqual(res.warn_count, 1)

    def test_header_end_without_body_warns(self):
        res = self.scan("notes.txt", [HEADER, END])
        self.assertEqual((res.fail_count, res.warn_count), (0, 1))

    def test_header_then_unrelated_line_warns(self):
        res = self.scan("a.py", [HEADER, "x = 1"])
        self.assertEqual((res.fail_count, res.warn_count), (0, 1))

    def test_pem_headers_then_body_fails(self):
        res = self.scan("key.pem",
                        [HEADER, "Proc-Type: 4,ENCRYPTED", "", KEY_BODY])
        self.assertEqual(res.fail_count, 1)

    def test_same_line_escaped_pem_fails(self):
        res = self.scan("cfg.json",
                        ['"key": "%s\\n%s\\n%s"' % (HEADER, KEY_BODY, END)])
        self.assertEqual(res.fail_count, 1)

    def test_32_char_wrapped_body_fails(self):
        # Some tools wrap PEM bodies at 32 chars/line; consecutive
        # lines accumulate to a real body.
        body = [KEY_BODY[i:i + 32] for i in range(0, len(KEY_BODY), 32)]
        res = self.scan("key.pem", [HEADER] + body + [END])
        self.assertEqual((res.fail_count, res.warn_count), (1, 0))

    def test_16_char_wrapped_body_fails(self):
        body = [KEY_BODY[i:i + 16] for i in range(0, len(KEY_BODY), 16)]
        res = self.scan("key.pem", [HEADER] + body + [END])
        self.assertEqual(res.fail_count, 1)

    def test_single_short_base64_line_warns(self):
        # One 32-char line then END: not enough body to call it a key.
        res = self.scan("notes.txt", [HEADER, KEY_BODY[:32], END])
        self.assertEqual((res.fail_count, res.warn_count), (0, 1))

    def test_short_base64_noise_warns(self):
        res = self.scan("notes.txt", [HEADER, "abcd1234", "xyz", END])
        self.assertEqual((res.fail_count, res.warn_count), (0, 1))

    def test_docs_header_with_prose_warns(self):
        res = self.scan("docs/setup.md",
                        [HEADER, "paste your key body here", END])
        self.assertEqual((res.fail_count, res.warn_count), (0, 1))

    def test_same_line_32_wrapped_escaped_pem_fails(self):
        body = "\\n".join(KEY_BODY[i:i + 32]
                           for i in range(0, len(KEY_BODY), 32))
        res = self.scan("cfg.json",
                        ['"key": "%s\\n%s\\n%s"' % (HEADER, body, END)])
        self.assertEqual(res.fail_count, 1)

    def test_real_key_in_docs_still_warns_not_silent(self):
        res = self.scan("docs/setup.md", [HEADER, KEY_BODY, END])
        self.assertEqual((res.fail_count, res.warn_count), (0, 1))


class TestExamplePathDowngrade(RepoCase):
    def test_example_fixture_password_warns(self):
        # openai-java shape: example/ + value literally "fixture"
        self.write("example/legacy/Legacy.java",
                   'char[] password = "fixture";\n')
        self.commit("chore: example")
        code, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "WARN")
        self.assertEqual(code, 0)

    def test_real_token_in_example_warns_not_silent(self):
        self.write("examples/demo.py", 'TOKEN = "%s"\n' % FAKE_GHP)
        self.commit("chore: demo")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "WARN")

    def test_real_token_in_docs_warns(self):
        self.write("docs/guide.md", "token: %s\n" % FAKE_GHP)
        self.commit("docs: guide")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "WARN")

    def test_fixture_value_in_real_code_warns(self):
        self.write("cfg.py", 'password = "fixture"\n')
        self.commit("chore: cfg")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "WARN")

    def test_real_password_in_real_code_fails(self):
        self.write("cfg.py", 'password = "Tr0ub4dor&3xK9"\n')
        self.commit("chore: cfg")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "FAIL")

    def test_sample_and_demo_paths_warn(self):
        for path in ("samples/a.py", "demo/b.py", "doc/c.md"):
            res = C._scan_diff(diff_for(path, ['t = "%s"' % FAKE_GHP]),
                               "committed")
            self.assertEqual((res.fail_count, res.warn_count), (0, 1),
                             path)


class TestScanSkipsAndBlocks(RepoCase):
    def test_lockfile_skipped_and_counted(self):
        self.write("package-lock.json",
                   '{"token": "%s"}\n' % FAKE_GHP)
        self.commit("chore: lock")
        _, data = self.check_json()
        self.assertEqual(self.status_of(data, "secrets"), "PASS")
        detail = [c for c in data["checks"]
                  if c["check"] == "secrets"][0]["detail"]
        self.assertIn("skipped", detail)

    def test_generated_path_skipped(self):
        res = C._scan_diff(
            diff_for("src/generated/api_pb2.py",
                     ['t = "%s"' % FAKE_GHP]), "committed")
        self.assertEqual(res.fail_count, 0)
        self.assertEqual(res.skipped_files, 1)

    def test_secret_after_lockfile_still_found(self):
        diff = (diff_for("yarn.lock", ['t = "%s"' % FAKE_GHP])
                + diff_for("app.py", ['t = "%s"' % FAKE_GHP]))
        res = C._scan_diff(diff, "committed")
        self.assertEqual(res.fail_count, 1)
        self.assertEqual(res.skipped_files, 1)

    def test_secret_at_end_of_300k_lines_found(self):
        lines = ["filler line %d" % i for i in range(300000)]
        lines.append('TOKEN = "%s"' % FAKE_GHP)
        res = C._scan_diff(diff_for("big.txt", lines), "committed")
        self.assertEqual(res.fail_count, 1)
        self.assertFalse(res.truncated)

    def test_key_header_body_across_blocks(self):
        # Header at a block boundary, body in the next block.
        filler = ["x" * 100] * 700
        res = C._scan_diff(
            diff_for("key.pem", filler + [HEADER, KEY_BODY, END]),
            "committed")
        self.assertEqual(res.fail_count, 1)


class TestLargeAheadHint(RepoCase):
    def _many_commits(self, n):
        for i in range(n):
            self.write("f.txt", "%d\n" % i)
            self.commit("chore: %d" % i)

    def test_large_ahead_notes_history_range(self):
        self._many_commits(C.LARGE_AHEAD_COMMITS + 1)
        _, data = self.check_json()
        behind = [c for c in data["checks"]
                  if c["check"] == "behind"][0]
        self.assertEqual(behind["status"], "PASS")  # grade unchanged
        self.assertIn("history range", behind["detail"])

    def test_small_ahead_no_note(self):
        self._many_commits(2)
        _, data = self.check_json()
        behind = [c for c in data["checks"]
                  if c["check"] == "behind"][0]
        self.assertNotIn("history range", behind["detail"])


if __name__ == "__main__":
    unittest.main()
