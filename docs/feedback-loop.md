# Feedback loop: every PR teaches Pawlish

Pawlish grows from real pull requests, not speculation. Two loops:

## 1. Own PRs (every submission)

Run `pawlish check` with the target preset before opening or updating
any PR, record real tests, and paste fresh proof. When review or CI
surfaces something Pawlish missed or misjudged, feed it back the same
day: a preset field, a check, or a regression test — with the PR that
taught it cited in the preset header / test docstring.

Lessons already fed back (2026-12):

| lesson | source | fed back as |
|---|---|---|
| Template four sections, context check | openclaw #206542/#229990 | `openclaw` preset `required_sections` |
| codecov/patch red while tests green | grpc-java #13232 | `test_line_ratio_min` coverage-balance WARN |
| CI red from unrelated flakes | grpc-java #13232 | `pawlish triage-ci` scope attribution |
| External PRs closed by policy | openai-java, pydantic, hono, zod | `[process] external_pr` reminder |
| Occupancy within minutes, fork claims | openclaw candidates | `[process] occupancy_recheck` checklist |
| LLM trailer ban + accountability | psf/requests | `[ai] forbidden_trailer` orthogonal to mode |
| Verified only via web/signed route | HikariCP #2443→#2445 | preset notes + `verified` fix hint |
| CLA differs per repo | grpc-java, druid | new presets with CLA names |
| "Please re-review" does not trigger bot review; ready/proof labels drop | openclaw #205415/#206542 | `[process] review_trigger` reminder (exact trigger comment) |
| Same bug alive in sibling implementation (Go snippet parser) after frontend fix | memos #6866 | `[process] sibling_implementations` reminder |
| Broad reclassification passes issue cases + spec corpus, breaks mixed-script adjacency / intraword underscore; widened eligibility then breaks mixed-length delimiter matches via rule of three | memos #6866 (CodeRabbit, twice) | `[process] negative_control_matrix` reminder: negative controls include mixed-length runs; legacy adjudication keeps original eligibility |
| Fix lands as dependency patch because code lives in external package; maintainer may prefer upstream fix + bump | memos #6866 | diff-detected `patches/*.patch` note in process reminders |

## 2. Daily typical-PR sampling (proposed, not scheduled)

Once a day, sample 3–5 recent PRs from typical projects across
languages (Java/Python/Go/TS), preferring merged PRs with bot checks
and closed/rejected PRs with a stated reason. For each, extract only
deterministic, reusable signal:

1. **Rule** — template sections, trailer/DCO/CLA, title grammar,
   generated-file pairs, changelog form, AI policy polarity.
2. **Failure mode** — what the bot/maintainer actually bounced.
3. **Encoding** — preset field first; a new check only when no field
   can express it; always a regression fixture (red + green).
4. **Verification** — cite the primary source (CONTRIBUTING/template/
   workflow) and set `last_verified`; never encode policy from a
   single PR comment alone.

Guardrails: read-only sampling, respect rate limits, no copying PR
text into fixtures, heuristic checks stay WARN, platform state
(CLA/labels/occupancy) is reminded as WARN/UNKNOWN — Pawlish never
guesses it. Scheduling this loop needs the maintainer's explicit
go-ahead; until then it runs on request.

### First sample round (2026-12-22, read-only, 6 repos)

spring-ai #6899 (triage stall, not template failure), grpc-java
#13240 (negative control + untested-items declaration + codecov),
openclaw #229998 (four sections + "What was not tested"; bot review
overridden by maintainer; skipped checks ≠ failures), kubernetes
#145252 (CLA label vs bot contradiction; ok-to-test gate), django
#22331 (new-contributor PR cap; coverage warning-only), requests
#7304 (autonomous-agent mass PRs closed). Fed back immediately:
requests/openclaw/grpc-java presets above. Queued items were
implemented the same day: proof completeness fields
(`record --negative-control`, `--not-tested`,
`require_negative_control` / `require_not_tested_declaration`),
coverage warn-vs-required semantics (`coverage_gate`: grpc-java
required, django warn), process reminders for PR caps and
ok-to-test (`new_contributor_pr_cap`, `ok_to_test_gate`,
`cla_label_may_conflict` on django/kubernetes), and citriage
skipped-aggregation (skipped/cancelled/approval-gated checks are
counted separately, never as failures).

### Second sample round (2026-12-23, read-only, 4 repos)

