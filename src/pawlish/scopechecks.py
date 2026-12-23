"""Scope checks from the 2026-12-23 daily sampling queue.

1. homu-ignore markers (rust-lang/rust PR template, sampled #168031).
   Verified semantics from .github/pull_request_template.md: the PR
   description becomes part of the merge-commit message; wrapping part
   of it in a pair of HTML comments containing `homu-ignore:start` /
   `homu-ignore:end` keeps that part out of the permanent git history.
   The template itself is wrapped that way and suggests wrapping the
   LLM disclosure. So the check is: markers must be well-formed HTML
   comments, correctly paired (no nesting, no orphans), and an LLM/AI
   disclosure sitting outside a block will land in history -- warn.

2. Lockfile scope (react/react #37191). The first fix edited the root
   yarn.lock, where basic-ftp was not present at all: a no-op. The
   vulnerable copy lived in compiler/yarn.lock. So: a package newly
   introduced into a lockfile (or named by a new resolutions/overrides
   entry in a manifest) that was absent from that lockfile's base
   version but present in another lockfile in the repo is very likely
   edited in the wrong scope. Exact package-name matching only;
   similar names (basic-ftp vs basic-ftp-extra) never count.
"""
import json
import os
import re

from .checks import Check
from .gitutil import git_out
from .messages import _issues_check

LOCKFILES = ("package-lock.json", "yarn.lock", "pnpm-lock.yaml")
MANIFEST = "package.json"

# ---------------------------------------------------------------- homu
_COMMENT = re.compile(r"<!--(.*?)-->", re.S)
_CODE_FENCE = re.compile(r"```.*?```|~~~.*?~~~", re.S)
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_MARKER = re.compile(r"homu-ignore:(start|end)\b")
_NEAR_MISS = re.compile(r"homu-ignore:(?!start\b|end\b)[A-Za-z]+")
_DISCLOSURE = re.compile(
    r"(?i)\b(llm disclosure|disclos\w+ (?:that )?(?:an? )?(?:llm|ai)\b"
    r"|used (?:an? )?(?:llm|ai|chatgpt|claude|copilot)\b"
    r"|(?:llm|ai)[- ](?:generated|assisted|written)\b"
    r"|generated (?:by|with) (?:an? )?(?:llm|ai|chatgpt|claude)\b"
    r"|ai assistance\b|with the help of (?:an? )?(?:llm|ai)\b)")


def _strip_code(text):
    return _INLINE_CODE.sub("", _CODE_FENCE.sub("", text))


def check_homu_ignore(preset, body):
    """Well-formed homu-ignore blocks; disclosure outside them warns."""
    if not preset.section("pr_body").get("homu_ignore"):
        return Check("homu_ignore", "SKIP",
                     "no homu-ignore rule configured")
    if preset.status_for("homu_ignore", section="pr_body") is None:
        return Check("homu_ignore", "SKIP", "disabled by preset")
    status = "WARN"  # heuristic: never FAIL (repo house rule)
    if body is None:
        return Check("homu_ignore", "UNKNOWN",
                     "no PR body supplied; cannot check homu-ignore "
                     "markers",
                     "pawlish check --body-file pr-body.md")
    issues = []
    text = _strip_code(body)
    blocks = []          # (start_offset, end_offset) of block content
    open_at = None
    for m in _COMMENT.finditer(text):
        inner = m.group(1)
        near = _NEAR_MISS.search(inner)
        if near:
            issues.append("malformed marker %r: only homu-ignore:start "
                          "and homu-ignore:end exist" % near.group(0))
            continue
        marker = _MARKER.search(inner)
        if not marker:
            continue
        if marker.group(1) == "start":
            if open_at is not None:
                issues.append("nested homu-ignore:start: close the "
                              "previous block with homu-ignore:end "
                              "first")
            else:
                open_at = m.end()
        else:
            if open_at is None:
                issues.append("homu-ignore:end without a preceding "
                              "homu-ignore:start")
            else:
                blocks.append((open_at, m.start()))
                open_at = None
    if open_at is not None:
        issues.append("homu-ignore:start without a closing "
                      "homu-ignore:end: everything after it would be "
                      "dropped from the merge-commit message")
        blocks.append((open_at, len(text)))
    # Markers outside HTML comments do nothing at merge time.
    outside_comments = _COMMENT.sub("", text)
    bare = _MARKER.search(outside_comments) or \
        _NEAR_MISS.search(outside_comments)
    if bare:
        issues.append("marker %r is not inside an HTML comment; write "
                      "<!-- homu-ignore:start --> ... "
                      "<!-- homu-ignore:end -->" % bare.group(0))
    for start, end in blocks:
        # Comment-only content is the untouched template: harmless.
        content = text[start:end].strip()
        if not content:
            issues.append("empty homu-ignore block: it excludes "
                          "nothing; remove it or put the disclosure "
                          "inside")
    # Disclosure outside any block enters permanent history.
    outside = list(text)
    for start, end in blocks:
        for i in range(start, end):
            outside[i] = " "
    outside = _COMMENT.sub("", "".join(outside))
    if _DISCLOSURE.search(outside):
        issues.append("LLM/AI disclosure sits outside a homu-ignore "
                      "block, so it will be copied into the "
                      "merge-commit message and permanent git history; "
                      "wrap it in <!-- homu-ignore:start --> ... "
                      "<!-- homu-ignore:end --> if that is not "
                      "intended")
    return _issues_check(
        "homu_ignore", status, issues,
        "homu-ignore markers paired; disclosure kept out of history",
        "fix the homu-ignore markers in the PR body")


