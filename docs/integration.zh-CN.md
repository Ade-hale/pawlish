# Pawlish 接入指南

中文 · [English](integration.md) · 使用手册：[中文](manual.zh-CN.md) /
[English](manual.md)

四种接入方式，按场景选：

| 方式 | 适合 | 拦截时机 |
|---|---|---|
| GitHub Action | 仓库维护者，给所有 PR 加一道规矩门 | PR 打开/更新时 |
| pre-commit hook | 贡献者自己，push 前本地拦 | `git push` 前（pre-push 阶段） |
| Agent / SKILL | 让 coding agent 开 PR 前自查 | agent 工作流内 |
| 其他 CI / 本地 git hook | GitLab 等平台、或不想装框架时 | 自行定义 |
| MCP server | 任意 MCP host（Claude Code、Codex、Cursor、Copilot） | agent 工作流内 |
| Agent 规则文件 | Cursor/Copilot/Windsurf/Cline/Roo 用户 | agent 开 PR 前 |

共同底线：pawlish 只读——不评论、不推送、不执行 PR 代码、不需要
token。所有接入都保持这个性质。

## 触发方式与配置治理

Pawlish 手动运行（CLI），或在你授权接入后自动运行（Action
在 PR 上、hook 在 commit/push 时、skill/MCP 在 agent 内）。
没有守护进程，没接入的仓库不会被扫。哪些可改、哪些只提醒、
哪些锁定（preset 命令永不自动执行、Action 只读且只跑
`pull_request`、secrets 不能 `off`、proof 不得伪造）见手册
「配置治理」一节；自定义 preset 接入前先校验：

```bash
pawlish config validate my-preset.toml
```

## GitHub Action

