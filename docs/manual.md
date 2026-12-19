# Pawlish manual

English · [中文](manual.zh-CN.md) · Integration:
[English](integration.md) / [中文](integration.zh-CN.md)

Pawlish is a local, deterministic PR branch pre-flight checker plus
a proof recorder that binds test evidence to a specific commit. It
inspects your branch on your own machine, against the target
repository's rules, before you open the PR: missing `Signed-off-by`,
a branch behind base, merge conflicts, a token leaked into the diff,
no issue link in the body, test proof recorded three commits ago —
the things maintainer bots bounce in public get caught locally
first, each with a copyable fix.

It only reports facts. It never commits, rebases, pushes, or
rewrites history; it needs no token, no LLM, and no network by
default.

## Quick start

### Install

From source for now (not yet on PyPI). You need Python ≥ 3.10 and
`git`; `gh` is optional (only for `--pr N`).

```bash
git clone https://github.com/Ade-hale/pawlish && cd pawlish
pip install .          # provides the `pawlish` command
```

Or run it straight from a checkout without installing:

```bash
PYTHONPATH=<pawlish checkout>/src python3 -m pawlish --help
```

Zero runtime dependencies.

### Your first check

In the repository you are about to send a PR from, on your branch:

```bash
pawlish check                              # generic preset, assumes no policy
pawlish check --preset spring-ai           # when a built-in preset exists
```

Output looks like this (real output, trimmed):

```text
pawlish: /path/to/repo (preset generic, base main, merge-base 32f2745)
[✓] worktree       working tree clean
[✓] behind         up to date with main (1 commit(s) ahead)
[✓] conflicts      branch merges cleanly into main (git merge-tree)
[✓] secrets        no known credential pattern in committed/staged/unstaged/untracked changes (...)
result: PASS (4 pass)
```

Every non-PASS line comes with a `fix:` line — a copyable command
or the missing piece spelled out. Fix, re-run, repeat until no FAIL
remains.

Add `.pawlish/` to your repository's `.gitignore`: proof records
live there and do not belong in version control (otherwise the
worktree check will flag untracked files).

## Core concepts

### The inspection layer: deterministic checks, not code review

Pawlish checks rules: branch state and repository policy. Every
verdict is deterministic — same input, same result, reproducible.
It says nothing about code quality and does no AI review; a green
run means branch state and proof are in order, nothing more.

### Presets: one rulebook per repository

Repository rules contradict each other rather than stacking: some
mandate Conventional Commits, others forbid them; some require an
AI-use disclosure, others ban AI trailers; legal models range over
CLA, DCO, and Verified signatures. A preset is one TOML file
describing what a repository actually enforces, and policy checks
are gated by it:

- target repo has a built-in preset → `--preset <name>`;
- otherwise `generic`, which runs branch-state checks only
  (worktree / behind / conflicts / secrets) and never guesses
  whether the repo wants DCO or Verified;
- or load your own with `--preset-file <path.toml>` (see
  "Writing a custom preset" below).

Every built-in preset cites primary sources and a `last_verified`
date in its header. Unverified policy stays off, with a note —
never invented.

### Statuses: PASS / FAIL / WARN / UNKNOWN / SKIP

| Status | Meaning | What to do |
|---|---|---|
| `PASS` | Fine | Nothing |
| `FAIL` | A bot or maintainer will bounce this | Fix before opening the PR; the `fix:` line says how |
| `WARN` | Heuristic reminder, or only partly decidable locally | Read it and judge; do not ignore it |
| `UNKNOWN` | Cannot be determined locally (no title/body given, label-gated check without labels, platform state) | Supply the missing input and re-run; never treat as passed |
| `SKIP` | Not applicable | Nothing |

Heuristic checks (companion / generated / test pairing, …) default
to WARN, never FAIL. The overall result is the heaviest status
present: any FAIL makes the run FAIL; WARN/UNKNOWN only makes it
WARN.

### Proof: test evidence bound to HEAD

