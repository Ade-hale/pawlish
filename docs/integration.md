# Integrating Pawlish

English · [中文](integration.zh-CN.md) · Manual:
[English](manual.md) / [中文](manual.zh-CN.md)

Four ways in, by scenario:

| Method | For | When it bites |
|---|---|---|
| GitHub Action | Maintainers adding a rules gate to every PR | PR opened/updated |
| pre-commit hook | Contributors checking locally before push | Before `git push` (pre-push stage) |
| Agent / SKILL | Coding agents self-checking before opening PRs | Inside the agent workflow |
| Other CI / local git hook | GitLab and friends, or no framework at all | Wherever you put it |
| MCP server | Any MCP host (Claude Code, Codex, Cursor, Copilot) | Inside the agent workflow |
| Agent rule files | Cursor/Copilot/Windsurf/Cline/Roo users | Before the agent opens a PR |

One invariant across all of them: pawlish is read-only. It never
comments, pushes, executes PR code, or needs a token. Keep it that
way in your wiring.

## Triggering and configuration governance

Pawlish runs manually (CLI) or automatically after you authorize
an integration (Action on PRs, hook on commit/push, skill/MCP
inside an agent). There is no daemon and nothing scans unwired
repositories. What you may configure, what only warns, and what
is locked (no auto-executing preset commands, read-only Action
on `pull_request` only, secrets never `off`, proof never
fabricated) is specified in the manual's configuration
governance section; validate custom presets before wiring them:

```bash
pawlish config validate my-preset.toml
```

## GitHub Action

`action.yml` at the repository root is a composite action: it runs
`pawlish check --markdown`, writes the report to the job summary,
and exposes `result` / `exit-code` / `summary` outputs. The full
example lives in [`../examples/pawlish.yml`](../examples/pawlish.yml);
copy it to `.github/workflows/pawlish.yml` in your repo and fill in
the owner and SHA. It is also listed on the GitHub Marketplace as
[Pawlish PR Check](https://github.com/marketplace/actions/pawlish-pr-check)
(`uses: Ade-hale/pawlish@v0.1.0`); pinning by full commit SHA is
still the recommended form:

```yaml
name: pawlish

on:
  pull_request:

permissions:
  contents: read

jobs:
  pawlish:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0

      - uses: Ade-hale/pawlish@<full-commit-sha>
        with:
          preset: generic
          base: origin/${{ github.base_ref }}
          title: ${{ github.event.pull_request.title }}
          strict: "false"
```

### Inputs

| Input | Default | Meaning |
|---|---|---|
| `preset` | `generic` | Built-in preset name (`pawlish --list-presets` lists all 19) |
| `preset-file` | empty | Path to a custom preset TOML in the checked-out repo |
| `base` | empty | Base ref to compare against; empty means preset target / `origin/HEAD` |
| `branch` | `HEAD` | Branch/ref to check |
| `strict` | `"false"` | `"true"` makes WARN/UNKNOWN fail the step too |
| `title` | empty | Proposed PR title, e.g. `github.event.pull_request.title` as above |
| `body-file` | empty | Path to a file holding the PR body (write it in an earlier step) |
| `base-max-age-days` | `"7"` | Stale-base threshold in days |
| `python-version` | `"3.12"` | Version for actions/setup-python |

Outputs: `result` (`PASS` / `WARN` / `FAIL`), `exit-code` (0 no
FAIL, 1 FAIL, 2 usage error), `summary` (the Markdown report, also
written to the job summary).

### Security rules (non-negotiable)

- **`pull_request` only; never `pull_request_target` with a PR-head
  checkout.** That combination hands write-scoped secrets to
  untrusted code — the classic supply-chain accident. Pawlish is
  read-only and needs no such privilege.
- **`permissions: contents: read` is enough.** No comments, no
  pushes, no token. Do not grant more.
- **Pin by full commit SHA, not by tag.** Tags move; the code you
  run should not change under you.
- **Inputs reach the CLI through env vars, never shell
  interpolation.** PR titles and bodies are untrusted input. The
  action already works this way internally; do not build your own
  shell commands out of `title:` either.
- **Check out with `fetch-depth: 0`.** Behind/conflict checks need
  the base history; a shallow clone has no merge-base to find.

Run with `strict: "false"` for a while and watch report quality
before turning on strict mode or making the check required.

## pre-commit hook

With the [pre-commit](https://pre-commit.com/) framework, add to
`.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/Ade-hale/pawlish
    rev: <full-commit-sha>
    hooks:
      - id: pawlish
        args: [--preset, spring-ai]   # optional, per target repo
```

The hook is defined in `.pre-commit-hooks.yaml` at the repository
root: entry `pawlish check`, no filenames passed, always runs,
**pre-push** stage by default — commit-based checks (DCO,
signatures, title grammar) need commits to exist. You can move it
earlier with `stages: [pre-commit]`, but expect the worktree check
to WARN about uncommitted files; that is by design.

Pin `rev` by full SHA here too. Any `check` option works in
`args`, e.g. `--strict` or `--base origin/dev`.

## Agent / SKILL integration

[`SKILL.md`](../SKILL.md) at the repository root is the skill file
for coding agents: check before opening the PR, handle
FAIL/WARN/UNKNOWN, `record` real tests, paste fresh proof. How you
wire it depends on the framework; the two common shapes:

- **Skill-directory frameworks**: drop the pawlish checkout (or at
  least `SKILL.md` + `references/`) into the framework's skills
  directory; the agent loads it by the trigger conditions in the
  description.
- **Rules-file frameworks**: merge the Workflow and Hard rules
  sections of `SKILL.md` into your project's agent rules (e.g.
  `AGENTS.md`), and make sure the `pawlish` command exists in the
  agent's environment (`pip install .`, or
  `PYTHONPATH=<pawlish>/src python3 -m pawlish`).

