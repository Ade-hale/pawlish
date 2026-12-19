"""Deterministic branch-state checks. No document scraping, no AI review,
no auto-fix: report facts with a copyable fix command."""
import json
import os
import re
import subprocess
from collections import Counter

from .gitutil import base_age_days, git_out, head_sha, run_git

STATUSES = ("PASS", "FAIL", "WARN", "UNKNOWN", "SKIP")

SECRET_PATTERNS = [
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("GitHub fine-grained token", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("AWS access key id", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Slack token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("API key (sk-)", re.compile(r"sk-[A-Za-z0-9]{20,}")),
    ("Private key block", re.compile(
        r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("Hardcoded password/secret", re.compile(
        r"(?i)(password|passwd|secret|api[_-]?key|access[_-]?token)"
        r"\s*[:=]\s*['\"][^'\"]{4,}['\"]")),
]
TEST_PATH = re.compile(
    r"(?i)(^|/)(tests?|__tests__|fixtures?|testdata|spec|e2e)(/|$)"
    r"|\.(test|spec)([.-][a-z]+)?\.[a-z]+$|_test\.[a-z]+$|test_[^/]+$"
    r"|test[-_]support")
PLACEHOLDER = re.compile(
    r"(?i)example|fake|dummy|placeholder|changeme|your[-_]|xxxx|sample|test")
# Streaming scan caps. The old whole-diff load + 200k-line cap both blew
# memory on large branches (223 MB diff) and silently stopped scanning;
# now the diff is streamed line by line as bytes with a combined-regex
# prefilter, and hitting a cap is an explicit WARN, never a silent PASS.
MAX_SCAN_LINES = 2000000
MAX_SCAN_BYTES = 512 * 1024 * 1024
MAX_STORED_HITS = 200
LONG_LINE = 65536

SECRET_PATTERNS_BYTES = [
    ("GitHub token", re.compile(rb"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("GitHub fine-grained token",
     re.compile(rb"github_pat_[A-Za-z0-9_]{20,}")),
    ("AWS access key id", re.compile(rb"AKIA[0-9A-Z]{16}")),
    ("Slack token", re.compile(rb"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("API key (sk-)", re.compile(rb"sk-[A-Za-z0-9]{20,}")),
    ("Private key block", re.compile(
        rb"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("Hardcoded password/secret", re.compile(
        rb"(?i:(?:password|passwd|secret|api[_-]?key|access[_-]?token)"
        rb"\s*[:=]\s*['\"][^'\"]{4,}['\"])")),
]
# One C-level regex over raw bytes decides whether a line is worth
# decoding and labelling; most added lines never match.
SECRET_PREFILTER = re.compile(b"|".join(
    b"(?:%s)" % pat.pattern for _, pat in SECRET_PATTERNS_BYTES))

CONVENTIONAL = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)"
    r"(\([^)]+\))?!?: .+")
AI_DISCLOSURE = re.compile(
    r"(?i)(ai[- ]?(assisted|generated|disclosure)|generated (with|by) "
    r"(claude|codex|copilot|chatgpt|an? ai)|co-authored-by:.*(claude|codex|"
    r"copilot)|disclosure:.*\bai\b|使用.{0,6}(ai|人工智能).{0,6}(辅助|生成))")
ISSUE_LINK = re.compile(r"(?i)\b(fixes|closes|resolves)\s+#\d+")


class Check:
    def __init__(self, name, status, detail, fix=None):
        assert status in STATUSES
        self.name, self.status, self.detail, self.fix = name, status, detail, fix

    def as_dict(self):
        d = {"check": self.name, "status": self.status, "detail": self.detail}
        if self.fix:
            d["fix"] = self.fix
        return d


def _mode_status(mode):
    return "FAIL" if mode == "required" else "WARN"


def _commits(repo, merge_base, branch):
    """Non-merge commits beyond base: list of dicts."""
    out = git_out(repo, "log", "--no-merges",
                  "--format=%H%x00%an%x00%ae%x00%G?%x00%B%x1e",
                  "%s..%s" % (merge_base, branch))
    rows = []
    for raw in out.split("\x1e"):
        if not raw.strip():
            continue
        parts = raw.strip("\n").split("\x00")
        if len(parts) < 5:
            continue
        rows.append({"sha": parts[0], "author": parts[1], "email": parts[2],
                     "sig": parts[3], "body": parts[4]})
    return rows


def _grouped(commits):
    counts = Counter(c["author"] for c in commits)
    by_author = ", ".join("%s %d" % kv for kv in counts.most_common(5))
    examples = "; ".join("%s %s" % (c["sha"][:7],
                                     c["body"].splitlines()[0][:60]
                                     if c["body"] else "")
                         for c in commits[:3])
    return "by author: %s; e.g. %s" % (by_author, examples)


def check_worktree(repo):
    out = git_out(repo, "status", "--porcelain")
    lines = [ln for ln in out.splitlines() if ln.strip()]
    if not lines:
        return Check("worktree", "PASS", "working tree clean")
    staged = sum(1 for ln in lines if ln[0] not in " ?")
    unstaged = sum(1 for ln in lines if len(ln) > 1 and ln[1] not in " ?")
    untracked = sum(1 for ln in lines if ln.startswith("??"))
    return Check(
        "worktree", "WARN",
        "%d uncommitted file(s) (%d staged, %d unstaged, %d untracked); "
        "commit-based checks do not cover them"
        % (len(lines), staged, unstaged, untracked),
        "git add -A && git commit  # or stash; then re-run pawlish check")


def check_dco(commits, mode):
    if not commits:
        return Check("dco", "SKIP", "no non-merge commits beyond base")
    bad = []
    for c in commits:
        signed = [ln for ln in c["body"].splitlines()
                  if ln.lower().startswith("signed-off-by:")]
        if not any(c["email"].lower() in ln.lower() for ln in signed):
            bad.append(c)
    if bad:
        return Check("dco", _mode_status(mode),
                     "%d of %d commit(s) lack Signed-off-by for the author; %s"
                     % (len(bad), len(commits), _grouped(bad)),
                     "git commit --amend -s  # per commit; for a stack: "
                     "git rebase --exec 'git commit --amend -s --no-edit' <base>")
    return Check("dco", "PASS",
                 "all %d commit(s) carry Signed-off-by" % len(commits))


def _signature_header(repo, sha):
    """Return 'ssh'/'gpg'/None from the commit object's gpgsig headers."""
    proc = run_git(repo, "cat-file", "commit", sha)
    if proc.returncode != 0:
        return None
    headers = proc.stdout.split("\n\n", 1)[0]
    for line in headers.splitlines():
        if line.startswith(("gpgsig ", "gpgsig-sha256 ")):
            if "SSH SIGNATURE" in headers:
                return "ssh"
            return "gpg"
    return None


def check_verified(repo, commits, mode):
    if not commits:
        return Check("verified", "SKIP", "no non-merge commits beyond base")
    bad, unverifiable, untrusted = [], [], []
    for c in commits:
        sig = c["sig"]
        if sig == "G":
            continue
        if sig == "U":
            untrusted.append(c)
        elif sig in ("B", "E", "X", "Y", "R"):
            bad.append(c)  # bad/expired/revoked: real failure even with header
        else:  # N or anything else: header presence decides
            kind = _signature_header(repo, c["sha"])
            if kind:
                unverifiable.append((c, kind))
            else:
                bad.append(c)
    note = ("a local signature is not GitHub Verified: GitHub shows Verified "
            "only if the signing key is uploaded to your GitHub account and "
            "the commit email matches")
    if bad:
        return Check("verified", _mode_status(mode),
                     "%d of %d commit(s) have no signature (or a bad/expired/"
                     "revoked one); %s. Note: %s"
                     % (len(bad), len(commits), _grouped(bad), note),
                     "git commit --amend -S --no-edit  # per commit; web-editor "
                     "commits on GitHub are signed automatically")
    if unverifiable:
        kinds = Counter(k for _, k in unverifiable)
        return Check("verified", "WARN",
                     "%d commit(s) carry a signature header (%s) that cannot "
                     "be verified locally (e.g. SSH allowedSignersFile not "
                     "configured); %s"
                     % (len(unverifiable),
                        ", ".join("%s %d" % kv for kv in kinds.items()), note),
                     "configure gpg.ssh.allowedSignersFile to verify locally, "
                     "and confirm the key is on your GitHub account")
    if untrusted:
        return Check("verified", "WARN",
                     "%d commit(s) have a valid signature from an untrusted "
                     "key; %s" % (len(untrusted), note),
                     "trust/import the key locally; confirm it is on GitHub")
    return Check("verified", "PASS",
                 "all %d commit(s) have a locally-verifiable good signature "
                 "(%s)" % (len(commits), note))


def check_behind(repo, base, branch, mode, stale_days):
    ahead = int(git_out(repo, "rev-list", "--count",
                        "%s..%s" % (base, branch)).strip())
    behind = int(git_out(repo, "rev-list", "--count",
                         "%s..%s" % (branch, base)).strip())
    age = base_age_days(repo, base)
    stale = age is not None and age > stale_days
    freshness = ""
    if age is not None:
        freshness = "; local %s last fetched %.1f day(s) ago" % (base, age)
    if behind > 0:
        return Check("behind", _mode_status(mode),
                     "branch is %d commit(s) behind %s (%d ahead)%s"
                     % (behind, base, ahead, freshness),
                     "git fetch origin && git rebase %s" % base)
    if stale:
        return Check("behind", "WARN",
                     "not behind local %s (%d ahead), but that ref may be "
                     "stale%s; behind/conflicts results are provisional"
                     % (base, ahead, freshness),
                     "git fetch origin  # then re-run pawlish check")
    if ahead == 0:
        return Check("behind", "WARN",
                     "no commits ahead of %s; nothing to open a PR with%s"
                     % (base, freshness),
                     "commit your changes on a branch first")
    return Check("behind", "PASS",
                 "up to date with %s (%d commit(s) ahead)%s"
                 % (base, ahead, freshness))


def check_conflicts(repo, base, branch, mode, stale_days):
    proc = run_git(repo, "merge-tree", "--write-tree", "--name-only",
                   base, branch)
    age = base_age_days(repo, base)
    stale = age is not None and age > stale_days
    if proc.returncode == 0:
        if stale:
            return Check("conflicts", "WARN",
                         "merges cleanly into local %s, but that ref was "
                         "last fetched %.1f day(s) ago; provisional"
                         % (base, age),
                         "git fetch origin  # then re-run pawlish check")
        return Check("conflicts", "PASS",
                     "branch merges cleanly into %s (git merge-tree)" % base)
    if proc.returncode == 1:
        lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        # first line is the tree oid; conflicted paths follow, then messages
        paths = [ln for ln in lines[1:] if not ln.startswith(("CONFLICT",
                 "Auto-merging", "Merge conflict"))][:10]
        return Check("conflicts", _mode_status(mode),
                     "merge conflicts with %s in: %s"
                     % (base, ", ".join(paths) if paths else "(see merge-tree)"),
                     "git fetch origin && git rebase %s  # resolve, then re-run"
                     % base)
    return Check("conflicts", "UNKNOWN",
                 "git merge-tree could not decide (exit %d): %s"
                 % (proc.returncode, (proc.stderr or proc.stdout).strip()[:200]),
                 "git fetch origin && git merge --no-commit %s  # manual check"
                 % base)


class ScanResult:
    """hits: [(location, label, level)]; truncated: a cap was hit, so
    absence of hits does NOT prove the rest is clean."""

    def __init__(self):
        self.hits = []
        self.truncated = False
        self.scanned_lines = 0
        self.fail_count = 0
        self.warn_count = 0

    def merge(self, other):
        self.hits.extend(other.hits)
        self.truncated = self.truncated or other.truncated
        self.scanned_lines += other.scanned_lines
        self.fail_count += other.fail_count
        self.warn_count += other.warn_count
        return self


def _line_labels(content):
    """Labels matching one added line (bytes). Long (minified) lines are
    scanned in overlapping chunks so a secret at the end is still found
    without one giant regex run."""
    if len(content) <= LONG_LINE:
        chunks = [content]
    else:
        step = LONG_LINE - 1024
        chunks = [content[i:i + LONG_LINE]
                  for i in range(0, len(content), step)]
    labels = []
    for chunk in chunks:
        if not SECRET_PREFILTER.search(chunk):
            continue
        for label, pat in SECRET_PATTERNS_BYTES:
            if label not in labels and pat.search(chunk):
                labels.append(label)
    return labels


def _record_hit(result, location, label, level):
    if level == "fail":
        result.fail_count += 1
    else:
        result.warn_count += 1
    if len(result.hits) < MAX_STORED_HITS:
        result.hits.append((location, label, level))


def _scan_diff_lines(lines, source):
    """Stream-scan unified-diff lines (bytes iterable). Only added lines
    are pattern-matched; the diff is never held in memory whole."""
    result = ScanResult()
    cur_file, cur_line, scanned_bytes = None, 0, 0
    for raw in lines:
        result.scanned_lines += 1
        scanned_bytes += len(raw)
        if result.scanned_lines > MAX_SCAN_LINES or \
                scanned_bytes > MAX_SCAN_BYTES:
            result.truncated = True
            break
        line = raw.rstrip(b"\r\n")
        if line.startswith(b"+++ "):
            name = line[4:]
            if name.startswith(b"b/"):
                name = name[2:]
            # git quotes unusual paths; strip quotes/tab suffix crudely
            cur_file = name.split(b"\t")[0].strip(b'"').decode(
                "utf-8", "replace")
            continue
        if line.startswith(b"@@ "):
            m = re.match(rb"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
            if m:
                cur_line = int(m.group(1))
            continue
        if line[:1] == b"+" and not line.startswith(b"+++"):
            content = line[1:]
            # cheap gate before chunking/decoding
            if len(content) <= LONG_LINE and \
                    not SECRET_PREFILTER.search(content):
                cur_line += 1
                continue
            for label in _line_labels(content):
                text = content[:4096].decode("utf-8", "replace")
                level = "warn" if (cur_file and TEST_PATH.search(cur_file)
                                   or PLACEHOLDER.search(text)) else "fail"
                _record_hit(result,
                            "%s:%d [%s, %s]" % (cur_file, cur_line,
                                                label, source),
                            label, level)
            cur_line += 1
    return result


def _scan_diff(diff, source):
    """Compat wrapper for in-memory diff text (tests/small inputs)."""
    return _scan_diff_lines(
        (ln.encode() for ln in diff.splitlines()), source)


def _git_diff_scan(repo, args, source):
    """Run git diff and stream its stdout through the scanner.
    --no-renames/--no-ext-diff/--no-textconv: rename detection is the
    expensive part on huge branches and textconv would execute
    user-configured drivers on untrusted content."""
    proc = subprocess.Popen(
        ["git", "-C", repo, "diff", "--unified=0", "--no-color",
         "--no-renames", "--no-ext-diff", "--no-textconv"] + args,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        result = _scan_diff_lines(proc.stdout, source)
        if result.truncated:
            proc.kill()
        _, stderr = proc.communicate(timeout=30)
    except Exception:
        proc.kill()
        raise
    if proc.returncode not in (0, -9) and not result.truncated:
        raise RuntimeError("git diff failed: %s"
                           % stderr.decode("utf-8", "replace")[:200])
    return result


def _scan_untracked(repo, rel):
    """Stream one untracked file as added lines. Binary content is
    scanned as bytes too (a token inside a blob is still a token);
    oversized files hit the same caps and report truncation."""
    path = os.path.join(repo, rel)
    result = ScanResult()
    try:
        fh = open(path, "rb")
    except OSError:
        result.truncated = True  # unreadable: cannot claim clean
        return result
    with fh:
        scanned_bytes = 0
        for lineno, raw in enumerate(fh, 1):
            result.scanned_lines += 1
            scanned_bytes += len(raw)
            if result.scanned_lines > MAX_SCAN_LINES or \
                    scanned_bytes > MAX_SCAN_BYTES:
                result.truncated = True
                break
            content = raw.rstrip(b"\r\n")
            if len(content) <= LONG_LINE and \
                    not SECRET_PREFILTER.search(content):
                continue
            for label in _line_labels(content):
                text = content[:4096].decode("utf-8", "replace")
                level = "warn" if (TEST_PATH.search(rel)
                                   or PLACEHOLDER.search(text)) else "fail"
                _record_hit(result, "%s:%d [%s, untracked]"
                            % (rel, lineno, label), label, level)
    return result


def check_secrets(repo, merge_base, branch, mode):
    total = ScanResult()
    total.merge(_git_diff_scan(
        repo, ["%s...%s" % (merge_base, branch)], "committed"))
    total.merge(_git_diff_scan(repo, ["--cached"], "staged"))
    total.merge(_git_diff_scan(repo, [], "unstaged"))
    untracked = git_out(repo, "ls-files", "--others", "--exclude-standard")
    for rel in untracked.splitlines():
        if rel.strip():
            total.merge(_scan_untracked(repo, rel))
    # de-dupe identical locations for display; counts stay as scanned
    seen, uniq = set(), []
    for h in total.hits:
        if h[0] not in seen:
            seen.add(h[0])
            uniq.append(h)
    fails = [h for h in uniq if h[2] == "fail"]
    warns = [h for h in uniq if h[2] != "fail"]
    trunc_note = ("; scan truncated at %d lines / %d MB cap, remainder "
                  "NOT scanned" % (MAX_SCAN_LINES,
                                    MAX_SCAN_BYTES // (1024 * 1024))
                  ) if total.truncated else ""
    if total.fail_count:
        return Check("secrets", _mode_status(mode),
                     "possible leaked credential(s) in added lines: %s%s%s"
                     % ("; ".join(h[0] for h in fails[:10]),
                        ("; plus %d test/fixture-looking hit(s) at WARN "
                         "level" % total.warn_count)
                        if total.warn_count else "",
                        trunc_note),
                     "remove the value, rotate/revoke it if it was ever "
                     "real, and rewrite the commit; never push a real secret")
    if total.warn_count or total.truncated:
        parts = []
        if warns:
            parts.append("credential-shaped string(s) only in "
                         "test/fixture paths or placeholder-looking "
                         "lines: %s" % "; ".join(h[0] for h in warns[:10]))
        if total.truncated:
            parts.append("scan truncated (%d lines scanned); the rest "
                         "was not checked" % total.scanned_lines)
        return Check("secrets", "WARN", "; ".join(parts),
                     "confirm fixtures are fake; if truncated, scan the "
                     "remainder with gitleaks before pushing")
    return Check("secrets", "PASS",
                 "no known credential pattern in committed/staged/unstaged/"
                 "untracked changes (%d diff lines streamed; lightweight "
                 "patterns only; for depth use gitleaks)"
                 % total.scanned_lines)


def check_title(title, mode):
    if not title:
        return Check("title", "UNKNOWN",
                     "no PR title supplied; cannot check title format",
                     "pawlish check --title '<your PR title>'")
    if CONVENTIONAL.match(title.strip()):
        return Check("title", "PASS", "title matches Conventional Commits: %r"
                     % title.strip()[:80])
    return Check("title", _mode_status(mode),
                 "title does not match Conventional Commits "
                 "(type(scope): subject): %r" % title.strip()[:80],
                 "rename to e.g. 'fix(feishu): preserve attachment filename'")


# Heading synonym groups: template authors and PR authors routinely use
# different words for the same section. Matching is by canonical group
# after normalization (emoji/numbering/punctuation/case stripped), not
# by exact substring -- exact matching false-reported missing sections
# whenever a heading was reworded.
_HEADING_GROUPS = [
    ("summary", {"summary", "description", "overview", "what", "changes",
                 "change", "what changed", "变更说明", "摘要", "概述",
                 "说明", "改动说明"}),
    ("motivation", {"motivation", "why", "background", "context",
                    "rationale", "背景", "动机", "原因"}),
    ("test plan", {"test plan", "testing", "tests", "test", "how to test",
                   "test report", "verification", "测试", "测试计划",
                   "测试报告", "验证"}),
    ("related issue", {"related issue", "related issues", "issue",
                       "issues", "linked issue", "关联 issue", "相关 issue"}),
    ("checklist", {"checklist", "check list", "清单", "检查清单"}),
    ("screenshots", {"screenshots", "screenshot", "screenshots videos",
                     "截图", "效果图"}),
    ("breaking changes", {"breaking changes", "breaking change",
                          "破坏性变更", "不兼容变更"}),
    ("type of change", {"type of change", "type", "change type",
                        "变更类型", "类型"}),
    ("proof", {"proof", "proof of testing", "evidence", "证明",
               "测试证明"}),
    ("ai disclosure", {"ai disclosure", "ai use", "ai assistance",
                       "ai 使用说明", "ai 披露"}),
]
_HEADING_CANON = {}
for _canon, _words in _HEADING_GROUPS:
    for _w in _words:
        _HEADING_CANON[_w] = _canon


def _normalize_heading(text):
    """'## 📝 1. Summary:' / '**Test Plan**' -> canonical key."""
    t = text.strip().lower()
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)      # images
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)  # links keep text
    t = re.sub(r"[*_`~]", "", t)                        # md emphasis
    # drop leading numbering / bullets / emoji & symbols (non-word, non-CJK)
    t = re.sub(r"^[\s\d.)\]:：、-]+", "", t)
    t = "".join(ch for ch in t
                if ch.isalnum() or ch.isspace() or "\u4e00" <= ch <= "\u9fff"
                or ch in "-/")
    t = re.sub(r"[-/]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return _HEADING_CANON.get(t, t)


def _body_headings(body):
    heads = re.findall(r"^#{1,6}\s+(.+)$", body, re.M)
    # bold-only lines are a common section style: **Summary**
    heads += re.findall(r"^\*\*([^*]{2,60})\*\*:?\s*$", body, re.M)
    return {_normalize_heading(h) for h in heads}


def _template_headings(repo):
    for rel in (".github/pull_request_template.md",
                ".github/PULL_REQUEST_TEMPLATE.md",
                "docs/pull_request_template.md",
                "pull_request_template.md"):
        path = os.path.join(repo, rel)
        if os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            return rel, [h.strip() for h in
                         re.findall(r"^#{1,3}\s+(.+)$", text, re.M)]
    return None, []


def check_template(repo, body, mode):
    rel, headings = _template_headings(repo)
    if rel is None:
        return Check("template", "SKIP",
                     "no PR template found in repo (.github/pull_request_"
                     "template.md etc.)")
    if not headings:
        return Check("template", "UNKNOWN",
                     "template %s has no headings to check against" % rel)
    if body is None:
        return Check("template", "UNKNOWN",
                     "template %s has %d section(s) but no PR body supplied"
                     % (rel, len(headings)),
                     "pawlish check --body-file pr-body.md")
    present = _body_headings(body)
    missing = [h for h in headings
               if _normalize_heading(h) not in present]
    if missing:
        return Check("template", _mode_status(mode),
                     "PR body is missing template section(s) from %s: %s"
                     % (rel, "; ".join(missing)),
                     "copy the headings from %s into the PR body and fill "
                     "them in" % rel)
    return Check("template", "PASS",
                 "PR body contains all %d template section(s) from %s "
                 "(heading synonyms/case/emoji tolerated)"
                 % (len(headings), rel))


def check_ai_disclosure(body, mode):
    if body is None:
        return Check("ai_disclosure", "UNKNOWN",
                     "no PR body supplied; cannot check AI disclosure",
                     "pawlish check --body-file pr-body.md")
    if AI_DISCLOSURE.search(body):
        return Check("ai_disclosure", "PASS",
                     "PR body contains an AI-use disclosure")
    return Check("ai_disclosure", _mode_status(mode),
                 "no AI-use disclosure found in PR body",
                 "add e.g. 'AI disclosure: implemented with AI assistance; "
                 "tests run locally, see proof below.'")


def check_issue_link(body, mode):
    if body is None:
        return Check("issue_link", "UNKNOWN",
                     "no PR body supplied; cannot check issue link",
                     "pawlish check --body-file pr-body.md  # or --pr N")
    if ISSUE_LINK.search(body):
        return Check("issue_link", "PASS",
                     "PR body links an issue (Fixes/Closes/Resolves #N)")
    return Check("issue_link", _mode_status(mode),
                 "PR body does not link an issue (Fixes/Closes/Resolves #N)",
                 "add a 'Fixes #<issue>' line to the PR body")


def check_proof(repo, branch, mode):
    from .proof import latest_record
    rec = latest_record(repo)
    if rec is None:
        return Check("proof", _mode_status(mode),
                     "no recorded test proof (.pawlish/ is empty)",
                     "pawlish record -- <your test command>")
    head = head_sha(repo, branch)
    if head and rec.get("head") != head:
        return Check("proof", _mode_status(mode),
                     "recorded proof is stale: recorded at %s, branch HEAD "
                     "is %s" % ((rec.get("head") or "?")[:7], head[:7]),
                     "pawlish record -- <your test command>  # re-run at HEAD")
    if rec.get("exit_code") not in (0, None):
        return Check("proof", _mode_status(mode),
                     "latest recorded command failed (exit %s): %s"
                     % (rec.get("exit_code"), rec.get("command", "")[:80]),
                     "fix the failure and re-record")
    return Check("proof", "PASS",
                 "proof recorded at current HEAD (%s), exit 0: %s"
                 % ((head or "?")[:7], rec.get("command", "")[:80]))


def check_cla(preset):
    return Check("cla", "WARN",
                 "preset %s flags a CLA; pawlish cannot verify whether "
                 "you signed it" % preset.name,
                 "sign the CLA via the repository's CLA bot/link before "
                 "opening the PR")


def fetch_pr_body(number):
    proc = subprocess.run(
        ["gh", "pr", "view", str(number), "--json", "body,title"],
        capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        return None, None, (proc.stderr or proc.stdout).strip()[:160]
    data = json.loads(proc.stdout)
    return data.get("body") or "", data.get("title") or "", None
