# Contributing a preset

[中文摘要](#中文摘要) · Schema reference: [`preset-schema.md`](preset-schema.md)

A preset is one TOML file in `src/pawlish/preset_data/<repo>.toml`
describing what a repository **actually enforces** on pull requests.
Presets are the product's accumulated asset: every field must be
traceable to a first-hand source, and anything unverified stays off.

## Rules

1. **First-hand sources only.** Every enforced field cites the repo's
   own CONTRIBUTING, PR template, AI policy, CLA/DCO document, or bot
   workflow — link them in the preset header comment. Blog posts,
   memory, and "everyone knows" do not count.
2. **Unverified policy stays off.** If you could not verify a rule,
   leave the section out (or `severity = "off"`) and say so in
   `notes`. Never guess: a wrong FAIL costs more trust than a missing
   check. "Not found in the files checked" is not "does not exist" —
   write it that way.
3. **`last_verified` is required** and means "I re-read the sources
   above on this date", not "I edited the file".
4. **Polarity matters.** Some repos *forbid* AI trailers, DCO
   trailers, or Conventional Commits. Model the ban
   (`forbidden_trailer`, `forbidden_prefixes`), do not just omit the
   requirement.
5. **Heuristics are WARN.** Size, trivial-PR, test pairing and other
   inferred thresholds default to `warn`; deterministic bot-enforced
   rules may be `fail`. Label inferred thresholds as inferred in a
   comment.
6. **Say what cannot be expressed.** CLA signing status, label
   state, milestone assignment and maintainer queues are not locally
   verifiable. Note them in the header comment instead of pretending
   a check covers them.

## Checklist for a new preset

- [ ] Header comment: source links + what was verified + what was not
- [ ] `name`, `description`, `last_verified`, `notes`
- [ ] `[checks]` gate plus the v2 sections the repo actually enforces
      (legal, title/commits grammar, AI mode, body semantics,
      changelog form, companion/generated/license, target branch,
      process reminders)
- [ ] Loads cleanly: `pawlish check --preset <repo>` and
      `pawlish --list-presets` shows the row you expect
- [ ] Tests: load test + one red fixture (typical violation) + one
      green fixture (compliant sample must not FAIL) in
      `tests/test_presets_m5.py` style
- [ ] No false FAIL on the compliant sample; generic preset unchanged

## Re-verification

Policies drift (e.g. Spring moved from CLA to DCO). When you touch a
preset, re-read its sources and bump `last_verified`. If upstream
changed, update the fields and note the change in the commit message;
if a source disappeared, downgrade the affected fields to `off`
rather than keeping stale enforcement.

## 中文摘要

preset 是描述「这个仓库真正强制什么」的 TOML 文件，放在
`src/pawlish/preset_data/<repo>.toml`。每项强制字段必须能追溯到
一手来源（CONTRIBUTING/PR 模板/AI 政策/CLA-DCO 文档/bot workflow），
链接写在文件头注释里；未核实的政策保持 `off` 并在 `notes` 注明，
绝不编造——「所查文件未见」不等于「没有」。`last_verified` 必填，
含义是「这天重读过来源」。反极性要建模（禁 AI trailer、禁 CC
就写禁令，不要只省略要求）。启发式阈值默认 WARN 并标注推断。
本地验不了的（CLA 签署、标签、milestone）写进头注释明说，不假装
检查覆盖。新 preset 须带加载测试 + 红/绿各一 fixture，合规样本
不得 FAIL。
