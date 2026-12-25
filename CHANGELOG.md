# Changelog

All notable changes to Pawlish （一把过） are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Hard gate baseline diff + typecheck shards (`baseline_diff`,
  `typecheck_shards` checks): every entry in the matrix needs a
  same-input old-version-vs-branch row (`[[proof.baseline]]`
  entry/input/baseline/branch/verdict/evidence, aligned both
  ways with `[[proof.entry]]`); behaviour that changed with
  verdict missing or `unchanged` FAILs, `intended-change`
  needs a reason, unit-test record evidence FAILs. And the
  typecheck shard(s) covering touched files must be declared
  run to `pass` (`[[proof.typecheck]]`, optional `covers`
  globs checked against changed code files); timeout/residual
  results FAIL, waiver only. Presets may require either
  dimension (`baseline_required` / `typecheck_required`, both
  now on for openclaw; generic silent). Motivated by a PR
  where every entry was really run and the suite was green,
  yet an interactive backticked-reference regression shipped
  because tests encoded the new expectation, and a timed-out
  typecheck shard carried as residual hid a fixture type error.
- Hard gate entry matrix (`entry_matrix` check): the proof
  declaration enumerates every entry point reaching the change
  (`[[proof.entry]]` name/expect/method/evidence); presets may
  require the dimension (`entries_required`, now on for openclaw)
  and/or a required-entry vocabulary (`proof_required_entries`),
  reviewer-named entries via `proof.required_entries`. Every
  entry must be really run -- method must be a real-run class
  (built/live/real/e2e/integration), unit-test records dressed as
  built FAIL, and a residual anchor does not count as tested;
  only a reasoned, expiring waiver passes an unrun entry (WARN).
  Entries the PR body never mentions WARN (documented promise vs
  entry table). No entry names hardcoded in generic.
- Hard gate phase 1 (`pawlish check --gate`, `.pawlish/gate.toml`
  declarations bound to head): proof-spec table vs preset spec
  (built/state source/trigger/scenarios with evidence), residual
  anchors required in the PR body, exact review-trigger check for
  comment drafts, dependency-patch narrowing coverage diff
  (dropped script/class tokens FAIL unless explained in body),
  edited-review re-read and saved-data compat declaration
  completeness, reasoned expiring waivers always summarised.
  Mock re-implementation shape detection ships shadow-only (WARN,
  never FAIL). Built-in presets carry opt-in specs (openclaw,
  memos); generic assumes none. `--comment-file` added.
- `pawlish triage-ci`: judge CI failures against the change scope.
  Given failing test identifiers and the branch diff, each failure is
  classified related / unrelated / unknown with evidence (module,
  package, directory and file-stem overlap). Unrelated failures —
  the classic upstream flaky red check in a sibling module — get a
  re-run suggestion and a paste-ready PR comment draft carrying the
  evidence; related failures exit 1. Also available inside
  `pawlish check --ci-failures-file` as the `ci-triage` check
  (WARN/UNKNOWN only, never FAIL).

- Feedback loop from real PRs (`docs/feedback-loop.md`): openclaw
  preset now carries the four-section template; new presets
  `grpc-java`, `druid`, `requests`, `openai-java` (23 built-ins);
  `[process] external_pr` + `occupancy_recheck` reminders for
  policy-closed repos and minute-scale claim races;
  `test_line_ratio_min` coverage-balance WARN for patch-coverage
  gates; `[ai] forbidden_trailer` orthogonal to disclosure mode.
- Queued sampling items: proof completeness (`record
  --negative-control` / `--not-tested`, preset
  `require_negative_control` / `require_not_tested_declaration`),
  `coverage_gate` warn-vs-required semantics, PR-cap / ok-to-test /
  CLA-label process reminders, and citriage skipped-aggregation
  (skipped/cancelled/approval-gated checks are not failures).
