---
trigger: model_decision
description: Run pawlish PR pre-flight checks before opening or updating a pull request
---

# Pawlish · 一把过

Before opening or updating a pull request, run pawlish against the
target repository's rules and fix what it reports:

```bash
pawlish check --preset <preset> --title "<PR title>" \
              --body-file <pr-body.md> --json
pawlish --list-presets   # 19 built in; generic if none matches
```

- `FAIL` — fix before opening the PR; each FAIL carries a fix.
  History rewrites (amend/rebase) need the human's go-ahead.
- `WARN` — read and judge; never silently ignore.
- `UNKNOWN` — supply the missing input and re-run; never report
  UNKNOWN as passed.
- Record real tests and paste only fresh proof:
  `pawlish record -- <test command>` then `pawlish proof`.
  If HEAD moved after recording, proof is STALE — re-record.
- Never fabricate proof, never claim GitHub Verified from a local
  check, never paste a real secret a check found, and respect the
  target repo's AI-disclosure policy.
- A green run means branch state and proof are in order, not that
  the code is good. Do not present it as a review verdict.
