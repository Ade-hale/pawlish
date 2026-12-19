# Security policy

## Reporting a vulnerability

Please report security issues privately through GitHub's private
vulnerability reporting on this repository (Security tab → Report a
vulnerability) instead of opening a public issue. You should get an
acknowledgement within a few days.

## Scope

pawlish is a local, read-only checker. The security properties it
promises, and which reports are in scope for:

- It never executes code from the checked-out branch, preset
  `[[commands]]`, PR titles, or PR bodies.
- The GitHub Action passes untrusted input (title/body) through
  environment variables only, never shell interpolation, requests no
  write permission, and must be triggered on `pull_request`, never on
  `pull_request_target` with a PR-head checkout.
- Proof recording redacts token-shaped strings and truncates output;
  a redaction bypass that leaks a real secret into a proof block is a
  vulnerability.
- The secret scan is best-effort detection, not a guarantee; a missed
  pattern is a bug report, not necessarily a vulnerability.
