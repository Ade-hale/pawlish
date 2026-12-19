"""Best-effort redaction for recorded output. This is a safety net, not a
guarantee: always review proof output before pasting it anywhere public."""
import os
import re

_PATTERNS = [
    (re.compile(r"github_pat_[A-Za-z0-9_]{10,}"), "[REDACTED:github-token]"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{10,}"), "[REDACTED:github-token]"),
    (re.compile(r"sk-[A-Za-z0-9_-]{16,}"), "[REDACTED:api-key]"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "[REDACTED:aws-key-id]"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "[REDACTED:slack-token]"),
    (re.compile(r"(?i)(authorization\s*:\s*)(bearer|basic|token)\s+\S+"),
     r"\1\2 [REDACTED]"),
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{16,}"), r"\1 [REDACTED]"),
    # URL embedded credentials: scheme://user:pass@host
    (re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)[^/\s:@]+:[^/\s:@]+@"),
     r"\1[REDACTED]@"),
    (re.compile(r"(?i)\b(password|passwd|secret|api[_-]?key|access[_-]?token|"
                r"auth[_-]?token)\b(\s*[:=]\s*)['\"]?[^\s'\"]+"),
     r"\1\2[REDACTED]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
                re.S), "[REDACTED:private-key]"),
]


def redact(text: str) -> str:
    if not text:
        return text
    out = text
    for pat, repl in _PATTERNS:
        out = pat.sub(repl, out)
    home = os.path.expanduser("~")
    if home and home != "~":
        out = out.replace(home, "~")
    # Other users' home paths: /home/<name>/ and /Users/<name>/
    out = re.sub(r"/(home|Users)/[^/\s]+", r"/\1/[REDACTED]", out)
    return out
