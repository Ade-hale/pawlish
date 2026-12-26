"""Preset loading (schema v3, backward compatible with v2).

Presets are plain TOML files so the community can contribute one per
repository without touching code. Schema v2 (see docs/preset-schema.md)
adds parameterised sections -- [legal] [title] [commits] [branch]
[pr_body] [[fragments]] [[companion]] [[generated]] [[commands]]
[path_rules] [ai] [process] -- on top of the original [checks] gate,
which stays backward compatible: an old preset with only [checks]
behaves exactly as before.

Check modes: "required" (FAIL), "warn" (WARN), "off" (not checked).
Section severity: "fail" | "warn" | "off" (synonyms of required/warn).
Unknown repository policy must be "off" with a note, never guessed.
Unknown fields are collected as warnings (not fatal); bad enum values
are a clear ValueError, never a traceback in the CLI.
"""
import os
import re

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    tomllib = None

MODES = ("required", "warn", "off")
SEVERITIES = ("fail", "warn", "off", "required")
CHECK_NAMES = ("worktree", "dco", "verified", "behind", "conflicts",
               "secrets", "title", "template", "ai_disclosure",
               "issue_link", "proof", "cla",
               # schema v2 checks (default off; configuring the matching
               # section activates them, see cli.run_check)
               "commit_message", "body_semantics", "target_branch",
               "changelog", "companion", "generated", "path_rules",
               "license_header", "command_coverage", "pr_size",
               "media_evidence", "breaking_change", "process_reminders",
               "homu_ignore", "lockfile_scope")

DEFAULTS = {
    "worktree": "warn", "dco": "off", "verified": "off",
    "behind": "warn", "conflicts": "required", "secrets": "required",
    "title": "off", "template": "off", "ai_disclosure": "off",
    "issue_link": "off", "proof": "off", "cla": "off",
    "commit_message": "off", "body_semantics": "off",
    "target_branch": "off", "changelog": "off", "companion": "off",
    "generated": "off", "path_rules": "off", "license_header": "off",
    "command_coverage": "off", "pr_size": "off", "media_evidence": "off",
    "breaking_change": "off", "process_reminders": "off", "homu_ignore": "off",
    "lockfile_scope": "off",
}

# Enum validation: (section, field) -> allowed values. A value outside
# the set is a preset authoring error: report it clearly, do not guess.
ENUMS = {
    ("legal", "mode"): ("none", "dco", "cla", "cla_dual", "originality"),
    ("legal", "license_header"): ("required", "warn", "off"),
    ("title", "grammar"): (
        "conventional", "conventional_scoped", "package_prefix",
        "subsystem_prefix", "area_prefix", "gh_issue", "jira_prefix",
        "bracket_tag", "imperative_no_prefix", "scoped", "regex", "free"),
    ("commits", "grammar"): (
        "conventional", "conventional_scoped", "package_prefix",
        "subsystem_prefix", "area_prefix", "gh_issue", "jira_prefix",
        "bracket_tag", "imperative_no_prefix", "scoped", "regex", "free"),
    ("commits", "final_message_source"): ("commits", "pr_title_body"),
    ("commits", "history_strategy"): (
        "rebase_squash", "incremental", "single_commit", "any"),
    ("commits", "merge_commits"): ("fail", "warn", "allow"),
    ("pr_body", "issue_link_mode"): (
        "none", "warn", "required", "one_of", "approved_assigned",
        "coordination"),
    ("pr_body", "release_note"): (
        "none", "section", "label", "fenced_block", "changelog_block",
        "fragment", "changie", "changeset",
        "bot_generated_do_not_write"),
    ("pr_body", "issue_ref_location"): ("body_only", "title_only", "any"),
    ("ai", "mode"): (
        "none_unknown", "required_section", "required_trailer",
        "forbidden_trailer", "should_disclose", "optional",
        "disclaimer_sentence", "human_accountability"),
    ("process", "design_gate"): (
        "none", "kip", "rfc", "proposal", "actionable_issue",
        "approved_assigned", "milestone", "issue_first"),
    ("process", "draft_policy"): ("allow", "forbidden", "no_triage"),
    ("process", "trivial_pr"): ("allow", "discouraged"),
    # Lesson 2026-12: whole repos can be closed to external PRs
    # (pydantic/hono/zod/openai-java) or help-wanted-only (cli/cli).
    ("process", "external_pr"): ("open", "closed", "collaborator_only",
                                 "help_wanted_only", "unknown"),
    ("path_rules", "test_pairing"): ("warn", "required", "off"),
    # Coverage gate semantics differ per repo (2026-12 sampling):
    # codecov/patch required (grpc-java) vs warning-only (django).
    ("path_rules", "coverage_gate"): ("warn", "required", "off"),
    ("path_rules", "lockfile_scope"): ("warn", "off"),
    # Hard gate (phase 1): opt-in specs ship in built-in presets;
    # "required" forces the gate even without --gate / gate file.
    ("gate", "mode"): ("required", "opt-in", "off"),
    ("gate", "proof_package"): ("built", "source", "any"),
    ("gate", "proof_trigger"): ("natural-timer", "manual", "any"),
    ("gate", "proof_endpoint"): ("mock", "real-model", "any"),
}
SECTIONS = ("checks", "legal", "title", "commits", "branch",
            "branch_routing", "pr_body", "path_rules", "ai", "process",
            "gate")
