# Pawlish manual

English · [中文](manual.zh-CN.md) · Integration:
[English](integration.md) / [中文](integration.zh-CN.md) ·
Per-product setup: [English](products.md) / [中文](products.zh-CN.md)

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

## Contents

- [Quick start](#quick-start)
- [Triggering, and per-product install & invocation](#triggering-and-per-product-install--invocation)
- [Core concepts](#core-concepts)
- [Commands](#commands)
- [Workflows](#workflows)
- [Presets](#presets)
- [Writing a custom preset](#writing-a-custom-preset)
- [Configuration governance](#configuration-governance)
- [FAQ](#faq)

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

## Triggering, and per-product install & invocation

Pawlish triggers two ways: **manually** (you run the command) and
**automatically after you wire it in** (CI, a hook, or an agent
runs it at PR / push / workflow nodes). There is no daemon;
nothing scans a repository you have not wired pawlish into, and
outward actions (commenting, pushing) always go through a human.
Each product installs and triggers differently — do not mix them
up. Condensed table below; per-product install commands and
removal steps live in [per-product setup](products.md).

| Product | Install | Invocation / trigger | Config |
|---|---|---|---|
| CLI | From source, `pip install .` (not on PyPI yet) | Manual commands | Flags / custom preset TOML |
| Claude Code | Plugin marketplace, one command | Agent self-checks before a PR, per skill | Bundled skill + `.mcp.json` |
| Codex | Copy the `AGENTS.md` template + optional MCP | Agent self-checks before a PR | `AGENTS.md`, `~/.codex/config.toml` |
| Cursor | Copy the `.mdc` rule + optional MCP | Loaded when the agent judges it relevant | `.cursor/rules/pawlish.mdc` |
| GitHub Copilot | Copy instructions + optional MCP | Agent self-checks before a PR | `.github/muse-instructions.md` |
| Windsurf | Copy the rule file | model_decision trigger | `.windsurf/rules/pawlish.md` |
| Cline / Roo Code | Copy the rule file | Agent self-checks before a PR | `.clinerules/pawlish.md` or `.roo/rules/pawlish.md` |
| QwenPaw | Not published yet (contest card draft) | Agent Card workflow, once published | Agent Card (AGENTS/SOUL) |
| DSH | No dedicated package; CLI / generic skill | Manual, or agent per skill | Host skill directory |
| Generic MCP host | Add `pawlish mcp` to host config | When the agent calls a tool | Host MCP config (e.g. `.mcp.json`) |
| GitHub Actions | [Marketplace: Pawlish PR Check](https://github.com/marketplace/actions/pawlish-pr-check), or copy the workflow example | On PR open / update | `.github/workflows/pawlish.yml` |
| GitLab CI | Copy the CI snippet | MR pipeline | `.gitlab-ci.yml` |
| Bitbucket | Copy the pipelines example | PR pipeline | `bitbucket-pipelines.yml` |
| Azure DevOps | Copy the pipeline example | PR pipeline | `azure-pipelines.yml` |
| Gitea / Forgejo | Copy the workflow example (installs CLI) | On PR open / update | `.forgejo/workflows/` or `.gitea/workflows/` |
| pre-commit | Add the hook to `.pre-commit-config.yaml` | Before `git push` (pre-push) | `.pre-commit-config.yaml` |
| Docker | Build the image locally (no public image) | Manual `docker run` | Mounted repo directory |

> Easy to confuse: rule-file products (Codex/Cursor/Copilot/
> Windsurf/Cline/Roo) share one contract but differ in path and
> loading — templates live in `examples/agents/`; do not drop one
> product's file into another's directory. Gitea/Forgejo have no
> composite action to reference; the workflow installs the CLI.
> MCP tools are read-only and deliberately omit `record`
> (running commands stays in the agent's shell). DSH has no
> dedicated package and cannot use the Claude Code plugin
> command. pre-commit runs at pre-push by default, not on commit.

Mainstream surfaces at a glance (details in the
[integration guide](integration.md) and
[per-product setup](products.md)):

- **AGENTS.md / CLAUDE.md**: agent instructions at the repo
  root; Codex/Cursor/Copilot/Windsurf/Cline/Roo read
  `AGENTS.md`, Claude Code reads `CLAUDE.md`. Template:
  `examples/agents/AGENTS-pawlish.md`.
- **Claude Code plugin**: this repository is its own
  marketplace; `/plugin marketplace add Ade-hale/pawlish`
  installs skill + MCP config in one command.
- **MCP server**: `pawlish mcp`, zero-dependency stdio
  JSON-RPC, read-only tools `pawlish_check` /
  `pawlish_presets` / `pawlish_proof`.
- **CI output formats**: `--sarif` (SARIF 2.1.0, for GitHub
  code scanning and similar ingestion), `--annotations`
  (GitHub/Gitea/Forgejo workflow commands).
- **Docker**: a `Dockerfile` is in the repo; build it yourself
  and mount the repository read-only. No public image.

Current status, stated plainly (2026-12-19): not on PyPI yet
(`uvx`/`pipx` do not work yet), QwenPaw Agent Card not
published yet, no public Docker image.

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
| `--sarif` | SARIF 2.1.0 findings (GitHub code scanning, GitLab/Azure ingestion) |
| `--annotations` | GitHub/Gitea/Forgejo workflow-command annotations |

`--json` / `--markdown` / `--sarif` / `--annotations` are
mutually exclusive; none means terminal text.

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
`breaking_change`, `proof` (present, passing, matching HEAD),
`homu_ignore` / `lockfile_scope` (below), and
`cla` (reminder only; signing cannot be verified locally).
Per-check notes live in
[`../references/checks.md`](../references/checks.md).

Two scope checks, both WARN only, never FAIL:

- `homu_ignore` (rust preset, `pr_body.homu_ignore`): the PR body
  becomes part of the merge-commit message, so text wrapped in
  `<!-- homu-ignore:start -->` … `<!-- homu-ignore:end -->` stays
  out of permanent git history. Markers must be well-formed HTML
  comments, paired, and not nested; malformed, bare (outside a
  comment), orphan, or empty blocks warn. An LLM/AI disclosure
  sitting outside a block also warns, because it would be copied
  into history — wrap it if that is not intended. Disclosure
  detection is a regex heuristic, so oddly worded disclosures can
  slip past and quoted examples can false-positive; markers inside
  code fences or inline code are ignored. No body supplied means
  UNKNOWN, not a pass.
- `lockfile_scope` (react preset,
  `path_rules.lockfile_scope = "warn"`): a package newly introduced
  into a changed lockfile (`yarn.lock`, `package-lock.json`, or
  `pnpm-lock.yaml`), or newly named by a `resolutions`/`overrides`
  entry in `package.json`, that was absent from that lockfile at
  base but present in another lockfile in the repo usually means
  the wrong scope was edited — editing it is a no-op for the real
  copy. The warning names the lockfile that actually contains the
  package; move the fix there and regenerate. New packages found
  in no base lockfile, with no manifest change, also warn as
  likely hand-edited entries. Only newly introduced packages are
  checked, by exact name (`basic-ftp` never matches
  `basic-ftp-extra`); pre-existing entries, added/deleted
  lockfiles, and version-only bumps are out of scope. An
  unparseable lockfile warns as unverified rather than passing
  silently, and without a resolvable merge base the check is
  UNKNOWN.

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

### Hard gate: `pawlish check --gate`

Reminders do not hold the last line: review rounds kept digging out
the same shapes (proof below spec, residuals missing from the body,
a narrowed dependency patch silently dropping coverage, a comment
without the exact re-review trigger). The hard gate turns those into
structured declarations in `.pawlish/gate.toml` (local, not
committed), bound to the current head -- code moves, declarations
must be re-signed.

```bash
pawlish check --preset openclaw --gate \
  --body-file pr-body.md --comment-file comment.md
```

The gate also runs when `.pawlish/gate.toml` exists, or when a
preset sets `[gate] mode = "required"`. Built-in presets ship
`mode = "opt-in"` with their spec (openclaw: built package,
old-version state, natural-timer trigger; memos: no proof spec),
so CI without a gate file is unchanged, and `generic` assumes no
spec at all. A supplied `--comment-file` always gets the exact
review-trigger check.

```toml
head = "<full or >=7-char prefix of current HEAD>"

[[residual]]
id = "mock-endpoint"
keywords = ["mock model"]   # all must appear in the PR body,
                            # or anchor: <!-- pawlish:residual mock-endpoint -->

[proof]
package = "built"           # built | source
state_source = "openclaw@2026.12.19 published"
trigger = "natural-timer"   # natural-timer | manual
endpoint = "mock"           # mock | real-model
required_scenarios = ["inline-literal", "disallowed"]
required_entries = ["cron-timer", "condition", "event-source", "stream"]

[[proof.entry]]             # every entry point reaching the change
name = "event-source"
expect = "saved reference expands, event data stays literal"
method = "built-gateway-detached-event"  # real-run class first:
                            # built-* | live-* | real-* | e2e-* | integration-*
evidence = "record:live5"   # fresh record at this head, or file path
# An entry that cannot really run: residual = "<residual id>" --
# but a residual anchor is NOT a test and FAILs entry_matrix;
# only a [[waiver]] on entry_matrix (reason + expiry) passes it.

[[proof.baseline]]          # same input, old version vs branch,
entry = "interactive"       # per entry in the matrix above
input = "Run the `$example-only` skill."
baseline = "expands, SKILL.md path in request"
branch = "expands, SKILL.md path in request"
verdict = "unchanged"       # or "intended-change" + reason = "..."
evidence = "record:baseline-interactive"  # real run, not unit

[[proof.typecheck]]         # shard(s) covering touched files
shard = "services-cron"
result = "pass"             # timeout/residual/skipped FAIL
covers = ["src/cron/**"]    # optional; then every changed code
evidence = "record:tsgo-cron"  # file must match a covers glob

[[proof.scenario]]
id = "inline-literal"
expect = "ok, literal reaches model"
evidence = "record:live4"   # proof record label at this head,
                            # or a file path in the repo

[review_reread]             # when the preset flags edited reviews
head = "<current HEAD>"
comment_id = "7935185474"   # the edited review comment re-read
edited_at = "2026-12-24T15:10:53+08:00"
blocking_items = ["code-region literals", "compat decision"]
# or: applies = false + reason = "first submission, no review yet"

[compat_decision]           # when saved-data behaviour changes
options = ["preserve saved-job literal semantics",
           "accept change, document literal marking"]
recommended = "preserve saved-job literal semantics"
awaiting = "maintainer"
# or: applies = false + reason = "no saved data touched"

[[waiver]]
check = "proof_spec"
reason = "built package cannot run on this host; CI built run covers it"
expires = "2027-01-31"
```

Checks, all FAIL unless noted:

- `gate`: file parses, head binding matches, waiver shape valid.
  Waivers need a reason of at least 20 characters and a future
  `expires` date; expired or thin waivers FAIL. A valid waiver turns
  its check into WARN with the reason on the record, and every run
  summarises residuals and waivers -- never silent. Head binding
  and waiver shape themselves are never waivable.
- `proof_spec`: declaration vs preset spec item by item
  (package/trigger/endpoint, forbidden state sources such as
  hand-constructed), required scenarios present, evidence points at
  a fresh proof record at this head or a real file. A spec miss may
  be carried openly as a `[[residual]]` whose id starts with
  `proof`, anchored in the body (WARN); presenting a weaker proof
  as meeting spec FAILs.
- `entry_matrix`: the proof declaration enumerates every entry
  point that can reach the changed code (`[[proof.entry]]`
  name/expect/method/evidence). Presets may require the dimension
  (`entries_required`, openclaw does) and/or name a required-entry
  vocabulary (`proof_required_entries`); reviewer-named entries go
  in `proof.required_entries`. Missing matrix, missing required
  entry, or an entry without evidence FAILs. **Every entry must be
  really run**: method must be a real-run class (`built-*`,
  `live-*`, `real-*`, `e2e-*`, `integration-*`), a unit-test record
  dressed as built FAILs, and a residual anchor does not count as
  tested -- the only way past an unrun entry is a reasoned,
  expiring waiver on `entry_matrix` (WARN, on the record). Which
  entries exist is change-specific, so no entry names are
  hardcoded in generic; completeness is checked, the enumeration
  itself is signed by the author. An entry the PR body never
  mentions WARNs (documented promise and entry table should cover
  the same entries; `body_keywords` overrides the words matched).
- `baseline_diff`: same-input old-vs-branch diff per entry
  (`[[proof.baseline]]` entry/input/baseline/branch/verdict/
  evidence), aligned both ways with the entry matrix -- a
  baseline row outside the matrix, or a matrix entry with no
  baseline row, FAILs. Presets may require the dimension
  (`baseline_required`, openclaw does). Behaviour that changed
  with verdict missing or `unchanged` FAILs: tests written
  against the new expectation vouch for their own assumption
  and cannot catch an old-behaviour regression (interactive
  backticked `$skill` expanded on the base, went literal on
  the branch, suite green). `intended-change` needs a reason
  the reviewer can judge; unit-test record evidence FAILs.
  Which inputs matter is change-specific and signed by the
  author; completeness and consistency are checked. A body
  that never mentions the baseline diff WARNs.
- `typecheck_shards`: the typecheck shard(s) covering touched
  files, run to completion (`[[proof.typecheck]]` shard/
  result/evidence, optional `covers` globs; when covers are
  declared every changed code file must match one). Presets
  may require it (`typecheck_required`, openclaw does).
  `result` other than `pass` FAILs -- a shard that timed out
  and was carried as a residual for CI is not a typecheck,
  and the fixture type error inside it reaches review. Split
  the shard and run it; the only way past a shard that truly
  cannot run is a reasoned, expiring waiver (WARN, on record).
- `residual_anchor`: every declared residual appears in the PR
  body via `<!-- pawlish:residual <id> -->` or all its keywords.
  Residuals without a body FAIL.
- `review_trigger`: the comment draft contains the preset's exact
  trigger verbatim. Plain wording does not re-run the bot.
- `patch_narrowing`: a modified or version-renamed
  `patches/*.patch` must not lose coverage tokens (Unicode property
  escapes, script/class names such as Bopomofo) versus the old
  patch, unless each dropped token is named in the PR body with
  why dropping it is safe. Narrowing a patch to what upstream
  still lacks inherits upstream's omissions; that is a regression,
  not a simplification.
- `mock_shape` (shadow, WARN only): a mock factory in added test
  lines whose body branches/filters/re-derives decisions is
  re-implementing production logic and tests a fake. Heuristic, so
  it warns with file:line evidence and never FAILs in phase 1;
  waive it with a reason when the fake is legitimate.
- `review_reread` / `compat_decision`: declaration completeness
  when the preset flags them. Content truth is signed by the
  author; completeness is checked. Compat options must include
  preserving saved-data semantics, not only flavours of the new
  behaviour, and the body must state the decision.

Gate summary (residuals, waivers, head) is in the `gate` check
detail and, with `--json`, under the top-level `gate` key. It is
not pasted into the PR body; the body carries the residuals
themselves. Matrix generation and the adversary round are phase 2.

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

### `pawlish config validate`

Validate one custom preset / config file without running checks:

```bash
pawlish config validate my-preset.toml          # human report
pawlish config validate my-preset.toml --json   # machine report
```

Grading and exit codes: see
[Configuration governance](#configuration-governance).

### `pawlish mcp`

Serve pawlish as an MCP server (stdio JSON-RPC, zero
dependencies) for mainstream agent hosts:

```bash
pawlish mcp
```

Three read-only tools: `pawlish_check`, `pawlish_presets`,
`pawlish_proof`. `record` is deliberately not exposed — running
commands belongs in the agent's own shell, with human approval.
Host config example (`.mcp.json`):

```json
{"mcpServers": {"pawlish": {"command": "pawlish", "args": ["mcp"]}}}
```

### Exit codes

| Command | 0 | 1 | 2 |
|---|---|---|---|
| `check` | No FAIL (with `--strict`, WARN/UNKNOWN also give 1) | At least one FAIL | Usage/environment error (not a repo, base not found, broken preset, …) |
| `record` | The recorded command's own exit code, passed through | Same | No command given, not a repo |
| `proof` | Emitted | Aborted at preview | Usage error |
| `config validate` | Valid (warnings may exist) | Errors found | Usage error |
| `mcp` | Clean exit (host disconnect) | — | Usage error |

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

28 built-in presets (`pawlish --list-presets` is the source of
truth):

| Preset | For | Highlights |
|---|---|---|
| `generic` | Any repository | Branch-state checks only; assumes no policy |
| `angular` | Angular | Google CLA, strict type(scope) grammar, scope whitelist |
| `elasticsearch` | Elasticsearch | Elastic CLA, per-path Java license headers, bot-created changelog |
| `nextjs` | Next.js | PRs target canary, verified signatures required |
| `cpython` | CPython | PSF CLA, `gh-N` titles, NEWS fragments |
| `django` | Django | AI disclosure exactly-one, `Fixed #ticket` titles |
| `go` | Go | Google CLA, package-prefix titles, AI trailers forbidden |
| `hikaricp` | HikariCP | Verified signatures required, base is dev, no DCO |
| `kubernetes` | Kubernetes | CNCF CLA, `/kind` + release-note block, AI disclosure |
| `liquibase` | Liquibase | Policy mostly unverified; branch-state checks only |
| `node` | Node.js | DCO per commit, subsystem-prefix titles |
| `open-code-review` | OpenCodeReview | Alibaba CLA, Conventional Commits, AI disclosure with tool/model |
| `memos` | Memos | Dual web/Go parsers, dependency patch, CodeRabbit |
| `openclaw` | OpenClaw | Proof-heavy review |
| `pytorch` | PyTorch | Foundation CLA, release-notes label |
| `react` | React | Meta CLA, Summary + test notes, screenshots for UI changes, lockfile-scope WARN |
| `rust` | Rust | No CLA/DCO, no merge commits, homu-ignore marker/disclosure WARN |
| `spring-ai` | Spring AI | DCO sign-off |
| `spring-framework` | Spring Framework | DCO, imperative subject ≤ 55 chars |
| `vue` | Vue core | Conventional Commits, changelog generated from commits — do not hand-write |
| `druid` | Alibaba Druid | Alibaba CLA, bvt tests, Java 8 |
| `grpc-java` | grpc-java | Google CLA (EasyCLA), patch-coverage gate |
| `openai-java` | openai-java | External fix PRs closed by policy; generated code, root-cause issue instead |
| `requests` | psf/requests | Strict AI policy, regression test required, no LLM trailers |
| `terraform` | Terraform | HashiCorp CLA, changie change file or no-changelog-needed label, AI title marker |
| `svelte` | Svelte | Changeset frontmatter (patch/minor/major) for version-bump changes |
| `kafka` | Apache Kafka | Title 15-120 chars starting KAFKA-/MINOR/HOTFIX, title+body become the squash commit, KIP for big changes |
| `rails` | Ruby on Rails | Feature/deprecation CHANGELOG entry at the top, ending with the author name |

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

## Configuration governance

### How pawlish is triggered

See [Triggering, and per-product install & invocation](#triggering-and-per-product-install--invocation):
manual CLI, or automatic at PR / push / agent nodes once wired
in; no daemon, outward actions go through a human.

### What you may configure

| Layer | Examples | Validation |
|---|---|---|
| Free | preset choice, custom preset policy, `--base`, `--strict`, output format (`--json` / `--markdown` / `--sarif` / `--annotations`), labels/title/body inputs | Bad values are a clean error (exit 2) |
| With a reminder | turning a check `off`, section `severity = "off"`, downgrading `secrets` to `warn`, relaxing thresholds | Allowed, but `config validate` and check output warn so the relaxation is conscious |
| Locked | see below | Rejected at load with an explicit error |

### Locked safety boundaries (not configurable)

- Preset-declared commands are **never auto-executed**; command
  coverage only reads proof records. Record real runs with
  `pawlish record`.
- The GitHub Action is **read-only** and must run on
  `pull_request`, never `pull_request_target` with a PR-head
  checkout. There is no input to enable commenting or pushing.
- **Secret findings cannot be silenced**: `checks.secrets` may be
  `required` or `warn`, never `off`, and author exemptions cannot
  exempt the secrets check.
- **Proof cannot be fabricated**, and stale proof is always
  marked STALE; freshness checking cannot be disabled.

A config that tries to cross a locked boundary -- however spelled
(`execute_commands`, `auto-execute`, `pull_request_target` as a
trigger value, ...) -- is rejected when loaded, with the reason.

### Validating a custom preset

```bash
pawlish config validate my-preset.toml          # human report
pawlish config validate my-preset.toml --json   # machine report
```

Exit codes: 0 = valid (warnings may exist), 1 = errors, 2 = usage.
Issues are graded: **error** (rejected at load: bad enum/regex/
type, locked boundary), **warning** (runs, but relaxes something:
unknown field, check turned off, secrets downgraded), **info**.
Example:

```text
pawlish config validate bad.toml
[✗] error   checks.secrets crosses a locked safety boundary: ...
               fix: remove it; locked boundaries are not configurable
result: INVALID (1 error, 0 warning)
```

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
[integration guide](integration.md). Per-product setup:
[install & invocation](products.md).