Workflow contract (already in SKILL.md; do not trim it when
integrating):

1. Run check with `--json` and branch on status: fix FAIL before
   opening the PR, read and judge WARN, supply missing input for
   UNKNOWN and never report it as passed.
2. If a `fix:` rewrites history (amend/rebase), get the human's
   go-ahead first.
3. Paste only fresh recorded proof; if HEAD moved, re-record.
4. Hard rules: never fabricate proof, never claim GitHub Verified
   from a local check, never paste a real secret the secrets check
   found, and respect the target repo's AI policy (disclose where
   required; never add `Signed-off-by` on a human's behalf where
   AI sign-off is forbidden).
5. A green run means branch state and proof are in order — not
   that the code is good. Do not present it as a review verdict.

Per-check reference: [`../references/checks.md`](../references/checks.md).

## Other CI platforms (example)

Pawlish is one command; any CI with Python ≥ 3.10 and git can run
it. This GitLab CI snippet is an example — not officially verified,
adapt it to your environment:

```yaml
# .gitlab-ci.yml (example)
pawlish:
  image: python:3.12
  variables:
    GIT_DEPTH: "0"        # full history for merge-base
  before_script:
    - pip install "git+https://github.com/Ade-hale/pawlish@<full-commit-sha>"
  script:
    - pawlish check --preset generic --base "origin/$CI_MERGE_REQUEST_TARGET_BRANCH_NAME" --markdown
```

Same rules as the GitHub Action: full clone depth, read-only
permissions, pin by SHA, and never splice untrusted input like
titles or bodies into shell commands. Exit code 1 means FAIL and
fails the job; add `--strict` to gate on WARN as well.

## Local git hook (manual example)

No framework needed: save this as `.git/hooks/pre-push` and
`chmod +x` it:

```bash
#!/bin/sh
# Inspect before push; a FAIL stops the push.
exec pawlish check --preset generic --base origin/main
```

Swap `--preset` and `--base` for your target repository. A
non-zero exit aborts the push; `git push --no-verify` bypasses it
in an emergency — know what you are bypassing first.

## MCP server (Claude Code, Codex, Cursor, Copilot, ...)

`pawlish mcp` serves the engine over stdio JSON-RPC with zero
dependencies. Tools: `pawlish_check`, `pawlish_presets`,
`pawlish_proof` — all read-only. `record` is deliberately not a
tool: it executes a command, and that belongs in the agent's own
shell where a human can see it.

```json
{"mcpServers": {"pawlish": {"command": "pawlish", "args": ["mcp"]}}}
```

That snippet is the `.mcp.json` shape most hosts accept; Codex uses
`[mcp_servers.pawlish]` in `~/.codex/config.toml` with the same
command/args. A FAIL verdict is a normal tool result, not a tool
error — the agent reads it and fixes the branch.

## Agent rule files (copy into your repo)

Templates in [`../examples/agents/`](../examples/agents/), one per
mainstream agent, all carrying the same workflow contract:

| Agent | Template | Install as |
|---|---|---|
| Codex / Cursor / Copilot / Windsurf / Cline / Roo (AGENTS.md) | `AGENTS-pawlish.md` | `AGENTS.md` (merge into yours) |
| Cursor | `cursor-pawlish.mdc` | `.cursor/rules/pawlish.mdc` |
| GitHub Copilot | `copilot-instructions.md` | `.github/muse-instructions.md` |
| Windsurf / Devin | `windsurf-pawlish.md` | `.windsurf/rules/pawlish.md` |
| Cline / Roo Code | `cline-pawlish.md` | `.clinerules/pawlish.md` or `.roo/rules/pawlish.md` |
| Claude Code | plugin in this repo | `/plugin marketplace add Ade-hale/pawlish` then `/plugin install pawlish@pawlish` |

Skill-directory agents (Claude Code, Codex, Cursor, Copilot) can
also load [`../SKILL.md`](../SKILL.md) directly; the plugin layout
under `skills/pawlish/` is the same skill.

## More CI examples

Ready-to-copy examples, all pin-by-SHA and full-depth clone:
[GitLab CI](../examples/gitlab-ci.yml) ·
[Bitbucket Pipelines](../examples/bitbucket-pipelines.yml) ·
[Azure Pipelines](../examples/azure-pipelines.yml) ·
[Gitea/Forgejo Actions](../examples/forgejo-pawlish.yml).
Output formats for machines: `--json`, `--sarif` (SARIF 2.1.0
findings for code-scanning ingestion), `--annotations`
(GitHub/Gitea/Forgejo workflow commands). The exit code is the
gate everywhere.

## Docker

```bash
docker build -t pawlish https://github.com/Ade-hale/pawlish.git
docker run --rm -v "$PWD:/repo" pawlish check --preset generic
```