TABLE_ARRAYS = ("fragments", "companion", "generated", "commands",
                "license_header", "branch_routing_rules", "lockfile",
                "author_exemptions", "conditional_sections")
TOP_KEYS = ("name", "description", "last_verified", "notes",
            "base_branch")
# Known fields per section (for unknown-field warnings). Dynamic keys
# command_values_<cmd> / field_enums_<field> in [pr_body] are allowed.
SECTION_KEYS = {
    "legal": {"mode", "cla_names", "cla_url", "email_must_match",
              "required_trailers", "forbidden_trailers",
              "license_header", "license_header_extensions",
              "license_header_paths", "license_header_template",
              "severity"},
    "title": {"grammar", "types", "scopes", "scope_required",
              "scope_vocab_from_dirs", "scope_must_match_changed_paths",
              "forbidden_prefixes", "max_length", "min_length",
              "subject_lowercase",
              "subject_uppercase_first", "no_trailing_period", "regex",
              "severity"},
    "commits": {"grammar", "final_message_source", "history_strategy",
                "merge_commits", "forbid_fixup", "body_wrap",
                "body_required", "blank_line_after_subject",
                "forbidden_patterns", "required_trailers",
                "forbidden_trailers", "max_subject_length",
                "subject_lowercase", "subject_uppercase_first",
                "no_trailing_period", "regex", "types", "scopes",
                "scope_required", "scope_must_match_changed_paths",
                "forbidden_prefixes", "max_length", "min_length",
                "severity"},
    "branch": {"target", "severity"},
    "pr_body": {"required_sections", "forbidden_sections",
                "checklist_must_check", "checklist_required_first_n",
                "checklist_section", "exactly_one_groups",
                "min_description_words", "placeholders",
                "required_commands", "issue_link_mode",
                "issue_verbs_allowed", "issue_verbs_forbidden",
                "issue_ref_location", "release_note",
                "release_note_section", "release_note_types",
                "release_note_none", "release_note_labels_one_of",
                "release_note_label_command",
                "forbid_changelog_paths", "screenshots_when_globs",
                "screenshot_variants", "api_globs",
                "breaking_section_required_when_api_changed",
                "fragment_exempt_globs", "fragment_exempt_labels",
                "require_negative_control",
                "require_not_tested_declaration", "homu_ignore", "severity"},
    "path_rules": {"forbidden_paths", "frozen_paths", "test_pairing",
                   "test_globs", "source_globs", "lockfile_pairs",
                   "api_globs", "test_line_ratio_min", "coverage_gate",
                   "lockfile_scope", "severity"},
    "ai": {"mode", "section_name", "min_description_words",
           "disclaimer_pattern", "autonomous_forbidden",
           "first_time_agent_forbidden", "forbidden_trailer",
           "severity"},
    "process": {"design_gate", "draft_policy", "trivial_pr",
                "external_pr", "occupancy_recheck",
                "new_contributor_pr_cap", "ok_to_test_gate",
                "cla_label_may_conflict", "review_trigger",
                "perf_benchmark_trigger", "review_platform",
                "external_ci", "stale_after_days", "stale_close_days",
                "sibling_implementations", "negative_control_matrix",
                "perf_size_evidence", "fixup_commits",
                "ci_skip_title_prefix", "pr_stack_max",
                "backport_title", "backport_by_maintainer",
                "pr_body_hint", "ai_title_marker",
                "edited_review_reread", "reuse_existing_parser", "mock_keep_production_path", "proof_spec_table", "saved_data_compat_decision", "sibling_char_class_matrix", "patch_narrowing_coverage", "conflict_resolution_route", "first_contributor_ci_approval",
                "size_warn_lines", "size_warn_files", "size_fail_lines",
                "size_fail_files", "trivial_max_lines", "stack_max",
                "scope_warn_dirs", "labels_suggest", "breaking_api_globs",
                "severity"},
    "gate": {"mode", "proof_required", "proof_package",
             "proof_trigger", "proof_endpoint",
             "proof_state_source_forbidden",
             "proof_required_scenarios", "entries_required",
             "proof_required_entries", "baseline_required",
             "typecheck_required", "severity"},
}


