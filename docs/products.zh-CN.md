# Pawlish 分产品安装与调用对照

中文 · [English](products.md) · 使用手册：[中文](manual.zh-CN.md) /
[English](manual.md) · 接入指南：[中文](integration.zh-CN.md) /
[English](integration.md)

不同产品装法和触发方式不一样，别混用。本文逐个产品写清：怎么装、
怎么调用、什么时候触发、配置改哪里、怎么停用。

先说清三件现状（2026-12-19）：

- **PyPI 尚未发布**，命令行现阶段从源码安装；`uvx pawlish` /
  `pipx install pawlish` 现在还用不了。
- **QwenPaw Agent Card 尚未发布**，卡片草稿在本地，参赛中；
  现在不能从魔搭 AgentHub 拉取。
- **Docker 没有公开镜像**，仓库里有 `Dockerfile`，需自己构建。

共同底线：pawlish 只读——不评论、不推送、不执行被检查分支的
代码、不需要 token。手动运行，或在你授权接入后于 PR / push /
agent 工作流节点自动运行；没有守护进程，没接入的仓库不会被扫。

## 总对照表

| 产品 | 安装方式 | 调用 / 触发 | 配置文件 | 权限边界 |
|---|---|---|---|---|
| 命令行 CLI | 源码 `pip install .` | 手动敲命令 | 命令参数 / 自定义 preset TOML | 本地只读 |
| Claude Code | 插件 marketplace 一条命令 | agent 开 PR 前按 skill 自动 | 插件自带 skill + `.mcp.json` | 只读工具；record 留在 shell |
| Codex | 复制 `AGENTS.md` 模板 + 可选 MCP 配置 | agent 开 PR 前按规则自动 | `AGENTS.md`、`~/.codex/config.toml` | 同上 |
| Cursor | 复制 `.mdc` 规则 + 可选 MCP | agent 判断相关时加载规则 | `.cursor/rules/pawlish.mdc` | 同上 |
| GitHub Copilot | 复制 instructions + 可选 MCP | agent 开 PR 前按规则自动 | `.github/muse-instructions.md` | 同上 |
| Windsurf | 复制规则文件 | model_decision 触发 | `.windsurf/rules/pawlish.md` | 同上 |
| Cline / Roo Code | 复制规则文件 | agent 开 PR 前按规则自动 | `.clinerules/pawlish.md` 或 `.roo/rules/pawlish.md` | 同上 |
| QwenPaw | 尚未发布（参赛卡片草稿） | 发布后由 Agent Card 工作流触发 | Agent Card（AGENTS/SOUL） | 先验货后审查；对外动作先给人看 |
| DSH | 无专用包；用 CLI / 通用 skill | 手动或 agent 按 skill | 视宿主的 skill 目录而定 | 只读 |
| 通用 MCP host | 配置里加 `pawlish mcp` | agent 调工具时 | host 的 MCP 配置（如 `.mcp.json`） | 工具全只读，无 record |
| GitHub Actions | [Marketplace：Pawlish PR Check](https://github.com/marketplace/actions/pawlish-pr-check)，或复制 workflow 示例 | PR 打开 / 更新自动 | `.github/workflows/pawlish.yml` | `contents: read`，只用 `pull_request` |
| GitLab CI | 复制 CI 示例片段 | MR pipeline 自动 | `.gitlab-ci.yml` | 只读；pin SHA |
| Bitbucket | 复制 pipelines 示例 | PR pipeline 自动 | `bitbucket-pipelines.yml` | 只读；pin SHA |
| Azure DevOps | 复制 pipeline 示例 | PR pipeline 自动 | `azure-pipelines.yml` | 只读；pin SHA |
| Gitea / Forgejo | 复制 workflow 示例 | PR 打开 / 更新自动 | `.forgejo/workflows/` 或 `.gitea/workflows/` | 只读；annotations 输出 |
| pre-commit | `.pre-commit-config.yaml` 加 hook | `git push` 前自动（pre-push） | `.pre-commit-config.yaml` | 本地只读，不提交不推送 |
| Docker | 本地构建镜像 | 手动 `docker run` | 挂载仓库目录 | 容器内只读检查 |

## 逐个产品

### 命令行 CLI

安装（源码，Python ≥ 3.10 + git）：

```bash
git clone https://github.com/Ade-hale/pawlish
cd pawlish
pip install .
pawlish --list-presets
```

不安装也能跑：`PYTHONPATH=src python3 -m pawlish --help`。

调用（手动）：

```bash
pawlish check --preset generic --title "<PR 标题>" --body-file pr-body.md
pawlish record -- <测试命令>
pawlish proof
```

配置改哪里：命令参数；自定义门规写成 preset TOML 后用
`--preset-file`，接入前先 `pawlish config validate <file>` 校验。
停用：`pip uninstall pawlish`。注意：PyPI 未发布，不要写
`pip install pawlish`，那装到的不是这个项目（或装不到）。

### Claude Code（插件）

安装（仓库本身就是 marketplace）：

```text
/plugin marketplace add Ade-hale/pawlish
/plugin install pawlish@pawlish
```

调用：插件带 skill（`skills/pawlish/SKILL.md`）和 MCP 配置
（`.mcp.json`，工具 `pawlish_check` / `pawlish_presets` /
`pawlish_proof`）。开 PR 前 agent 按 skill 自动先验货；你也可以
直接让它跑。`record` 不在 MCP 工具里，执行测试命令留在 agent
自己的 shell、看得见。

前提：`pawlish` 命令要在环境里可用（先按 CLI 一节装好），
MCP 配置里写的就是 `pawlish mcp`。

停用：在插件管理里卸载 pawlish 插件，并按需移除 marketplace。
注意：不要把插件的 skill 和根目录 `SKILL.md` 当两份改——仓库里
两份由测试保证一致，你只管用。

### Codex

安装：把 [`../examples/agents/AGENTS-pawlish.md`](../examples/agents/AGENTS-pawlish.md)
合并进你仓库的 `AGENTS.md`；`pawlish` 命令先按 CLI 一节装好。

可选 MCP：在 `~/.codex/config.toml` 加：

```toml
[mcp_servers.pawlish]
command = "pawlish"
args = ["mcp"]
```

调用：agent 开 PR 前按 `AGENTS.md` 约定自动跑 check；
触发时机是工作流约定，不是系统级拦截——agent 没遵守时不会
有人拦它，硬拦截靠 CI 或 pre-push hook。

停用：删掉 `AGENTS.md` 里合并进去的那节，以及 config.toml 里的
`[mcp_servers.pawlish]` 段。

### Cursor

安装：复制 [`../examples/agents/cursor-pawlish.mdc`](../examples/agents/cursor-pawlish.mdc)
到你仓库 `.cursor/rules/pawlish.mdc`。模板 frontmatter 是
`alwaysApply: false`，靠 description 让 agent 在开 PR 场景加载；
想每次都带上就改 `alwaysApply: true`（更占上下文）。

可选 MCP：`.mcp.json` 形态见「通用 MCP host」一节。

调用：agent 开 PR 前按规则自动；停用：删 `.cursor/rules/pawlish.mdc`
（和 MCP 配置段）。

### GitHub Copilot

安装：复制 [`../examples/agents/copilot-instructions.md`](../examples/agents/copilot-instructions.md)
到 `.github/muse-instructions.md`（已有文件就合并，不要覆盖
团队原有指令）。

可选 MCP：按 Copilot 的 MCP 配置加 `pawlish mcp`，形态同
`.mcp.json`。

调用：agent 开 PR 前按 instructions 自动。停用：删合并进去的那节
（和 MCP 配置段）。

### Windsurf

安装：复制 [`../examples/agents/windsurf-pawlish.md`](../examples/agents/windsurf-pawlish.md)
到 `.windsurf/rules/pawlish.md`。模板 trigger 是
`model_decision`，模型判断相关时加载。

调用：开 PR 场景自动加载后按规则跑。停用：删该规则文件。

### Cline / Roo Code

安装：复制 [`../examples/agents/cline-pawlish.md`](../examples/agents/cline-pawlish.md)
到 `.clinerules/pawlish.md`（Cline）或 `.roo/rules/pawlish.md`
（Roo Code）。

调用：agent 开 PR 前按规则自动。停用：删对应规则文件。

以上规则文件型产品（Codex/Cursor/Copilot/Windsurf/Cline/Roo）
工作流契约相同：check 用 `--json` 按 FAIL/WARN/UNKNOWN 分流，
proof 只贴新鲜记录，改写历史先经人同意。区别只在文件放哪、
怎么触发加载，别把 A 产品的路径写到 B 产品里。

### QwenPaw

状态：**参赛中，Agent Card 尚未发布**，现在没有可拉取的卡片，
不要按「已上架」写安装命令。卡片设计是两层：先确定性验货
（规矩问题机器判定），过关后 agent 读 diff 做影响/风险审查；
报告先给人看，不自动发 PR 评论。

发布后本节补：AgentHub 拉取方式、卡片名、调用入口。在那之前，
QwenPaw 里想用 pawlish，走 CLI 或 MCP（若宿主支持）。

### DSH

状态：**没有专用 DSH 插件包**。现阶段两种用法：

- 手动跑 CLI（见命令行一节）；
- 宿主支持 skill 目录时，把仓库根目录 `SKILL.md` +
  `references/` 放进 skill 目录，`pawlish` 命令装好即可；
  支持 MCP 时按「通用 MCP host」接。

不要把 Claude Code 插件命令用在 DSH 上，两边格式不同。

### 通用 MCP host

安装：先装 CLI，再在 host 的 MCP 配置里加（多数 host 接受
`.mcp.json` 形态）：

```json
{"mcpServers": {"pawlish": {"command": "pawlish", "args": ["mcp"]}}}
```

调用：agent 在工作流里调工具——`pawlish_check`（验货）、
`pawlish_presets`（列门规）、`pawlish_proof`（读证明状态），
全部只读。**没有 `record` 工具**，这是故意的：它要执行命令，
留在 agent shell 里让人看得见。FAIL 是正常工具结果不是工具
错误，agent 读完去修分支。

停用：删配置里的 pawlish 段。注意：MCP 只提供检查能力，
不保证 agent 一定会调用；要硬保证靠 CI / hook。

### GitHub Actions

安装：从 [GitHub Marketplace 上架页](https://github.com/marketplace/actions/pawlish-pr-check)
（`uses: Ade-hale/pawlish@v0.1.0`），或复制
[`../examples/pawlish.yml`](../examples/pawlish.yml)
到 `.github/workflows/pawlish.yml`，把 `<owner>` 换成
`Ade-hale`、`<full-commit-sha>` 换成完整 commit SHA（pin SHA
不 pin tag）。

调用：PR 打开/更新自动跑，报告进 job summary，outputs 有
`result` / `exit-code` / `summary`。配置改 workflow 里的
inputs（`preset`、`base`、`strict` 等，见接入指南）。

安全底线：只用 `pull_request` 触发，**绝不
`pull_request_target` + PR head checkout**；`permissions:
contents: read` 足够，不要给写权限；checkout 用
`fetch-depth: 0`。

停用：删 workflow 文件，或在 Actions 设置里禁用该 workflow。

### GitLab CI

安装：把 [`../examples/gitlab-ci.yml`](../examples/gitlab-ci.yml)
片段并入 `.gitlab-ci.yml`，`<full-commit-sha>` 换真实 SHA。

调用：merge request pipeline 自动跑；示例同时产出 SARIF
artifact。配置改片段里的 `--preset` / `--base`；`GIT_DEPTH: "0"`
不要删，merge-base 需要完整历史。

停用：删片段。注意示例未经官方验证，按你的 runner 环境调整；
标题等不可信输入不要拼进 shell。

### Bitbucket

安装：把 [`../examples/bitbucket-pipelines.yml`](../examples/bitbucket-pipelines.yml)
并入 `bitbucket-pipelines.yml`，换真实 SHA。

调用：PR pipeline 自动跑，`clone: depth: full` 不要改浅。
停用：删对应 step。

### Azure DevOps

安装：把 [`../examples/azure-pipelines.yml`](../examples/azure-pipelines.yml)
并入你的 pipeline YAML，换真实 SHA。

调用：PR pipeline 自动跑，退出码卡 job；Markdown 报告在日志里，
SARIF 需另配扩展摄入。`fetchDepth: 0` 不要删。
停用：删对应 steps。

### Gitea / Forgejo

安装：复制 [`../examples/forgejo-pawlish.yml`](../examples/forgejo-pawlish.yml)
到 `.forgejo/workflows/pawlish.yml`（Forgejo）或
`.gitea/workflows/pawlish.yml`（Gitea），换真实 SHA。

调用：PR 自动跑，`--annotations` 输出 workflow commands，
runner 会转成 PR 注解。注意这里没有现成的 pawlish composite
action 可引用，示例是装 CLI 后直接跑命令，别照 GitHub 的
`uses: Ade-hale/pawlish@...` 写。
停用：删 workflow 文件。

### pre-commit

安装：在 `.pre-commit-config.yaml` 加：

```yaml
repos:
  - repo: https://github.com/Ade-hale/pawlish
    rev: <full-commit-sha>
    hooks:
      - id: pawlish
        args: [--preset, spring-ai]   # 可选，按目标仓库选
```

调用：默认 **pre-push** 阶段，`git push` 前自动跑；commit 类
检查需要已有提交，所以不在 pre-commit 阶段。配置改 `args`
（可加 `--strict`、`--base origin/dev` 等 check 参数）；
`rev` pin 完整 SHA。

停用：删这段配置并 `pre-commit uninstall --hook-type pre-push`。
紧急绕过 `git push --no-verify`，绕过前想清楚拦下的是什么。

### Docker

状态：没有公开镜像，自己构建：

```bash
git clone https://github.com/Ade-hale/pawlish
cd pawlish
docker build -t pawlish .
docker run --rm -v "$PWD:/repo" pawlish check --preset generic
```

镜像入口就是 `pawlish` 命令，工作目录 `/repo`，把要检查的
仓库挂进去。调用是手动的；想在 CI 里用，把镜像推到你自己的
registry 再引用，不要写不存在的公开镜像名。
停用：`docker rmi pawlish`。

## 选择指南

| 场景 | 用哪个 | 一句话 |
|---|---|---|
| 个人本地、偶尔查 | CLI | 装一次，敲命令 |
| 个人本地、每次 push 都查 | pre-commit（pre-push） | 本地硬拦截，不等 CI |
| 用 coding agent 开 PR | 对应产品的规则文件 / 插件 / MCP | agent 自查，FAIL 修完再开 |
| 团队仓库、所有 PR 把关 | GitHub Action 或对应 CI 示例 | 服务端自动，报告进 PR |
| 多个 agent 产品混用 | AGENTS.md + MCP | 一份约定 + 一套只读工具通吃 |
| 不想装 Python 环境 | Docker（自建镜像） | 挂载仓库跑 |
| QwenPaw 里用 | 等 Agent Card 发布；现在用 CLI/MCP | 参赛中，未上架 |

组合建议：agent 规则（开 PR 前自查）+ CI（服务端兜底）是
标准搭配；本地再加 pre-push 是三层。只装一层时优先 CI，
因为它不依赖任何人记得跑。
