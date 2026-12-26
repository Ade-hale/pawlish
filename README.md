<p align="center">
  <img src="assets/banner.svg" alt="Pawlish · 一把过 — Polish it before the bot pounces" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Ade-hale/pawlish/actions/workflows/test.yml"><img src="https://github.com/Ade-hale/pawlish/actions/workflows/test.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-%E2%89%A53.10-blue" alt="Python ≥ 3.10">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License: MIT">
  <img src="https://img.shields.io/badge/dependencies-zero-brightgreen" alt="Zero dependencies">
</p>

<p align="center"><a href="README.zh-CN.md">中文</a> · English</p>

**Pawlish** — *paw* + *polish* — is a local, deterministic pre-flight check
for a pull-request branch, plus a proof recorder that binds your test
evidence to the exact commit it was run at.
External contributors rarely get bounced for the code itself; they get
bounced for the surrounding stuff — a missing `Signed-off-by`, unsigned
commits, a stale base, a leaked token, proof recorded three commits ago.
Maintainer-side bots catch these *after* you open the PR, in public.
Pawlish catches them *before*, on your machine — one paw through the
branch, and the PR goes through in one pass. 一把过。

Think of it as inspection before the gate: every house has its rules, and
Pawlish reads them before you knock, not after the bot sends you home.
No CI install, no token, no LLM, no network by default. It reports facts
and gives you a copyable fix command; it never commits, rebases, pushes,
or rewrites anything.