# ------------------------------------------------------------ lockfile
def _yarn_packages(text):
    pkgs = set()
    for line in text.splitlines():
        if not line or line[0] in " \t#":
            continue
        if not line.rstrip().endswith(":"):
            continue
        for key in line.rstrip()[:-1].split(","):
            key = key.strip().strip('"').strip("'")
            if not key or key == "__metadata":
                continue
            # name@range / @scope/name@range / name@npm:range
            at = key.rfind("@")
            if at > 0:
                pkgs.add(key[:at])
    return pkgs


def _package_lock_packages(text):
    data = json.loads(text)
    pkgs = set()
    for path in (data.get("packages") or {}):
        if "node_modules/" in path:
            pkgs.add(path.rsplit("node_modules/", 1)[1])
    def walk(deps):
        for name, info in (deps or {}).items():
            pkgs.add(name)
            if isinstance(info, dict):
                walk(info.get("dependencies"))
    walk(data.get("dependencies"))
    return pkgs


_PNPM_ENTRY = re.compile(
    r"^\s+/?((?:@[^/\s:'\"]+/)?[^@\s:'\"/]+)@[^:\s]+:\s*$")


def _pnpm_packages(text):
    pkgs = set()
    for line in text.splitlines():
        m = _PNPM_ENTRY.match(line)
        if m and m.group(1) not in ("specifier", "version"):
            pkgs.add(m.group(1))
    return pkgs


_PARSERS = {"yarn.lock": _yarn_packages,
            "package-lock.json": _package_lock_packages,
            "pnpm-lock.yaml": _pnpm_packages}


def lockfile_packages(path, text):
    """Exact package names in a lockfile; ValueError if unparseable."""
    return _PARSERS[os.path.basename(path)](text)


def _manifest_overrides(text):
    """Package names named by resolutions/overrides in package.json."""
    data = json.loads(text)
    names = set()
    for field in ("resolutions", "overrides"):
        value = data.get(field)
        if isinstance(value, dict):
            for key in value:
                # yarn resolutions may be "**/pkg" or "parent/pkg"
                names.add(key.rsplit("/", 1)[-1]
                          if not key.startswith("@") else
                          "/".join(key.split("/")[-2:]))
    return names


def _git_show(repo, ref, path):
    try:
        return git_out(repo, "show", "%s:%s" % (ref, path))
    except Exception:
        return None


