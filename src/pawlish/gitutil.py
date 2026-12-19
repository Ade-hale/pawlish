import os
import re
import subprocess
import time


class GitError(RuntimeError):
    pass


def run_git(repo, *args, timeout=120):
    return subprocess.run(["git", "-C", repo] + list(args),
                          capture_output=True, text=True, timeout=timeout)


def git_out(repo, *args):
    proc = run_git(repo, *args)
    if proc.returncode != 0:
        raise GitError("git %s failed: %s" % (" ".join(args), proc.stderr.strip()))
    return proc.stdout


def is_repo(repo):
    return run_git(repo, "rev-parse", "--git-dir").returncode == 0


def head_sha(repo, ref="HEAD"):
    proc = run_git(repo, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    return proc.stdout.strip() if proc.returncode == 0 else None


def find_base(repo, requested):
    """Explicit --base, then origin/HEAD default branch, then common names."""
    candidates = []
    if requested:
        candidates.append(requested)
    else:
        proc = run_git(repo, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
        if proc.returncode == 0:
            ref = proc.stdout.strip()
            if ref.startswith("refs/remotes/"):
                candidates.append(ref[len("refs/remotes/"):])
        candidates += ["origin/main", "origin/master", "origin/dev",
                       "main", "master", "dev"]
    seen = []
    for ref in candidates:
        if ref in seen:
            continue
        seen.append(ref)
        if head_sha(repo, ref):
            return ref, True
    return (requested or "main"), False


def _fetch_head_age_days(repo, base):
    """FETCH_HEAD mtime, but only when that fetch actually covered `base`.

    FETCH_HEAD lines look like:
      <sha>\\t\\tbranch 'main' of https://github.com/org/repo
      <sha>\\tnot-for-merge\\tbranch 'dev' of ...
    A fetch of some other branch says nothing about this base ref, so it
    must not make a stale base look fresh (or vice versa)."""
    if "/" not in base:
        return None
    remote, _, branch = base.partition("/")
    git_dir = git_out(repo, "rev-parse", "--git-dir").strip()
    if not os.path.isabs(git_dir):
        git_dir = os.path.join(repo, git_dir)
    fetch_head = os.path.join(git_dir, "FETCH_HEAD")
    try:
        with open(fetch_head, encoding="utf-8", errors="replace") as fh:
            content = fh.read()
        mtime = os.path.getmtime(fetch_head)
    except OSError:
        return None
    for line in content.splitlines():
        m = re.search(r"branch '([^']+)' of (\S+)", line)
        if m and m.group(1) == branch:
            # If we can resolve the remote URL, require it to match so a
            # fetch from a different remote with a same-named branch does
            # not count. Unresolvable remote: accept the branch match.
            url = run_git(repo, "remote", "get-url", remote)
            if url.returncode == 0:
                def _tail(u):
                    u = u.strip().rstrip("/").removesuffix(".git")
                    return re.split(r"[/:]", u)[-2:]
                want, got = _tail(url.stdout), _tail(m.group(2))
                if want and got and want != got:
                    continue
            return max(0.0, (time.time() - mtime) / 86400.0)
    return None


def _reflog_age_days(repo, base):
    """Age of the last local update of refs/remotes/<base> per its reflog.
    A fetch that moves the ref writes a reflog entry; a fetch that finds
    it already up to date does not, so this alone can overstate staleness
    -- hence it is only the fallback when FETCH_HEAD does not cover base."""
    proc = run_git(repo, "reflog", "show", "--date=unix", "-1",
                   "--format=%gd", "refs/remotes/" + base)
    if proc.returncode != 0:
        return None
    m = re.search(r"@\{(\d+)\}", proc.stdout)
    if not m:
        return None
    return max(0.0, (time.time() - int(m.group(1))) / 86400.0)


def base_age_days(repo, base):
    """Age of the local copy of a remote-tracking base, per-ref where
    possible: FETCH_HEAD mtime when that fetch covered this branch, else
    the ref's own reflog. Returns None when freshness cannot be
    determined (local branch / no fetch record). Commit time is NOT
    used: an old commit is not a stale ref."""
    if "/" not in base:
        return None
    age = _fetch_head_age_days(repo, base)
    if age is not None:
        return age
    return _reflog_age_days(repo, base)


# ------------------------------------------------------------ glob/files
def _glob_regex(pattern):
    """Translate a path glob to regex. Supports ** (any depth, incl.
    zero dirs), * (within a path segment), ? and {a,b} alternation.
    A pattern without / matches the basename at any depth."""
    pat = pattern.strip()
    if "/" not in pat:
        pat = "**/" + pat
    out, i = [], 0
    while i < len(pat):
        ch = pat[i]
        if pat.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pat.startswith("/**", i) and i + 3 == len(pat):
            out.append("(?:/.*)?")
            i += 3
        elif ch == "*":
            if pat.startswith("**", i):
                out.append(".*")
                i += 2
            else:
                out.append("[^/]*")
                i += 1
        elif ch == "?":
            out.append("[^/]")
            i += 1
        elif ch == "{":
            end = pat.find("}", i)
            if end == -1:
                out.append(re.escape(ch))
                i += 1
            else:
                alts = pat[i + 1:end].split(",")
                out.append("(?:%s)" % "|".join(
                    _glob_regex(a)[3:-3] if False else re.escape(a)
                    for a in alts))
                i = end + 1
        else:
            out.append(re.escape(ch))
            i += 1
    return "^" + "".join(out) + "$"


_GLOB_CACHE = {}


def match_glob(path, pattern):
    rx = _GLOB_CACHE.get(pattern)
    if rx is None:
        rx = re.compile(_glob_regex(pattern))
        _GLOB_CACHE[pattern] = rx
    return bool(rx.match(path))


def match_any(path, patterns):
    return any(match_glob(path, p) for p in patterns or [])


def changed_files(repo, merge_base, branch):
    """All paths the PR would touch: committed diff vs merge-base plus
    staged/unstaged/untracked worktree changes. Returns
    {path: status-letter} with A/M/D (A wins over M for new files)."""
    result = {}

    def absorb(text, default="M"):
        for line in text.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            status = parts[0][:1] or default
            path = parts[-1].strip().strip('"')
            if path:
                if result.get(path) != "A":
                    result[path] = status

    absorb(git_out(repo, "diff", "--name-status", "--no-renames",
                   "%s...%s" % (merge_base, branch)))
    absorb(git_out(repo, "diff", "--name-status", "--cached",
                   "--no-renames"))
    absorb(git_out(repo, "diff", "--name-status", "--no-renames"))
    for rel in git_out(repo, "ls-files", "--others",
                       "--exclude-standard").splitlines():
        if rel.strip() and rel not in result:
            result[rel.strip()] = "A"
    return result


def diff_stats(repo, merge_base, branch):
    """(files, added, deleted) for the committed diff. Binary files
    count as files with 0 lines (numstat '-')."""
    files = added = deleted = 0
    out = git_out(repo, "diff", "--numstat", "--no-renames",
                  "%s...%s" % (merge_base, branch))
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        files += 1
        added += int(parts[0]) if parts[0].isdigit() else 0
        deleted += int(parts[1]) if parts[1].isdigit() else 0
    return files, added, deleted