- Own-PR review-round lessons (2026-12-24): nine opt-in
  `[process]` WARN reminders -- `edited_review_reread`,
  `reuse_existing_parser`, `mock_keep_production_path`,
  `proof_spec_table`, `saved_data_compat_decision` (openclaw),
  `sibling_char_class_matrix`, `patch_narrowing_coverage`,
  `conflict_resolution_route`, `first_contributor_ci_approval`
  (new `memos` preset, 24 built-ins). Generic preset unchanged.
- memos #6866 lessons: `[process] sibling_implementations` and
  `negative_control_matrix` reminders, plus a diff-detected
  dependency-patch note (`patches/*.patch` in the change: disclose
  the external-package landing spot and the upstream-fix
  alternative). Negative-control reminder also covers mixed-length
  delimiter runs: widening match eligibility must keep legacy
  adjudication (rule of three) on the original eligibility.
- `[process] review_trigger`: repos where re-review is bot-triggered
  by an exact comment (openclaw: `@clawsweeper re-review`); plain
  "Please re-review" does not trigger it and stale ready/proof
  labels drop until the bot re-reviews the new head.
- Scope checks from daily sampling, both WARN only: `homu_ignore`
  (rust preset `pr_body.homu_ignore` — homu-ignore markers must be
  well-formed, paired, and unnested, and an LLM/AI disclosure
  outside a block warns because it would enter the merge-commit
  message and permanent git history; disclosure detection is a
  regex heuristic) and `lockfile_scope` (react preset
  `path_rules.lockfile_scope = "warn"` — a package newly
  introduced into a lockfile, or newly named by a
  resolutions/overrides entry, that lives in another lockfile in
  the repo warns as a wrong-scope no-op and names the real
  lockfile; yarn/package-lock/pnpm formats, exact names, newly
  introduced packages only).

## [0.1.0] - 2026-12-18

First public release. Pawlish — *paw* + *polish*, 中文名「一把过」:
polish it before the bot pounces.

### Added

- Deterministic, local, zero-dependency branch pre-flight checks
  (Python ≥ 3.10): worktree state, DCO sign-off, Verified signatures,
  behind-base, merge conflicts via `git merge-tree`, streaming secret
  scan, proof freshness.
- Commit-message grammar engine with 12 styles (Conventional Commits,
  package/subsystem/area prefixes, `gh-N`, Jira, bracket tags, imperative
  no-prefix, regex, free, …), trailer requirements and bans, merge/fixup
  detection, and final-message synthesis checks.
- AI-policy modes with correct polarity, including
  `forbidden_trailer` (report the trailer, never the missing disclosure)
  and `none_unknown` (never report).
- PR body semantics: checklist completion, exactly-one groups,
  placeholder residue, forbidden sections, required bot commands with
  legal values, issue-link modes.
- Changelog/release-note forms: body section, label, fenced block,
  changelog block, fragment files, changie, changeset, and
  bot-generated-do-not-write.
- File obligations: companion files, generated-file pairs,
  forbidden/frozen paths, lockfile sync, test pairing, license headers,
  target-branch routing, PR size/scope, UI media evidence, breaking
  change cross-checks.
- Proof recorder: binds test command, exit code, duration, and output
  tail to the exact HEAD, redacts secrets, marks stale proof.
- 15 built-in repository presets verified against upstream docs, each
  with sources and `last_verified`: generic, openclaw, spring-ai,
  hikaricp, liquibase, kubernetes, rust, go, cpython, node, react, vue,
  django, pytorch, spring-framework. `--list-presets` lists them.
- Three surfaces: CLI (`check` / `record` / `proof`), a read-only
  composite GitHub Action, and a pre-commit hook, plus an agent
  `SKILL.md`.
- Preset schema v2 documentation and a preset contributing guide.

### Notes

- Heuristic checks default to WARN, not FAIL.
- Platform state (labels, CLA signing, approvals, milestones) is
  reminded or reported UNKNOWN, never pretended to be verified.
- Preset `[[commands]]` are only checked against proof records; they
  are never executed.
