"""CI failure triage: is a red check our fault, or upstream flake?

Given failing test identifiers (from CI logs) and the files a branch
changed, decide per failure whether it lands inside the change scope.

Deterministic and evidence-first, in line with the rest of pawlish:
scope overlap is computed from paths, module names, package segments
and class/file stems — never guessed from vibes.  A failure with an
identifiable scope that shares nothing with the changed files is
reported as *unrelated* (likely upstream flaky: re-run, or note it on
the PR with the evidence).  A failure overlapping the change scope is
*related* (treat as a real failure).  Anything without an identifiable
scope is *unknown* — pawlish says so instead of guessing.

Heuristic by nature, so as a check it reports WARN/UNKNOWN, never FAIL
(see AGENTS.md).
"""

import os
import re

from .checks import Check

# Words that carry no scope information in test identifiers.
_STOP = {
    "test", "tests", "spec", "failed", "failure", "error", "task",
    "src", "main", "java", "kotlin", "scala", "python", "go", "js",
    "ts", "tsx", "jsx", "py", "rb", "rs", "c", "cpp", "h", "com",
    "org", "io", "net", "the", "and", "for", "with", "when", "then",
    "should", "expected", "true", "false", "null", "none",
}

_FLAKY_SIGNALS = re.compile(
    r"(?i)(network closed|connection (reset|refused|timed out)|"
    r"unavailable|timed? ?out|deadline exceeded|broken pipe|"
    r"address already in use|no space left|rate limit|"
    r"service unavailable|502|503|504|flaky)")

_PATH_RE = re.compile(r"[\w.\-]+(?:/[\w.\-]+)+")
_DOTTED_RE = re.compile(r"\b(?:[a-z_][\w]*\.){2,}[\w$]+")
_CLASS_RE = re.compile(r"\b[A-Z][A-Za-z0-9]*(?:Test|Tests|Spec|IT)\b")
_SKIPPED_RE = re.compile(
    r"(?i)(\bskipped\b|\bcancelled\b|\bcanceled\b|\bneutral\b|"
    r"action_required|awaiting approval|workflow.*approval|"
    r"checks? (?:were )?skipped|skipped checks?)")
_MODULE_RE = re.compile(r":([\w.\-]+)(?::[\w.\-]+)*")
_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_\-]{2,}")


def _segments(path):
    return [s for s in re.split(r"[/\\]", path) if s and s != "."]


def _stem(name):
    base = os.path.basename(name)
    return base.rsplit(".", 1)[0] if "." in base else base


def _norm(token):
    return re.sub(r"[^a-z0-9]", "", token.lower())


def changed_scope(changed_paths):
    """Scope fingerprints of the changed files.

    Returns dict with normalized path segments, file stems, directory
    segment sequences (for package matching) and top-level modules.
    """
    segments, stems, dir_seqs, modules = set(), set(), [], set()
    for path in changed_paths or []:
        segs = _segments(path)
        if not segs:
            continue
        modules.add(_norm(segs[0]))
        for seg in segs[:-1]:
            if _norm(seg) not in _STOP:
                segments.add(_norm(seg))
        stem = _norm(_stem(segs[-1]))
        if stem and stem not in _STOP:
            stems.add(stem)
        dir_seqs.append([_norm(s) for s in segs[:-1]])
    return {"segments": segments, "stems": stems,
            "dir_seqs": dir_seqs, "modules": modules,
            "paths": list(changed_paths or [])}


def failure_scope(line):
    """Identifiable scope tokens in one failure identifier line."""
    paths = _PATH_RE.findall(line)
    dotted = _DOTTED_RE.findall(line)
    classes = _CLASS_RE.findall(line)
    modules = [m for m in _MODULE_RE.findall(line)
               if _norm(m) not in _STOP]
    tokens = set()
    for path in paths:
        for seg in _segments(path):
            n = _norm(_stem(seg))
            if n and n not in _STOP:
                tokens.add(n)
    for name in dotted:
        for seg in name.split("."):
            n = _norm(seg)
            if n and n not in _STOP:
                tokens.add(n)
    for cls in classes:
        tokens.add(_norm(cls))
        tokens.add(_norm(re.sub(r"(Test|Tests|Spec|IT)$", "", cls)))
    for mod in modules:
        tokens.add(_norm(mod))
        for part in re.split(r"[-_]", mod):
            n = _norm(part)
            if n and n not in _STOP:
                tokens.add(n)
    return {"paths": paths, "dotted": dotted, "classes": classes,
            "modules": modules, "tokens": tokens}


def _package_overlap(dotted, scope):
    """Dotted package appears as a directory sequence in a changed file."""
    for name in dotted:
        parts = [_norm(p) for p in name.split(".")[:-1]]
        parts = [p for p in parts if p not in _STOP]
        if len(parts) < 2:
            continue
        for seq in scope["dir_seqs"]:
            joined = "/".join(seq)
            if "/".join(parts) in joined:
                return name
    return None