# ---------------------------------------------------------------- TOML
def _strip_comment(line):
    """Remove a trailing # comment that is outside any string."""
    out, quote, esc = [], None, False
    for ch in line:
        if esc:
            out.append(ch)
            esc = False
            continue
        if ch == "\\" and quote == '"':
            out.append(ch)
            esc = True
            continue
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            out.append(ch)
            continue
        if ch == "#":
            break
        out.append(ch)
    return "".join(out).rstrip()


def _split_top(text):
    """Split on commas that are not inside strings/brackets/braces."""
    parts, buf, quote, esc, depth = [], [], None, False, 0
    for ch in text:
        if esc:
            buf.append(ch)
            esc = False
            continue
        if ch == "\\" and quote == '"':
            buf.append(ch)
            esc = True
            continue
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
            continue
        buf.append(ch)
    if "".join(buf).strip():
        parts.append("".join(buf))
    return parts


def _parse_value(val):
    val = val.strip()
    if val.startswith('"') and val.endswith('"') and len(val) >= 2:
        # TOML basic strings share JSON escapes for our subset
        import json
        try:
            return json.loads(val)
        except ValueError:
            return val[1:-1]
    if val.startswith("'") and val.endswith("'") and len(val) >= 2:
        return val[1:-1]  # literal string: no escapes
    if val in ("true", "false"):
        return val == "true"
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_value(p) for p in _split_top(inner)]
    if val.startswith("{") and val.endswith("}"):
        table = {}
        for part in _split_top(val[1:-1]):
            m = re.match(r"^\s*([A-Za-z0-9_-]+)\s*=\s*(.+)$", part, re.S)
            if not m:
                raise ValueError("unsupported inline table entry: %r" % part)
            table[m.group(1)] = _parse_value(m.group(2))
        return table
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", val):
        return val  # bare TOML date: keep ISO string (gate expires)
    try:
        return int(val.replace("_", ""))
    except ValueError:
        pass
    try:
        return float(val)
    except ValueError:
        pass
    raise ValueError("unsupported TOML value: %r" % val)


