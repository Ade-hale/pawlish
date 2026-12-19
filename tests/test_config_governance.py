"""Configuration governance: locked boundaries, validation levels."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pawlish.configgov import locked_violations, validate_preset_file
from pawlish.presets import Preset, builtin_presets


def validate(text):
    with tempfile.NamedTemporaryFile(
            "w", suffix=".toml", delete=False) as fh:
        fh.write(text)
        path = fh.name
    try:
        return validate_preset_file(path)
    finally:
        os.unlink(path)


def levels(issues):
    return [i.level for i in issues]


class LockedBoundaryTest(unittest.TestCase):
    def test_builtin_presets_cross_no_locked_boundary(self):
        for preset in builtin_presets():
            self.assertEqual(locked_violations(preset.data), [],
                             preset.name)

    def test_secrets_off_rejected_at_load(self):
        with self.assertRaises(ValueError):
            Preset({"checks": {"secrets": "off"}}, "test")

    def test_secrets_warn_allowed_but_reminded(self):
        preset = Preset({"checks": {"secrets": "warn"}}, "test")
        self.assertEqual(preset.mode("secrets"), "warn")
        issues, _ = validate('name="x"\n[checks]\nsecrets="warn"\n')
        self.assertIn("warning", levels(issues))
        self.assertNotIn("error", levels(issues))

    def test_auto_execute_spellings_rejected(self):
        for text in ('execute_commands = true\n',
                     'auto-execute = true\n',
                     '[security]\nAUTO_EXECUTE = "yes"\n',
                     '[[commands]]\nname="t"\nrun="make test"\n'
                     'execute_commands = true\n'):
            issues, preset = validate(text)
            self.assertIn("error", levels(issues), text)
            self.assertIsNone(preset, text)

    def test_explicitly_disabling_locked_key_is_fine(self):
        issues, preset = validate('auto_execute = false\n'
                                  'auto_comment = "never"\n')
        self.assertNotIn("error", levels(issues))
        self.assertIsNotNone(preset)

    def test_pull_request_target_value_rejected(self):
        issues, _ = validate('[ci]\ntrigger = "pull_request_target"\n')
        self.assertIn("error", levels(issues))

    def test_auto_comment_and_push_rejected(self):
        for key in ("auto_comment", "auto_push", "write_permission"):
            issues, _ = validate("%s = true\n" % key)
            self.assertIn("error", levels(issues), key)

    def test_fake_and_stale_proof_rejected(self):
        for key in ("fake_proof", "allow_stale_proof"):
            issues, _ = validate("%s = true\n" % key)
            self.assertIn("error", levels(issues), key)

    def test_author_exemption_cannot_exempt_secrets(self):
        issues, _ = validate(
            '[[author_exemptions]]\nnames=["bot"]\n'
            'checks=["secrets"]\n')
        self.assertIn("error", levels(issues))


class ValidateLevelsTest(unittest.TestCase):
    def test_legal_config_valid(self):
        issues, preset = validate(
            'name="mine"\n[checks]\ndco="required"\n')
        self.assertEqual(levels(issues), ["info"])
        self.assertIsNotNone(preset)

    def test_unknown_field_warns_with_name(self):
        issues, preset = validate('name="x"\n[legal]\nmod="dco"\n')
        warnings = [i.message for i in issues
                    if i.level == "warning"]
        self.assertTrue(any("legal.mod" in w for w in warnings))
        self.assertIsNotNone(preset)

    def test_bad_enum_is_error_not_traceback(self):
        issues, preset = validate('[legal]\nmode="bogus"\n')
        self.assertIn("error", levels(issues))
        self.assertIsNone(preset)

    def test_bad_regex_is_error(self):
        issues, _ = validate('[title]\ngrammar="regex"\n'
                             'regex="(["\n')
        self.assertIn("error", levels(issues))

    def test_check_off_warns(self):
        issues, _ = validate('name="x"\n[checks]\ntitle="off"\n')
        self.assertIn("warning", levels(issues))
        self.assertNotIn("error", levels(issues))

    def test_section_severity_off_warns(self):
        issues, _ = validate('name="x"\n[ai]\nmode="optional"\n'
                             'severity="off"\n')
        self.assertIn("warning", levels(issues))

    def test_empty_file_warns_and_uses_defaults(self):
        issues, preset = validate("")
        self.assertIn("warning", levels(issues))
        self.assertIsNotNone(preset)

    def test_non_toml_is_error(self):
        issues, preset = validate("this is [not toml")
        self.assertIn("error", levels(issues))
        self.assertIsNone(preset)

    def test_missing_file_is_error(self):
        issues, preset = validate_preset_file("/nonexistent/x.toml")
        self.assertIn("error", levels(issues))
        self.assertIsNone(preset)

    def test_severity_out_of_bounds_is_error(self):
        issues, _ = validate('[ai]\nseverity="banana"\n')
        self.assertIn("error", levels(issues))


class CliValidateTest(unittest.TestCase):
    def test_cli_exit_codes(self):
        from pawlish.cli import main
        with tempfile.NamedTemporaryFile(
                "w", suffix=".toml", delete=False) as fh:
            fh.write('name="x"\n[checks]\nsecrets="off"\n')
            bad = fh.name
        with tempfile.NamedTemporaryFile(
                "w", suffix=".toml", delete=False) as fh:
            fh.write('name="x"\n')
            good = fh.name
        try:
            self.assertEqual(main(["config", "validate", bad]), 1)
            self.assertEqual(main(["config", "validate", good]), 0)
            self.assertEqual(
                main(["config", "validate", good, "--json"]), 0)
        finally:
            os.unlink(bad)
            os.unlink(good)


if __name__ == "__main__":
    unittest.main()
