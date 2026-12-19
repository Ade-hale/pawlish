"""Configuration governance: what users may tune, what is locked.

Three layers (see docs/manual.md "Configuration governance"):

1. Freely configurable -- preset choice, custom preset policy,
   base branch, strict mode, output format, severity within bounds.
2. Configurable with a reminder -- turning checks off, downgrading
   severity, relaxing thresholds. Allowed, but validation warns so
   the relaxation is a conscious choice, never a silent one.
3. Locked safety boundaries -- not configurable at any layer:
   preset-declared commands are never auto-executed, the GitHub
   Action stays read-only on pull_request (never
   pull_request_target), pawlish never comments or pushes on its
   own, a real secret finding can never be silenced to "off", and
   proof can never be fabricated or passed off as fresh when stale.
   A config that tries to cross a locked boundary is rejected at
   load time with an explicit error, however it is spelled.

`pawlish config validate <file>` runs the same checks standalone
and reports errors / warnings / info with fix suggestions.
"""
import os

# Keys that, wherever they appear in a preset/config table, mean
# "cross a locked boundary". Matched case-insensitively with
# '-' and '_' treated alike, so spelling variants do not slip by.
LOCKED_KEYS = {
    # auto-executing preset-declared or branch code
    "execute_commands": "preset-declared commands are never "
                        "auto-executed; record real runs with "
                        "`pawlish record` instead",
    "auto_execute": "preset-declared commands are never "
                    "auto-executed; record real runs with "
                    "`pawlish record` instead",
    "run_commands": "preset-declared commands are never "
                    "auto-executed; record real runs with "
                    "`pawlish record` instead",
    "run_preset_commands": "preset-declared commands are never "
                           "auto-executed",
    "execute_preset_commands": "preset-declared commands are never "
                               "auto-executed",
    "execute_branch_code": "code from a checked branch is never "
                           "executed",
    # acting on the PR / repository without a human
    "auto_comment": "pawlish never comments on a PR by itself; "
                    "reports go to a human first",
    "comment_on_pr": "pawlish never comments on a PR by itself; "
                     "reports go to a human first",
    "auto_push": "pawlish never pushes by itself",
    "push_changes": "pawlish never pushes by itself",
    "write_permission": "the Action is read-only; write permission "
                        "is not configurable",
    "permissions_write": "the Action is read-only; write "
                         "permission is not configurable",
    # privileged CI trigger
    "pull_request_target": "the Action must run on pull_request, "
                           "never pull_request_target with a PR-head "
                           "checkout",
    "allow_pull_request_target": "the Action must run on "
                                 "pull_request, never "
                                 "pull_request_target",
    # silencing secret findings
    "disable_secrets": "secret findings cannot be silenced; the "
                       "floor is warn, never off",
    "secrets_off": "secret findings cannot be silenced; the floor "
                   "is warn, never off",
    "ignore_secrets": "secret findings cannot be silenced; the "
                      "floor is warn, never off",
    # fabricating proof
    "fake_proof": "proof is never fabricated; record a real run "
                  "with `pawlish record`",
    "fabricate_proof": "proof is never fabricated; record a real "
                       "run with `pawlish record`",
    "allow_stale_proof": "stale proof is always marked STALE; it "
                         "cannot be passed off as fresh",
    "proof_freshness_off": "stale proof is always marked STALE; "
                           "freshness checking cannot be disabled",
}

# Values that cross a locked boundary wherever they appear.
LOCKED_VALUES = {
    "pull_request_target": "the Action must run on pull_request, "
                           "never pull_request_target with a "
                           "PR-head checkout",
}


def _norm(key):
    return str(key).strip().lower().replace("-", "_")


