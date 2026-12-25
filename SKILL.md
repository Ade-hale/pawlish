---
name: pawlish
description: >-
  Deterministic PR branch pre-flight check plus proof recording, by
  Ade-hale: DCO Signed-off-by, Verified signature headers, behind-base,
  merge conflicts, leaked secrets, PR title/template/AI-disclosure,
  and test-proof freshness bound to HEAD, gated by per-repository
  presets. Use before opening or updating a pull request, before
  pushing a contribution branch, or when a maintainer bot bounced a PR
  for non-code reasons. 开 PR 前、推送贡献分支前、或 PR 被机器人因
  DCO/签名/proof 等非代码原因打回时使用。This is the branch-state +
  proof-freshness tool, not a code-review skill and not a
  CONTRIBUTING-rule extractor; Pawlish (一把过) is identified by its
  preset + record/proof workflow.
---

# Pawlish · 一把过 — polish it before the bot pounces

You are about to open or update a pull request. Run pawlish first,
fix what it reports, record real test proof, and only then open the
PR. pawlish is deterministic and local: no token, no LLM judgement,
no network by default. It never commits, rebases, or pushes — those
decisions stay with the human unless they explicitly asked you to.

## Workflow

1. **Check.** From the repo root, pick the preset for the target
   repository if one exists — 19 built in: `generic`, `kubernetes`,
   `rust`, `go`, `cpython`, `node`, `react`, `vue`, `django`,
   `pytorch`, `spring-framework`, `openclaw`, `spring-ai`,
   `hikaricp`, `liquibase`, `open-code-review`, `angular`,
   `nextjs`, `elasticsearch` (run
   `pawlish --list-presets` to confirm); otherwise `generic` (it
   assumes no policy rather than guessing).

   ```bash
   pawlish check --preset <preset> --title "<proposed PR title>" \
                  --body-file <pr-body.md> --json
   ```

   If `pawlish` is not installed, run it from a checkout:
   `PYTHONPATH=<pawlish>/src python3 -m pawlish check ...`

2. **Handle results by status** (see `references/checks.md`):
   - `FAIL` — fix it before opening the PR. Each FAIL carries a
     copyable fix command; explain what you are about to run if it
     rewrites commits (amend/rebase), and get the human's go-ahead
     for history rewrites.
   - `WARN` — read it, do not ignore it. Common ones: uncommitted
     files (commit-based checks do not cover them), stale local base
     ref (fetch and re-run), signature header that cannot be verified
     locally (local signature is **not** GitHub Verified — say so,
     never claim Verified), credential-shaped strings in test
     fixtures (confirm they are fake).
   - `UNKNOWN` — could not determine (no title/body supplied, merge
     undecidable). Supply the missing input and re-run; never report
     UNKNOWN as passed.
   - `SKIP` — not applicable; fine.
   Re-run `check` after fixing until no FAIL remains.

   Before pushing a re-review round, also run the hard gate when
   the preset carries a spec (openclaw, memos) or a gate file
   exists: `pawlish check --preset <preset> --gate --body-file
   <pr-body.md> --comment-file <comment.md> --json`. Declarations
   live in `.pawlish/gate.toml` bound to head (manual "Hard gate");
   fix FAIL, carry spec misses only as body-anchored residuals,
   enumerate every entry point reaching the change in
   `[[proof.entry]]` and really run each one (built/real
   environment; unit-test evidence and residual anchors do not
   count as tested), diff every entry against main / the old
   version on the same inputs in `[[proof.baseline]]` (changed
   behaviour needs an `intended-change` verdict with a reason;
   new-expectation tests cannot catch old-behaviour
   regressions), run the typecheck shard(s) covering touched
   files to pass in `[[proof.typecheck]]` (a timeout carried
   as residual FAILs; split the shard), waive only with a
   written reason and expiry,
   and report the
   residual/waiver summary to the human. `mock_shape` is shadow
   WARN only.

3. **Record proof.** Run the real test command through the recorder
   so evidence is bound to the exact HEAD:

   ```bash
   pawlish record -- <the actual test command>
   pawlish proof
   ```

4. **Paste proof honestly.** Put the `proof` Markdown block in the PR
   body. Review it first — redaction is a safety net, not a
   guarantee. If HEAD moves after recording (amend, rebase, fixup),
   the proof is **STALE**: re-record, do not paste stale proof.

## Hard rules

- **Never fabricate proof.** Do not write "tests pass" you did not
  run, do not edit recorded output, do not paste proof from another
  commit or branch. If tests could not run, say exactly that in the
  PR body and list what was not tested.
- **Never claim GitHub Verified** from a local check. Report what
  pawlish reported (signature header present / unverifiable / none).
- **Never paste a real secret** that the secrets check found, into
  the PR, chat, or anywhere. Remove it, tell the human to rotate it
  if it was ever real.
- Respect the target repo's AI policy: if the preset or template
  requires an AI-use disclosure, include an honest one. Do not add
  `Signed-off-by` on behalf of a human where the repo forbids AI
  sign-off; surface that to the human instead.
- A green pawlish run means branch state and proof are in order.
  It says nothing about code quality — do not present it as review.
