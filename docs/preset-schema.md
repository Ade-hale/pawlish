# Preset schema v2

[中文摘要](#中文摘要) · Examples: built-ins in `src/pawlish/preset_data/` (`pawlish --list-presets`)

A preset is one TOML file describing what a repository actually
enforces. Policy is never guessed: unconfigured checks stay silent,
unverified policy stays `off` with a note, and every preset carries a
`last_verified` date. Old presets with only `[checks]` keep working
unchanged.

**Activation rule.** Configuring a section activates its check
(`[title]`/`[commits]` → `commit_message`, `[ai]` → `ai_disclosure`,
`[[companion]]` → `companion`, …). The generic preset configures none
of them, so it never invents policy. `[checks]` remains the master
gate and overrides section severity.

**Severity.** Each section accepts `severity = "fail" | "warn" |
"off"`; `[checks]` entries accept `required | warn | off`
(`required` = FAIL). Precedence: explicit `[checks]` > section
severity > check default (heuristics default to WARN). Unknown fields
are reported as preset warnings and ignored; bad enum values are a
clear error (exit 2), never a traceback.

## Complete example

```toml
name = "my-repo"
description = "What this repo enforces."
last_verified = "2026-12-17"
notes = "Unverified policy stays off."

[checks]                 # master gate, backward compatible
worktree = "warn"
behind = "warn"
conflicts = "required"
secrets = "required"
proof = "warn"
# dco/verified/title/template/ai_disclosure/issue_link/cla plus the
# v2 checks below can also be gated here explicitly.

[legal]
mode = "cla"             # none | dco | cla | cla_dual | originality
cla_names = ["Meta CLA", "Linux Foundation EasyCLA"]  # cla_dual
cla_url = "https://..."
email_must_match = true
required_trailers = []   # e.g. ["Signed-off-by"]
forbidden_trailers = ["Co-authored-by"]  # reverse-polarity repos
license_header = "warn"  # required | warn | off (new files only)
license_header_extensions = [".go", ".py"]
license_header_paths = ["src/**"]
license_header_template = "Copyright {year} The Example Authors"

[title]
grammar = "conventional_scoped"
# conventional | conventional_scoped | package_prefix |
# subsystem_prefix | area_prefix | gh_issue | jira_prefix |
# bracket_tag | imperative_no_prefix | scoped | regex | free
types = ["feat", "fix", "docs"]
scopes = ["core", "api"]           # whitelist; empty = any
scope_required = true
scope_must_match_changed_paths = true  # monorepo scope = package dir
forbidden_prefixes = ["feat:", "fix:"] # anti-Conventional repos
max_length = 72
subject_lowercase = false
subject_uppercase_first = false
no_trailing_period = false
regex = "^..."                     # grammar = "regex"
severity = "warn"

[commits]
grammar = "conventional"           # defaults to [title] grammar
final_message_source = "commits"   # or "pr_title_body" (Gerrit-style)
history_strategy = "any"           # rebase_squash | incremental |
                                   # single_commit | any
merge_commits = "warn"             # fail | warn | allow
forbid_fixup = true
body_wrap = 72
body_required = false
forbidden_patterns = ["closing-keyword", "mention", "github-ref"]
required_trailers = []
forbidden_trailers = []
severity = "warn"

[branch]
target = "main"                    # kafka: trunk, HA: dev, next: canary
severity = "warn"

[branch_routing]                   # label or title type -> target
feat = "minor"

[[branch_routing_rules]]           # or glob/label/type rules
label = "new API goes to minor"
when_globs = ["src/api/**"]
when_labels = ["api"]
when_title_types = ["feat"]
target = "minor"

[pr_body]
required_sections = ["Summary", "Test plan"]
forbidden_sections = ["# Summary"]
checklist_must_check = true
exactly_one_groups = ["Type of change"]
min_description_words = 20
placeholders = ["[REPLACE ME]"]
required_commands = ["/kind"]
command_values_kind = ["bug", "feature", "cleanup"]
field_enums_risk_level = ["Low", "Medium", "High"]
issue_link_mode = "required"
# none | warn | required | one_of | approved_assigned | coordination
issue_verbs_allowed = ["Fixes", "Updates"]
issue_verbs_forbidden = ["Resolves", "Close"]
issue_ref_location = "body_only"   # body_only | title_only | any
release_note = "fenced_block"
# none | section | label | fenced_block | changelog_block |
# fragment | changie | changeset | bot_generated_do_not_write
release_note_section = "Release notes"
release_note_types = ["FEATURE", "BUGFIX"]
release_note_none = "NONE"
release_note_labels_one_of = ["release notes: *", "topic: not user facing"]
forbid_changelog_paths = ["CHANGELOG.md"]
screenshots_when_globs = ["src/ui/**"]
screenshot_variants = ["light", "dark"]
api_globs = ["src/api/**"]
breaking_section_required_when_api_changed = true
severity = "warn"

[[fragments]]                      # changelog fragment files
dir = "Misc/NEWS.d/next"
pattern = '^\d{4}-\d{2}-\d{2}\.gh-issue-(\d+)\..+\.rst$'
sections = ["Library", "Tests"]    # optional allowed subdirs
issue_must_match = true

[[companion]]                      # change X requires change Y
label = "API change needs goldens"
when_globs = ["src/api/**"]
require_globs = ["tests/goldens/**"]
require_body_link = "goldens"      # regex; body link can satisfy
severity = "warn"

[[generated]]                      # source <-> generated pairs
source_globs = ["src/**/modular_*.py"]
generated_globs = ["src/**/modeling_*.py"]
regen_command = "make fix-repo"    # hint only, never executed
severity = "warn"

[[commands]]                       # proof coverage only, NEVER run
name = "lint"
command = "make lint"
when_globs = ["src/**"]

[[license_header]]                 # per-path header rules (optional)
paths = ["x-pack/**"]
extensions = [".java"]
template = "Copyright {year} Example BV"

[path_rules]
forbidden_paths = ["CHANGELOG.md", "integration-cli/**"]
frozen_paths = ["api/go1*.txt"]
test_pairing = "warn"              # warn | required | off
source_globs = ["src/**"]
test_globs = ["tests/**"]
lockfile_pairs = [["Cargo.toml", "Cargo.lock"], ["go.mod", "go.sum"]]
api_globs = ["src/api/**"]
severity = "warn"

[ai]
mode = "required_section"
# none_unknown | required_section | required_trailer |
# forbidden_trailer | should_disclose | optional |
# disclaimer_sentence | human_accountability
section_name = "Agent details"
min_description_words = 5
autonomous_forbidden = true
first_time_agent_forbidden = false
severity = "warn"

[process]
design_gate = "none"
# none | kip | rfc | proposal | actionable_issue |
# approved_assigned | milestone | issue_first
draft_policy = "allow"             # allow | forbidden | no_triage
trivial_pr = "allow"               # allow | discouraged
size_warn_lines = 2000
size_warn_files = 200
size_fail_lines = 5000
stack_max = 10
scope_warn_dirs = 4
labels_suggest = []
breaking_api_globs = ["src/api/**"]
severity = "warn"
```

## Semantics worth knowing

- **Reverse polarity is first-class.** `ai.mode =
  "forbidden_trailer"` FAILs on an agent trailer and never demands
  disclosure; `legal.forbidden_trailers = ["Signed-off-by"]` models
  repos that ban DCO trailers. `ai.mode = "none_unknown"` and
  `title.grammar = "free"` never report.
- **`required_trailer` cannot FAIL a human-only PR.** Locally we
  cannot know whether AI was used, so: trailer present = PASS,
  body disclosure without trailer = issue, neither = WARN reminder.
- **`bot_generated_do_not_write` never reports a missing entry.**
  It only flags direct `CHANGELOG.md` edits.
- **`[[commands]]` are never executed.** A preset is untrusted
  repository input; `command_coverage` only reads
  `.pawlish/records.jsonl` and checks a matching command was
  recorded at current HEAD with exit 0. Record it yourself:
  `pawlish record -- make lint`.
- **Heuristics default to WARN** (size, trivial, test pairing,
  companion/generated). Deterministic rules can be `fail`.
- **Labels** for label-gated release notes / routing come from
  `--labels 'a,b'`; without it those checks report UNKNOWN, not FAIL.
- Python 3.10 uses a built-in TOML-subset parser (sections, table
  arrays, nested/multi-line arrays, inline tables); 3.11+ uses
  `tomllib`. Both are tested to agree on the examples above.

## 中文摘要

preset 是描述「这个仓库真正强制什么」的 TOML 文件。没配置的检查
保持沉默，未核实的政策保持 `off` 并注明，`last_verified` 必填。
配置了某个 section 就激活对应检查，`[checks]` 仍是总闸且优先级
最高；generic preset 不配置任何政策 section，所以绝不乱报。
反极性是一等公民：`ai.mode="forbidden_trailer"` 时有 AI trailer
才 FAIL、无披露不报；`none_unknown`/`free` 永不报告。
`[[commands]]` 只核对 record 记录、绝不执行（preset 是不可信输入）。
启发式检查默认 WARN。完整字段与示例见上文与
内置 `preset_data/`（kubernetes/go/django 等 15 个，政策只用已核实内容；贡献指南见 preset-contributing.md）。