def _collect(repo, changed, merge_base, branch):
    """({'base': {path: text}, 'new': {path: text}}) from git."""
    base, new = {}, {}
    try:
        tracked = git_out(repo, "ls-files").splitlines()
    except Exception:
        tracked = []
    lock_paths = [p for p in tracked
                  if os.path.basename(p) in LOCKFILES]
    for path in sorted(set(lock_paths) | set(changed)):
        if os.path.basename(path) not in LOCKFILES and \
                os.path.basename(path) != MANIFEST:
            continue
        if merge_base:
            text = _git_show(repo, merge_base, path)
            if text is not None:
                base[path] = text
        text = _git_show(repo, branch, path) if branch else None
        if text is None:
            try:
                with open(os.path.join(repo, path),
                          encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                text = None
        if text is not None:
            new[path] = text
    return {"base": base, "new": new}


def check_lockfile_scope(preset, repo, changed, merge_base=None,
                         branch=None, contents=None):
    """New lockfile/resolution packages must belong to that lockfile's
    scope, not to another lockfile elsewhere in the repo."""
    cfg = preset.section("path_rules")
    if cfg.get("lockfile_scope", "off") == "off":
        return Check("lockfile_scope", "SKIP",
                     "no lockfile-scope rule configured")
    if preset.status_for("lockfile_scope",
                         section="path_rules") is None:
        return Check("lockfile_scope", "SKIP", "disabled by preset")
    status = "WARN"  # heuristic: never FAIL (repo house rule)
    paths = [p for p in changed
             if os.path.basename(p) in LOCKFILES + (MANIFEST,)]
    if not paths:
        return Check("lockfile_scope", "SKIP",
                     "no lockfile or manifest changed")
    if contents is None:
        if not repo or not merge_base:
            return Check("lockfile_scope", "UNKNOWN",
                         "no merge base; cannot compare lockfile "
                         "scope against the base version",
                         "run inside the repo with a resolvable base")
        contents = _collect(repo, changed, merge_base, branch)
    base, new = contents.get("base", {}), contents.get("new", {})
    issues = []
    # Parse every base lockfile once; a malformed one is reported,
    # never silently treated as empty (that would fake a no-op).
    base_pkgs, malformed = {}, []
    for path, text in sorted(base.items()):
        if os.path.basename(path) not in LOCKFILES:
            continue
        try:
            base_pkgs[path] = lockfile_packages(path, text)
        except Exception:
            malformed.append(path)
    for path in malformed:
        issues.append("cannot parse base %s; lockfile scope for it "
                      "is unverified" % path)

    def elsewhere(pkg, own_path):
        return [p for p, pkgs in sorted(base_pkgs.items())
                if p != own_path and pkg in pkgs]

    manifest_changed = any(os.path.basename(p) == MANIFEST
                           for p in paths)
    for path in sorted(paths):
        name = os.path.basename(path)
        if path not in base or path not in new:
            continue  # added/deleted file: no base scope to violate
        if name in LOCKFILES:
            if path in malformed:
                continue
            try:
                introduced = lockfile_packages(path, new[path]) - \
                    base_pkgs[path]
            except Exception:
                issues.append("cannot parse changed %s; lockfile "
                              "scope unverified" % path)
                continue
            for pkg in sorted(introduced):
                other = elsewhere(pkg, path)
                if other:
                    issues.append(
                        "%s newly introduces %s, which was absent "
                        "from %s at base but present in %s; the fix "
                        "likely belongs in that lockfile's scope "
                        "(editing this one is a no-op for it)"
                        % (path, pkg, path, ", ".join(other)))
                elif not manifest_changed:
                    issues.append(
                        "%s newly introduces %s with no manifest "
                        "change and %s exists in no lockfile at "
                        "base; hand-edited lockfile entries usually "
                        "do nothing -- regenerate it instead"
                        % (path, pkg, pkg))
        else:  # manifest resolutions/overrides
            try:
                introduced = _manifest_overrides(new[path]) - \
                    _manifest_overrides(base[path])
            except Exception:
                issues.append("cannot parse changed %s; resolution "
                              "scope unverified" % path)
                continue
            sibling = [p for p in base_pkgs
                       if os.path.dirname(p) == os.path.dirname(path)]
            for pkg in sorted(introduced):
                if any(pkg in base_pkgs[p] for p in sibling):
                    continue
                other = elsewhere(pkg, sibling[0] if sibling else path)
                if other:
                    issues.append(
                        "%s adds a resolution/override for %s, but "
                        "%s is absent from the sibling lockfile%s "
                        "and present in %s; the resolution will not "
                        "reach that copy"
                        % (path, pkg, pkg,
                           " (%s)" % sibling[0] if sibling else "",
                           ", ".join(other)))
                elif sibling:
                    issues.append(
                        "%s adds a resolution/override for %s, but "
                        "%s is in no lockfile at base; it changes "
                        "nothing until the dependency exists"
                        % (path, pkg, pkg))
    return _issues_check(
        "lockfile_scope", status, issues,
        "lockfile changes land in the scope that contains the package",
        "move the fix to the lockfile that actually contains the "
        "package, then regenerate")