def _balanced(text):
    depth, quote, esc = 0, None, False
    for ch in text:
        if esc:
            esc = False
            continue
        if ch == "\\" and quote == '"':
            esc = True
            continue
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
    return depth <= 0 and quote is None


def _parse_toml_fallback(text):
    """TOML subset for Python 3.10: [section], [a.b], [[table-array]],
    key = string|bool|int|float|array (nested, multi-line)|inline table.
    Enough for every preset in docs/preset-schema.md; anything else is a
    clear ValueError, never a silent misparse."""
    root, cur = {}, None
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        i += 1
        line = _strip_comment(raw).strip()
        if not line:
            continue
        if line.startswith("[[") and line.endswith("]]"):
            name = line[2:-2].strip()
            entry = {}
            parts = [p.strip() for p in name.split(".")]
            node = root
            for part in parts[:-1]:
                node = node.setdefault(part, {})
                if not isinstance(node, dict):
                    raise ValueError("preset: %r used as both table "
                                     "and table-array" % name)
            node.setdefault(parts[-1], [])
            if not isinstance(node[parts[-1]], list):
                raise ValueError("preset: %r used as both table and "
                                 "table-array" % name)
            node[parts[-1]].append(entry)
            cur = entry
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip()
            cur = root
            for part in name.split("."):
                cur = cur.setdefault(part.strip(), {})
                if not isinstance(cur, dict):
                    raise ValueError("preset: section %r conflicts with "
                                     "an earlier value" % name)
            continue
        m = re.match(r"^([A-Za-z0-9_-]+)\s*=\s*(.+)$", line, re.S)
        if not m:
            raise ValueError("unsupported TOML line: %r" % raw)
        key, val = m.group(1), m.group(2).strip()
        while not _balanced(val) and i < len(lines):
            val += "\n" + _strip_comment(lines[i]).strip()
            i += 1
        if not _balanced(val):
            raise ValueError("unbalanced TOML value for key %r" % key)
        (cur if cur is not None else root)[key] = _parse_value(val)
    return root


def parse_toml(text):
    if tomllib is not None:
        try:
            return tomllib.loads(text)
        except Exception as exc:  # TOMLDecodeError etc: one clear error
            raise ValueError("invalid preset TOML: %s" % exc)
    return _parse_toml_fallback(text)