仓库根目录的 `action.yml` 是 composite action：跑 `pawlish check
--markdown`，报告写入 job summary，并输出 `result` /
`exit-code` / `summary`。完整示例见
[`../examples/pawlish.yml`](../examples/pawlish.yml)，复制到你的
仓库 `.github/workflows/pawlish.yml` 并替换 owner 与 SHA。
它也已上架 GitHub Marketplace：
[Pawlish PR Check](https://github.com/marketplace/actions/pawlish-pr-check)
（`uses: Ade-hale/pawlish@v0.1.0`）；推荐写法仍是按完整
commit SHA pin：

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

### inputs

| input | 默认 | 说明 |
|---|---|---|
| `preset` | `generic` | 内置 preset 名（`pawlish --list-presets` 看全部 19 个） |
| `preset-file` | 空 | 仓库内自定义 preset TOML 的路径 |
| `base` | 空 | 对比的 base ref；空则用 preset 目标分支 / `origin/HEAD` |
| `branch` | `HEAD` | 要检查的分支/ref |
| `strict` | `"false"` | `"true"` 时 WARN/UNKNOWN 也让 step 失败 |
| `title` | 空 | 拟用 PR 标题，如上例传 `github.event.pull_request.title` |
| `body-file` | 空 | PR 正文文件路径（需先在 workflow 里把正文写成文件） |
| `base-max-age-days` | `"7"` | base ref 过期阈值（天） |
| `python-version` | `"3.12"` | setup-python 的版本 |

outputs：`result`（`PASS` / `WARN` / `FAIL`）、`exit-code`
（0 无 FAIL、1 有 FAIL、2 用法错误）、`summary`（Markdown 报告，
同时写入 job summary）。

### 安全规则（不可谈判）

- **只用 `pull_request` 触发，绝不 `pull_request_target` +
  PR head checkout。** 后者把带写权限的 secrets 交给不可信代码，
  是经典的供应链事故形态。pawlish 只读、不需要那种权限。
- **`permissions: contents: read` 足够。** 它不评论、不推送、
  不需要 token，不要给它更多权限。
- **按完整 commit SHA pin，不要按 tag。** tag 可以被移动，你跑的
  代码不该在不知情时变掉。
- **输入只经 env 传给 CLI，绝不 shell 插值。** PR 标题/正文是
  不可信输入；action 内部已按此实现，你在 workflow 里传
  `title:` 时也不要自己拼 shell 命令。
- **checkout 用 `fetch-depth: 0`。** behind / conflicts 检查需要
  base 的历史，浅克隆会让 merge-base 找不到。

先用 `strict: "false"` 跑一段时间看报告质量，误报清零后再考虑
开 strict 或把 check 设为 required status check。

## pre-commit hook

用 [pre-commit](https://pre-commit.com/) 框架时，在
`.pre-commit-config.yaml` 里加：

```yaml
repos:
  - repo: https://github.com/Ade-hale/pawlish
    rev: <full-commit-sha>
    hooks:
      - id: pawlish
        args: [--preset, spring-ai]   # 可选，按目标仓库选
```

hook 定义在仓库根目录 `.pre-commit-hooks.yaml`：入口
`pawlish check`，不传文件名、总是运行，默认 **pre-push** 阶段
——commit 类检查（DCO、签名、标题语法）需要已有提交，pre-commit
阶段跑只会看到未提交文件。确实想提前跑可以改
`stages: [pre-commit]`，但 worktree 检查会 WARN 未提交文件，
属预期。

`rev` 同样建议 pin 完整 SHA。args 里可以加任何 `check` 参数，
如 `--strict`、`--base origin/dev`。

## Agent / SKILL 接入

仓库根目录 [`SKILL.md`](../SKILL.md) 是给 coding agent 的技能
文件：开 PR 前跑 check → 按 FAIL/WARN/UNKNOWN 处理 →
`record` 真实测试 → 粘贴新鲜 proof。接入方式取决于你的 agent
框架，常见两种：

- **技能目录型框架**：把整个 pawlish 仓库（或至少 `SKILL.md` +
  `references/`）放进框架的 skills 目录，agent 按 description
  里的触发条件自动加载。
- **规则文件型框架**：把 `SKILL.md` 的 Workflow 与 Hard rules
  两节并入项目的 agent 规则文件（如 `AGENTS.md`），并确保
  `pawlish` 命令在 agent 环境里可用（`pip install .`，或
  `PYTHONPATH=<pawlish>/src python3 -m pawlish`）。

agent 工作流约定（SKILL.md 已写明，接入时不要删减）：

1. check 用 `--json`，按 status 分流：FAIL 修完再开 PR；WARN
   读完判断；UNKNOWN 补输入重跑，绝不报成通过。
2. FAIL 的 `fix:` 若涉及改写历史（amend/rebase），先经人同意。
3. proof 只贴 record 出来的新鲜记录；HEAD 动过就重新 record。
4. 硬边界：不编造 proof、不凭本地检查声称 GitHub Verified、
   不把 secrets 检查命中的真实密钥贴到任何地方、尊重目标仓库
   的 AI 披露政策（该披露的如实披露，禁止 AI sign-off 的仓库
   不要替人加 `Signed-off-by`）。
5. 绿灯只代表分支状态和 proof 没问题，不代表代码质量过关，
   不要把 pawlish 结果当 code review 结论汇报。

检查项逐条说明见 [`../references/checks.md`](../references/checks.md)。

## 其他 CI 平台（示例）

pawlish 本质是一条命令，任何能跑 Python ≥ 3.10 + git 的 CI 都
能接。以下 GitLab CI 片段为示例（未经官方验证，按你的环境
调整）：

```yaml
# .gitlab-ci.yml（示例）
pawlish:
  image: python:3.12
  variables:
    GIT_DEPTH: "0"        # 需要完整历史做 merge-base
  before_script:
    - pip install "git+https://github.com/Ade-hale/pawlish@<full-commit-sha>"
  script:
    - pawlish check --preset generic --base "origin/$CI_MERGE_REQUEST_TARGET_BRANCH_NAME" --markdown
```

要点与 GitHub Action 相同：完整克隆深度、只读权限、pin SHA、
标题/正文等不可信输入不要拼进 shell。退出码 1 即有 FAIL，
CI 直接据此判红；想连 WARN 一起卡加 `--strict`。

## 本地 git hook（手动示例）

不想装 pre-commit 框架时，手写一个 pre-push hook。把下面存为
`.git/hooks/pre-push` 并 `chmod +x`：

```bash
#!/bin/sh
# push 前验货；有 FAIL 拦下 push
exec pawlish check --preset generic --base origin/main
```

按目标仓库换 `--preset` 和 `--base`。退出码非 0 时 git 会中止
push；紧急情况 `git push --no-verify` 可绕过——绕过前想清楚
拦下的是什么。

## MCP server（Claude Code、Codex、Cursor、Copilot 等）

`pawlish mcp` 以零依赖 stdio JSON-RPC 提供引擎。工具：
`pawlish_check`、`pawlish_presets`、`pawlish_proof`，全部只读。
`record` 故意不做成工具：它要执行命令，应该留在 agent 自己的
shell 里、让人看得见。

```json
{"mcpServers": {"pawlish": {"command": "pawlish", "args": ["mcp"]}}}
```

这是多数 host 接受的 `.mcp.json` 形态；Codex 在
`~/.codex/config.toml` 里用 `[mcp_servers.pawlish]`，command/args
相同。FAIL 是正常的工具结果、不是工具错误——agent 读完去修分支。

## Agent 规则文件（复制进你的仓库）

模板在 [`../examples/agents/`](../examples/agents/)，每个主流
agent 一份，工作流契约相同：

| Agent | 模板 | 装到 |
|---|---|---|
| Codex / Cursor / Copilot / Windsurf / Cline / Roo（AGENTS.md） | `AGENTS-pawlish.md` | `AGENTS.md`（合并进你的） |
| Cursor | `cursor-pawlish.mdc` | `.cursor/rules/pawlish.mdc` |
| GitHub Copilot | `copilot-instructions.md` | `.github/muse-instructions.md` |
| Windsurf / Devin | `windsurf-pawlish.md` | `.windsurf/rules/pawlish.md` |
| Cline / Roo Code | `cline-pawlish.md` | `.clinerules/pawlish.md` 或 `.roo/rules/pawlish.md` |
| Claude Code | 本仓库即插件 | `/plugin marketplace add Ade-hale/pawlish` 后 `/plugin install pawlish@pawlish` |

支持 skill 目录的 agent（Claude Code、Codex、Cursor、Copilot）
也可直接加载 [`../SKILL.md`](../SKILL.md)；`skills/pawlish/`
下是同一 skill 的插件布局。

## 更多 CI 示例

可直接复制，全部 pin SHA + 全深度克隆：
[GitLab CI](../examples/gitlab-ci.yml) ·
[Bitbucket Pipelines](../examples/bitbucket-pipelines.yml) ·
[Azure Pipelines](../examples/azure-pipelines.yml) ·
[Gitea/Forgejo Actions](../examples/forgejo-pawlish.yml)。
机器输出格式：`--json`、`--sarif`（SARIF 2.1.0，供 code
scanning 摄入）、`--annotations`（GitHub/Gitea/Forgejo workflow
commands）。所有平台都以退出码为门。

## Docker

```bash
docker build -t pawlish https://github.com/Ade-hale/pawlish.git
docker run --rm -v "$PWD:/repo" pawlish check --preset generic
```