def triage_failure(line, scope):
    """Verdict for one failure line against the changed-file scope."""
    line = line.strip()
    if _SKIPPED_RE.search(line):
        # Sampling lesson (openclaw #229998): skipped/cancelled/
        # approval-gated checks are not failures; aggregate separately.
        return {"failure": line, "verdict": "skipped",
                "flaky_signal": False,
                "evidence": ["check state is skipped/cancelled/neutral "
                             "or awaiting approval, not a failure"],
                "suggestion": "do not chase it as a red check; if CI "
                              "must run, ask a maintainer to approve / "
                              "ok-to-test"}
    fs = failure_scope(line)
    flaky = bool(_FLAKY_SIGNALS.search(line))
    evidence = []
    if not scope["paths"]:
        return {"failure": line, "verdict": "unknown", "flaky_signal": flaky,
                "evidence": ["no changed files supplied; scope is empty"],
                "suggestion": "supply the branch diff (--base/--changed) "
                              "before judging this failure"}
    # Direct path overlap.
    for path in fs["paths"]:
        for changed in scope["paths"]:
            if path == changed or changed.endswith("/" + path) \
                    or path.endswith("/" + changed):
                evidence.append("failure path %s matches changed file %s"
                                % (path, changed))
                return _related(line, flaky, evidence)
    pkg = _package_overlap(fs["dotted"], scope)
    if pkg:
        evidence.append("failure package %s matches a changed directory"
                        % pkg)
        return _related(line, flaky, evidence)
    stem_hits = {t for t in fs["tokens"] for st in scope["stems"]
                 if t == st or (len(st) >= 4 and t.endswith(st))}
    if stem_hits:
        evidence.append("failure names changed file stem(s): %s"
                        % ", ".join(sorted(stem_hits)))
        return _related(line, flaky, evidence)
    # Only distinctive segments count: top-level modules and package
    # leaf directories.  Generic middle segments (org names like
    # "grpc" in io/grpc/rls) would flag every sibling module related.
    leaf = {seq[-1] for seq in scope["dir_seqs"] if seq}
    seg_hits = fs["tokens"] & leaf
    module_hits = fs["tokens"] & scope["modules"]
    identifiable = bool(fs["paths"] or fs["dotted"] or fs["classes"]
                        or fs["modules"])
    if seg_hits or module_hits:
        evidence.append("failure scope overlaps changed area(s): %s"
                        % ", ".join(sorted(seg_hits | module_hits)))
        return _related(line, flaky, evidence)
    if not identifiable:
        return {"failure": line, "verdict": "unknown",
                "flaky_signal": flaky,
                "evidence": ["no path, package, class or module "
                             "identifiable in the failure line"],
                "suggestion": "paste the failing test's full name or "
                              "log line; pawlish will not guess"}
    where = []
    if fs["modules"]:
        where.append("module %s" % ", ".join(fs["modules"]))
    if fs["dotted"]:
        where.append("package %s" % fs["dotted"][0])
    if fs["classes"]:
        where.append("class %s" % ", ".join(fs["classes"]))
    if fs["paths"]:
        where.append("path %s" % fs["paths"][0])
    evidence.append("failure scope (%s) shares no module, package, "
                    "directory or file stem with the %d changed file(s)"
                    % ("; ".join(where), len(scope["paths"])))
    if flaky:
        evidence.append("log line carries a flaky signal "
                        "(network/timeout/unavailable class)")
    return {"failure": line, "verdict": "unrelated",
            "flaky_signal": flaky, "evidence": evidence,
            "suggestion": "likely upstream flaky, not this change: "
                          "re-run the job; if it stays red, note the "
                          "evidence on the PR instead of changing code"}


def _related(line, flaky, evidence):
    return {"failure": line, "verdict": "related", "flaky_signal": flaky,
            "evidence": evidence,
            "suggestion": "inside the change scope: treat as a real "
                          "failure and fix it before asking for review"}


def triage_failures(lines, changed_paths):
    scope = changed_scope(changed_paths)
    rows = [triage_failure(ln, scope) for ln in lines if ln and ln.strip()]
    counts = {v: sum(1 for r in rows if r["verdict"] == v)
              for v in ("related", "unrelated", "unknown", "skipped")}
    return {"changed_files": scope["paths"], "failures": rows,
            "summary": counts}


def check_ci_triage(lines, changed_paths):
    """pawlish check integration: WARN/UNKNOWN only, never FAIL."""
    report = triage_failures(lines, changed_paths)
    counts = report["summary"]
    total = sum(counts.values())
    if total == 0:
        return Check("ci-triage", "UNKNOWN",
                     "no CI failure lines supplied",
                     "pass --ci-failures-file with failing test names")
    detail = ("%d CI item(s): %d related, %d unrelated, %d unknown, "
              "%d skipped (not failures)"
              % (total, counts["related"], counts["unrelated"],
                 counts["unknown"], counts.get("skipped", 0)))
    if counts["related"]:
        names = "; ".join(r["failure"][:80] for r in report["failures"]
                          if r["verdict"] == "related")
        return Check("ci-triage", "WARN", detail + " — related: " + names,
                     "fix related failures; unrelated ones are likely "
                     "upstream flaky (re-run / note evidence on the PR)")
    if counts.get("skipped") and not (
            counts["related"] or counts["unrelated"] or counts["unknown"]):
        return Check("ci-triage", "PASS",
                     detail + " — skipped checks are not failures")
    if counts["unknown"] and not counts["unrelated"]:
        return Check("ci-triage", "UNKNOWN", detail,
                     "failure lines lack identifiable scope; paste full "
                     "test names from the CI log")
    return Check("ci-triage", "PASS",
                 detail + " — none inside the change scope; likely "
                 "upstream flaky, re-run or note evidence on the PR")


def comment_draft(report):
    """PR comment draft for unrelated failures (evidence, not excuse)."""
    unrelated = [r for r in report["failures"]
                 if r["verdict"] == "unrelated"]
    if not unrelated:
        return None
    lines = ["CI note: the following failure(s) appear unrelated to "
             "this change (scope checked with pawlish ci-triage):", ""]
    for r in unrelated:
        lines.append("- `%s`" % r["failure"])
        for ev in r["evidence"]:
            lines.append("  - %s" % ev)
    lines += ["", "Changed files in this PR: %s."
              % ", ".join("`%s`" % p for p in report["changed_files"]),
              "Re-running the job to confirm flakiness."]
    return "\n".join(lines)
