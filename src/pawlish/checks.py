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
# Docs/example trees routinely *talk about* credentials (how to fill a
# .pem into CI secrets, sample configs). Hits there are WARN, never
# silent and never FAIL: a real key pasted into docs still surfaces.
EXAMPLE_PATH = re.compile(
    r"(?i)(^|/)(docs?|examples?|samples?|demos?)(/|$)")
PLACEHOLDER = re.compile(
    r"(?i)example|fake|dummy|placeholder|changeme|your[-_]|xxxx|sample|test"
    r"|fixture|mock|stub|redacted|not[-_ ]a[-_ ]real")
# Lockfiles and generated output are machine-written bulk: scanning
# them dominates large-branch cost and their credential-shaped strings
# are hashes. Skipped files are counted and reported, never silent.
SKIP_SCAN_PATH = re.compile(
    r"(?i)(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|Cargo\.lock"
    r"|go\.sum|poetry\.lock|Pipfile\.lock|composer\.lock|Gemfile\.lock"
    r"|flake\.lock|uv\.lock|bun\.lockb?)$"
    r"|(^|/)(generated|__generated__|__snapshots__)(/|$)"
    r"|\.generated\.[a-z]+$|_pb2(_grpc)?\.py$|\.pb\.go$|\.snap$")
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
# Cheaper literal gate per added line: every secret pattern starts
# with one of these literals, so a line without any of them cannot
# contain a hit and skips the full pattern set.
BLOCK_PREFILTER = re.compile(
    rb"gh[pousr]_|github_pat_|AKIA|xox[baprs]-|sk-|-----BEGIN"
    rb"|(?i:password|passwd|secret|api[_-]?key|access[_-]?token)")
# A branch this far ahead is a history range, not a single PR.
LARGE_AHEAD_COMMITS = 50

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


def _author_exempt(commit, exemptions, check="dco"):
    """Schema v3 author/commit exemptions: fnmatch patterns on author
    name/email, email domain, subject prefix, or a body marker such as
    a backport trailer. Only preset-configured rules exempt; identity
    is never guessed."""
    import fnmatch
    subject = commit["body"].splitlines()[0] if commit["body"] else ""
    for entry in exemptions or []:
        if check not in (entry.get("checks") or []):
            continue
        if any(fnmatch.fnmatchcase(commit["author"].lower(), pat.lower())
               for pat in entry.get("names", []) or []):
            return True
        if any(fnmatch.fnmatchcase(commit["email"].lower(), pat.lower())
               for pat in entry.get("emails", []) or []):
            return True
        domain = commit["email"].rsplit("@", 1)[-1].lower()
        if any(fnmatch.fnmatchcase(domain, pat.lower().lstrip("@"))
               for pat in entry.get("domains", []) or []):
            return True
        if any(subject.lower().startswith(pat.lower())
               for pat in entry.get("subject_prefixes", []) or []):
            return True
        if any(marker.lower() in commit["body"].lower()
               for marker in entry.get("body_contains", []) or []):
            return True
    return False


def check_dco(commits, mode, exemptions=None):
    if not commits:
        return Check("dco", "SKIP", "no non-merge commits beyond base")
    exempt = [c for c in commits if _author_exempt(c, exemptions)]
    commits = [c for c in commits if c not in exempt]
    if not commits:
        return Check("dco", "PASS",
                     "all %d commit(s) exempt from DCO by preset "
                     "author_exemptions" % len(exempt))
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
                 "all %d commit(s) carry Signed-off-by%s"
                 % (len(commits),
                    " (%d exempt)" % len(exempt) if exempt else ""))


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
    if ahead > LARGE_AHEAD_COMMITS:
        # History ranges contain upstream commits: DCO/signature/size
        # findings then describe other people's history, not this PR.
        freshness += ("; note: %d commits ahead looks like a history "
                      "range or very large branch, not a single PR — "
                      "results include upstream history; consider "
                      "checking a narrower range" % ahead)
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
        self.skipped_files = 0

    def merge(self, other):
        self.hits.extend(other.hits)
        self.truncated = self.truncated or other.truncated
        self.scanned_lines += other.scanned_lines
        self.fail_count += other.fail_count
        self.warn_count += other.warn_count
        self.skipped_files += other.skipped_files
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