`record` runs your real test command and stores the exit code,
duration, and output tail (redacted, truncated) bound to the
current HEAD SHA in `.pawlish/records.jsonl`. `proof` turns that
into a Markdown block you can paste into the PR body. If HEAD
moves afterwards (amend, rebase, extra commit), the old record is
marked **STALE** — proof is never silently reused for code it did
not test.

## Commands

### `pawlish check`

Branch-state and policy checks under a preset.

```bash
pawlish check --preset hikaricp --title "fix: preserve filename" \
               --body-file pr-body.md
```

| Option | Meaning |
|---|---|
| `--repo <path>` | Repository path (default: current directory) |
| `--base <ref>` | Base ref to compare against (default: preset target, else `origin/HEAD`, else `origin/main\|master\|dev`) |
| `--branch <ref>` | Branch/ref to check (default `HEAD`) |
| `--preset <name>` | Built-in preset (`pawlish --list-presets` lists them) |
| `--preset-file <path.toml>` | Custom preset file |
| `--title <text>` | Proposed PR title; supplying it enables the title check even if the preset leaves it off |
| `--body-file <path>` | File with the proposed PR body; template, body semantics, AI disclosure, and issue-link checks read it |
| `--labels <a,b,c>` | Comma-separated PR labels; label-gated release notes and branch routing need them, otherwise those checks report UNKNOWN, not FAIL |
| `--pr <N>` | Read title/body from PR number N via `gh` (optional; needs `gh` installed and authenticated; unreadable PRs report UNKNOWN and suggest `--body-file`) |
| `--base-max-age-days <days>` | Local base ref not fetched for longer than this counts as stale (default 7) |
| `--strict` | WARN/UNKNOWN also exit 1, for stricter CI gates |
| `--json` | JSON output (shape below) |
| `--markdown` | Markdown table, handy for PR comments and CI summaries |

`--json` and `--markdown` are mutually exclusive; neither means
terminal text.

Which checks run depends on the preset. The usual suspects:
`worktree` (uncommitted files), `dco` (`Signed-off-by` per
commit), `verified` (signature headers), `behind` (behind base /
stale base), `conflicts` (merge rehearsal via `git merge-tree`,
no worktree touched), `secrets` (committed, staged, unstaged, and
untracked changes all scanned), `title` and `commit_message`
(title and per-commit grammar, trailers, merge/fixup commits),
`template` (required template sections), `body_semantics`
(checklists, exactly-one groups, placeholders, bot commands, enum
fields), `ai_disclosure` (polarity-aware), `issue_link`,
`target_branch` (target and routing), `changelog` (section /
label / fenced block / fragment / changie / changeset /
bot-generated forms), `companion` / `generated` / `path_rules` /
`license_header`, `command_coverage` (matches records only, never
executes preset commands), `pr_size` / `media_evidence` /
`breaking_change`, `proof` (present, passing, matching HEAD), and
`cla` (reminder only; signing cannot be verified locally).
Per-check notes live in
[`../references/checks.md`](../references/checks.md).

JSON shape:

```json
{
  "repo": "/path/to/repo",
  "base": "main",
  "branch": "HEAD",
  "merge_base": "<sha>",
  "preset": {"name": "generic", "source": "builtin:generic",
             "last_verified": "2026-12-17"},
  "checks": [
    {"check": "worktree", "status": "PASS",
     "detail": "working tree clean", "fix": null}
  ],
  "summary": {"PASS": 4, "FAIL": 0, "WARN": 0, "UNKNOWN": 0, "SKIP": 0},
  "result": "PASS"
}
```

### `pawlish record`

Run a real command and store the result as a proof record.

```bash
pawlish record -- python3 -m unittest discover tests
pawlish record --label "unit tests" -- ./gradlew test
```

| Option | Meaning |
|---|---|
| `--repo <path>` | Repository path (default: current directory) |
| `--label <text>` | Name for this record, shown in the proof block |
| `-- <command...>` | The command, run as given; its exit code becomes record's exit code |