# ---------------------------------------------------------------- preset
class Preset:
    def __init__(self, data, source):
        if not isinstance(data, dict):
            raise ValueError("preset %s: top level must be a table" % source)
        self.data = data
        self.name = data.get("name", "custom")
        self.description = data.get("description", "")
        self.last_verified = data.get("last_verified", "unknown")
        self.notes = data.get("notes", "")
        branch = data.get("branch") or {}
        self.base_branch = data.get("base_branch") or branch.get("target")
        self.source = source
        # Locked safety boundaries (configgov) are enforced at load
        # so every entry point inherits the same floor.
        from .configgov import enforce_locked
        enforce_locked(data, source)
        self.warnings = self._collect_warnings(data, source)
        self._validate_enums(data, source)
        self._validate_types(data, source)
        checks = data.get("checks", {}) or {}
        if not isinstance(checks, dict):
            raise ValueError("preset %s: [checks] must be a table" % source)
        self.raw_checks = dict(checks)
        self.modes = {}
        for name in CHECK_NAMES:
            mode = checks.get(name, DEFAULTS[name])
            if mode not in MODES:
                raise ValueError("preset %s: check %s has invalid mode %r "
                                 "(expected one of %s)"
                                 % (source, name, mode, MODES))
            self.modes[name] = mode
        for name in checks:
            if name not in CHECK_NAMES:
                self.warnings.append("unknown check %r in [checks] ignored"
                                     % name)

    # -- validation helpers
    def _collect_warnings(self, data, source):
        warnings = []
        for key in data:
            if key in TOP_KEYS or key in SECTIONS or key in TABLE_ARRAYS:
                continue
            warnings.append("unknown top-level field %r ignored" % key)
        for section, known in SECTION_KEYS.items():
            table = data.get(section)
            if table is None:
                continue
            if not isinstance(table, dict):
                raise ValueError("preset %s: [%s] must be a table"
                                 % (source, section))
            for key in table:
                if key in known:
                    continue
                if section == "pr_body" and (
                        key.startswith("command_values_")
                        or key.startswith("field_enums_")):
                    continue
                warnings.append("unknown field %s.%s ignored"
                                % (section, key))
            sev = table.get("severity")
            if sev is not None and sev not in SEVERITIES:
                raise ValueError(
                    "preset %s: [%s] severity %r invalid (expected %s)"
                    % (source, section, sev, SEVERITIES))
        for name in TABLE_ARRAYS:
            value = data.get(name)
            if value is not None and not isinstance(value, list):
                raise ValueError("preset %s: [[%s]] must be a table array"
                                 % (source, name))
        return warnings

    def _validate_types(self, data, source):
        """Bad types/regexes are preset authoring errors: one clear
        ValueError at load time, never a crash mid-check."""
        int_fields = {
            ("title", "max_length"), ("commits", "body_wrap"),
            ("commits", "max_subject_length"),
            ("pr_body", "min_description_words"),
            ("pr_body", "checklist_required_first_n"),
            ("ai", "min_description_words"),
            ("process", "size_warn_lines"), ("process", "size_warn_files"),
            ("process", "size_fail_lines"), ("process", "size_fail_files"),
            ("process", "trivial_max_lines"), ("process", "stack_max"),
            ("process", "scope_warn_dirs"),
        }
        bool_fields = {
            ("legal", "email_must_match"), ("title", "scope_required"),
            ("title", "scope_must_match_changed_paths"),
            ("title", "subject_lowercase"),
            ("title", "subject_uppercase_first"),
            ("title", "no_trailing_period"), ("commits", "forbid_fixup"),
            ("commits", "body_required"),
            ("commits", "blank_line_after_subject"),
            ("pr_body", "checklist_must_check"),
            ("pr_body", "breaking_section_required_when_api_changed"),
            ("pr_body", "require_negative_control"),
            ("pr_body", "require_not_tested_declaration"),
            ("pr_body", "homu_ignore"),
            ("process", "ok_to_test_gate"),
            ("process", "cla_label_may_conflict"),
            ("process", "sibling_implementations"),
            ("process", "negative_control_matrix"),
            ("process", "perf_size_evidence"),
            ("process", "fixup_commits"),
            ("process", "backport_by_maintainer"),
            ("process", "edited_review_reread"),
            ("process", "reuse_existing_parser"),
            ("process", "mock_keep_production_path"),
            ("process", "proof_spec_table"),
            ("process", "saved_data_compat_decision"),
            ("process", "sibling_char_class_matrix"),
            ("process", "patch_narrowing_coverage"),
            ("process", "conflict_resolution_route"),
            ("process", "first_contributor_ci_approval"),

            ("gate", "proof_required"), ("gate", "entries_required"),
            ("gate", "baseline_required"),
            ("gate", "typecheck_required"),
            ("ai", "autonomous_forbidden"),
            ("ai", "first_time_agent_forbidden"),
        }
        for section, field in int_fields | bool_fields:
            table = data.get(section) or {}
            if not isinstance(table, dict) or field not in table:
                continue
            want = int if (section, field) in int_fields else bool
            if not isinstance(table[field], want) or \
                    (want is int and isinstance(table[field], bool)):
                raise ValueError(
                    "preset %s: [%s] %s must be %s, got %r"
                    % (source, section, field, want.__name__,
                       table[field]))
        process = data.get("process") or {}
        if isinstance(process, dict):
            # Sampling 2026-12-23: string process reminders must be
            # non-empty; stale day counts positive ints.
            for field in ("review_trigger", "perf_benchmark_trigger",
                          "review_platform", "external_ci",
                          "ci_skip_title_prefix", "backport_title",
                          "pr_body_hint", "ai_title_marker"):
                if field in process:
                    val = process[field]
                    if not isinstance(val, str) or not val.strip():
                        raise ValueError(
                            "preset %s: [process] %s must be a "
                            "non-empty string, got %r"
                            % (source, field, val))
            for field in ("stale_after_days", "stale_close_days",
                          "pr_stack_max"):
                if field in process:
                    val = process[field]
                    if not isinstance(val, int) \
                            or isinstance(val, bool) or val <= 0:
                        raise ValueError(
                            "preset %s: [process] %s must be a "
                            "positive integer, got %r"
                            % (source, field, val))
        # Sampling 2026-12-26 (kafka PR linter): a title length
        # floor is a positive int, same discipline as the cap.
        for section in ("title", "commits"):
            table = data.get(section) or {}
            if isinstance(table, dict) and "min_length" in table:
                val = table["min_length"]
                if not isinstance(val, int) \
                        or isinstance(val, bool) or val <= 0:
                    raise ValueError(
                        "preset %s: [%s] min_length must be a "
                        "positive integer, got %r"
                        % (source, section, val))
        gate = data.get("gate") or {}
        if isinstance(gate, dict):
            # Entry vocabulary / scenario ids / forbidden sources are
            # name lists; a bare string would iterate per character
            # and silently require nonsense entries.
            for field in ("proof_required_entries",
                          "proof_required_scenarios",
                          "proof_state_source_forbidden"):
                value = gate.get(field)
                if value is not None and (not isinstance(value, list)
                        or not all(isinstance(v, str) and v.strip()
                                   for v in value)):
                    raise ValueError(
                        "preset %s: [gate] %s must be a list of "
                        "non-empty strings, got %r"
                        % (source, field, value))
        pr_body = data.get("pr_body") or {}
        if isinstance(pr_body, dict):
            n = pr_body.get("checklist_required_first_n")
            if n is not None and (not isinstance(n, int)
                                  or isinstance(n, bool) or n < 0):
                raise ValueError(
                    "preset %s: [pr_body] checklist_required_first_n "
                    "must be a non-negative integer, got %r" % (source, n))
        for entry in data.get("author_exemptions", []) or []:
            if not isinstance(entry, dict):
                raise ValueError("preset %s: [[author_exemptions]] entries "
                                 "must be tables" % source)
            for check in entry.get("checks", []) or []:
                if check not in CHECK_NAMES:
                    raise ValueError(
                        "preset %s: author_exemptions check %r is not a "
                        "known check" % (source, check))
            for field in ("names", "emails", "domains",
                          "subject_prefixes", "body_contains"):
                value = entry.get(field)
                if value is not None and (not isinstance(value, list)
                        or not all(isinstance(v, str) for v in value)):
                    raise ValueError(
                        "preset %s: author_exemptions.%s must be a list "
                        "of strings" % (source, field))
        for entry in data.get("conditional_sections", []) or []:
            if not isinstance(entry, dict):
                raise ValueError("preset %s: [[conditional_sections]] "
                                 "entries must be tables" % source)
            for field in ("when_section", "require_section"):
                if not isinstance(entry.get(field), str)                         or not entry.get(field):
                    raise ValueError(
                        "preset %s: conditional_sections.%s is required"
                        % (source, field))
            words = entry.get("min_words", 0)
            if not isinstance(words, int) or isinstance(words, bool)                     or words < 0:
                raise ValueError(
                    "preset %s: conditional_sections.min_words must be "
                    "a non-negative integer" % source)
        regex_fields = [(data.get("title") or {}, "regex"),
                        (data.get("commits") or {}, "regex"),
                        (data.get("ai") or {}, "disclaimer_pattern")]
        regex_fields += [(e, "pattern")
                         for e in data.get("fragments", []) or []
                         if isinstance(e, dict)]
        regex_fields += [(e, "require_body_link")
                         for e in data.get("companion", []) or []
                         if isinstance(e, dict)]
        for table, field in regex_fields:
            if isinstance(table, dict) and table.get(field):
                try:
                    re.compile(table[field])
                except re.error as exc:
                    raise ValueError(
                        "preset %s: invalid regex in %s %r: %s"
                        % (source, field, table[field], exc))

    def _validate_enums(self, data, source):
        for (section, field), allowed in ENUMS.items():
            table = data.get(section) or {}
            if not isinstance(table, dict):
                continue
            value = table.get(field)
            if value is not None and value not in allowed:
                raise ValueError(
                    "preset %s: [%s] %s = %r is not one of %s"
                    % (source, section, field, value, ", ".join(allowed)))

    # -- accessors
    def mode(self, check):
        return self.modes[check]

    def section(self, name):
        value = self.data.get(name)
        return value if isinstance(value, dict) else {}

    def table_array(self, name):
        value = self.data.get(name)
        if isinstance(value, list):
            return [v for v in value if isinstance(v, dict)]
        return []

    def has_section(self, name):
        return isinstance(self.data.get(name), dict) and bool(self.data[name])

    def status_for(self, check, section=None, default="warn"):
        """Resolve FAIL/WARN/None(off) for a check.

        Precedence: explicit [checks] entry > section severity >
        default. "required" and "fail" both mean FAIL."""
        if check in self.raw_checks:
            mode = self.raw_checks[check]
        elif section and self.section(section).get("severity"):
            mode = self.section(section)["severity"]
        else:
            mode = default
        if mode == "off":
            return None
        return "FAIL" if mode in ("required", "fail") else "WARN"