_PLACEHOLDER_VALUE = re.compile(
    r"(?i)(^|[-_./ ])(fixture|example|fake|dummy|placeholder|changeme"
    r"|sample|test|mock|stub|redacted)([-_./ ]|$)|^your[-_]|^x{4,}"
    r"|not[-_ ]a[-_ ]real")
_QUOTED_VALUE = re.compile(r"[:=]\s*['\"]([^'\"]*)['\"]")


def _hit_level(path, text, label):
    """FAIL only for credential-shaped strings in real code paths.
    Test/example/docs paths and placeholder values downgrade to WARN
    (still reported, never silent)."""
    if path and (TEST_PATH.search(path) or EXAMPLE_PATH.search(path)):
        return "warn"
    if label == "Hardcoded password/secret":
        m = _QUOTED_VALUE.search(text)
        if m and _PLACEHOLDER_VALUE.search(m.group(1).strip()):
            return "warn"
    if PLACEHOLDER.search(text):
        return "warn"
    return "fail"


# One wrapped body line: PEM wraps at 64 chars by convention, but
# some tools wrap at 32 (or narrower). A single short line proves
# nothing; consecutive pure-base64 lines accumulating to a real
# body length do.
_KEY_BODY_PART = re.compile(rb"^[A-Za-z0-9+/]{16,}={0,2}$")
_KEY_BODY_MIN = 40
_KEY_END = re.compile(rb"-----END (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")
_PEM_HEADER = re.compile(rb"^[A-Za-z-]+:\s*\S")


def _same_line_key_body(content):
    """Header and base64 body on one line (escaped PEM in JSON/config).
    Escaped line breaks are removed first so a body wrapped at 32
    chars per escaped line still accumulates to a full body."""
    m = re.search(rb"PRIVATE KEY-----", content)
    if not m:
        return False
    tail = content[m.end():].replace(b"\\n", b"").replace(b"\\r", b"")
    return bool(re.search(rb"[A-Za-z0-9+/]{40,}={0,2}", tail))


class _PendingKey:
    """A BEGIN PRIVATE KEY header whose body has not been seen yet.
    Docs that merely mention the header are not a leaked key: FAIL
    requires following base64 body lines accumulating to at least
    _KEY_BODY_MIN chars; header-only is WARN."""

    def __init__(self, location, path, text):
        self.location, self.path, self.text = location, path, text
        self.age = 0
        self.body_chars = 0

    def flush(self, result, body_found):
        if body_found:
            _record_hit(result, self.location, "Private key block",
                        _hit_level(self.path, self.text,
                                   "Private key block"))
        else:
            _record_hit(result, self.location,
                        "Private key header only (no key body)", "warn")


def _scan_added_line(result, content, cur_file, cur_line, source, pending):
    """Scan one added line; returns the pending private-key header
    state (a header is only judged once following lines show whether
    a key body follows)."""
    stripped = content.strip().strip(b"\"\'")
    if pending is not None:
        if _KEY_BODY_PART.match(stripped):
            pending.body_chars += len(stripped.rstrip(b"="))
            if pending.body_chars >= _KEY_BODY_MIN:
                pending.flush(result, body_found=True)
                return None
            return pending
        if _KEY_END.search(content):
            pending.flush(result, body_found=False)
            return None
        if pending.body_chars == 0 and \
                (not stripped or _PEM_HEADER.match(stripped)):
            pending.age += 1
            if pending.age <= 3:
                return pending
        pending.flush(result, body_found=False)
        pending = None
    if len(content) <= LONG_LINE and not BLOCK_PREFILTER.search(content):
        return pending
    for label in _line_labels(content):
        text = content[:4096].decode("utf-8", "replace")
        location = "%s:%d [%s, %s]" % (cur_file, cur_line, label, source)
        if label == "Private key block":
            if _same_line_key_body(content):
                _record_hit(result, location, label,
                            _hit_level(cur_file, text, label))
            elif pending is None:
                pending = _PendingKey(location, cur_file, text)
            continue
        _record_hit(result, location, label,
                    _hit_level(cur_file, text, label))
    return pending


