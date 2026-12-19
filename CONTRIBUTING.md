# Contributing to Pawlish · 一把过

Thanks for helping. pawlish is a small, deterministic tool; the bar is
simple: **no false FAILs**. A check that cries wolf gets disabled, and a
disabled check helps nobody.

## Ground rules

- **Deterministic and local.** No network, no token, no LLM in the check
  path. Facts in, verdicts out.
- **Heuristics default to WARN.** Only deterministic, policy-backed
  findings may FAIL. Platform state (labels, CLA signing, approvals) is
  reminded or reported UNKNOWN, never pretended to be verified.
- **Never execute preset commands.** `[[commands]]` are checked against
  proof records only. This is a security boundary, not a preference.
- **Zero runtime dependencies**, Python ≥ 3.10, standard library only.
- **Boundary tests.** Every new check ships with red/green fixtures and
  boundary cases: empty, blank, duplicate, mixed, truncated, renamed,
  conflicting combinations. Run the full suite before opening a PR:

  ```bash
  PYTHONPATH=src python3 -m unittest discover tests
  ```

- **Dogfood.** Run pawlish on your own branch and paste the proof:

  ```bash
  pawlish check
  pawlish record -- PYTHONPATH=src python3 -m unittest discover tests
  pawlish proof
  ```

## Contributing a preset

Presets are the highest-value contribution. Read
[docs/preset-contributing.md](docs/preset-contributing.md) first: every
field needs a primary source, unverified policy stays `off`, polarity
must be modeled correctly, and `last_verified` is required. The schema
is documented in [docs/preset-schema.md](docs/preset-schema.md).

## Reporting bugs

Include the preset, the exact command, the output (redact anything
secret), and what the repository's own bot or docs say the rule is. A
false FAIL report with a primary source is the most useful issue you can
file.
