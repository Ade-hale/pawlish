<p align="center">
  <img src="assets/banner.svg" alt="Pawlish · 一把过 — 在 bot 当众打回你之前，先让爪子挠一遍" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Ade-hale/pawlish/actions/workflows/test.yml"><img src="https://github.com/Ade-hale/pawlish/actions/workflows/test.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-%E2%89%A53.10-blue" alt="Python ≥ 3.10">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License: MIT">
  <img src="https://img.shields.io/badge/dependencies-zero-brightgreen" alt="零依赖">
</p>

<p align="center">中文 · <a href="README.md">English</a></p>

**Pawlish** = Paw + polish，中文名「一把过」。它是本地、确定性的 PR
分支预检工具，外加一个把测试证据绑定到具体 commit 的 proof 记录器。
外部贡献者很少因为代码本身被打回，被打回的是周边事项：缺
`Signed-off-by`、仓库要求 Verified 但提交没签名、分支落后 main、合并
冲突、diff 里漏了 token、PR 正文没链 issue 或没测试证明——或者证明是
三个 commit 之前跑的。维护者侧的 bot 在你开 PR 之后当众抓这些；
Pawlish 在开之前、你的机器上先挠一遍——挠干净了，PR 一把过。

进门之前先验货：每家仓库都有自己的门规，Pawlish 在你敲门之前把规矩
读完，而不是等 bot 把你打回了再读。不用装 CI、不用 token、不用 LLM、
默认不联网。它只报告事实并给出可复制的修复命令；绝不提交、rebase、
推送或改写历史。

