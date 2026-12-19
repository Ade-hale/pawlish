# Pawlish by product: install and invocation

English · [中文](products.zh-CN.md) · Manual:
[English](manual.md) / [中文](manual.zh-CN.md) · Integration guide:
[English](integration.md) / [中文](integration.zh-CN.md)

Each product installs and triggers differently; do not mix them up.
This page goes product by product: how to install, how it is
invoked, when it triggers, where the config lives, how to turn it
off.

Three status notes first (2026-12-19):

- **Not yet on PyPI.** The CLI installs from source for now;
  `uvx pawlish` / `pipx install pawlish` do not work yet.
- **The QwenPaw Agent Card is not published yet.** The card is a
  local draft entered in a contest; there is nothing to pull from
  ModelScope AgentHub today.
- **No public Docker image.** The repo ships a `Dockerfile`; build
  it yourself.

Common ground: pawlish is read-only — it never comments, pushes,
executes code from the checked branch, or needs a token. It runs
manually, or automatically at PR / push / agent-workflow points
after you opt in. There is no daemon; repos you did not wire up
are never scanned.

## Comparison table

| Product | Install | Invocation / trigger | Config file | Permission boundary |
|---|---|---|---|---|
| CLI | From source, `pip install .` | Manual command | CLI flags / custom preset TOML | Local, read-only |
| Claude Code | Plugin marketplace, one command | Agent, before opening a PR, per the skill | Plugin skill + `.mcp.json` | Read-only tools; record stays in the shell |
| Codex | Copy the `AGENTS.md` template + optional MCP | Agent, before a PR, per the rules | `AGENTS.md`, `~/.codex/config.toml` | Same |
| Cursor | Copy the `.mdc` rule + optional MCP | Rule loads when the agent judges it relevant | `.cursor/rules/pawlish.mdc` | Same |
| GitHub Copilot | Copy instructions + optional MCP | Agent, before a PR, per the rules | `.github/muse-instructions.md` | Same |
| Windsurf | Copy the rule file | `model_decision` trigger | `.windsurf/rules/pawlish.md` | Same |
| Cline / Roo Code | Copy the rule file | Agent, before a PR, per the rules | `.clinerules/pawlish.md` or `.roo/rules/pawlish.md` | Same |
| QwenPaw | Not published yet (contest card draft) | Agent Card workflow, once published | Agent Card (AGENTS/SOUL) | Verify first, review second; human sees report before any outward action |
| DSH | No dedicated package; use CLI / generic skill | Manual, or agent per the skill | Host's skill directory, if supported | Read-only |
| Generic MCP host | Add `pawlish mcp` to host config | Agent tool calls | Host MCP config (e.g. `.mcp.json`) | All tools read-only; no record tool |
| GitHub Actions | [Marketplace: Pawlish PR Check](https://github.com/marketplace/actions/pawlish-pr-check), or copy the workflow example | Automatic on PR open/update | `.github/workflows/pawlish.yml` | `contents: read`; `pull_request` only |
| GitLab CI | Copy the CI snippet | Automatic on MR pipelines | `.gitlab-ci.yml` | Read-only; pin by SHA |
| Bitbucket | Copy the pipelines example | Automatic on PR pipelines | `bitbucket-pipelines.yml` | Read-only; pin by SHA |
| Azure DevOps | Copy the pipeline example | Automatic on PR pipelines | `azure-pipelines.yml` | Read-only; pin by SHA |
| Gitea / Forgejo | Copy the workflow example | Automatic on PR open/update | `.forgejo/workflows/` or `.gitea/workflows/` | Read-only; annotations output |
| pre-commit | Add the hook to `.pre-commit-config.yaml` | Automatic before `git push` (pre-push) | `.pre-commit-config.yaml` | Local, read-only; never commits or pushes |
| Docker | Build the image locally | Manual `docker run` | Mounted repo directory | Read-only check inside the container |

## Product by product

### CLI

Install (from source; Python ≥ 3.10 + git):

```bash
git clone https://github.com/Ade-hale/pawlish
cd pawlish
pip install .
pawlish --list-presets
```

No install needed either: `PYTHONPATH=src python3 -m pawlish --help`.

Invoke (manual):

```bash
pawlish check --preset generic --title "<PR title>" --body-file pr-body.md
pawlish record -- <test command>
pawlish proof
```

Config: CLI flags; custom rules go in a preset TOML passed with
`--preset-file` — validate it first with
`pawlish config validate <file>`.
Remove: `pip uninstall pawlish`. Note: it is not on PyPI yet, so
do not write `pip install pawlish`; that is not this project (or
nothing at all).

### Claude Code (plugin)

Install (the repo is its own marketplace):

```text
/plugin marketplace add Ade-hale/pawlish
/plugin install pawlish@pawlish
```

Invoke: the plugin ships a skill (`skills/pawlish/SKILL.md`) and
an MCP config (`.mcp.json`; tools `pawlish_check`,
`pawlish_presets`, `pawlish_proof`). The agent runs the check
before opening a PR; you can also just ask it to. `record` is not
an MCP tool — running tests stays in the agent's own shell, where
you can see it.

Prerequisite: the `pawlish` command must exist in the environment
(install per the CLI section); the MCP config literally runs
`pawlish mcp`.

Remove: uninstall the pawlish plugin in the plugin manager, and
drop the marketplace if you no longer want it. Note: the plugin
skill and the root `SKILL.md` are the same skill in two layouts,
kept identical by a test — as a user you do not edit either.

### Codex

Install: merge
[`../examples/agents/AGENTS-pawlish.md`](../examples/agents/AGENTS-pawlish.md)
into your repo's `AGENTS.md`, with the `pawlish` command installed
per the CLI section.

Optional MCP, in `~/.codex/config.toml`:

```toml
[mcp_servers.pawlish]
command = "pawlish"
args = ["mcp"]
```

Invoke: the agent runs the check before a PR because `AGENTS.md`
says so. That is a workflow convention, not a system-level gate —
if the agent skips it, nothing stops it. Hard gates are CI or the
pre-push hook.

Remove: delete the merged section from `AGENTS.md` and the
`[mcp_servers.pawlish]` block from config.toml.

### Cursor

Install: copy
[`../examples/agents/cursor-pawlish.mdc`](../examples/agents/cursor-pawlish.mdc)
to `.cursor/rules/pawlish.mdc` in your repo. The template ships
`alwaysApply: false`, so the description pulls it in for PR work;
flip to `alwaysApply: true` to always include it (more context).

Optional MCP: the `.mcp.json` shape under "Generic MCP host".

Invoke: the agent follows the rule before a PR. Remove: delete
`.cursor/rules/pawlish.mdc` (and any MCP entry).

### GitHub Copilot

Install: copy
[`../examples/agents/copilot-instructions.md`](../examples/agents/copilot-instructions.md)
to `.github/muse-instructions.md` — merge into the existing
file if there is one; do not overwrite your team's instructions.

Optional MCP: add `pawlish mcp` in Copilot's MCP config, same
`.mcp.json` shape.

Invoke: the agent follows the instructions before a PR. Remove:
delete the merged section (and any MCP entry).

### Windsurf

Install: copy
[`../examples/agents/windsurf-pawlish.md`](../examples/agents/windsurf-pawlish.md)
to `.windsurf/rules/pawlish.md`. The template trigger is
`model_decision`; the model loads it when relevant.

Invoke: loaded for PR work, then the agent follows it. Remove:
delete the rule file.

### Cline / Roo Code

Install: copy
[`../examples/agents/cline-pawlish.md`](../examples/agents/cline-pawlish.md)
to `.clinerules/pawlish.md` (Cline) or `.roo/rules/pawlish.md`
(Roo Code).

Invoke: the agent follows the rule before a PR. Remove: delete
the rule file.

The rule-file products above (Codex / Cursor / Copilot /
Windsurf / Cline / Roo) share one workflow contract: `check
--json`, triage by FAIL/WARN/UNKNOWN, paste only fresh proof,
history rewrites need the human's go-ahead. They differ only in
where the file goes and how it loads — do not put one product's
path into another.

### QwenPaw

Status: **contest entry, Agent Card not published yet.** There is
no card to pull today, so there is no install command to write.
The card is designed in two layers: deterministic verification
first (rule problems judged by the engine), then the agent reads
the diff for impact/risk review; the report goes to the human
before any outward action, and nothing posts PR comments
automatically.

Once published, this section gets the AgentHub pull instructions,
the card name, and the invocation entry point. Until then, using
pawlish inside QwenPaw means the CLI, or MCP if the host supports
it.

### DSH

Status: **no dedicated DSH plugin package.** Two ways today:

- Run the CLI manually (CLI section above);
- If the host has a skill directory, drop the repo-root
  `SKILL.md` + `references/` into it with the `pawlish` command
  installed; if it speaks MCP, wire it per "Generic MCP host".

Do not use the Claude Code plugin commands on DSH; the formats
differ.

### Generic MCP host

Install: install the CLI first, then add to the host's MCP config
(most hosts accept the `.mcp.json` shape):

```json
{"mcpServers": {"pawlish": {"command": "pawlish", "args": ["mcp"]}}}
```

Invoke: the agent calls tools in its workflow —
`pawlish_check` (verify), `pawlish_presets` (list rule sets),
`pawlish_proof` (proof status) — all read-only. **There is no
`record` tool**, on purpose: it executes commands, so it stays in
the agent's shell where a human can see it. A FAIL is a normal
tool result, not a tool error; the agent reads it and fixes the
branch.

Remove: delete the pawlish entry from the config. Note: MCP
provides the capability, it does not guarantee the agent calls
it; hard guarantees come from CI or hooks.

### GitHub Actions

Install: from the [GitHub Marketplace listing](https://github.com/marketplace/actions/pawlish-pr-check)
(`uses: Ade-hale/pawlish@v0.1.0`), or copy
[`../examples/pawlish.yml`](../examples/pawlish.yml)
to `.github/workflows/pawlish.yml`, replacing `<owner>` with
`Ade-hale` and `<full-commit-sha>` with a full commit SHA (pin by
SHA, not by tag).

Invoke: automatic on PR open/update; the report lands in the job
summary, outputs are `result` / `exit-code` / `summary`. Config
lives in the workflow inputs (`preset`, `base`, `strict`, …; see
the integration guide).

Safety floor: trigger on `pull_request` only, **never
`pull_request_target` with a PR-head checkout**;
`permissions: contents: read` is enough, do not grant write;
check out with `fetch-depth: 0`.

Remove: delete the workflow file, or disable the workflow in the
Actions settings.

### GitLab CI

Install: merge the
[`../examples/gitlab-ci.yml`](../examples/gitlab-ci.yml) snippet
into `.gitlab-ci.yml`, replacing `<full-commit-sha>` with a real
SHA.

Invoke: automatic on merge-request pipelines; the example also
produces a SARIF artifact. Config is the `--preset` / `--base`
flags in the snippet; keep `GIT_DEPTH: "0"` — merge-base needs
full history.

Remove: delete the snippet. Note: the example is not officially
verified; adjust for your runner, and never interpolate untrusted
input (titles, bodies) into shell.

### Bitbucket

Install: merge
[`../examples/bitbucket-pipelines.yml`](../examples/bitbucket-pipelines.yml)
into `bitbucket-pipelines.yml`, replacing the SHA placeholder.

Invoke: automatic on PR pipelines; keep `clone: depth: full`.
Remove: delete the step.

### Azure DevOps

Install: merge
[`../examples/azure-pipelines.yml`](../examples/azure-pipelines.yml)
into your pipeline YAML, replacing the SHA placeholder.

Invoke: automatic on PR pipelines; the exit code gates the job,
the Markdown report is in the log, SARIF needs a separate
extension to ingest. Keep `fetchDepth: 0`.
Remove: delete the steps.

### Gitea / Forgejo

Install: copy
[`../examples/forgejo-pawlish.yml`](../examples/forgejo-pawlish.yml)
to `.forgejo/workflows/pawlish.yml` (Forgejo) or
`.gitea/workflows/pawlish.yml` (Gitea), replacing the SHA
placeholder.

Invoke: automatic on PRs; `--annotations` emits workflow commands
the runner turns into PR annotations. Note there is no pawlish
composite action to reference here — the example installs the CLI
and runs it; do not copy GitHub's `uses: Ade-hale/pawlish@...`
form.
Remove: delete the workflow file.

### pre-commit

Install: add to `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/Ade-hale/pawlish
    rev: <full-commit-sha>
    hooks:
      - id: pawlish
        args: [--preset, spring-ai]   # optional, per target repo
```

Invoke: **pre-push** stage by default, automatic before
`git push`; commit-based checks need commits to exist, so it does
not run at pre-commit stage. Config is `args` (any `check` flags,
e.g. `--strict`, `--base origin/dev`); pin `rev` to a full SHA.

Remove: delete the block and run
`pre-commit uninstall --hook-type pre-push`. The emergency bypass
is `git push --no-verify` — know what you are bypassing first.

### Docker

Status: no public image; build it yourself:

```bash
git clone https://github.com/Ade-hale/pawlish
cd pawlish
docker build -t pawlish .
docker run --rm -v "$PWD:/repo" pawlish check --preset generic
```

The image entrypoint is the `pawlish` command with working
directory `/repo`; mount the repo to check there. Invocation is
manual; for CI, push the image to your own registry and reference
that — do not write a public image name that does not exist.
Remove: `docker rmi pawlish`.

## Choosing

| Situation | Use | In one line |
|---|---|---|
| Personal, occasional checks | CLI | Install once, run the command |
| Personal, check every push | pre-commit (pre-push) | Local hard gate, no waiting for CI |
| Coding agent opens your PRs | That product's rule file / plugin / MCP | Agent self-checks, fixes FAIL before opening |
| Team repo, every PR gated | GitHub Action or the matching CI example | Server-side, report on the PR |
| Several agent products in use | AGENTS.md + MCP | One convention, one read-only tool set |
| No Python environment handy | Docker (self-built) | Mount the repo and run |
| Inside QwenPaw | Wait for the Agent Card; CLI/MCP today | Contest entry, not published yet |

Standard pairing: agent rules (self-check before opening) + CI
(server-side backstop); add pre-push locally for a third layer. If
you only install one, pick CI — it does not depend on anyone
remembering to run it.