def _scan_diff_lines(lines, source):
    """Stream-scan unified-diff lines (bytes iterable). Only added
    lines are pattern-matched, behind a cheap literal gate;
    lockfile/generated files are skipped and counted. The diff is
    never held in memory whole. (Block-level prefiltering was
    measured slower on a 224 MB real diff: credential literals are
    dense enough that most blocks match anyway.)"""
    result = ScanResult()
    cur_file, cur_line, scanned_bytes = None, 0, 0
    cur_skipped = False
    pending = None
    for raw in lines:
        result.scanned_lines += 1
        scanned_bytes += len(raw)
        if result.scanned_lines > MAX_SCAN_LINES or \
                scanned_bytes > MAX_SCAN_BYTES:
            result.truncated = True
            break
        if raw.startswith(b"+++ "):
            if pending is not None:
                pending.flush(result, body_found=False)
                pending = None
            name = raw[4:].rstrip(b"\r\n")
            if name.startswith(b"b/"):
                name = name[2:]
            cur_file = name.split(b"\t")[0].strip(b'"').decode(
                "utf-8", "replace")
            cur_skipped = bool(cur_file
                               and SKIP_SCAN_PATH.search(cur_file))
            if cur_skipped:
                result.skipped_files += 1
            continue
        if raw.startswith(b"@@ "):
            if pending is not None:
                pending.flush(result, body_found=False)
                pending = None
            m = re.match(rb"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", raw)
            if m:
                cur_line = int(m.group(1))
            continue
        if raw[:1] == b"+" and raw[1:3] != b"++":
            if not cur_skipped:
                pending = _scan_added_line(
                    result, raw[1:].rstrip(b"\r\n"), cur_file,
                    cur_line, source, pending)
            cur_line += 1
    if pending is not None:
        pending.flush(result, body_found=False)
    return result


def _scan_diff(diff, source):
    """Compat wrapper for in-memory diff text (tests/small inputs)."""
    return _scan_diff_lines(
        (ln.encode() for ln in diff.splitlines()), source)


