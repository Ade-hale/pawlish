# 反哺闭环：每个 PR 都教 Pawlish 一课

Pawlish 从真实 PR 里长，不靠猜。两条闭环：

## 1. 自家 PR（每次提交）

开/更新任何 PR 前用目标 preset 跑 `pawlish check`、记录真实测试、
贴新鲜 proof。评审或 CI 暴露 Pawlish 漏检/误判时，当天反哺：
一个 preset 字段、一个检查或一条回归测试，并在 preset 头部/测试
docstring 里注明教会它的 PR。

已反哺的教训（2026-12）：

| 教训 | 来源 | 反哺形式 |
|---|---|---|
| 模板四段、context check | openclaw #206542/#229990 | `openclaw` preset `required_sections` |
| tests 绿但 codecov/patch 红 | grpc-java #13232 | `test_line_ratio_min` 覆盖平衡 WARN |
| CI 红源于无关 flaky | grpc-java #13232 | `pawlish triage-ci` 范围归因 |
| 外部 PR 被政策关闭 | openai-java、pydantic、hono、zod | `[process] external_pr` 提醒 |
| 分钟级占坑、fork 认领 | openclaw 候选 | `[process] occupancy_recheck` 清单 |
| LLM trailer 禁令+担责 | psf/requests | `[ai] forbidden_trailer` 与 mode 正交 |
| Verified 只有网页/签名路线 | HikariCP #2443→#2445 | preset notes + `verified` 修复提示 |
| CLA 各仓不同 | grpc-java、druid | 新 preset 带 CLA 名称 |
| 「Please re-review」不触发机器人重审，ready/proof 标签会掉 | openclaw #205415/#206542 | `[process] review_trigger` 提醒（须发准确触发词） |
| 前端修完，同一 bug 在兄弟实现里还活着（Go snippet 解析器） | memos #6866 | `[process] sibling_implementations` 提醒 |
| 大范围重分类过了 issue 例子+规范语料，却破坏混合文字相邻/词内下划线；放宽匹配资格后又经三的规则破坏混合长度定界符匹配 | memos #6866（CodeRabbit 两次抓到） | `[process] negative_control_matrix` 提醒：负对照含混合长度组合，旧判定规则用原始资格 |
| 代码在外部包里，修复只能落成依赖 patch；维护者可能更想上游修完再 bump | memos #6866 | process reminders 按 diff 检出 `patches/*.patch` 提醒 |

## 2. 每日典型 PR 采样（方案，未建定时）

每天从各语言典型项目抽 3–5 个近期 PR（Java/Python/Go/TS），优先
带 bot 检查的已合并 PR 与写明原因的被拒 PR。每个只提取确定性、
可复用的信号：

1. **规则**——模板段落、trailer/DCO/CLA、标题语法、生成文件对、
   changelog 形式、AI 政策极性。
2. **失败模式**——bot/维护者实际打回了什么。
3. **编码**——先 preset 字段；字段表达不了才加新检查；必带回归
   fixture（红+绿）。
4. **核实**——引用一手来源（CONTRIBUTING/模板/workflow）并写
   `last_verified`；不凭单条 PR 评论编码政策。

护栏：只读采样、守限流、不把 PR 原文抄进 fixture、启发式检查
只 WARN、平台状态（CLA/标签/占坑）只提醒 WARN/UNKNOWN 不猜。
建定时任务须维护者明确点头；在此之前按需手动跑。

### 首轮样本（2026-12-22，只读，6 仓）

spring-ai #6899（triage 停滞，非模板失败）、grpc-java #13240
（负对照+未测声明+codecov）、openclaw #229998（四段+What was
not tested；bot 评审被维护者覆盖；skipped≠失败）、kubernetes
#145252（CLA 标签与 bot 矛盾；ok-to-test 门）、django #22331
（新贡献者 PR 限额；覆盖率仅警告）、requests #7304（自主 agent
量产 PR 被关）。已即时反哺：上表 requests/openclaw/grpc-java
preset。排队项已同日实现：proof 完整性字段
（`record --negative-control`、`--not-tested`、
`require_negative_control` / `require_not_tested_declaration`）、
覆盖率 warn/required 语义（`coverage_gate`：grpc-java required、
django warn）、PR 限额与 ok-to-test 流程提醒
（`new_contributor_pr_cap`、`ok_to_test_gate`、
`cla_label_may_conflict`，落在 django/kubernetes preset）、
citriage skipped 聚合（skipped/cancelled/等批准单独计数，
不算失败）。

### 第二轮样本（2026-12-23，只读，4 仓）

