# Pawlish 使用手册

中文 · [English](manual.md) · 接入指南：[中文](integration.zh-CN.md) /
[English](integration.md) · 分产品安装：[中文](products.zh-CN.md) /
[English](products.md)

Pawlish（一把过）是本地、确定性的 PR 分支预检工具，外加一个把测试
证据绑定到具体 commit 的 proof 记录器。它在你开 PR 之前、你的机器
上，按目标仓库的规矩先验一遍货：缺 `Signed-off-by`、分支落后
base、合并冲突、diff 里漏了 token、PR 正文没链 issue、测试证明是
三个 commit 之前跑的——这些会被维护者侧 bot 当众打回的问题，先在
本地抓出来，并给出可复制的修复命令。

它只报告事实：绝不提交、rebase、推送或改写历史；不用 token、
不用 LLM、默认不联网。

## 目录

- [快速开始](#快速开始)
- [触发方式与分产品安装调用](#触发方式与分产品安装调用)
- [核心概念](#核心概念)
- [命令详解](#命令详解)
- [典型工作流](#典型工作流)
- [preset 一览与选择](#preset-一览与选择)
- [自定义 preset 入门](#自定义-preset-入门)
- [配置治理](#配置治理)
- [常见问题](#常见问题)

## 快速开始

### 安装

目前从源码安装（尚未发布到 PyPI）。需要 Python ≥ 3.10 和 `git`；
`gh` 可选（仅 `--pr N` 用）。

```bash
git clone https://github.com/Ade-hale/pawlish && cd pawlish
pip install .          # 装好后命令是 pawlish
```

不想安装也可以从源码直接跑：

```bash
PYTHONPATH=<pawlish 仓库>/src python3 -m pawlish --help
```

零运行时依赖。

### 第一次 check

在你准备提 PR 的仓库、你的分支上：

```bash
pawlish check                              # generic preset，不假设仓库政策
pawlish check --preset spring-ai           # 目标仓库有内置 preset 时带上
```

输出长这样（真实输出节选）：

```text
pawlish: /path/to/repo (preset generic, base main, merge-base 32f2745)
[✓] worktree       working tree clean
[✓] behind         up to date with main (1 commit(s) ahead)
[✓] conflicts      branch merges cleanly into main (git merge-tree)
[✓] secrets        no known credential pattern in committed/staged/unstaged/untracked changes (...)
result: PASS (4 pass)
```

有问题时每条非 PASS 都附一行 `fix:`，是可复制的修复命令或补法
说明。修完重跑，直到没有 FAIL。

建议把 `.pawlish/` 加进你仓库的 `.gitignore`——proof 记录存在
那里，不该进版本库（不加的话 worktree 检查会提醒有未跟踪文件）。

## 触发方式与分产品安装调用

pawlish 有两种触发：**手动**（自己敲命令）和**授权后自动**
（装进 CI / hook / agent 后，在 PR、push、agent 工作流节点自动
跑）。没有守护进程；没接入的仓库不会被扫；评论、推送等对外
动作一律经人确认。不同产品装法和触发不一样，别混用——下表是
精简版，逐产品安装命令、卸载方式见
[分产品安装与调用对照](products.zh-CN.md)。

| 产品 | 安装方式 | 调用 / 触发 | 配置位置 |
|---|---|---|---|
| 命令行 CLI | 源码 `pip install .`（PyPI 未发布） | 手动敲命令 | 命令参数 / 自定义 preset TOML |
| Claude Code | 插件 marketplace 一条命令 | agent 开 PR 前按 skill 自动 | 插件自带 skill + `.mcp.json` |
| Codex | 复制 `AGENTS.md` 模板 + 可选 MCP | agent 开 PR 前按规则自动 | `AGENTS.md`、`~/.codex/config.toml` |
| Cursor | 复制 `.mdc` 规则 + 可选 MCP | agent 判断相关时加载 | `.cursor/rules/pawlish.mdc` |
| GitHub Copilot | 复制 instructions + 可选 MCP | agent 开 PR 前按规则自动 | `.github/muse-instructions.md` |
| Windsurf | 复制规则文件 | model_decision 触发 | `.windsurf/rules/pawlish.md` |
| Cline / Roo Code | 复制规则文件 | agent 开 PR 前按规则自动 | `.clinerules/pawlish.md` 或 `.roo/rules/pawlish.md` |
| QwenPaw | 尚未发布（参赛卡片草稿） | 发布后由 Agent Card 工作流触发 | Agent Card（AGENTS/SOUL） |
| DSH | 无专用包；用 CLI / 通用 skill | 手动或 agent 按 skill | 视宿主 skill 目录而定 |
| 通用 MCP host | 配置里加 `pawlish mcp` | agent 调工具时 | host 的 MCP 配置（如 `.mcp.json`） |
| GitHub Actions | [Marketplace：Pawlish PR Check](https://github.com/marketplace/actions/pawlish-pr-check)，或复制 workflow 示例 | PR 打开 / 更新自动 | `.github/workflows/pawlish.yml` |
| GitLab CI | 复制 CI 示例片段 | MR pipeline 自动 | `.gitlab-ci.yml` |
| Bitbucket | 复制 pipelines 示例 | PR pipeline 自动 | `bitbucket-pipelines.yml` |
| Azure DevOps | 复制 pipeline 示例 | PR pipeline 自动 | `azure-pipelines.yml` |
| Gitea / Forgejo | 复制 workflow 示例（装 CLI 跑命令） | PR 打开 / 更新自动 | `.forgejo/workflows/` 或 `.gitea/workflows/` |
| pre-commit | `.pre-commit-config.yaml` 加 hook | `git push` 前自动（pre-push） | `.pre-commit-config.yaml` |
| Docker | 本地构建镜像（无公开镜像） | 手动 `docker run` | 挂载仓库目录 |

> 易混点：规则文件型产品（Codex/Cursor/Copilot/Windsurf/
> Cline/Roo）契约相同但路径与加载方式不同，模板在
> `examples/agents/`，别把一家的文件塞进另一家目录；
> Gitea/Forgejo 没有可引用的 composite action，是装 CLI 跑
> 命令；MCP 工具全只读、故意不暴露 `record`（执行命令留在
> agent shell）；DSH 没有专用包，不能用 Claude Code 的插件
> 命令；pre-commit 默认在 pre-push 阶段跑，不是 commit 时。

主流适配面速览（细节见[接入指南](integration.zh-CN.md)与
[分产品对照](products.zh-CN.md)）：

- **AGENTS.md / CLAUDE.md**：仓库根目录放 agent 指令，
  Codex/Cursor/Copilot/Windsurf/Cline/Roo 读 `AGENTS.md`，
  Claude Code 读 `CLAUDE.md`；模板 `examples/agents/AGENTS-pawlish.md`。
- **Claude Code 插件**：仓库本身即 marketplace，
  `/plugin marketplace add Ade-hale/pawlish` 一条命令装，
  自带 skill 与 MCP 配置。
- **MCP server**：`pawlish mcp` 零依赖 stdio JSON-RPC，只读
  工具 `pawlish_check` / `pawlish_presets` / `pawlish_proof`。
- **CI 输出格式**：`--sarif`（SARIF 2.1.0，GitHub code
  scanning 等摄入）、`--annotations`（GitHub/Gitea/Forgejo
  workflow commands）。
- **Docker**：仓库有 `Dockerfile`，自己构建后挂载仓库目录
  只读检查；没有公开镜像。

现状如实标注（2026-12-19）：PyPI 尚未发布（`uvx`/`pipx`
还用不了）、QwenPaw Agent Card 尚未发布、Docker 无公开镜像。

## 核心概念

### 验货层：确定性检查，不是代码审查

Pawlish 查的是「规矩」：分支状态和仓库政策。判定全部是确定性的
——同样的输入永远同样的结论，可以复现。它不评价代码质量，不做
AI review；绿灯只说明分支状态和 proof 没问题。

### preset：每家仓库一套门规

仓库规则是互斥的，不是叠加的：有的仓库强制 Conventional Commits，
有的明令禁止；有的要求填 AI 披露，有的禁止 AI trailer；法律类型
有 CLA、DCO、Verified 签名等多种。preset 就是把一家仓库实际
执行的规矩写成一个 TOML 文件，政策检查由 preset 门控：

- 有内置 preset 的仓库用 `--preset <name>`；
- 没有的用 `generic`——它只做分支状态检查（worktree / behind /
  conflicts / secrets），绝不猜仓库要不要 DCO 或 Verified；
- 也可以用 `--preset-file <path.toml>` 加载自己的 preset
  （见下文「自定义 preset 入门」）。

每个内置 preset 头部标注一手来源与 `last_verified` 日期；没核实
的政策保持关闭并注明，绝不编造。

### 分级：PASS / FAIL / WARN / UNKNOWN / SKIP

| 状态 | 含义 | 你该做什么 |
|---|---|---|
| `PASS` | 这项没问题 | 不用管 |
| `FAIL` | 会被 bot / 维护者打回 | 开 PR 前修掉，`fix:` 行给了修法 |
| `WARN` | 启发式提醒，或本地只能部分判定 | 读一遍再判断，不要无视 |
| `UNKNOWN` | 本地判不了（没给标题/正文、标签门禁没给标签、平台状态等） | 补齐输入重跑；绝不当作通过 |
| `SKIP` | 不适用 | 不用管 |

启发式检查（companion / generated / test pairing 等）默认只 WARN
不 FAIL。总体结果取最重的一级：有 FAIL 总体就是 FAIL；只有
WARN/UNKNOWN 时总体是 WARN。

### proof：绑定 HEAD 的测试证据

`record` 跑你的真实测试命令，把退出码、耗时和输出尾部（脱敏、
截断）绑定当前 HEAD SHA 存进 `.pawlish/records.jsonl`。`proof`
把它生成可粘贴进 PR 正文的 Markdown 块。HEAD 变了（amend、
rebase、补 commit），旧记录自动标 **STALE**——证明不会被悄悄
复用到没测过的代码上。

## 命令详解

### `pawlish check`

按 preset 做分支状态 + 政策检查。

```bash
pawlish check --preset hikaricp --title "fix: preserve filename" \
               --body-file pr-body.md
```

| 参数 | 说明 |
|---|---|
| `--repo <path>` | 仓库路径，默认当前目录 |
| `--base <ref>` | 对比的 base ref；默认 preset 的目标分支，否则 `origin/HEAD`，再否则 `origin/main\|master\|dev` |
| `--branch <ref>` | 要检查的分支/ref，默认 `HEAD` |
| `--preset <name>` | 内置 preset 名（`pawlish --list-presets` 看全部） |
| `--preset-file <path.toml>` | 自定义 preset 文件 |
| `--title <text>` | 拟用的 PR 标题；给了才查标题语法（preset 没开标题检查时也查） |
| `--body-file <path>` | 拟用的 PR 正文文件；模板/正文语义/AI 披露/issue 链接等检查读它 |
| `--labels <a,b,c>` | PR 标签，逗号分隔；标签门禁的 release note、分支路由靠它判定，没给时相关项报 UNKNOWN 不报 FAIL |
| `--pr <N>` | 用 `gh` 读已有 PR 的标题/正文（可选，需装 `gh` 并登录；读不到报 UNKNOWN 并提示改用 `--body-file`） |
| `--base-max-age-days <天>` | 本地 base ref 超过这么多天没 fetch 就报过期，默认 7 |
| `--strict` | WARN/UNKNOWN 也让退出码为 1（CI 里想卡严一点时用） |
| `--json` | JSON 输出（结构见下） |
| `--markdown` | Markdown 表格输出，适合贴进 PR 评论或 CI summary |
| `--sarif` | SARIF 2.1.0 输出，GitHub code scanning 等摄入 |
| `--annotations` | GitHub/Gitea/Forgejo workflow-command 注解输出 |

`--json` / `--markdown` / `--sarif` / `--annotations` 四选一；
都不给是终端文本。

检查项随 preset 配置增减，常见的有：`worktree`（未提交文件）、
`dco`（逐 commit `Signed-off-by`）、`verified`（签名头）、
`behind`（落后 base / base 过期）、`conflicts`（`git merge-tree`
预演合并，不落 worktree）、`secrets`（已提交/暂存/未暂存/未跟踪
全扫）、`title` 与 `commit_message`（标题与逐 commit 语法、
trailer、merge/fixup）、`template`（模板必填段）、
`body_semantics`（checklist、恰好一项、占位符、bot 命令、枚举
字段）、`ai_disclosure`（带极性）、`issue_link`、
`target_branch`（目标分支与路由）、`changelog`（段/标签/围栏块/
碎片/changie/changeset/bot 生成等形态）、`companion` /
`generated` / `path_rules` / `license_header`、
`command_coverage`（只核对 record 记录，绝不执行 preset 命令）、
`pr_size` / `media_evidence` / `breaking_change`、`proof`
（存在/通过/与 HEAD 一致）、`homu_ignore` / `lockfile_scope`
（见下）、`cla`（仅提醒，本地验不了签署）。
逐项说明见 [`../references/checks.md`](../references/checks.md)。

两项作用域检查，都是 WARN only，永不 FAIL：

- `homu_ignore`（rust preset，`pr_body.homu_ignore`）：PR 正文会
  进 merge commit message，被
  `<!-- homu-ignore:start -->` … `<!-- homu-ignore:end -->`
  包住的部分不进永久 git 历史。标记必须是格式正确的 HTML
  注释、成对、不嵌套；写错、裸露在注释外、孤儿标记、空块都会
  WARN。LLM/AI 披露落在块外也 WARN——它会被抄进历史，不想留
  就包进块里。披露识别是正则启发式，措辞怪的可能漏检、引用的
  示例可能误报；代码围栏和行内代码里的标记不算。没给正文时是
  UNKNOWN，不算通过。
- `lockfile_scope`（react preset，
  `path_rules.lockfile_scope = "warn"`）：改动的 lockfile
  （`yarn.lock`、`package-lock.json`、`pnpm-lock.yaml`）新引入
  的包，或 `package.json` 里新增 `resolutions`/`overrides` 点名
  的包，若 base 时不在这份 lockfile 里、却在仓里另一份 lockfile
  里，多半是改错了作用域——改它对真身那份不起作用。WARN 会点名
  真正含这个包的 lockfile，把修复挪过去再重新生成。新包在任何
  base lockfile 里都没有、又没改 manifest 的，也 WARN，多半是
  手改条目。只查新引入的包，按包名精确匹配（`basic-ftp` 不会
  命中 `basic-ftp-extra`）；既有条目、新增/删除的 lockfile、
  只升版本的改动不在范围内。lockfile 解析不了时 WARN 标未验证，
  不静默放行；解不出 merge base 时是 UNKNOWN。

JSON 输出结构：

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

### 硬关卡：`pawlish check --gate`

提醒守不住最后一关：评审一轮轮挖的都是同类形态（证明低于规格、
残余没进正文、收窄依赖 patch 时静默丢覆盖、评论缺确切的
re-review 触发词）。硬关卡把这些变成 `.pawlish/gate.toml` 里的
结构化声明（本地文件，不提交），绑定当前 head——代码动了，
声明必须重签。

```bash
pawlish check --preset openclaw --gate \
  --body-file pr-body.md --comment-file comment.md
```

`.pawlish/gate.toml` 存在时也会自动跑；preset 设
`[gate] mode = "required"` 则强制跑。内置 preset 是
`mode = "opt-in"` 加各自规格（openclaw：built 包、旧版 state、
自然触发；memos：无证明规格），所以没有 gate 文件的 CI 不受
影响，`generic` 不假设任何规格。给了 `--comment-file` 就一定
查确切触发词。

声明格式见英文手册同节示例（head、[[residual]]、[proof] +
[[proof.entry]] 入口矩阵、[[proof.baseline]] 基线对照、
[[proof.typecheck]] 类型检查 shard、[[proof.scenario]]、
[review_reread]、[compat_decision]、[[waiver]]）。

检查项，除注明外都是 FAIL：

- `gate`：文件可解析、head 绑定一致、豁免形态合法。豁免理由
  至少 20 字、带未来 `expires` 日期；过期或理由太薄直接 FAIL。
  有效豁免把对应检查转 WARN 并把理由记在案，每次运行汇总残余
  与豁免清单，不许静默。head 绑定和豁免形态本身不可豁免。
- `proof_spec`：声明与 preset 规格逐项对表（package/trigger/
  endpoint、禁止的 state 来源如 hand-constructed），必备场景
  齐全，evidence 指向本 head 的新鲜 proof 记录或真实文件。
  规格没满可以作为 id 以 `proof` 开头的 [[residual]] 锚进正文
  公开携带（WARN）；把弱证明说成达标则 FAIL。
- `entry_matrix`：证明声明必须枚举改动触及代码的每个入口
  （`[[proof.entry]]` 入口名/预期行为/证明方式/证据）。preset
  可要求这一维度（`entries_required`，openclaw 已开）和/或定义
  必备入口词表（`proof_required_entries`）；评审点名的入口写进
  `proof.required_entries`。缺矩阵、缺必备入口、入口无证据都
  FAIL。**每个入口都要真正测试过**：method 必须是真跑类
  （`built-*`、`live-*`、`real-*`、`e2e-*`、`integration-*`），
  单测记录冒充 built 直接 FAIL，残余锚点不算测过——跑不了的
  入口只有带理由+过期的 `entry_matrix` 豁免能过（转 WARN，
  留痕）。入口有哪些随改动而定，generic 不硬编码入口名；机器
  查矩阵完整性，枚举本身作者签字。正文从不提某个入口则 WARN
  （文档承诺与入口表须对齐，`body_keywords` 可改匹配词）。
- `baseline_diff`：每个入口同一组输入的旧版对分支 diff
  （`[[proof.baseline]]` 入口/输入/旧行为/分支行为/判定/证据），
  与入口矩阵双向对齐——矩阵外的基线行、或矩阵入口缺基线行都
  FAIL。preset 可要求这一维度（`baseline_required`，openclaw
  已开）。行为变了却判定缺失或写 `unchanged` 直接 FAIL：按新
  预期写的测试在给自己的假设背书，抓不住旧行为回归（交互
  反引号 `$skill` 旧版展开、分支变字面，套件全绿）。
  `intended-change` 必须带评审能判断的理由；单测记录当证据
  FAIL。哪些输入重要随改动而定、作者签字，机器查完整性与
  一致性。正文从不提基线对照则 WARN。
- `typecheck_shards`：触碰文件所在的类型检查 shard 必须跑完
  （`[[proof.typecheck]]` shard/result/证据，可选 `covers`
  glob；声明了 covers 时每个改动的代码文件必须命中一个）。
  preset 可要求（`typecheck_required`，openclaw 已开）。
  `result` 不是 `pass` 直接 FAIL——shard 超时写成残余靠 CI
  不是类型检查，里面的 fixture 类型错误会漏到评审。超时就
  拆小跑完；真跑不了只有带理由+过期的豁免能过（WARN 留痕）。
- `residual_anchor`：每条残余必须出现在 PR 正文里
  （`<!-- pawlish:residual <id> -->` 锚点或 keywords 全命中）。
  有残余没正文 FAIL。
- `review_trigger`：评论草稿含 preset 的确切触发词原文。
  普通措辞触发不了机器人。
- `patch_narrowing`：修改或改名升级的 `patches/*.patch` 相对旧
  patch 不得丢覆盖 token（Unicode 属性转义、脚本/类名如
  Bopomofo），除非每个丢弃 token 都在正文点名并说明为何安全。
  把 patch 收窄到上游还缺的部分会继承上游遗漏，那是退步，
  不是简化。
- `mock_shape`（shadow，仅 WARN）：新增测试行里 mock factory
  体内出现分支/过滤/重推导判定，说明替身在重实现 production
  逻辑、测的是假货。启发式检查带 file:line 证据警告，一期
  永不 FAIL；fake 合法时写理由豁免。
- `review_reread` / `compat_decision`：preset 标记时查声明
  完整性。内容真伪作者签字，完整性机器查。兼容选项必须包含
  保留存量语义，不能只有新行为的几种口味，正文必须写明决策。

gate 汇总（残余、豁免、head）在 `gate` 检查详情里，`--json`
时在顶层 `gate` 键下。不贴进 PR 正文；正文带的是残余本身。
矩阵生成器与对抗轮是二期。

### `pawlish record`

跑一条真实命令并把结果记成 proof 记录。

```bash
pawlish record -- python3 -m unittest discover tests
pawlish record --label "unit tests" -- ./gradlew test
```

| 参数 | 说明 |
|---|---|
| `--repo <path>` | 仓库路径，默认当前目录 |
| `--label <text>` | 给这条记录起个名字，proof 里显示 |
| `-- <command...>` | 要跑的命令，原样执行；退出码就是 record 的退出码 |

记录内容：命令、退出码、耗时、HEAD SHA、输出尾部（100 行 /
8KB，脱敏：token 形态、Authorization、URL 凭据、home 路径）。
命令失败也会如实记录，proof 里显示 FAIL——不会替你美化。

### `pawlish proof`

把记录生成可粘贴的 Markdown 证明块。

```bash
pawlish proof                  # 交互终端先预览，确认后输出
pawlish proof --output proof.md
```

| 参数 | 说明 |
|---|---|
| `--repo <path>` | 仓库路径，默认当前目录 |
| `--branch <ref>` | 对照哪个 ref 的 HEAD 判断新鲜度，默认 `HEAD` |
| `--yes` | 跳过预览确认（脚本里用；粘贴前仍要自己看） |
| `--output <path>` | 写到文件而不是标准输出 |

生成形态（真实输出）：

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

最后一行留了「Not tested」空位：没覆盖到的老实写上。脱敏是兜底
不是保证，粘贴前务必自己看一遍。

### `pawlish --list-presets`

列出全部内置 preset（法律类型、标题语法、AI 模式、changelog
形态、目标分支、核实日期）。`pawlish presets` /
`pawlish list-presets` 等价；加 `--json` 输出 JSON。

### `pawlish config validate`

单独校验一份自定义 preset / 配置文件，不跑检查：

```bash
pawlish config validate my-preset.toml          # 人读报告
pawlish config validate my-preset.toml --json   # 机读报告
```

分级与退出码见[配置治理](#配置治理)。

### `pawlish mcp`

以 MCP server 形式运行（stdio JSON-RPC，零依赖），供主流
agent host 调用：

```bash
pawlish mcp
```

只读工具三个：`pawlish_check`（验货）、`pawlish_presets`
（列 preset）、`pawlish_proof`（生成证明块）。故意不暴露
`record`——执行命令应留在 agent 自己的 shell 里并经人确认。
host 配置示例（`.mcp.json`）：

```json
{"mcpServers": {"pawlish": {"command": "pawlish", "args": ["mcp"]}}}
```

### 退出码

| 命令 | 0 | 1 | 2 |
|---|---|---|---|
| `check` | 无 FAIL（`--strict` 时 WARN/UNKNOWN 也算 1） | 有 FAIL | 用法/环境错误（不是仓库、base 找不到、preset 坏等） |
| `record` | 被记录命令自身的退出码（原样透传） | 同左 | 没给命令、不是仓库 |
| `proof` | 已输出 | 预览时取消 | 用法错误 |
| `config validate` | 合法（可有警告） | 有错误 | 用法错误 |
| `mcp` | 正常退出（host 断开） | — | 用法错误 |

## 典型工作流

### 提 PR 前自查

```bash
git fetch origin
pawlish check --preset <目标仓库> --title "<拟用标题>" --body-file pr-body.md
# 按 fix: 行逐条修，修完重跑，直到无 FAIL
pawlish record -- <真实测试命令>
pawlish proof    # 贴进 PR 正文
```

标题和正文先写进文件再查——很多打回发生在正文里（模板段缺失、
checklist 没勾、AI 披露填错、release note 形态不对），不给
`--title`/`--body-file` 这些项只能报 UNKNOWN。

### 被 bot 打回后定位

bot 的评论通常只说「不符合规范」。把 PR 的标题/正文喂给 pawlish
本地复现：

```bash
pawlish check --preset <目标仓库> --pr <PR 号>     # 用 gh 读标题/正文
# 或手动存下正文：
pawlish check --preset <目标仓库> --body-file pr-body.md --labels <已有标签>
```

FAIL 项就是打回原因，`fix:` 行是修法。注意标签门禁类检查要带
`--labels`，否则只会报 UNKNOWN。

### record 证明并贴进 PR

在最终 HEAD 上 record，再 proof。顺序很重要：先把代码改完、
commit 完，再 record；record 之后又改代码，proof 就过期了。

### proof 过期处理

proof 标 STALE 或 `check` 里 `proof` 项 FAIL 时，不要改记录、
不要贴旧证明：在当前 HEAD 上重新 `pawlish record -- <测试命令>`
再 `pawlish proof`。测试跑不了就如实写进 PR 正文，列明没测什么。

## preset 一览与选择

共 28 个内置 preset（以 `pawlish --list-presets` 实际输出为准）：

| preset | 适用仓库 | 要点 |
|---|---|---|
| `generic` | 任何仓库 | 只做分支状态检查，不假设政策 |
| `angular` | Angular | Google CLA、严格 type(scope) 语法、scope 白名单 |
| `elasticsearch` | Elasticsearch | Elastic CLA、Java license header 按目录区分、changelog bot 生成 |
| `nextjs` | Next.js | 目标分支 canary、Verified 签名强制 |
| `cpython` | CPython | PSF CLA、`gh-N` 标题、NEWS 碎片 |
| `django` | Django | AI 披露恰好一项、`Fixed #ticket` 标题 |
| `go` | Go | Google CLA、包名前缀标题、禁止 AI trailer |
| `hikaricp` | HikariCP | 要求 Verified 签名、base 是 dev、无 DCO |
| `kubernetes` | Kubernetes | CNCF CLA、`/kind` + release-note 块、AI 披露 |
| `liquibase` | Liquibase | 政策多未核实，只做分支状态检查 |
| `node` | Node.js | 逐 commit DCO、子系统前缀标题 |
| `open-code-review` | OpenCodeReview | Alibaba CLA、Conventional Commits、AI 披露带工具/模型 |
| `memos` | Memos | web/Go 双解析器、依赖 patch、CodeRabbit |
| `openclaw` | OpenClaw | 重 proof 的评审 |
| `pytorch` | PyTorch | Foundation CLA、release-notes 标签 |
| `react` | React | Meta CLA、Summary + 测试说明、UI 改动要截图、lockfile 作用域 WARN |
| `rust` | Rust | 无 CLA/DCO、禁止 merge commit、homu-ignore 标记/披露 WARN |
| `spring-ai` | Spring AI | DCO sign-off |
| `spring-framework` | Spring Framework | DCO、祈使句标题 ≤55 字符 |
| `vue` | Vue core | Conventional Commits、changelog 由 commit 生成勿手写 |
| `druid` | Alibaba Druid | 阿里 CLA、bvt 测试、Java 8 |
| `grpc-java` | grpc-java | Google CLA（EasyCLA）、patch 覆盖率门 |
| `openai-java` | openai-java | 外部修复 PR 被政策关闭；生成代码禁手改，改走根因 issue |
| `requests` | psf/requests | AI 政策严格、须带回归测试、禁 LLM trailer |
| `terraform` | Terraform | HashiCorp CLA、changie change file 或 no-changelog-needed 标签、AI 标题标记 |
| `svelte` | Svelte | 版本变更须带 changeset（patch/minor/major frontmatter） |
| `kafka` | Apache Kafka | 标题 15-120 字符以 KAFKA-/MINOR/HOTFIX 开头，标题+正文即 squash commit，大改走 KIP |
| `rails` | Ruby on Rails | 功能/弃用在框架 CHANGELOG 顶部加条目并署作者名 |

选择原则：目标仓库在表里就用对应 preset；不在表里用 `generic`
兜底，并考虑给它写一个自定义 preset。`generic` 的边界是只查
分支状态——DCO、标题语法、AI 披露这些政策项它一概不猜，
绿灯不代表政策过关。

## 自定义 preset 入门

preset 是一个 TOML 文件。最小示例（要求 DCO + Conventional
Commits 标题）：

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

规矩：配置了哪个 section 就激活哪项检查；没核实的政策保持关闭
并注明，不要编造。完整字段参考见
[`preset-schema.md`](preset-schema.md)，贡献内置 preset 的流程见
[`preset-contributing.md`](preset-contributing.md)。

## 配置治理

### 触发方式

见[触发方式与分产品安装调用](#触发方式与分产品安装调用)：
手动 CLI，或授权接入后在 PR / push / agent 节点自动跑；
没有守护进程，对外动作经人确认。

### 哪些配置可以改

| 层 | 例子 | 校验 |
|---|---|---|
| 自由改 | preset 选择、自定义 preset 规矩、`--base`、`--strict`、输出格式（`--json` / `--markdown` / `--sarif` / `--annotations`）、labels/title/body 输入 | 坏值干净报错（exit 2） |
| 改了会提醒 | 把某检查设 `off`、节 `severity = "off"`、把 `secrets` 降为 `warn`、放宽阈值 | 允许，但 `config validate` 与 check 输出会警告，让放宽是自觉选择 |
| 锁定 | 见下 | 加载时拒绝并说明原因 |

### 锁定安全边界（不允许手动修改）

- preset 声明的命令**永不自动执行**；命令覆盖只读 proof 记录，
  真实运行用 `pawlish record` 记录。
- GitHub Action **只读**，必须跑在 `pull_request`，禁止
  `pull_request_target` + PR head checkout；没有开启评论/推送
  的 input。
- **密钥检出不得静默**：`checks.secrets` 只能 `required` 或
  `warn`，不能 `off`，作者豁免也不能豁免 secrets 检查。
- **proof 不得伪造**，过期必标 STALE，新鲜度检查不能关。

试图突破锁定边界的配置——无论怎么写（`execute_commands`、
`auto-execute`、把 `pull_request_target` 写成触发值等）——
加载时一律拒绝并说明原因。

### 校验自定义 preset

```bash
pawlish config validate my-preset.toml          # 人读报告
pawlish config validate my-preset.toml --json   # 机读报告
```

退出码：0 = 合法（可有警告），1 = 有错误，2 = 用法错误。
问题分级：**error**（加载拒绝：坏枚举/正则/类型、锁定边界）、
**warning**（能跑但放宽了什么：未知字段、关检查、secrets
降级）、**info**。示例：

```text
pawlish config validate bad.toml
[✗] error   checks.secrets crosses a locked safety boundary: ...
               fix: remove it; locked boundaries are not configurable
result: INVALID (1 error, 0 warning)
```

## 常见问题

**误报怎么办？**
先看分级：启发式项默认 WARN，判断后可以带着 WARN 开 PR。
secrets 检查对 test/example/docs 路径、占位值、无私钥本体的
表头降级 WARN（仍报告不静默），lockfile 与生成文件跳过并在
结果里计数。如果确属误报且是 FAIL，把场景（路径形态、命中
规则）报到仓库 issue；不要为了过检查去改真实代码形态。真密钥
命中时先移除、再轮换，不要把密钥贴进任何地方。

**UNKNOWN 是什么？**
本地判不了：没给标题/正文、标签门禁没给 `--labels`、CLA 签署
状态、审批状态这类平台信息。补齐输入重跑；平台状态类 UNKNOWN
只能去平台上确认。UNKNOWN 绝不等于通过。

**为什么不自动执行 preset 里的命令？**
preset 是仓库输入，等于不可信代码。`[[commands]]` 只与你的
record 记录核对（跑没跑、是否新鲜、是否通过），命令本身请你
自己用 `pawlish record -- <命令>` 跑。同理 pawlish 不执行被
检查分支的代码。

**本地签名为什么只报 WARN？**
本地能看到 commit 有 SSH/GPG 签名头，但验不了 GitHub 会不会
显示 Verified——那取决于 key 是否上传到账号、邮箱是否匹配。
所以签名头存在但本地不可验时报 WARN 并明说；完全无签名、仓库
又要求 Verified 时才 FAIL。不要凭本地检查声称 GitHub Verified。

**大分支 / 历史区间提示是什么意思？**
分支 ahead 超过 50 个 commit 时，behind 结果会附注结果包含上游
历史、建议缩小检查区间。拿历史区间（比如 `main~200..main`）
跑 check，DCO/标题类检查会把上游 commit 一起算，红一片不代表
你的 PR 有问题。等级不变，只是提醒口径。

**base 过期提示？**
本地 base ref 超过 `--base-max-age-days`（默认 7 天）没 fetch，
behind/conflicts 结论标 provisional。先 `git fetch origin` 再
重跑，别拿着过期 base 的绿灯开 PR。

**它会改我的仓库吗？**
不会。check 只读 git 状态和文件；record 只跑你给的命令并写
`.pawlish/records.jsonl`；proof 只生成文本。提交、rebase、推送
永远是你自己的决定。

接入 CI / pre-commit / Agent 见[接入指南](integration.zh-CN.md)，
分产品装法见[分产品安装与调用对照](products.zh-CN.md)。
