# Pawlish · 一把过 — agent instructions

Deterministic PR branch pre-flight checks plus proof recording.
Python ≥ 3.10, zero runtime dependencies, src layout.

## Working in this repository

- Run the full suite before calling anything done:
  `PYTHONPATH=src python3 -m unittest discover tests`
- Heuristic checks report WARN, never FAIL. Platform state (CLA,
  labels, approvals) is reminded as WARN/UNKNOWN, never guessed.
- Never execute preset-declared commands or code from a checked
  branch. Command coverage only reads proof records.
- Preset policy must come from primary sources with `last_verified`
  recorded; unverified policy stays off and is marked, not invented
  (see `docs/preset-contributing.md`).
- `SKILL.md` and `skills/pawlish/SKILL.md` are the same skill in two
  layouts (root + plugin). Edit both; a test enforces they match.
  Same for `references/` and `skills/pawlish/references/`.
- Docs are bilingual: change `README.md`/`docs/*.md` and the
  `.zh-CN.md` counterpart together.
- Public actions (push, PR, release, publish) need the maintainer's
  explicit go-ahead, one step at a time.

## Using pawlish on a pull request

Before opening or updating a PR, follow `SKILL.md`: run
`pawlish check --json` with the target repository's preset, fix
FAIL, judge WARN, supply missing input for UNKNOWN, record real
tests with `pawlish record`, and paste only fresh `pawlish proof`
output. Never fabricate proof, never claim GitHub Verified from a
local check, never paste a real secret a check found.