> 📌 Status: v0.1.0, local-first. The GitHub Action is on the
> [Marketplace as Pawlish PR Check](https://github.com/marketplace/actions/pawlish-pr-check);
> the CLI is not yet published to PyPI.
> Pawlish is also entered in the QwenPaw × ModelScope AgentHub
> co-creation track as the Agent Card “Pawlish · 一把过”.

<p align="center">
  <img src="assets/terminal.svg" alt="Real pawlish check output: go preset flags a forbidden AI trailer" width="92%">
  <br>
  <sub>Real output (wrapped, excerpted): the <code>go</code> preset catches an AI
  co-author trailer that Go forbids — the exact opposite of Kubernetes,
  which requires AI disclosure. Every house, its own rules.</sub>
</p>

### Less work for maintainers, full responsibility for submitters

Large repositories are tightening their contribution rules: no
unsupervised automated submissions, no shifting responsibility onto
tools, and low-effort volume can mean a permanent ban. Maintainers do
not need more pull requests. They need pull requests they can
understand, verify, and hold someone accountable for.

Pawlish does that work before submission: it checks the change against
the target repository's own rules, binds test proof to the current HEAD
and marks it stale when it expires, and states plainly what was not
verified. Review comes after the gate, not instead of it. What a
maintainer opens is a submission that has already checked itself, with
evidence attached and responsibility clear.

## ⚔️ How it works

```mermaid
flowchart LR
    A["🌿 Your branch"] --> B{"🚪 pawlish check<br/>preset = house rules"}
    B -->|"✗ FAIL: fix command given"| A
    B -->|"✓ pass / ⚠ warn"| C["🧪 pawlish record<br/>run real tests, bind to HEAD"]
    C --> D["📋 pawlish proof<br/>paste-ready evidence block"]
    D --> E["🎉 Open the PR — 一把过"]
```

1. **🚪 Check** — deterministic branch-state + policy checks against the
   target repo's preset. Every finding comes with a copyable fix.
2. **🧪 Record** — run your real test command; output tail is redacted
   and stored bound to the current HEAD SHA.
3. **📋 Proof** — emit a paste-ready Markdown block. If HEAD has moved,
   old proof is marked **STALE**, never silently reused.

## 📦 Install (from source, for now)

```bash
git clone https://github.com/Ade-hale/pawlish && cd pawlish
pip install .          # or: PYTHONPATH=src python3 -m pawlish --help
```

Python ≥ 3.10, zero runtime dependencies. `git` is required; `gh` is
optional (only for `--pr N`).

## 🚀 Usage

```bash
# Deterministic branch-state checks (generic preset: no assumed policy)
pawlish check

# With a repository preset (policy checks the repo actually enforces)
pawlish check --preset spring-ai
pawlish check --preset hikaricp --title "fix: preserve filename" \
               --body-file pr-body.md

# Record test proof bound to HEAD, then emit a paste-ready block
pawlish record -- python3 -m unittest discover tests
pawlish proof

# CI red but not your fault? Judge failures against the change scope
pawlish triage-ci --failure ":grpc-xds:test FooTest FAILED"
pawlish check --ci-failures-file failures.txt   # same, as a check

# Hard gate: structured declarations bound to head (proof spec,
# entry matrix -- every entry really run, baseline diff vs old
# version per entry, typecheck shards run to pass, residual
# anchors in body, patch coverage, exact review trigger)
pawlish check --preset openclaw --gate \
               --body-file pr-body.md --comment-file comment.md
```

Output formats: terminal (default), `--json`, `--markdown`,
`--sarif`, `--annotations`.

### 🤖 GitHub Action

`action.yml` is a composite action: read-only, no token, never
comments/pushes/executes PR code. It writes the Markdown report to the
job summary and exposes `result` / `exit-code` / `summary` outputs.
Listed on the GitHub Marketplace as
[Pawlish PR Check](https://github.com/marketplace/actions/pawlish-pr-check)
(`uses: Ade-hale/pawlish@v0.1.0`). See
[`examples/pawlish.yml`](examples/pawlish.yml) for a consumer
workflow. Security rules, non-negotiable:

- Trigger on `pull_request`, **never** `pull_request_target` with a
  PR-head checkout (that hands write-scoped secrets to untrusted code).
- `permissions: contents: read` is enough; pawlish needs no write.
- Pin the action by **full commit SHA**, not by tag.
- Inputs (including PR title) reach the CLI through env vars, never
  shell interpolation, so a hostile title cannot inject commands.
- `actions/checkout` needs `fetch-depth: 0` for merge-base checks.

### 🧠 Agent skill

[`SKILL.md`](SKILL.md) teaches an agent to run check → fix FAIL/WARN →
`record` real tests → paste fresh proof, and never fabricate proof or
claim GitHub Verified from a local check. Check reference:
[`references/checks.md`](references/checks.md). This repo is also a
Claude Code plugin (`/plugin marketplace add Ade-hale/pawlish`), an
MCP server (`pawlish mcp`, tools: check/presets/proof), and ships
rule-file templates for Cursor/Copilot/Windsurf/Cline/Roo in
[`examples/agents/`](examples/agents/) — see the integration guide.

### 🪝 pre-commit hook

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/Ade-hale/pawlish
    rev: <full-commit-sha>
    hooks:
      - id: pawlish
        args: [--preset, spring-ai]   # optional
```

The hook runs at the `pre-push` stage by default (commit-based checks
need commits); override `stages:` if you want it earlier.

📖 Docs: [Manual](docs/manual.md) · [Integration guide](docs/integration.md)

🧩 Per-product setup: [Install & invocation](docs/products.md)

## ✅ Checks

| check | what it verifies |
|---|---|
| `worktree` | uncommitted files exist (commit checks don't cover them) |
| `dco` | every non-merge commit carries `Signed-off-by` for its author |
| `verified` | every non-merge commit carries a signature (see caveat below) |
| `behind` | branch is not behind base; warns if the local base ref is stale |
| `conflicts` | branch merges cleanly into base (`git merge-tree`, no worktree) |
| `secrets` | no credential-shaped strings in committed/staged/unstaged/untracked changes |
| `title` | PR title matches the preset grammar (Conventional, `pkg:`, `gh-N:`, regex, free, …) |
| `commit_message` | every commit matches the grammar + trailer/merge/fixup rules (or the synthesised final message) |
| `template` | PR body contains the repo template's sections |
| `body_semantics` | checklist complete, exactly-one groups, placeholders, bot commands, enum fields |
| `ai_disclosure` | AI policy with polarity: required section/trailer, forbidden trailer, should-disclose, none |
| `issue_link` | issue link with repo-allowed verbs/mode (`Fixes #N`, one-of, approved, coordination) |
| `target_branch` | base matches preset target / routing rules |
| `changelog` | release note in repo form: section, label, fenced block, fragment, changie, changeset, bot-generated |
| `companion` / `generated` | companion-file and source↔generated obligations |
| `path_rules` | forbidden/frozen paths, lockfile sync, test pairing |
| `license_header` | new files carry the required header |
| `command_coverage` | preset commands have fresh recorded proof (records only — never executed) |
| `pr_size` / `media_evidence` / `breaking_change` | size/trivial/stack, UI screenshots, breaking-change declaration |
| `proof` | recorded proof exists, passed, and matches current HEAD |
| `cla` | reminder only — pawlish cannot verify you signed a CLA |
| `ci-triage` | CI failures judged against the change scope: related vs unrelated upstream flaky, with evidence and a PR comment draft (`triage-ci`) |

Every check reports `PASS / FAIL / WARN / UNKNOWN / SKIP`. `UNKNOWN` means
"could not determine" and is never silently counted as a pass.

## 🏯 Presets — 28 大门派，28 套门规

Policy checks are **preset-gated**: with the generic preset, pawlish does
not guess that your repo wants DCO or Verified. Every school has its
own house rules — 28 大门派，28 套门规 — and there are 28 built-in
presets (`pawlish --list-presets`, or `pawlish presets --json`). Each is
a plain TOML file whose header cites first-hand sources and a
`last_verified` date; unverified policy is left `off` with a note, never
invented. Contribute one for your repo via `--preset-file` today, or a PR
adding `preset_data/<repo>.toml` — see
[`docs/preset-contributing.md`](docs/preset-contributing.md).

| preset | legal | title grammar | AI mode | changelog | target | last_verified |
|---|---|---|---|---|---|---|
| `angular` | cla | conventional | none_unknown | bot_generated_do_not_write | main | 2026-12-19 |
| `cpython` | cla | gh_issue | optional | fragment | main | 2026-12-18 |
| `django` | cla-optional | regex | required_section | none | main | 2026-12-18 |
| `druid` | cla | free | none_unknown | none | - | 2026-12-22 |
| `elasticsearch` | cla | free | none_unknown | bot_generated_do_not_write | main | 2026-12-19 |
| `generic` | none | free | none_unknown | none | - | 2026-12-17 |
| `go` | cla | package_prefix | forbidden_trailer | none | master | 2026-12-18 |
| `grpc-java` | cla | free | none_unknown | none | - | 2026-12-22 |
| `hikaricp` | verified-signatures | free | none_unknown | none | origin/dev | 2026-12-22 |
| `kafka` | none | regex | none_unknown | none | - | 2026-12-26 |
| `kubernetes` | cla | imperative_no_prefix | required_section | fenced_block | master | 2026-12-18 |
| `liquibase` | none | free | none_unknown | label | - | 2026-12-25 |
| `memos` | none | free | none_unknown | none | - | 2026-12-24 |
| `nextjs` | verified-signatures | free | none_unknown | none | canary | 2026-12-19 |
| `node` | dco | subsystem_prefix | should_disclose | none | main | 2026-12-18 |
| `open-code-review` | cla | conventional | should_disclose | none | main | 2026-12-19 |
| `openai-java` | none | free | none_unknown | none | - | 2026-12-11 |
| `openclaw` | none | free | none_unknown | none | - | 2026-12-24 |
| `pytorch` | cla | free | human_accountability | label | main | 2026-12-18 |
| `rails` | none | free | none_unknown | none | main | 2026-12-26 |
| `react` | cla | free | none_unknown | none | main | 2026-12-18 |
| `requests` | none | free | human_accountability | none | - | 2026-12-20 |
| `rust` | none | free | should_disclose | none | main | 2026-12-18 |
| `spring-ai` | dco | free | none_unknown | none | - | 2026-12-17 |
| `spring-framework` | dco | imperative_no_prefix | human_accountability | none | main | 2026-12-18 |
| `svelte` | none | free | none_unknown | changeset | main | 2026-12-26 |
| `terraform` | cla | free | should_disclose | changie | main | 2026-12-26 |
| `vue` | none | free | none_unknown | bot_generated_do_not_write | main | 2026-12-18 |

Schema v2 adds parameterised sections (`[legal] [title] [commits]
[branch] [pr_body] [[fragments]] [[companion]] [[generated]]
[[commands]] [path_rules] [ai] [process]`) on top of the original
`[checks]` gate, which stays backward compatible. Repository rules
are mutually exclusive, not additive — title grammars, AI-disclosure
polarity, legal type and release-note form all differ per repo — so
configuring a section activates its check and the generic preset,
configuring none, never invents policy. Full reference:
[`docs/preset-schema.md`](docs/preset-schema.md); the built-in
kubernetes/go/django presets in `preset_data/` are worked examples.

```toml
name = "my-repo"
description = "What this repo enforces."
last_verified = "2026-12-17"
notes = "Unverified policy stays off."

[checks]
dco = "required"      # required | warn | off
verified = "off"
proof = "warn"

[title]
grammar = "conventional_scoped"
severity = "warn"

[ai]
mode = "forbidden_trailer"   # reverse polarity is first-class
```

## 🧪 Proof recording

`record` runs your test command, captures the output tail (last 100
lines / 8 KB), **redacts** token-shaped strings, `Authorization` headers,
URL credentials and home paths, and stores it in `.pawlish/records.jsonl`
bound to the current HEAD SHA. `proof` renders a Markdown block and marks
records **STALE** when HEAD has moved. In an interactive terminal it shows
a preview and asks before emitting; non-interactive runs say so on stderr.

⚠️ Redaction is a safety net, **not a guarantee**. Always review proof
output before pasting it anywhere public.

## 🔢 Exit codes

| command | code | meaning |
|---|---|---|
| `check` | 0 | no FAIL (WARN/UNKNOWN/SKIP may exist; `--strict` makes them 1) |
| `check` | 1 | at least one FAIL |
| `check` | 2 | usage/environment error (not a repo, base not found, …) |
| `record` | * | the recorded command's own exit code |
| `proof` | 0 / 1 / 2 | emitted / aborted at preview / usage error |

## ⚠️ Honest boundaries

- **Local signature ≠ GitHub Verified.** A commit can carry an SSH/GPG
  signature header that cannot be verified locally (e.g. no
  `gpg.ssh.allowedSignersFile`); pawlish reports that as WARN, not FAIL.
  GitHub shows Verified only if the key is uploaded to your account and
  the commit email matches.
- **Secret scanning is lightweight** (a small pattern set), streamed
  line-by-line so huge diffs stay bounded in memory (caps: 2M lines /
  512 MB per scan; hitting a cap is an explicit WARN, never a silent
  PASS). Test/example/docs paths, placeholder-looking values, and
  private-key headers without a key body are downgraded to WARN
  (still reported, never silent); lockfiles and generated output
  are skipped and counted in the result. Committed binary content
  is not emitted by
  `git diff` and so is not scanned; untracked files are scanned as
  bytes. For depth, use [gitleaks](https://github.com/gitleaks/gitleaks).
- **Base freshness is per-ref where possible**: `FETCH_HEAD` counts
  only when that fetch covered this branch (and remote), otherwise the
  remote-tracking ref's own reflog is used. Still an approximation —
  a fetch that finds the ref already up to date writes no reflog — so
  stale-base results are labelled provisional.
- **No document scraping**: pawlish does not extract rules from
  CONTRIBUTING files; policy comes from explicit presets.
- **Preset commands are never executed.** `[[commands]]` entries are
  only matched against `.pawlish/records.jsonl`; a preset is
  untrusted repository input. Record commands yourself with
  `pawlish record -- <command>`.
- **Heuristics default to WARN** (size, trivial, test pairing,
  companion/generated). Label-gated checks need `--labels` and
  report UNKNOWN without it, never FAIL. Process gates (KIP/RFC/
  milestone) are reminders only — pawlish cannot verify them.
- The GitHub Action's dogfood job is verified on a real PR
  (Ade-hale/pawlish#1, CI matrix + dogfood all green).
- **No AI review, no auto-fix, no red→green double-run** (yet).
  GitLab/Bitbucket/Azure/Forgejo run the same CLI; see examples.
  It checks branch state and proof freshness, nothing else.
- CLA signing cannot be verified locally; the `cla` check is a reminder.

## 🛠️ Development

```bash
python3 -m unittest discover tests -v
```

Fixture-repo tests cover the boundary matrix: empty repo, uncommitted /
staged / untracked changes, merge commits, SSH/GPG signature headers,
stale/missing/dev base branches, per-ref fetch freshness, large diffs
(secret beyond the old 200k-line cap, truncation WARN, binary files,
200k-char lines), fake secrets in test paths, title/template
(synonym/case/emoji/Chinese headings)/disclosure variants, stale proof,
redaction samples, JSON validity, and the Action/SKILL/hook YAML
structure plus its security assertions (read-only, no
`pull_request_target`, inputs via env only), plus schema-v2 boundary
tests: every title grammar legal/illegal, AI reverse polarity,
exactly-one groups, changelog forms (incl. bot-generated never
reporting missing), companion/generated/license/size/media/breaking,
preset robustness (unknown fields warn, bad enums/regex/types error
cleanly, old presets unchanged, generic stays silent).

## 📄 License

MIT