> 📌 状态：v0.1.0，本地优先。GitHub Action 已上架
> [Marketplace（Pawlish PR Check）](https://github.com/marketplace/actions/pawlish-pr-check)；
> CLI 尚未发布到 PyPI。
> Pawlish 同时参加 QwenPaw × 魔搭 AgentHub 联合共创赛道，
> Agent Card 名同为「Pawlish · 一把过」。

<p align="center">
  <img src="assets/terminal.svg" alt="pawlish check 真实输出：go preset 抓到被禁止的 AI trailer" width="92%">
  <br>
  <sub>真实输出（折行、节选）：<code>go</code> preset 抓到 Go 明令禁止的 AI
  co-author trailer——而 Kubernetes 恰恰要求填 AI 披露。每家门派，规矩相反。</sub>
</p>

### 为维护者省力，为提交者担责

越来越多的大型仓库在收紧提交规矩：禁止无人监督的自动提交、禁止把责任推给工具、低质量刷量直接封禁。维护者要的从来不是更多 PR，而是能看懂、能验证、有人负责的 PR。

Pawlish 在提交之前先做这件事：按目标仓库的门规逐项验货，测试证明绑定当前提交、过期明确标 stale，没验证的如实写明残余。过关之后才谈审查。维护者打开 PR 时，看到的是已经自检过、证据齐全、责任清楚的提交。

## ⚔️ 怎么工作

```mermaid
flowchart LR
    A["🌿 你的分支"] --> B{"🚪 pawlish check<br/>preset = 门规"}
    B -->|"✗ FAIL：给出修复命令"| A
    B -->|"✓ 通过 / ⚠ 提醒"| C["🧪 pawlish record<br/>跑真实测试，绑定 HEAD"]
    C --> D["📋 pawlish proof<br/>可粘贴的证明块"]
    D --> E["🎉 开 PR — 一把过"]
```

1. **🚪 验货（check）**——按目标仓库的 preset 做确定性分支状态 + 政策
   检查，每条问题附可复制的修复命令。
2. **🧪 记录（record）**——跑你的真实测试命令，输出尾部脱敏后绑定
   当前 HEAD SHA 存档。
3. **📋 证明（proof）**——生成可直接粘贴的 Markdown 证明块；HEAD
   变了，旧证明标 **STALE**，绝不悄悄复用。

## 📦 安装（目前从源码）

```bash
git clone https://github.com/Ade-hale/pawlish && cd pawlish
pip install .          # 或 PYTHONPATH=src python3 -m pawlish --help
```

Python ≥ 3.10，零运行时依赖。需要 `git`；`gh` 可选（仅 `--pr N` 用）。

## 🚀 用法

```bash
pawlish check                              # 通用 preset，不假设仓库政策
pawlish check --preset spring-ai           # 带仓库 preset
pawlish check --preset hikaricp --title "fix: preserve filename" \
               --body-file pr-body.md
pawlish record -- python3 -m unittest discover tests
pawlish proof                              # 生成可粘贴的 Markdown 证明
pawlish triage-ci --failure ":grpc-xds:test FooTest FAILED"  # CI 红是上游 flaky 还是改动相关
pawlish check --ci-failures-file failures.txt                # 同上，作为 check
pawlish check --preset openclaw --gate --body-file pr-body.md \
               --comment-file comment.md  # 硬关卡：声明绑定 head，证明对表/入口逐个真跑/基线对照/类型 shard 跑完/残余锚点/patch 覆盖
```

输出：终端（默认）、`--json`、`--markdown`、`--sarif`、`--annotations`。

### 🤖 GitHub Action

`action.yml` 是 composite action：只读、不用 token、绝不评论/推送/执行
PR 代码，Markdown 报告写入 job summary，并输出 `result`/`exit-code`/
`summary`。已上架 GitHub Marketplace：
[Pawlish PR Check](https://github.com/marketplace/actions/pawlish-pr-check)
（`uses: Ade-hale/pawlish@v0.1.0`）。消费方 workflow 示例见
[`examples/pawlish.yml`](examples/pawlish.yml)。安全规则不可谈判：
只用 `pull_request` 触发，**绝不** `pull_request_target` + PR head
checkout；`permissions: contents: read` 足够；按**完整 commit SHA**
pin，不要按 tag；输入（含 PR 标题）只经 env 传给 CLI、绝不 shell
插值，恶意标题无法注入命令；checkout 需 `fetch-depth: 0`。

### 🧠 Agent skill

[`SKILL.md`](SKILL.md) 教 agent 开 PR 前跑 check → 处理 FAIL/WARN →
`record` 真实测试 → 粘贴新鲜 proof，且绝不编造 proof、绝不凭本地
检查声称 GitHub Verified。检查简表见
[`references/checks.md`](references/checks.md)。本仓库同时是
Claude Code 插件（`/plugin marketplace add Ade-hale/pawlish`）、
MCP server（`pawlish mcp`，工具 check/presets/proof），并在
[`examples/agents/`](examples/agents/) 提供
Cursor/Copilot/Windsurf/Cline/Roo 规则模板，详见接入指南。

### 🪝 pre-commit hook

```yaml
repos:
  - repo: https://github.com/Ade-hale/pawlish
    rev: <full-commit-sha>
    hooks:
      - id: pawlish
        args: [--preset, spring-ai]   # 可选
```

默认 `pre-push` 阶段运行（commit 类检查需要已有提交），可改 `stages:`。

📖 完整文档：[使用手册](docs/manual.zh-CN.md) · [接入指南](docs/integration.zh-CN.md)

🧩 分产品安装：[安装与调用对照](docs/products.zh-CN.md)

## ✅ 检查项

`worktree`（未提交文件）、`dco`、`verified`、`behind`（含 base 过期
提示）、`conflicts`（`git merge-tree`，不落 worktree）、`secrets`
（已提交/已暂存/未暂存/未跟踪全扫，测试路径降级 WARN）、`title`
（preset 语法：Conventional/`pkg:`/`gh-N:`/regex/free 等）、
`commit_message`（逐 commit 语法+trailer/merge/fixup，或合成最终
消息）、`template`（模板必填段）、`body_semantics`（checklist/
恰好一项/占位符/bot 命令/枚举）、`ai_disclosure`（带极性：强制
披露/禁 trailer/应披露/无要求）、`issue_link`（动词与模式）、
`target_branch`、`changelog`（段/标签/围栏块/碎片/changie/
changeset/bot 生成）、`companion`/`generated`/`path_rules`/
`license_header`、`command_coverage`（只核对 record、绝不执行
preset 命令）、`pr_size`/`media_evidence`/`breaking_change`、
`proof`（存在/通过/与 HEAD 一致）、`cla`（仅提醒，无法本地验证
签署）。每项分 `PASS/FAIL/WARN/UNKNOWN/SKIP`，UNKNOWN 绝不冒充 PASS。

## 🏯 Preset — 28 大门派，28 套门规

政策检查由 **preset 门控**：28 大门派、28 套门规，generic 不猜仓库
要不要 DCO/Verified。共 28 个内置 preset（`pawlish --list-presets`，
或 `pawlish presets --json`），均为头部标注一手来源与
`last_verified` 的 TOML；未核实的政策保持 `off` 并注明，绝不编造。
贡献新 preset 见
[`docs/preset-contributing.md`](docs/preset-contributing.md)。

| preset | 法律 | 标题语法 | AI 模式 | changelog | 目标分支 | last_verified |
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

schema v2 在原 `[checks]` 总闸之上加参数化 section（`[legal]
[title] [commits] [branch] [pr_body] [[fragments]] [[companion]]
[[generated]] [[commands]] [path_rules] [ai] [process]`），旧 preset
完全兼容；配置了 section 才激活对应检查。仓库规则是互斥的不是
叠加的（标题语法、AI 披露极性、法律类型、release note 形态各仓
不同），反极性是一等公民。完整参考见
[`docs/preset-schema.md`](docs/preset-schema.md)；内置
kubernetes/go/django preset 即为完整示例。

启发式检查默认 WARN；标签门禁需 `--labels`，没给报 UNKNOWN 不报
FAIL；GitHub Action 的 dogfood job 已在真实 PR 上验证（Ade-hale/pawlish#1，CI 矩阵与 dogfood 全绿）。

## 🧪 Proof 记录

`record` 捕获测试输出尾部（100 行/8KB）、脱敏（token 形态、
Authorization、URL 凭据、home 路径）、绑定 HEAD 存入
`.pawlish/records.jsonl`；`proof` 生成 Markdown，HEAD 变了标
**STALE**。交互终端先预览确认，非交互会明说。

⚠️ 脱敏是兜底**不是保证**，粘贴前务必自己看一遍。

## 🔢 退出码

`check`：0 无 FAIL（`--strict` 时 WARN/UNKNOWN 也为 1）、1 有 FAIL、
2 用法/环境错误。`record`：被记录命令自身的退出码。`proof`：0 已输出、
1 预览时取消、2 用法错误。

## ⚠️ 诚实边界

- **本地有签名 ≠ GitHub Verified**：SSH/GPG 签名头本地验不了时报 WARN
  不报 FAIL；GitHub 显示 Verified 取决于 key 是否上传账号且邮箱匹配。
- 密钥扫描是轻量模式集，流式逐行扫描、大 diff 内存有界（上限
  200 万行/512MB，触顶明确 WARN 绝不静默 PASS）；test/example/docs
  路径、占位值、无私钥本体的表头降级 WARN（仍报告、不静默），
  lockfile 与生成文件跳过并在结果中计数；已提交的二进制内容
  `git diff` 不输出故不扫，未跟踪文件按字节扫。深度扫描请用 gitleaks。
- base 新鲜度尽量 per-ref：FETCH_HEAD 只在那次 fetch 覆盖本分支
  （及 remote）时才算，否则用 remote-tracking ref 自身 reflog；仍是
  近似，过期结果标 provisional。
- 不做文档提取规矩、不做 AI review、不自动修复、不做红→绿双跑、
  暂不支持 GitLab。CLA 无法本地验证，仅提醒。
- **preset 命令永不执行**：`[[commands]]` 只与 record 记录核对，
  preset 是不可信的仓库输入；命令请自己用 `pawlish record` 记录。
- 启发式检查默认 WARN；平台状态（CLA/标签/审批）本地判不了的报
  UNKNOWN 或仅提醒，绝不冒充判定。

## 🛠️ 开发

```bash
python3 -m unittest discover tests -v
```

## 📄 License

MIT
