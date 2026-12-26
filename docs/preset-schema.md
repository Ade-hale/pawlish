# Preset schema v3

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
min_length = 15                    # title floor (kafka linter: 15-120)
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
forbid_fixup = true         # false: "fixup! <subject>" allowed and
                            # the inner subject is grammar-checked
                            # (wip!/squash! stay flagged either way)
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
checklist_required_first_n = 5     # schema v3: only first N required,
checklist_section = "Checklist"    # rest if-applicable (Django)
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
# changeset files present in the diff are content-checked:
# frontmatter bump patch|minor|major per package + summary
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

[[author_exemptions]]              # schema v3: exempt commits from checks
checks = ["dco"]
names = ["*[bot]"]                 # fnmatch on author name
emails = ["bot@example.com"]       # fnmatch on author email
domains = ["example.com"]          # fnmatch on email domain
subject_prefixes = ["deps:"]       # commit subject prefix
body_contains = ["Backport-PR-URL:"]  # marker anywhere in message

[[conditional_sections]]           # schema v3: checked box -> section
when_section = "AI Assistance Disclosure (REQUIRED)"
when_checked_contains = "If AI tools were used"  # substring, any case
require_section = "AI Assistance Disclosure (REQUIRED)"
min_words = 5                      # prose words in that section only,
                                   # checkbox lines excluded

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
# Sampling reminders (WARN only, platform state never guessed):
perf_size_evidence = true   # benchmark + bundle-size delta in body
fixup_commits = true        # feedback as fixup! commits, autosquashed
ci_skip_title_prefix = "[no-ci]"  # title prefix that disables CI
pr_stack_max = 9            # max PRs in one stack
backport_title = "[X.Y] <original title> (GH-NNNNNN)"
backport_by_maintainer = true  # PRs target default branch only;
                               # maintainers backport, no DIY cherry-pick PRs
pr_body_hint = "What? / Why? / How?"  # repo PR-body form reminder
ai_title_marker = "🤖🤖🤖"  # agent submissions self-disclose in title;
                               # body AI disclosure + human-crafted text
# Review-round lessons (WARN only, opt-in per repo, never generic
# hard rules): edited bot review holds the blocking reasons;
# reuse the repo parser; mocks keep the real helper; proof spec
# checked item by item; saved-data intent = maintainer either/or;
# sibling char-class matrix; patch narrowing vs old coverage;
# conflicted branch web-resolve route; first-contributor CI
# approval gate (blocked != red).
edited_review_reread = true
reuse_existing_parser = true
mock_keep_production_path = true
proof_spec_table = true
saved_data_compat_decision = true
sibling_char_class_matrix = true
patch_narrowing_coverage = true
conflict_resolution_route = true
first_contributor_ci_approval = true
labels_suggest = []
breaking_api_globs = ["src/api/**"]
severity = "warn"
```

```toml
[gate]
# Hard gate phase 1 (pawlish check --gate; manual "Hard gate").
# mode: opt-in (spec only, runs on --gate or gate file) |
# required (always runs) | off. Built-ins ship opt-in; one repo's
# proof spec never becomes generic policy.
mode = "opt-in"
proof_required = true
proof_package = "built"          # built | source | any
proof_trigger = "natural-timer"  # natural-timer | manual | any
proof_endpoint = "any"           # mock | real-model | any
proof_state_source_forbidden = ["hand-constructed", "fresh-store"]
proof_required_scenarios = []    # scenario ids every gate must declare
entries_required = true          # [[proof.entry]] matrix mandatory:
                                 # every entry reaching the change,
                                 # really run (built/live/real/e2e/
                                 # integration method class); unit
                                 # evidence and residual anchors do
                                 # not count, waiver only
baseline_required = true         # [[proof.baseline]] same-input
                                 # old-vs-branch diff per entry;
                                 # changed behaviour without an
                                 # intended-change verdict + reason
                                 # FAILs (new-expectation tests
                                 # vouch for their own assumption)
typecheck_required = true        # [[proof.typecheck]] shard(s)
                                 # covering touched files run to
                                 # pass; timeout/residual FAILs,
                                 # waiver only
proof_required_entries = []      # entry-name vocabulary every gate
                                 # must declare (change-specific
                                 # names belong in the gate file's
                                 # proof.required_entries, not here,
                                 # unless the repo truly fixes them)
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
- **Checklist first-N (v3).** `checklist_required_first_n` requires
  only the first N boxes (optionally scoped by `checklist_section`);
  later items are if-applicable and never reported. N=0 disables;
  fewer items than N is itself an issue.
- **Author exemptions (v3).** `[[author_exemptions]]` exempts commits
  from named checks by author name/email/domain fnmatch, subject
  prefix, or a body marker (bot/deps/backport DCO exemptions).
  Identity is matched, never guessed; unconfigured means no exemption.
- **Conditional sections (v3).** `[[conditional_sections]]` triggers
  when a checked box in `when_section` contains
  `when_checked_contains`; then `require_section` must exist and hold
  at least `min_words` prose words counted in that section only.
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
启发式检查默认 WARN。v3 新增：checklist 前 N 项必填（其余
if-applicable）、作者/提交豁免（bot/deps/backport 免 DCO 等）、
条件必填节（勾选触发、字数按节计）。完整字段与示例见上文与
内置 `preset_data/`（kubernetes/go/django 等 19 个，政策只用已核实内容；贡献指南见 preset-contributing.md）。