rust #168031（实验换 hasher：`@bors try @rust-timer queue` 跑
perf，回归须逐 benchmark 说明；模板 `homu-ignore` 标记让 LLM
披露不进合并历史）、go #84266（GitHub PR 导入 Gerrit、讨论在
那边，GitHub PR 关闭 = CL 已合并不是被拒）、node #68394（完整
CI 是 ci.nodejs.org 的 Jenkins、只有 collaborator/triager 能
启动；AIX flaky 在别的 PR 也挂；codecov patch 97.7% 照样
landed）、react #37191（stale bot：90 天标 stale、再 7 天关，
见 `shared_stale.yml`，任意评论保活；改根 lockfile 是 no-op，
真身在 compiler/yarn.lock）。同日反哺为 `[process]` 提醒
（只 WARN）：`perf_benchmark_trigger`（rust）、
`review_platform`（go）、`external_ci`（node）、
`stale_after_days`/`stale_close_days`（react），带类型校验与
红绿 fixture（`tests/test_sampling_20261223.py`）。排队的两项同日落地：
`homu-ignore` 披露标记检查（rust preset，`pr_body.homu_ignore`）
与 lockfile 作用域检查（react preset，`path_rules.lockfile_scope`；
yarn/package-lock/pnpm 精确包名匹配、只 WARN，
`tests/test_scope_checks.py`）。

### 第三轮样本（2026-12-24，只读，4 仓）

vue #16761（已合并 perf PR，带 benchmark 表；contributing.md
要求看 perf/size 影响与额外 bundle size，dev-only 代码放
`__DEV__` 分支）、angular #72234（已合并；`target: patch` /
`action: merge` 是 caretaker 平台状态，只观察不编码——但核
CONTRIBUTING 评审环 + `using-fixup-commits.md` 发现反馈以
`fixup!` 提交落地、合并脚本自动 squash，而 angular preset
此前把这类提交禁了）、pytorch #198391（25 个 PR 的 ghstack 里
的 `[no-ci]` 草稿；CONTRIBUTING：该前缀关 CI 且有 check job
拦无 CI 合并，栈须少于 10 个 PR）、cpython #164442（已合并
`[3.15] ... (GH-164257)` 回移植；模板定死回移植标题格式，尾号
是原 PR 号不是 issue 号）。同日反哺：`[process]` 提醒（只
WARN）`perf_size_evidence`（vue）、`fixup_commits`（angular，
另加 `forbid_fixup = false` 与 `fixup!` 内层标题校验；
`wip!`/`squash!` 仍报）、`ci_skip_title_prefix` +
`pr_stack_max`（pytorch，标题带前缀时提醒更强）、
`backport_title`（cpython），带类型校验与红绿 fixture
（`tests/test_sampling_20261224.py`）。无排队项。

### 自家 PR 重审轮（2026-12-24，openclaw #229990、memos #6866）

一天里自家 PR 的重审轮次，同日反哺为 opt-in 的 `[process]`
提醒（只 WARN；generic preset 保持沉默，一家的规矩不写成通用
硬规则）：`edited_review_reread`（阻塞原因只在机器人编辑过的
评审评论里，评论数/标签不变不等于没评审，silver/gold/diamond
rating 与 status 分开看）、`reuse_existing_parser`（自写
code-span 扫描漏 tilde fence 与三反引号 inline span；矩阵 =
fence 种类 × 反引号长度 × 未闭合 × 转义）、
`mock_keep_production_path`（测试替身重实现了 production
resolver，等于测假货；标注齐全不等于测到真路径）、
`proof_spec_table`（built 包 + 旧版 state 副本 + 已保存 job
自然触发，对源码 + 新建 store + 手动触发；残余写进正文不等于
证明达标）、`saved_data_compat_decision`（已保存 job 裸 token
意图不可恢复，提前框成维护者二选一并给 literal 标记法）。
新增 `memos` preset（共 24 个内置）承载双实现一侧：
`sibling_char_class_matrix`（Script 与 Script_Extensions 的
长音符、注音、迭代符号、半角假名，双端逐类对照）、
`patch_narrowing_coverage`（收窄依赖 patch 会继承上游遗漏，
对照旧 patch 覆盖面）、`conflict_resolution_route`（冲突分支
没有 Update branch 按钮：网页解冲突取 main 侧落 merge commit
再整文件覆盖；推全差异带不了 workflow 文件和二进制）、
`first_contributor_ci_approval`（workflow 等维护者批准时的
blocked 不是 CI 红）。类型校验与 fixture 在
`tests/test_lessons_20261224.py`。