Stored: command, exit code, duration, HEAD SHA, and the output
tail (100 lines / 8 KB, redacted: token shapes, Authorization
headers, URL credentials, home paths). A failing command is
recorded as failing and shows as FAIL in the proof — no cosmetic
surgery.

### `pawlish proof`

Emit the Markdown proof block.

```bash
pawlish proof                  # interactive terminals preview first
pawlish proof --output proof.md
```

| Option | Meaning |
|---|---|
| `--repo <path>` | Repository path (default: current directory) |
| `--branch <ref>` | Ref whose HEAD decides freshness (default `HEAD`) |
| `--yes` | Skip the preview confirmation (for scripts; still review before pasting) |
| `--output <path>` | Write to a file instead of stdout |

What it emits (real output):

```markdown
## Proof of testing

- **test** `python3 -c print('1 passed')` — PASS, 0.03s, at commit `996a348`

  <details><summary>output (tail, redacted)</summary>

  ```
  1 passed
  ```
  </details>

_Recorded with pawlish; output tail is redacted and truncated. Not tested: <fill in what was not covered>._
```

The trailing "Not tested" line is yours to fill in honestly.
Redaction is a safety net, not a guarantee — read the block before
pasting it anywhere.

### `pawlish --list-presets`

Lists all built-in presets (legal model, title grammar, AI mode,
changelog form, target branch, verification date).
`pawlish presets` and `pawlish list-presets` are equivalent; add
`--json` for JSON.

### Exit codes

| Command | 0 | 1 | 2 |
|---|---|---|---|
| `check` | No FAIL (with `--strict`, WARN/UNKNOWN also give 1) | At least one FAIL | Usage/environment error (not a repo, base not found, broken preset, …) |
| `record` | The recorded command's own exit code, passed through | Same | No command given, not a repo |
| `proof` | Emitted | Aborted at preview | Usage error |

## Workflows

### Before opening a PR

```bash
git fetch origin
pawlish check --preset <target-repo> --title "<proposed title>" --body-file pr-body.md
# work through the fix: lines, re-run until no FAIL
pawlish record -- <real test command>
pawlish proof    # paste into the PR body
```

Write the title and body first, then check them: many bounces live
in the body (missing template sections, unchecked checklists,
wrong AI disclosure, wrong release-note form), and without
`--title`/`--body-file` those checks can only say UNKNOWN.

### After a bot bounced your PR

Bot comments tend to say "does not follow the guidelines" and stop
there. Reproduce locally with the PR's own title and body:

```bash
pawlish check --preset <target-repo> --pr <PR number>   # reads via gh
# or save the body yourself:
pawlish check --preset <target-repo> --body-file pr-body.md --labels <current labels>
```

The FAIL lines are the reason; the `fix:` lines are the remedy.
Label-gated checks need `--labels`, or they only report UNKNOWN.

### Recording proof for the PR body

Record at the final HEAD, then emit proof. Order matters: finish
the code, commit, then record. Change code after recording and the
proof goes stale.

### When proof goes stale

If proof is marked STALE or the `proof` check FAILs, do not edit
records and do not paste the old block: re-run
`pawlish record -- <test command>` at the current HEAD, then
`pawlish proof`. If the tests cannot run, say so in the PR body
and list what was not tested.

## Presets

16 built-in presets (`pawlish --list-presets` is the source of
truth):

