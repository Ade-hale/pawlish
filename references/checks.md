# pawlish checks reference

Statuses: `PASS` / `FAIL` (fix before opening the PR) / `WARN` (read
and judge) / `UNKNOWN` (could not determine — never treat as pass) /
`SKIP` (not applicable). Policy checks are preset-gated: `generic`
assumes no repository policy.

| check | verifies | typical FAIL/WARN | agent action |
|---|---|---|---|
| `worktree` | uncommitted files | WARN: staged/unstaged/untracked exist | commit or stash, then re-run; commit checks don't cover dirty files |
| `dco` | `Signed-off-by` by author on every non-merge commit | FAIL: missing sign-off | `git commit --amend -s` per commit (history rewrite — ask human); never sign off for a human where repo policy forbids AI sign-off |
| `verified` | signature header on every non-merge commit | FAIL: none/bad; WARN: header present but unverifiable locally (SSH) | sign commits; report exactly what was found — local signature ≠ GitHub Verified |
| `behind` | branch not behind base; base ref freshness (per-ref) | FAIL/WARN: behind, or local base stale | `git fetch origin`, rebase if needed, re-run |
| `conflicts` | merges cleanly into base (`git merge-tree`) | FAIL: conflicted paths listed | rebase onto base, resolve, re-run |
| `secrets` | credential-shaped strings in committed/staged/unstaged/untracked added lines (streamed) | FAIL: real-looking; WARN: test/fixture path, placeholder, or scan truncated | remove + rotate if ever real; confirm fixtures fake; truncated → scan remainder with gitleaks |
| `title` | Conventional Commits title | FAIL/WARN/UNKNOWN (no title given) | rename to `type(scope): subject`; supply `--title` |
| `template` | PR body contains template sections (synonyms/case/emoji tolerated) | FAIL/WARN: missing sections; UNKNOWN: no body given | copy template headings into body and fill them; supply `--body-file` |
| `ai_disclosure` | AI policy with polarity (disclose / forbidden trailer / accountability) | FAIL/WARN per preset mode | follow the preset polarity; never add a disclosure/trailer the repo forbids |
| `issue_link` | body has `Fixes/Closes/Resolves #N` | FAIL/WARN: none | add the issue link |
| `proof` | recorded proof exists, exit 0, matches HEAD | FAIL: none / failed / STALE | `pawlish record -- <real test command>` at current HEAD; never fabricate |
| `cla` | reminder only | WARN: preset flags a CLA | human signs via repo CLA flow; agent cannot verify |
| `commit_message` | per-commit grammar/trailers/merge/fixup, or synthesised final message | FAIL/WARN: grammar or trailer violations | reword commits; respect forbidden trailers (some repos ban AI/DCO trailers) |
| `body_semantics` | checklist, exactly-one groups, placeholders, bot commands, enums | FAIL/WARN: unchecked/multi-checked/placeholder | fix the body items listed |
| `target_branch` | base matches preset target/routing | FAIL/WARN: wrong base | rebase onto the right target |
| `changelog` | release note in repo form (section/label/block/fragment/changie/changeset/bot) | FAIL/WARN: missing/malformed/direct CHANGELOG edit | add the entry in repo form; never hand-write bot-generated changelogs |
| `companion`/`generated`/`path_rules` | companion files, source↔generated, forbidden/frozen paths, lockfiles, test pairing | WARN mostly | add companion/regenerate; never hand-edit generated files |
| `license_header` | new files carry required header | WARN/FAIL: missing header | add header to new files |
| `command_coverage` | preset commands recorded fresh at HEAD | WARN: missing/stale/failed record | `pawlish record -- <command>`; preset commands are never executed by pawlish |
| `pr_size`/`media_evidence`/`breaking_change` | size/trivial/stack, UI screenshots, breaking declaration | WARN mostly | split PR, attach screenshots, declare breaking impact |
| `process_reminders` | design gate/draft/labels, external-PR policy, occupancy recheck, sibling implementations, negative-control matrix, dependency patch in diff | WARN only | confirm prerequisites; closed/collaborator-only repos: do not open a fix PR; recheck occupancy (closed_by incl. forks, number+keyword PR search, body end, all comments) before starting and pushing; fix/search sibling implementations; keep unchanged-behaviour cases green; disclose dependency-patch landing spot |
| `path_rules` coverage balance | production vs test added lines (`test_line_ratio_min`) | WARN: thin tests vs new code | cover every new branch; patch-coverage gates bounce this even when tests pass; `coverage_gate=required` makes it FAIL, `warn` is warning-only |

| `homu_ignore`/`lockfile_scope` | homu-ignore marker pairing + disclosure placement (rust); new lockfile/resolution packages must belong to that lockfile's scope, not another lockfile's (react #37191) | WARN only | pair the markers / wrap the disclosure; move the fix to the lockfile that actually contains the package |

| `gate`/`proof_spec`/`entry_matrix`/`baseline_diff`/`typecheck_shards`/`residual_anchor`/`review_trigger`/`patch_narrowing`/`review_reread`/`compat_decision` | hard gate declarations in `.pawlish/gate.toml` bound to head: proof spec vs preset, entry matrix (every entry reaching the change enumerated and really run), baseline diff (same input old version vs branch per entry; unexplained change FAILs), typecheck shards covering touched files run to pass (timeout/residual FAILs), residuals anchored in body, exact comment trigger, patch coverage lost while narrowing, edited-review/compat declaration completeness, waiver reason+expiry | FAIL: spec miss, missing entry matrix/required entry, entry evidence not a real-run class (built/live/real/e2e/integration) or unit-test record, residual-only entry, baseline row misaligned with entry matrix or changed behaviour without intended-change reason, typecheck result not pass or changed code outside declared covers, unanchored residual, missing trigger, dropped coverage token, stale head, thin/expired waiver | really run every entry; diff each entry against the old version on the same inputs and reason every intended change; run touched-file typecheck shards to pass (split on timeout); carry proof spec miss as anchored `proof*` residual; unrun entry passes only via waiver with >=20-char reason + expiry (summarised, never silent) |
| `mock_shape` | mock factory in added test lines re-implementing production decisions | WARN only (shadow) | move seam below the real helper, or waive with reason |

Exit codes (`check`): 0 = no FAIL (`--strict`: WARN/UNKNOWN also 1),
1 = FAIL, 2 = usage/environment error. `record` returns the recorded
command's exit code. `proof`: 0 emitted, 1 aborted at preview,
2 usage error.

Presets: 23 built-ins (`pawlish --list-presets` is authoritative;
TOML, `last_verified` dated; unverified policy stays `off`).
Custom: `--preset-file <path>.toml`. Schema v2 reference:
`docs/preset-schema.md`; built-in presets: `pawlish --list-presets`.
