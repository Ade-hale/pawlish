"""record/proof: capture a test command's result bound to HEAD, then emit
a paste-ready Markdown proof block. Output is redacted + truncated at
record time; review before pasting anywhere public."""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

from .gitutil import head_sha
from .redact import redact

MAX_TAIL_LINES = 100
MAX_TAIL_CHARS = 8000


def records_path(repo):
    return os.path.join(repo, ".pawlish", "records.jsonl")


def load_records(repo):
    path = records_path(repo)
    if not os.path.isfile(path):
        return []
    rows = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rows


def latest_record(repo):
    rows = load_records(repo)
    return rows[-1] if rows else None


def record(repo, command, label=None, kind="test", not_tested=None):
    """Run command, capture tail, redact, bind to HEAD. Returns (record, exit)."""
    if not command:
        raise ValueError("record needs a command: pawlish record -- <cmd>")
    head = head_sha(repo, "HEAD")
    start = time.time()
    from collections import deque
    tail_lines = deque(maxlen=MAX_TAIL_LINES)
    proc = subprocess.Popen(command, cwd=repo, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True,
                            errors="replace")
    assert proc.stdout is not None
    for line in proc.stdout:  # stream: never hold full output in memory
        tail_lines.append(line.rstrip("\n"))
    proc.wait()
    duration = time.time() - start
    tail = "\n".join(tail_lines)
    if len(tail) > MAX_TAIL_CHARS:
        tail = "...[truncated]...\n" + tail[-MAX_TAIL_CHARS:]
    if kind not in ("test", "negative_control"):
        raise ValueError("record kind must be test or negative_control")
    rec = {
        "command": redact(" ".join(command)),
        "label": label,
        "kind": kind,
        "not_tested": redact(not_tested) if not_tested else None,
        "exit_code": proc.returncode,
        "duration_s": round(duration, 2),
        "head": head,
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "output_tail": redact(tail),
    }
    path = records_path(repo)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec, proc.returncode


def render_proof(repo, branch="HEAD"):
    rows = load_records(repo)
    head = head_sha(repo, branch)
    if not rows:
        return ("## Proof of testing\n\n_No proof recorded yet. Run "
                "`pawlish record -- <test command>` first._\n")
    lines = ["## Proof of testing", ""]
    for rec in rows:
        stale = head is not None and rec.get("head") != head
        status = "PASS" if rec.get("exit_code") == 0 else \
            "FAIL (exit %s)" % rec.get("exit_code")
        lines.append("- **%s** `%s` — %s, %.2fs, at commit `%s`%s"
                     % (rec.get("label") or (
                         "negative control"
                         if rec.get("kind") == "negative_control" else "test"),
                        rec.get("command", ""),
                        status, rec.get("duration_s", 0),
                        (rec.get("head") or "unknown")[:7],
                        " ⚠️ **STALE: HEAD has moved since this was "
                        "recorded; re-run before relying on it**" if stale
                        else ""))
        tail = (rec.get("output_tail") or "").strip()
        if tail:
            lines += ["", "  <details><summary>output (tail, redacted)</summary>",
                      "", "  ```"]
            lines += ["  " + ln for ln in tail.splitlines()]
            lines += ["  ```", "  </details>", ""]
    declared = [r["not_tested"] for r in rows if r.get("not_tested")]
    if declared:
        lines += ["", "**What was not tested:** "
                  + "; ".join(dict.fromkeys(declared)), ""]
    else:
        lines += ["", "_Recorded with pawlish; output tail is redacted and "
                  "truncated. Not tested: <fill in what was not covered>._",
                  ""]
    return "\n".join(lines)


def emit_proof(repo, branch="HEAD", assume_yes=False, output=None,
               stdin=None, stderr=None):
    """Preview-confirm before emitting. Non-interactive: say so on stderr."""
    stdin = stdin or sys.stdin
    stderr = stderr or sys.stderr
    text = render_proof(repo, branch)
    interactive = bool(getattr(stdin, "isatty", lambda: False)())
    if interactive and not assume_yes:
        print("--- proof preview (review for anything sensitive) ---",
              file=stderr)
        print(text, file=stderr)
        print("Emit this proof? [y/N] ", end="", file=stderr, flush=True)
        answer = stdin.readline().strip().lower()
        if answer not in ("y", "yes"):
            print("aborted; nothing emitted", file=stderr)
            return None
    elif not interactive and not assume_yes:
        print("note: non-interactive session, preview confirmation skipped; "
              "review the proof before pasting it anywhere public",
              file=stderr)
    if output:
        with open(output, "w", encoding="utf-8") as fh:
            fh.write(text)
    return text