def _git_diff_scan(repo, args, source):
    """Run git diff and stream its stdout through the scanner.
    --no-renames/--no-ext-diff/--no-textconv: rename detection is the
    expensive part on huge branches and textconv would execute
    user-configured drivers on untrusted content. When grep is
    available it pre-filters to header/added lines in C (roughly
    halves the lines Python touches on large branches); without it
    the scanner reads the diff directly, same results."""
    import shutil
    git = subprocess.Popen(
        ["git", "-C", repo, "diff", "--unified=0", "--no-color",
         "--no-renames", "--no-ext-diff", "--no-textconv"] + args,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    grep = None
    stream = git.stdout
    if shutil.which("grep"):
        grep = subprocess.Popen(
            ["grep", "-aE", r"^(\+\+\+ |@@ |\+)"],
            stdin=git.stdout, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL)
        git.stdout.close()
        stream = grep.stdout
    try:
        result = _scan_diff_lines(stream, source)
        if result.truncated:
            git.kill()
            if grep:
                grep.kill()
        if grep:
            grep.communicate(timeout=30)
        _, stderr = git.communicate(timeout=30)
    except Exception:
        git.kill()
        if grep:
            grep.kill()
        raise
    if git.returncode not in (0, -9) and not result.truncated:
        raise RuntimeError("git diff failed: %s"
                           % stderr.decode("utf-8", "replace")[:200])
    return result


def _scan_untracked(repo, rel):
    """Stream one untracked file as added lines. Binary content is
    scanned as bytes too (a token inside a blob is still a token);
    oversized files hit the same caps and report truncation."""
    path = os.path.join(repo, rel)
    result = ScanResult()
    if SKIP_SCAN_PATH.search(rel):
        result.skipped_files += 1
        return result
    try:
        fh = open(path, "rb")
    except OSError:
        result.truncated = True  # unreadable: cannot claim clean
        return result
    with fh:
        scanned_bytes = 0
        pending = None
        for lineno, raw in enumerate(fh, 1):
            result.scanned_lines += 1
            scanned_bytes += len(raw)
            if result.scanned_lines > MAX_SCAN_LINES or \
                    scanned_bytes > MAX_SCAN_BYTES:
                result.truncated = True
                break
            pending = _scan_added_line(
                result, raw.rstrip(b"\r\n"), rel, lineno, "untracked",
                pending)
        if pending is not None:
            pending.flush(result, body_found=False)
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
    skip_note = ("; %d lockfile/generated file(s) skipped"
                 % total.skipped_files) if total.skipped_files else ""
    if total.fail_count:
        return Check("secrets", _mode_status(mode),
                     "possible leaked credential(s) in added lines: %s%s%s"
                     % ("; ".join(h[0] for h in fails[:10]),
                        ("; plus %d test/fixture-looking hit(s) at WARN "
                         "level" % total.warn_count)
                        if total.warn_count else "",
                        trunc_note + skip_note),
                     "remove the value, rotate/revoke it if it was ever "
                     "real, and rewrite the commit; never push a real secret")
    if total.warn_count or total.truncated:
        parts = []
        if warns:
            parts.append("credential-shaped string(s) only in "
                         "test/example/docs paths, placeholder-looking "
                         "lines, or private-key headers without a key "
                         "body: %s" % "; ".join(h[0] for h in warns[:10]))
        if total.truncated:
            parts.append("scan truncated (%d lines scanned); the rest "
                         "was not checked" % total.scanned_lines)
        if skip_note:
            parts.append(skip_note.lstrip("; "))
        return Check("secrets", "WARN", "; ".join(parts),
                     "confirm fixtures are fake; if truncated, scan the "
                     "remainder with gitleaks before pushing")
    return Check("secrets", "PASS",
                 "no known credential pattern in committed/staged/unstaged/"
                 "untracked changes (%d diff lines streamed%s; "
                 "lightweight patterns only; for depth use gitleaks)"
                 % (total.scanned_lines, skip_note))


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


def check_proof(repo, branch, mode, preset=None, body=None):
    from .proof import load_records
    rows = load_records(repo)
    rec = rows[-1] if rows else None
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
    # Latest *test* record must pass; a negative control may exit
    # non-zero by design and must not poison the proof.
    tests = [r for r in rows if r.get("kind") != "negative_control"]
    latest_test = tests[-1] if tests else None
    if latest_test is None:
        return Check("proof", _mode_status(mode),
                     "only negative-control proof recorded; no passing "
                     "test proof at HEAD",
                     "pawlish record -- <your test command>")
    if head and latest_test.get("head") != head:
        return Check("proof", _mode_status(mode),
                     "recorded test proof is stale (negative control is "
                     "fresh, tests are not); re-run tests at HEAD",
                     "pawlish record -- <your test command>")
    if latest_test.get("exit_code") not in (0, None):
        return Check("proof", _mode_status(mode),
                     "latest recorded test failed (exit %s): %s"
                     % (latest_test.get("exit_code"),
                        latest_test.get("command", "")[:80]),
                     "fix the failure and re-record")
    # Proof completeness (2026-12 sampling: grpc-java negative
    # control, openclaw "What was not tested").
    cfg = preset.section("pr_body") if preset is not None else {}
    missing = []
    if cfg.get("require_negative_control"):
        fresh = [r for r in rows
                 if r.get("kind") == "negative_control"
                 and (not head or r.get("head") == head)]
        if not fresh:
            missing.append("no fresh negative-control record "
                           "(pawlish record --negative-control -- <cmd>)")
    if cfg.get("require_not_tested_declaration"):
        declared = any(r.get("not_tested") for r in rows)
        if not declared and body:
            declared = bool(re.search(
                r"(?im)^#{1,6}\s*(what was not tested|not tested|"
                r"未测|未覆盖)\b.*$\n+\s*\S", body)) or bool(
                re.search(r"(?i)not tested\s*:\s*\S", body))
        if not declared:
            missing.append("no not-tested declaration (record "
                           "--not-tested '...' or a 'What was not "
                           "tested' body section)")
    if missing:
        return Check("proof", _mode_status(mode),
                     "proof incomplete: " + "; ".join(missing),
                     "complete the proof before asking for review")
    return Check("proof", "PASS",
                 "proof recorded at current HEAD (%s), exit 0: %s"
                 % ((head or "?")[:7],
                    latest_test.get("command", "")[:80]))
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