| Preset | For | Highlights |
|---|---|---|
| `generic` | Any repository | Branch-state checks only; assumes no policy |
| `cpython` | CPython | PSF CLA, `gh-N` titles, NEWS fragments |
| `django` | Django | AI disclosure exactly-one, `Fixed #ticket` titles |
| `go` | Go | Google CLA, package-prefix titles, AI trailers forbidden |
| `hikaricp` | HikariCP | Verified signatures required, base is dev, no DCO |
| `kubernetes` | Kubernetes | CNCF CLA, `/kind` + release-note block, AI disclosure |
| `liquibase` | Liquibase | Policy mostly unverified; branch-state checks only |
| `node` | Node.js | DCO per commit, subsystem-prefix titles |
| `open-code-review` | OpenCodeReview | Alibaba CLA, Conventional Commits, AI disclosure with tool/model |
| `openclaw` | OpenClaw | Proof-heavy review |
| `pytorch` | PyTorch | Foundation CLA, release-notes label |
| `react` | React | Meta CLA, Summary + test notes, screenshots for UI changes |
| `rust` | Rust | No CLA/DCO, no merge commits |
| `spring-ai` | Spring AI | DCO sign-off |
| `spring-framework` | Spring Framework | DCO, imperative subject ≤ 55 chars |
| `vue` | Vue core | Conventional Commits, changelog generated from commits — do not hand-write |

Pick the preset for the target repository when one exists;
otherwise fall back to `generic` and consider writing a preset for
that repo. Know generic's boundary: it checks branch state only.
DCO, title grammar, and AI disclosure are not guessed, so a green
generic run does not mean the policy side is clean.

## Writing a custom preset

A preset is one TOML file. Minimal example (DCO required,
Conventional Commits titles):

```toml
name = "my-repo"
description = "What this repo enforces."
last_verified = "2026-12-19"

[checks]
worktree = "warn"
behind = "warn"
conflicts = "required"
secrets = "required"
proof = "warn"

[legal]
mode = "dco"

[title]
grammar = "conventional"
types = ["feat", "fix", "docs"]
severity = "warn"
```

```bash
pawlish check --preset-file my-repo.toml
```

Configuring a section activates its check. Policy you have not
verified stays off, with a note — do not invent rules. Full field
reference: [`preset-schema.md`](preset-schema.md). Contributing a
built-in preset: [`preset-contributing.md`](preset-contributing.md).

## FAQ

**What about false positives?**
Check the status first: heuristics default to WARN, and opening a
PR with a judged WARN is fine. The secrets check downgrades
test/example/docs paths, placeholder values, and private-key
headers without a key body to WARN (still reported, never silent);
lockfiles and generated files are skipped and counted in the
result. A genuine FAIL-level false positive is worth an issue with
the path shape and the rule that fired — do not contort real code
to please the checker. If a real secret fires, remove it and
rotate it; never paste it anywhere.

**What does UNKNOWN mean?**
Not decidable locally: no title/body supplied, a label-gated check
without `--labels`, CLA signing state, approval state. Supply the
input and re-run; platform state has to be confirmed on the
platform. UNKNOWN never means passed.

**Why doesn't it run the preset's commands?**
A preset is repository input, which makes it untrusted code.
`[[commands]]` entries are only matched against your records (did
it run, is it fresh, did it pass); run the command yourself via
`pawlish record -- <command>`. For the same reason pawlish never
executes code from the branch under inspection.

**Why is a local signature only a WARN?**
Locally you can see an SSH/GPG signature header, but not whether
GitHub will display Verified — that depends on the key being
uploaded to the account and the email matching. Header present but
unverifiable locally is a WARN that says so; no signature at all in
a repo that requires Verified is a FAIL. Never claim GitHub
Verified from a local check.

**What is the large-branch / history-range hint?**
Past 50 commits ahead, the behind result notes that the run covers
upstream history and suggests a narrower range. Checking a history
range (say `main~200..main`) makes DCO/title checks grade upstream
commits too; a wall of red there says nothing about your PR. The
status is unchanged — it is a note about scope.

**Stale base warning?**
The local base ref has not been fetched for more than
`--base-max-age-days` (default 7), so behind/conflicts verdicts are
provisional. `git fetch origin` and re-run; do not open a PR on a
green light from a stale base.

**Will it modify my repository?**
No. `check` reads git state and files; `record` runs the command
you gave it and writes `.pawlish/records.jsonl`; `proof` emits
text. Committing, rebasing, and pushing stay your decisions.

Wiring pawlish into CI, pre-commit, or an agent:
[integration guide](integration.md).