rust #168031 (experimental hasher swap: `@bors try @rust-timer
queue` perf runs, regressions must be justified per benchmark;
template `homu-ignore` markers keep LLM disclosure out of merge
history), go #84266 (GitHub PR imported to Gerrit, discussion
there, closed GitHub PR = CL merged not rejected), node #68394
(full CI is Jenkins at ci.nodejs.org started by
collaborators/triagers; AIX flaky also failing other PRs; codecov
patch 97.7% still landed), react #37191 (stale bot: 90 days to
stale, +7 to close per `shared_stale.yml`, any comment keeps it
alive; root-lockfile fix was a no-op, real copy in
compiler/yarn.lock). Fed back same day as `[process]` reminders
(WARN only): `perf_benchmark_trigger` (rust), `review_platform`
(go), `external_ci` (node), `stale_after_days`/`stale_close_days`
(react), with type validation and red/green fixtures
(`tests/test_sampling_20261223.py`). The two queued items landed the same day:
`homu-ignore` disclosure-marker check (rust preset,
`pr_body.homu_ignore`) and lockfile-scope check (react preset,
`path_rules.lockfile_scope`; exact package-name matching across
yarn/package-lock/pnpm, WARN only, `tests/test_scope_checks.py`).

### Third sample round (2026-12-24, read-only, 4 repos)

vue #16761 (merged perf PR carrying a benchmark table;
contributing.md asks for perf/size impact and extra bundle size,
dev-only code in `__DEV__` branches), angular #72234 (merged;
`target: patch` / `action: merge` labels are caretaker platform
state, observed not encoded -- but verifying the review loop in
CONTRIBUTING + `using-fixup-commits.md` showed feedback lands as
`fixup!` commits the merge script autosquashes, which the angular
preset previously forbade), pytorch #198391 (`[no-ci]` draft inside
a 25-PR ghstack; CONTRIBUTING: the prefix disables CI and a check
job blocks merging without it, stacks stay under 10 PRs), cpython
#164442 (merged `[3.15] ... (GH-164257)` backport; template fixes
the backport title form, trailing number = original PR). Fed back
same day: `[process]` reminders (WARN only) `perf_size_evidence`
(vue), `fixup_commits` (angular, plus `forbid_fixup = false` and
inner-subject validation for `fixup!` commits; `wip!`/`squash!`
stay flagged), `ci_skip_title_prefix` + `pr_stack_max` (pytorch,
title-aware when the prefix is present), `backport_title`
(cpython), with type validation and red/green fixtures
(`tests/test_sampling_20261224.py`). No queued items.

### Own-PR review rounds (2026-12-24, openclaw #229990, memos #6866)

One day of re-review rounds on our own PRs, fed back the same day
as opt-in `[process]` reminders (WARN only; generic preset stays
silent, one repo's rules never become generic hard rules):
`edited_review_reread` (blocking reasons lived only in the edited
clawsweeper comment; unchanged comment count/labels did not mean
unreviewed, and the silver/gold/diamond rating reads separately
from status), `reuse_existing_parser` (hand-rolled code-span
scanner missed tilde fences and triple-backtick inline spans;
matrix = fence kind x run length x unclosed x escaped),
`mock_keep_production_path` (test double re-implemented the
resolver, so it tested a fake; annotations complete != real path
ran), `proof_spec_table` (built package + old-version state copy
+ saved-job natural trigger vs source + fresh store + manual run;
residuals in the body do not meet the spec),
`saved_data_compat_decision` (bare-token intent in saved jobs is
unrecoverable: frame a maintainer either/or with a literal-marking
form up front). New `memos` preset (24 built-ins) carries the
sibling side: `sibling_char_class_matrix` (Script vs
Script_Extensions long-vowel mark, Bopomofo, iteration marks,
halfwidth kana, compared class by class on both parsers),
`patch_narrowing_coverage` (narrowing a dependency patch inherits
upstream omissions; diff against the old patch's coverage),
`conflict_resolution_route` (conflicted branch has no
Update-branch button: web-resolve taking the main side, then
overwrite whole files; a full-tree push cannot carry workflow
files or binaries), `first_contributor_ci_approval`
(mergeable=blocked with workflows awaiting maintainer approval is
not a red CI). Type validation + fixtures in
`tests/test_lessons_20261224.py`.

### Fourth sample round (2026-12-25, read-only, 4 repos)

elasticsearch #171542 (merged; `v9.7.0` version label is triage
platform state; CONTRIBUTING: "we will merge your change and
usually take care of backporting it to appropriate branches
ourselves"), spring-framework #37552 (merged; CONTRIBUTING:
always PR against `main`, backports considered case-by-case and
reflected as the fix version), next.js #102507 (merged external
PR structured as What?/Why?/How? -- the template's maintainer
sections, which external contributors also follow in practice;
their descriptions must be human-written), liquibase #7708 +
#8260 (merged with `TypeBug` / `skipReleaseNotes` labels; the
template makes one of nine labels mandatory -- a workflow fails
the merge without one -- and asks for a customer-facing
"Release note" section, blank plus `skipReleaseNotes` when not
customer-facing). Fed back same day: `[process]` reminders
(WARN only) `backport_by_maintainer` (elasticsearch +
spring-framework -- one field from two repos saying the same
thing) and `pr_body_hint` (nextjs What?/Why?/How?, liquibase
Release-note form), plus liquibase `release_note = "label"`
with the nine-label `release_note_labels_one_of` gate (existing
field, label state UNKNOWN when not supplied, never guessed).
Type validation + red/green fixtures
(`tests/test_sampling_20261225.py`). No queued items.

### Fifth sample round (2026-12-26, read-only, 4 repos)

terraform #39578 (merged with a changie change file under
`.changes/v1.18/`; CONTRIBUTING: user-facing changes need the
change file in the folder matching `version/VERSION`, otherwise
the `no-changelog-needed` label, HashiCorp CLA, AI use disclosed
in the body and LLM-agent submissions put a robot marker in the
title with a human-crafted description), svelte #19957 (merged
with a changeset whose frontmatter is `'svelte': patch` plus a
summary; CONTRIBUTING: changeset only when the change should bump
a version), kafka #24819 (merged `KAFKA-21724: ...`; the in-repo
PR-format linter requires title 15-120 chars starting `KAFKA-` /
`MINOR` / `HOTFIX`, body non-empty, and title + body become the
squashed commit message), rails #61031 (merged feature with the
entry at the top of `activerecord/CHANGELOG.md` ending in the
author name; the contributing guide: feature/deprecation entries
only, minor bug fixes generally none). Fed back same day: four
new presets (`terraform`, `svelte`, `kafka`, `rails`, 28
built-ins), `[process] ai_title_marker` reminder (WARN only,
title-aware), title `min_length` floor, and changeset content
validation (frontmatter bump + summary; files not on disk are
not judged). Type validation + red/green fixtures
(`tests/test_sampling_20261226.py`). No queued items.
