"""Docs/preset sync gate: every built-in preset must appear in the
README and manual tables (both languages), the README rows must match
the preset summaries field for field, and the stated preset counts
must match the library. Sampling rounds kept adding presets while
the tables lagged (19 rows under a "24" heading at 28 presets);
this makes that drift a red test instead of a residual note."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from pawlish.presets import builtin_presets, preset_summary  # noqa: E402

DOCS = ("README.md", "README.zh-CN.md",
        "docs/manual.md", "docs/manual.zh-CN.md")


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class TestDocsPresetSync(unittest.TestCase):
    def setUp(self):
        self.summaries = [preset_summary(p) for p in builtin_presets()]
        self.names = [s["name"] for s in self.summaries]

    def test_every_preset_in_every_table(self):
        for rel in DOCS:
            text = read(rel)
            for name in self.names:
                self.assertIn("| `%s` |" % name, text,
                              "%s missing preset %s" % (rel, name))

    def test_readme_rows_match_summaries(self):
        for rel in ("README.md", "README.zh-CN.md"):
            text = read(rel)
            for s in self.summaries:
                row = "| `%s` | %s | %s | %s | %s | %s | %s |" % (
                    s["name"], s["legal"], s["title_grammar"],
                    s["ai_mode"], s["changelog"],
                    s["target_branch"] or "-", s["last_verified"])
                self.assertIn(row, text, "%s stale row: %s" % (rel, row))

    def test_stated_counts_match_library(self):
        count = str(len(self.names))
        for rel in DOCS:
            text = read(rel)
            stated = re.findall(
                r"(\d+) (?:大门派|built-in|个内置 preset)", text)
            self.assertTrue(stated, "%s states no preset count" % rel)
            for value in stated:
                self.assertEqual(value, count,
                                 "%s says %s presets, library has %s"
                                 % (rel, value, count))


if __name__ == "__main__":
    unittest.main()
