"""Lessons 2026-12-24 (openclaw #229990/#206542, memos #6866):
edited bot reviews, hand-rolled parser gaps, mock re-implementing
production logic, proof-spec mismatch, saved-data intent, sibling
char classes, patch narrowing, conflict route, first-contributor
CI approval. All WARN-only process reminders, opt-in per repo;
generic preset stays silent."""
import unittest

from pawlish import filechecks as F
from pawlish.presets import Preset, load_preset

FIELDS = ["edited_review_reread", "reuse_existing_parser",
          "mock_keep_production_path", "proof_spec_table",
          "saved_data_compat_decision", "sibling_char_class_matrix",
          "patch_narrowing_coverage", "conflict_resolution_route",
          "first_contributor_ci_approval"]


def reminders(proc):
    preset = Preset({"name": "x", "process": proc}, "test")
    return F.check_process_reminders(preset, [], 1)


class Lessons20261224(unittest.TestCase):
    def test_each_field_warns_with_its_lesson(self):
        needles = {
            "edited_review_reread": "edited review",
            "reuse_existing_parser": "tilde",
            "mock_keep_production_path": "tests a fake",
            "proof_spec_table": "item by item",
            "saved_data_compat_decision": "either/or",
            "sibling_char_class_matrix": "Script_Extensions",
            "patch_narrowing_coverage": "regression",
            "conflict_resolution_route": "no Update-branch",
            "first_contributor_ci_approval": "not a red CI",
        }
        for field in FIELDS:
            c = reminders({field: True})
            self.assertEqual(c.status, "WARN", field)
            self.assertIn(needles[field], c.detail, field)

    def test_key_specifics_present(self):
        c = reminders({f: True for f in FIELDS})
        for needle in ("rating", "status label", "triple-backtick",
                       "unclosed", "escaped", "mock-isolation",
                       "built package", "old-version state",
                       "natural trigger", "mark the literal",
                       "Bopomofo", "halfwidth kana",
                       "old patch's coverage", "workflow files",
                       "awaiting maintainer approval"):
            self.assertIn(needle, c.detail, needle)

    def test_bad_types_rejected(self):
        for field in FIELDS:
            for bad in ("yes", 1, []):
                with self.assertRaises(ValueError,
                                       msg="%s=%r" % (field, bad)):
                    Preset({"name": "x", "process": {field: bad}},
                           "test")

    def test_openclaw_carries_review_lessons(self):
        proc = load_preset("openclaw").section("process")
        for field in FIELDS[:5]:
            self.assertTrue(proc[field], field)
        # memos-specific lessons are not openclaw policy.
        for field in FIELDS[5:]:
            self.assertNotIn(field, proc, field)

    def test_memos_preset_carries_sibling_lessons(self):
        memos = load_preset("memos")
        proc = memos.section("process")
        for field in FIELDS[5:] + ["sibling_implementations",
                                   "negative_control_matrix"]:
            self.assertTrue(proc[field], field)
        for field in FIELDS[:5]:
            self.assertNotIn(field, proc, field)
        c = F.check_process_reminders(memos, [], 1)
        self.assertEqual(c.status, "WARN")
        self.assertIn("Bopomofo", c.detail)

    def test_generic_stays_silent(self):
        proc = load_preset("generic").section("process")
        for field in FIELDS:
            self.assertNotIn(field, proc, field)
        c = reminders({"design_gate": "none"})
        self.assertEqual(c.status, "SKIP")


if __name__ == "__main__":
    unittest.main()