def _truthy(value):
    """A locked key only counts when it asks to enable the thing;
    explicitly disabling it (false / "off" / "never") is fine."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() not in (
            "", "false", "off", "no", "never", "disabled")
    return bool(value)


def _walk(data, path=""):
    """Yield (dotted_path, key, value) for every table entry."""
    if isinstance(data, dict):
        for key, value in data.items():
            here = "%s.%s" % (path, key) if path else str(key)
            yield here, key, value
            yield from _walk(value, here)
    elif isinstance(data, list):
        for i, value in enumerate(data):
            yield from _walk(value, "%s[%d]" % (path, i))


def locked_violations(data):
    """Return [(path, reason)] for every locked-boundary attempt."""
    found = []
    for path, key, value in _walk(data):
        norm = _norm(key)
        if norm in LOCKED_KEYS and _truthy(value):
            found.append((path, LOCKED_KEYS[norm]))
        if isinstance(value, str) and \
                _norm(value) in LOCKED_VALUES:
            found.append((path, LOCKED_VALUES[_norm(value)]))
    # secrets floor: [checks] secrets = "off" silences real findings
    checks = data.get("checks") if isinstance(data, dict) else None
    if isinstance(checks, dict) and checks.get("secrets") == "off":
        found.append(("checks.secrets",
                      "secret findings cannot be silenced; the "
                      "floor is warn, never off"))
    # author exemptions must not exempt the secrets check
    for i, entry in enumerate(
            (data.get("author_exemptions") or [])
            if isinstance(data, dict) else []):
        if isinstance(entry, dict) and \
                "secrets" in (entry.get("checks") or []):
            found.append(("author_exemptions[%d].checks" % i,
                          "the secrets check cannot be exempted "
                          "by author"))
    return found


def enforce_locked(data, source):
    """Raise ValueError if config crosses a locked boundary.

    Called from preset loading, so every entry point (check, MCP,
    Action) inherits the same floor."""
    violations = locked_violations(data)
    if violations:
        detail = "; ".join("%s: %s" % v for v in violations)
        raise ValueError(
            "preset %s crosses a locked safety boundary: %s. "
            "These are not configurable; see the manual's "
            "configuration governance section." % (source, detail))


class Issue:
    def __init__(self, level, message, fix=""):
        self.level = level          # error | warning | info
        self.message = message
        self.fix = fix

    def as_dict(self):
        return {"level": self.level, "message": self.message,
                "fix": self.fix}


def validate_preset_file(path):
    """Validate one custom preset/config file.

    Returns (issues, preset_or_None). Errors mean the config would
    be rejected at load; warnings mean it runs but relaxes
    something; info is neutral guidance."""
    from .presets import Preset, parse_toml

    issues = []
    if not os.path.isfile(path):
        return [Issue("error", "file not found: %s" % path,
                      "check the path; validate takes a preset "
                      "TOML file")], None
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        return [Issue("error", "cannot read %s: %s" % (path, exc))], None
    if not text.strip():
        issues.append(Issue(
            "warning", "file is empty: every check falls back to "
            "generic defaults",
            "add at least a name and the [checks] you intend, or "
            "use a built-in preset"))
        return issues, Preset({}, path)
    try:
        data = parse_toml(text)
    except ValueError as exc:
        return [Issue("error", str(exc),
                      "fix the TOML syntax; pawlish presets are "
                      "plain TOML tables")], None
    for where, reason in locked_violations(data):
        issues.append(Issue(
            "error", "%s crosses a locked safety boundary: %s"
            % (where, reason),
            "remove it; locked boundaries are not configurable"))
    try:
        preset = Preset(data, path)
    except ValueError as exc:
        # locked violations already reported above in friendlier form
        if not any(i.level == "error" for i in issues):
            issues.append(Issue("error", str(exc),
                                "fix the field named in the error"))
        return issues, None
    for warning in preset.warnings:
        issues.append(Issue(
            "warning", warning,
            "unknown fields are ignored, not guessed; remove or "
            "rename the field"))
    checks = data.get("checks") or {}
    if checks.get("secrets") == "warn":
        issues.append(Issue(
            "warning", "checks.secrets downgraded to warn: real "
            "secret findings will not fail the check",
            "keep required unless this repo's findings are known "
            "fixtures; off is not allowed"))
    for name, mode in sorted(checks.items()):
        if mode == "off" and name != "secrets":
            issues.append(Issue(
                "warning", "check %s is off: it will not run" % name,
                "keep it on unless the target repo truly has no "
                "such rule"))
    for section in ("legal", "title", "commits", "branch", "pr_body",
                    "path_rules", "ai", "process"):
        table = data.get(section)
        if isinstance(table, dict) and table.get("severity") == "off":
            issues.append(Issue(
                "warning", "[%s] severity is off: that whole rule "
                "group will not run" % section,
                "use warn to keep visibility without failing"))
    if not data.get("name"):
        issues.append(Issue(
            "info", "no name field: reports will call this preset "
            "'custom'",
            "add name = \"...\" so reports are unambiguous"))
    if not any(i.level in ("error", "warning") for i in issues):
        issues.append(Issue(
            "info", "config is within bounds: no locked boundary "
            "crossed, no check silenced"))
    return issues, preset


def run_config_validate(args):
    """`pawlish config validate <file> [--json]` exit codes:
    0 = no errors (warnings may exist), 1 = errors, 2 = usage."""
    import json as _json

    issues, preset = validate_preset_file(args.file)
    errors = [i for i in issues if i.level == "error"]
    warnings = [i for i in issues if i.level == "warning"]
    if getattr(args, "json", False):
        print(_json.dumps({
            "file": args.file,
            "valid": not errors,
            "preset": preset.name if preset else None,
            "issues": [i.as_dict() for i in issues],
        }, indent=2, ensure_ascii=False))
    else:
        marks = {"error": "✗", "warning": "!", "info": "·"}
        print("pawlish config validate: %s" % args.file)
        for issue in issues:
            print("[%s] %-7s %s" % (marks[issue.level], issue.level,
                                    issue.message))
            if issue.fix and issue.level != "info":
                print("               fix: %s" % issue.fix)
        print("result: %s (%d error, %d warning)" % (
            "INVALID" if errors else "VALID",
            len(errors), len(warnings)))
    return 1 if errors else 0