def builtin_names():
    here = os.path.join(os.path.dirname(__file__), "preset_data")
    return sorted(f[:-5] for f in os.listdir(here) if f.endswith(".toml"))


def preset_summary(preset):
    """One-row summary for --list-presets / README table generation.

    Derived only from what the preset actually configures; legacy
    [checks]-only presets report their gate modes, never guessed policy.
    """
    legal = preset.section("legal")
    legal_mode = legal.get("mode")
    if legal_mode == "none" and legal.get("cla_names"):
        legal_mode = "cla-optional"
    if legal_mode is None:
        if preset.mode("dco") != "off":
            legal_mode = "dco"
        elif preset.mode("cla") != "off":
            legal_mode = "cla"
        elif preset.mode("verified") != "off":
            legal_mode = "verified-signatures"
        else:
            legal_mode = "none"
    title = preset.section("title")
    grammar = title.get("grammar") or (
        "conventional" if preset.mode("title") != "off" else "free")
    ai = preset.section("ai")
    ai_mode = ai.get("mode") or (
        "required_section" if preset.mode("ai_disclosure") != "off"
        else "none_unknown")
    pr_body = preset.section("pr_body")
    changelog = pr_body.get("release_note") or (
        "fragment" if preset.table_array("fragments") else "none")
    return {
        "name": preset.name,
        "description": preset.description,
        "legal": legal_mode,
        "title_grammar": grammar,
        "ai_mode": ai_mode,
        "changelog": changelog,
        "target_branch": (preset.section("branch").get("target")
                          or preset.base_branch or ""),
        "last_verified": preset.last_verified,
    }


def builtin_presets():
    return [load_preset(name) for name in builtin_names()]


def load_preset(name=None, path=None):
    if path:
        with open(path, encoding="utf-8") as fh:
            return Preset(parse_toml(fh.read()), path)
    name = name or "generic"
    here = os.path.join(os.path.dirname(__file__), "preset_data", name + ".toml")
    if not os.path.isfile(here):
        raise ValueError("unknown preset %r (built-in: %s; or use --preset-file)"
                         % (name, ", ".join(builtin_names())))
    with open(here, encoding="utf-8") as fh:
        return Preset(parse_toml(fh.read()), "builtin:" + name)
