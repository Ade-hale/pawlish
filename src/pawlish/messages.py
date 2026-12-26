"""Schema-v2 message/body checks: commit-message grammar engine, AI
policy modes (including reverse polarity), PR-body semantics, target
branch routing, and changelog/release-note forms.

Design rule from the 29-repo survey: repository rules are mutually
exclusive, not additive. Every check here is preset-parameterised and
stays silent unless the preset configures it -- generic/free/
none_unknown must never produce noise.
"""
import os
import re

from .checks import (AI_DISCLOSURE, Check, _body_headings,
                     _normalize_heading)
from .gitutil import git_out, match_any

DEFAULT_TYPES = ("feat", "fix", "docs", "style", "refactor", "perf",
                 "test", "build", "ci", "chore", "revert")
AGENT_TRAILER = re.compile(
    r"(?im)^(co-authored-by|generated-by|assisted-by|co-developed-by|"
    r"created with|ai-assisted-by)\s*:.*"
    r"(claude|codex|copilot|chatgpt|gpt|gemini|deepseek|aider|cursor|"
    r"devin|\bai\b|\bllm\b|bot\b|anthropic|openai)")
ANY_TRAILER = re.compile(r"(?im)^([A-Za-z][A-Za-z0-9-]*)\s*:\s*(.+)$")


def _status(preset, check, section=None, default="warn"):
    return preset.status_for(check, section=section, default=default)


def _issues_check(name, status, issues, ok_detail, fix=None):
    if not issues:
        return Check(name, "PASS", ok_detail)
    shown = "; ".join(issues[:6])
    if len(issues) > 6:
        shown += "; +%d more" % (len(issues) - 6)
    return Check(name, status or "WARN", shown, fix)


# ------------------------------------------------------------ grammar
def _scope_matches_paths(scope, changed_paths):
    """Monorepo scope<->path consistency: scope names a directory or a
    path segment of a changed file (libs/core -> scope 'core')."""
    if not changed_paths:
        return True
    for path in changed_paths:
        parts = path.split("/")
        if scope in parts[:-1] or path.startswith(scope + "/"):
            return True
    return False


def validate_subject(subject, cfg, changed_paths=None):
    """Return list of issue strings for one subject line. cfg is the
    merged [title]/[commits] config dict."""
    subject = (subject or "").strip()
    grammar = cfg.get("grammar", "free")
    issues = []
    if not subject:
        return ["empty subject"]
    for prefix in cfg.get("forbidden_prefixes", []) or []:
        if subject.lower().startswith(prefix.lower()):
            issues.append("forbidden prefix %r in %r" % (prefix, subject[:60]))
    max_len = cfg.get("max_length") or cfg.get("max_subject_length")
    if max_len and len(subject) > int(max_len):
        issues.append("subject is %d chars (max %d): %r"
                      % (len(subject), int(max_len), subject[:60]))
    # Sampling 2026-12-26 (kafka pr-format linter): titles also
    # have a floor -- too short is bounced, not just too long.
    min_len = cfg.get("min_length")
    if min_len and len(subject) < int(min_len):
        issues.append("subject is %d chars (min %d): %r"
                      % (len(subject), int(min_len), subject[:60]))
    if cfg.get("no_trailing_period") and subject.endswith("."):
        issues.append("subject ends with a period: %r" % subject[:60])
    if cfg.get("subject_lowercase"):
        m = re.search(r"[A-Za-z]", subject)
        if m and m.group(0).isupper():
            issues.append("subject should start lowercase: %r" % subject[:60])
    if cfg.get("subject_uppercase_first"):
        m = re.search(r"[A-Za-z]", subject)
        if m and m.group(0).islower():
            issues.append("subject should start uppercase: %r" % subject[:60])

    types = [t.lower() for t in (cfg.get("types") or DEFAULT_TYPES)]
    scopes = cfg.get("scopes") or []
    scope = None

    def check_scope(value):
        if scopes and value not in scopes:
            issues.append("scope %r not in whitelist %s" % (value, scopes))
        if cfg.get("scope_must_match_changed_paths") and value and \
                not _scope_matches_paths(value, changed_paths):
            issues.append("scope %r does not match any changed path "
                          "(monorepo scope must name the touched package)"
                          % value)

    if grammar == "free":
        pass
    elif grammar in ("conventional", "conventional_scoped"):
        m = re.match(r"^([A-Za-z]+)(?:\(([^)]+)\))?(!)?:\s+(.+)$", subject)
        if not m:
            issues.append("not Conventional Commits "
                          "(type(scope): subject): %r" % subject[:60])
        else:
            typ, scope = m.group(1).lower(), m.group(2)
            if typ not in types:
                issues.append("type %r not in whitelist %s" % (typ, types))
            if (grammar == "conventional_scoped"
                    or cfg.get("scope_required")) and not scope:
                issues.append("scope is required: %r" % subject[:60])
            if scope:
                check_scope(scope)
    elif grammar in ("package_prefix", "subsystem_prefix", "area_prefix",
                     "scoped"):
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9_./-]*):\s+(.+)$", subject)
        if not m:
            issues.append("expected '<prefix>: <description>': %r"
                          % subject[:60])
        else:
            scope = m.group(1)
            if scope.lower() in DEFAULT_TYPES and \
                    grammar != "scoped":
                issues.append("prefix %r looks like a Conventional type; "
                              "this repo wants a package/area prefix"
                              % scope)
            check_scope(scope)
    elif grammar == "gh_issue":
        if not re.match(r"^(\[[^\]]+\]\s*)?(gh|GH)-\d+:\s+.+$", subject):
            issues.append("expected 'gh-<issue>: <summary>': %r"
                          % subject[:60])
    elif grammar == "jira_prefix":
        allowed = types if cfg.get("types") else []
        m = re.match(r"^([A-Z][A-Z0-9]+-\d+|[A-Z]+):\s+.+$", subject)
        if not m:
            issues.append("expected '<PROJECT>-<n>: <summary>': %r"
                          % subject[:60])
        elif allowed and not re.match(r"^[A-Z][A-Z0-9]+-\d+$", m.group(1)) \
                and m.group(1).lower() not in allowed:
            issues.append("prefix %r not an issue key or allowed type %s"
                          % (m.group(1), allowed))
    elif grammar == "bracket_tag":
        m = re.match(r"^\[([^\]]+)\]\s+(.+)$", subject)
        if not m:
            issues.append("expected '[tag] <summary>': %r" % subject[:60])
        elif scopes and m.group(1) not in scopes:
            issues.append("tag %r not in whitelist %s" % (m.group(1), scopes))
    elif grammar == "imperative_no_prefix":
        if re.match(r"^(feat|fix|docs|style|refactor|perf|test|build|ci|"
                    r"chore|revert)(\([^)]+\))?!?:\s", subject):
            issues.append("Conventional prefix not used in this repo; "
                          "write an imperative subject: %r" % subject[:60])
    elif grammar == "regex":
        pattern = cfg.get("regex")
        if pattern and not re.match(pattern, subject):
            issues.append("subject does not match preset regex %r: %r"
                          % (pattern, subject[:60]))
    return issues


def _trailers(message):
    """Trailer block lines as [(key_lower, value)] (case-insensitive)."""
    lines = [ln.rstrip() for ln in (message or "").splitlines()]
    out = []
    for line in reversed(lines):
        if not line.strip():
            if out:
                break
            continue
        m = ANY_TRAILER.match(line)
        if m and " " not in m.group(1):
            out.append((m.group(1).lower(), m.group(2).strip()))
        elif out:
            break
    return list(reversed(out))


def _message_issues(message, cfg, legal, changed_paths=None,
                    author_email=None):
    lines = (message or "").splitlines()
    subject = lines[0] if lines else ""
    # Sampling 2026-12-24 (angular): review feedback lands as
    # "fixup! <original subject>" and the merge script autosquashes
    # it, so a preset with forbid_fixup=false validates the inner
    # subject instead of flagging the form. squash!/wip!/amend! are
    # never a mergeable form and stay flagged either way.
    fixup = re.match(r"(?i)^fixup!\s+(.+)$", subject)
    if fixup and not cfg.get("forbid_fixup", True):
        issues = validate_subject(fixup.group(1), cfg, changed_paths)
    else:
        issues = validate_subject(subject, cfg, changed_paths)
        if fixup and cfg.get("forbid_fixup", True):
            issues.append("fixup/wip commit must be squashed before "
                          "PR: %r" % subject[:60])
    if re.match(r"(?i)^(squash|wip|amend)!", subject) or \
            re.match(r"(?i)^wip[:\s]", subject):
        issues.append("fixup/wip commit must be squashed before PR: %r"
                      % subject[:60])
    body_lines = lines[1:]
    if cfg.get("body_required") and not any(ln.strip() for ln in body_lines):
        issues.append("commit body is required (explain why): %r"
                      % subject[:60])
    if cfg.get("blank_line_after_subject", True) and len(lines) > 1 \
            and lines[1].strip():
        issues.append("missing blank line after subject: %r" % subject[:60])
    wrap = cfg.get("body_wrap")
    if wrap:
        for ln in body_lines:
            # URLs and trailer lines are exempt from wrap in practice
            if len(ln) > int(wrap) and "://" not in ln and \
                    not ANY_TRAILER.match(ln):
                issues.append("body line is %d chars (wrap at %d): %r"
                              % (len(ln), int(wrap), ln[:60]))
                break
    for pattern in cfg.get("forbidden_patterns", []) or []:
        if pattern == "github-ref" and re.search(r"(?<![\w/])#\d+\b|"
                                                 r"github\.com/", message):
            issues.append("GitHub reference (#n/URL) forbidden in commit "
                          "message: %r" % subject[:60])
        elif pattern == "closing-keyword" and re.search(
                r"(?i)\b(fixes|closes|resolves|fixed|closed)\s+#\d+",
                message):
            issues.append("closing keyword forbidden in commit message "
                          "(put it in the PR body): %r" % subject[:60])
        elif pattern == "mention" and re.search(r"(?<![\w`])@[A-Za-z0-9-]",
                                                message):
            issues.append("@mention forbidden in commit message: %r"
                          % subject[:60])
        elif pattern == "skip-ci" and re.search(
                r"\[(skip ci|ci skip|no ci|skip actions|"
                r"actions skip)\]|^skip-checks:\s*true\s*$",
                message, re.I | re.M):
            issues.append("skip-ci marker forbidden in commit message: %r"
                          % subject[:60])
    trailers = _trailers(message)
    keys = [k for k, _ in trailers]
    required = list(cfg.get("required_trailers", []) or []) + \
        list(legal.get("required_trailers", []) or [])
    forbidden = list(cfg.get("forbidden_trailers", []) or []) + \
        list(legal.get("forbidden_trailers", []) or [])
    for key in required:
        if key.lower() not in keys:
            issues.append("missing required trailer %s: %r"
                          % (key, subject[:60]))
        elif key.lower() == "signed-off-by" and author_email:
            values = [v for k, v in trailers if k == key.lower()]
            if not any(author_email.lower() in v.lower() for v in values):
                issues.append("Signed-off-by email does not match author "
                              "%s: %r" % (author_email, subject[:60]))
    for key in forbidden:
        if key.lower() in keys:
            issues.append("forbidden trailer %s present: %r"
                          % (key, subject[:60]))
    return issues


def _all_commits(repo, merge_base, branch):
    out = git_out(repo, "log", "--format=%H%x00%an%x00%ae%x00%P%x00%B%x1e",
                  "%s..%s" % (merge_base, branch))
    rows = []
    for raw in out.split("\x1e"):
        if not raw.strip():
            continue
        parts = raw.strip("\n").split("\x00")
        if len(parts) < 5:
            continue
        rows.append({"sha": parts[0], "author": parts[1],
                     "email": parts[2],
                     "parents": parts[3].split(), "body": parts[4]})
    return rows


def check_commit_message(repo, merge_base, branch, preset, title=None,
                         body=None, changed_paths=None):
    """M3 grammar engine over every commit (or the synthesised final
    message for Gerrit-style repos)."""
    status = _status(preset, "commit_message", "commits")
    if status is None:
        return Check("commit_message", "SKIP", "disabled by preset")
    cfg = dict(preset.section("title"))
    cfg.update(preset.section("commits"))
    legal = preset.section("legal")
    commits = _all_commits(repo, merge_base, branch)
    non_merge = [c for c in commits if len(c["parents"]) < 2]
    merges = [c for c in commits if len(c["parents"]) >= 2]
    issues = []

    merge_mode = cfg.get("merge_commits", "warn")
    if merges and merge_mode != "allow":
        issues.append("%d merge commit(s) in branch (repo policy: %s); "
                      "rebase instead" % (len(merges), merge_mode))
        if merge_mode == "fail":
            status = "FAIL"
    if cfg.get("history_strategy") == "single_commit" and \
            len(non_merge) > 1:
        issues.append("repo expects a single commit, branch has %d"
                      % len(non_merge))

    if cfg.get("final_message_source") == "pr_title_body":
        # Gerrit-style: commit messages are discarded; PR title+body is
        # the final message. Validate that, warn about the rest.
        if not title:
            return Check("commit_message", "UNKNOWN",
                         "final message is PR title+body (commit messages "
                         "are discarded upstream) but no --title supplied",
                         "pawlish check --title '<title>' --body-file ...")
        final = title.strip() + "\n\n" + (body or "")
        issues += _message_issues(final, cfg, legal, changed_paths)
        if len(non_merge) > 1:
            issues.append("note: %d local commits; upstream imports the "
                          "PR as one change, commit messages are dropped"
                          % len(non_merge))
        return _issues_check(
            "commit_message", status, issues,
            "synthesised final message (PR title+body) matches repo grammar",
            "fix the PR title/body; local commit messages will be dropped")

    if not non_merge:
        return Check("commit_message", "SKIP",
                     "no non-merge commits beyond base")
    per_commit = []
    for c in non_merge:
        found = _message_issues(c["body"], cfg, legal, changed_paths,
                                author_email=c["email"])
        for issue in found:
            per_commit.append("%s: %s" % (c["sha"][:7], issue))
    issues += per_commit
    return _issues_check(
        "commit_message", status, issues,
        "all %d commit message(s) match grammar %r"
        % (len(non_merge), cfg.get("grammar", "free")),
        "amend/reword the offending commits (git rebase -i) before opening")


def check_title_v2(title, preset, changed_paths=None):
    """Title check through the grammar engine when [title] is set;
    legacy Conventional behaviour otherwise (explicit --title)."""
    cfg = preset.section("title")
    status = _status(preset, "title", "title")
    if status is None and cfg:
        return Check("title", "SKIP", "disabled by preset")
    if status is None:
        # Legacy: user explicitly supplied --title, old presets left the
        # check off; still give the Conventional verdict at WARN level.
        status = "WARN"
    if not title:
        return Check("title", "UNKNOWN",
                     "no PR title supplied; cannot check title format",
                     "pawlish check --title '<your PR title>'")
    if not cfg:
        from .checks import check_title
        return check_title(title, "required" if status == "FAIL" else "warn")
    issues = validate_subject(title, cfg, changed_paths)
    return _issues_check(
        "title", status, issues,
        "title matches grammar %r: %r" % (cfg.get("grammar", "free"),
                                          title.strip()[:80]),
        "rename the PR title to match the repo grammar in the preset")


# ------------------------------------------------------------ AI policy
def check_ai_policy(preset, body, commits, legacy_mode=None):
    """AI disclosure with polarity. Reverse-polarity repos (elastic/go
    style) FAIL on an agent trailer and never demand disclosure;
    none_unknown/optional never report."""
    ai = preset.section("ai")
    mode = ai.get("mode")
    status = _status(preset, "ai_disclosure", "ai")
    if status is None:
        return Check("ai_disclosure", "SKIP", "disabled by preset")
    if mode is None:
        # legacy binary behaviour for old presets
        from .checks import check_ai_disclosure
        return check_ai_disclosure(body, legacy_mode or "warn")
    if mode in ("none_unknown", "optional"):
        return Check("ai_disclosure", "SKIP",
                     "preset AI policy is %s: no disclosure requirement "
                     "is asserted (unknown policy is never guessed)" % mode)
    messages = "\n".join(c["body"] for c in commits or [])
    trailer_hit = AGENT_TRAILER.search(messages) or \
        (body and AGENT_TRAILER.search(body))
    disclosed = bool(body and AI_DISCLOSURE.search(body))
    section = ai.get("section_name")
    if section and body:
        disclosed = disclosed or \
            _normalize_heading(section) in _body_headings(body)

    # Lesson 2026-12 (psf/requests): a repo can demand human
    # accountability AND forbid LLM Co-Authored-By trailers; the
    # trailer ban is orthogonal to the disclosure mode.
    if ai.get("forbidden_trailer") and trailer_hit:
        return Check("ai_disclosure", status,
                     "AI agent trailer present but this repo forbids "
                     "AI attribution trailers (e.g. LLM Co-Authored-By)",
                     "remove Co-Authored-By/Generated-by agent trailers "
                     "from every commit")
    if mode == "forbidden_trailer":
        if trailer_hit:
            return Check("ai_disclosure", status,
                         "AI agent trailer present but this repo forbids "
                         "AI attribution trailers (disclosure, if any, "
                         "belongs in the PR body)",
                         "remove Co-Authored-By/Generated-by agent trailers "
                         "from every commit")
        return Check("ai_disclosure", "PASS",
                     "no AI attribution trailer (repo forbids them; "
                     "disclosure is not demanded)")
    if body is None and mode != "required_trailer":
        return Check("ai_disclosure", "UNKNOWN",
                     "no PR body supplied; cannot check AI policy %s" % mode,
                     "pawlish check --body-file pr-body.md")
    if mode == "required_trailer":
        if trailer_hit:
            return Check("ai_disclosure", "PASS",
                         "AI use disclosed via commit trailer")
        if disclosed:
            return Check("ai_disclosure", status,
                         "AI use disclosed in body but repo wants a commit "
                         "trailer (Co-Authored-By/Generated-by)",
                         "add the AI trailer to the commit(s)")
        # Cannot know locally whether AI was used at all: never FAIL
        # a possibly human-only PR for a missing trailer.
        return Check("ai_disclosure", "WARN",
                     "no AI trailer found; if AI tools were used this "
                     "repo requires a Co-Authored-By/Generated-by trailer "
                     "(human-only PRs need nothing)",
                     "add the trailer if AI assisted; otherwise ignore")
    if mode == "should_disclose":
        if disclosed:
            return Check("ai_disclosure", "PASS", "AI use disclosed")
        return Check("ai_disclosure", "WARN",
                     "repo asks contributors to disclose AI use; none "
                     "found (if no AI was used, ignore)",
                     "add a one-line AI disclosure if applicable")
    if mode == "required_section":
        min_words = int(ai.get("min_description_words") or 0)
        if disclosed:
            if min_words and body:
                words = len(re.findall(r"[A-Za-z0-9']+|[\u4e00-\u9fff]",
                                       body))
                # crude but deterministic: whole-body word floor
                if words < min_words:
                    return Check("ai_disclosure", status,
                                 "AI disclosure present but body is only "
                                 "%d words (min %d describing tools/use)"
                                 % (words, min_words),
                                 "describe which AI tools were used and how")
            return Check("ai_disclosure", "PASS",
                         "AI disclosure present%s"
                         % (" in section %r" % section if section else ""))
        return Check("ai_disclosure", status,
                     "repo requires an AI disclosure%s; none found"
                     % (" section %r" % section if section else ""),
                     "add the disclosure section naming tools and use")
    if mode == "disclaimer_sentence":
        pattern = ai.get("disclaimer_pattern") or \
            r"(?i)(reviewed|verified|understand|accountable|responsible)"
        if body and re.search(pattern, body):
            return Check("ai_disclosure", "PASS",
                         "human-accountability statement present")
        return Check("ai_disclosure", status,
                     "repo wants a statement that a human reviewed and "
                     "is accountable for this change; none found",
                     "add e.g. 'I reviewed every line and am accountable "
                     "for this change.'")
    if mode == "human_accountability":
        if disclosed or (body and re.search(
                r"(?i)(reviewed|accountable|understand every)", body)):
            return Check("ai_disclosure", "PASS",
                         "human review/accountability stated")
        return Check("ai_disclosure", "WARN",
                     "repo allows AI help but a human must review and "
                     "remain accountable; state that in the body "
                     "(autonomous-bot PRs are forbidden)",
                     "add a human-review statement")
    return Check("ai_disclosure", "UNKNOWN", "unhandled AI mode %r" % mode)


# ------------------------------------------------------------ body
def _sections(body):
    """[(heading_text, content)] split on markdown headings."""
    parts = re.split(r"(?m)^(#{1,6}\s+.+)$", body or "")
    out = []
    if parts and parts[0].strip():
        out.append(("", parts[0]))
    for i in range(1, len(parts) - 1, 2):
        out.append((parts[i].lstrip("#").strip(), parts[i + 1]))
    return out


def _checkboxes(text):
    return [(m.group(1).lower() == "x", m.group(2).strip())
            for m in re.finditer(r"(?m)^\s*[-*]\s*\[([ xX])\]\s*(.*)$",
                                 text or "")]


def _word_count(body):
    text = re.sub(r"(?m)^#{1,6}\s+.*$", " ", body or "")
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"^\s*[-*]\s*\[[ xX]\]\s*", " ", text, flags=re.M)
    return len(re.findall(r"[A-Za-z0-9']+|[\u4e00-\u9fff]", text))


def check_body_semantics(preset, body, title=None):
    cfg = preset.section("pr_body")
    status = _status(preset, "body_semantics", "pr_body")
    if status is None:
        return Check("body_semantics", "SKIP", "disabled by preset")
    if body is None:
        return Check("body_semantics", "UNKNOWN",
                     "no PR body supplied; cannot check body semantics",
                     "pawlish check --body-file pr-body.md")
    issues = []
    sections = _sections(body)
    headings = {_normalize_heading(h): (h, c) for h, c in sections if h}

    for req in cfg.get("required_sections", []) or []:
        if _normalize_heading(req) not in headings:
            issues.append("missing required section %r" % req)
        elif not headings[_normalize_heading(req)][1].strip():
            issues.append("required section %r is empty" % req)
    for bad in cfg.get("forbidden_sections", []) or []:
        if _normalize_heading(bad) in headings:
            issues.append("forbidden section %r present (repo template "
                          "bans it)" % bad)
    exactly_one = [_normalize_heading(g)
                   for g in cfg.get("exactly_one_groups", []) or []]
    for group in cfg.get("exactly_one_groups", []) or []:
        key = _normalize_heading(group)
        if key not in headings:
            issues.append("exactly-one group %r missing from body" % group)
            continue
        boxes = _checkboxes(headings[key][1])
        checked = sum(1 for done, _ in boxes if done)
        if checked != 1:
            issues.append("group %r must have exactly one box checked, "
                          "found %d of %d" % (group, checked, len(boxes)))
    if cfg.get("checklist_must_check"):
        for heading, content in sections:
            if _normalize_heading(heading) in exactly_one:
                continue  # governed by exactly-one, not all-checked
            for done, label in _checkboxes(content):
                if not done:
                    issues.append("unchecked checklist item: %r"
                                  % label[:70])
    first_n = cfg.get("checklist_required_first_n") or 0
    if first_n:
        wanted = cfg.get("checklist_section")
        matched = False
        for heading, content in sections:
            if _normalize_heading(heading) in exactly_one:
                continue
            if wanted and _normalize_heading(heading) != \
                    _normalize_heading(wanted):
                continue
            boxes = _checkboxes(content)
            if not boxes and not wanted:
                continue
            matched = True
            if len(boxes) < first_n:
                issues.append(
                    "checklist %r has %d item(s); the first %d are "
                    "required" % (heading, len(boxes), first_n))
            for done, label in boxes[:first_n]:
                if not done:
                    issues.append(
                        "unchecked required checklist item (first %d): %r"
                        % (first_n, label[:70]))
            # items after the first N are if-applicable: never reported
        if wanted and not matched:
            issues.append("checklist section %r missing from body" % wanted)
    for rule in preset.table_array("conditional_sections"):
        when = headings.get(_normalize_heading(rule["when_section"]))
        if not when:
            continue  # trigger section absent: required_sections reports it
        needle = (rule.get("when_checked_contains") or "").lower()
        triggered = any(
            done and (not needle or needle in label.lower())
            for done, label in _checkboxes(when[1]))
        if not triggered:
            continue
        require = rule["require_section"]
        found = headings.get(_normalize_heading(require))
        if not found:
            issues.append(
                "section %r is required when %r is checked in %r"
                % (require, rule.get("when_checked_contains"),
                   rule["when_section"]))
            continue
        min_words = int(rule.get("min_words") or 0)
        if min_words:
            # count words in the required section only, checkbox lines
            # excluded, so other sections cannot dilute the floor
            prose = re.sub(r"(?m)^\s*[-*]\s*\[[ xX]\].*$", " ",
                           found[1])
            words = _word_count(prose)
            if words < min_words:
                issues.append(
                    "section %r has %d word(s) of description (min %d) "
                    "when %r is checked"
                    % (require, words, min_words,
                       rule.get("when_checked_contains")))
    for placeholder in cfg.get("placeholders", []) or []:
        if placeholder and placeholder.lower() in body.lower():
            issues.append("template placeholder left in body: %r"
                          % placeholder)
    min_words = int(cfg.get("min_description_words") or 0)
    if min_words and _word_count(body) < min_words:
        issues.append("body is %d words (min %d substantive words)"
                      % (_word_count(body), min_words))
    for command in cfg.get("required_commands", []) or []:
        name = command.lstrip("/")
        m = re.search(r"(?m)^\s*/%s\s+(\S+)" % re.escape(name), body)
        if not m:
            issues.append("missing required bot command %s <value>" % command)
            continue
        allowed = cfg.get("command_values_" + name) or []
        if allowed and m.group(1) not in allowed:
            issues.append("%s value %r not in %s"
                          % (command, m.group(1), allowed))
    for key, allowed in cfg.items():
        if not key.startswith("field_enums_"):
            continue
        field = key[len("field_enums_"):].replace("_", " ")
        m = re.search(r"(?im)^\s*(?:\*\*)?%s(?:\*\*)?\s*[:：]\s*(\S+)"
                      % re.escape(field), body)
        if not m:
            # also accept the value as first line under a matching heading
            found = headings.get(_normalize_heading(field))
            if found:
                first = [ln.strip() for ln in found[1].splitlines()
                         if ln.strip()]
                m = re.match(r"(\S+)", first[0]) if first else None
        if not m:
            issues.append("enum field %r missing (expected one of %s)"
                          % (field, allowed))
        elif m.group(1).strip("`.,") not in allowed:
            issues.append("enum field %r is %r, expected one of %s"
                          % (field, m.group(1), allowed))
    return _issues_check("body_semantics", status, issues,
                         "PR body semantics OK (checklist/groups/commands/"
                         "enums/placeholders)",
                         "fix the PR body items listed above")


def check_issue_link_v2(preset, body, title=None, legacy_mode=None):
    cfg = preset.section("pr_body")
    mode = cfg.get("issue_link_mode")
    status = _status(preset, "issue_link", "pr_body")
    if status is None and mode is not None:
        return Check("issue_link", "SKIP", "disabled by preset")
    if mode is None:
        from .checks import check_issue_link
        return check_issue_link(body, legacy_mode or "warn")
    if mode == "none":
        return Check("issue_link", "SKIP",
                     "preset issue_link_mode=none: no link required")
    if body is None:
        return Check("issue_link", "UNKNOWN",
                     "no PR body supplied; cannot check issue link",
                     "pawlish check --body-file pr-body.md")
    allowed = [v.lower() for v in cfg.get("issue_verbs_allowed", [])
               or ["fixes", "closes", "resolves", "refs", "part of"]]
    forbidden = [v.lower() for v in cfg.get("issue_verbs_forbidden", [])
                 or []]
    location = cfg.get("issue_ref_location", "any")
    haystack = body if location != "title_only" else (title or "")
    issues = []
    for verb in forbidden:
        if re.search(r"(?i)\b%s\s+#\d+" % re.escape(verb), haystack):
            issues.append("forbidden issue verb %r (repo allows %s)"
                          % (verb, allowed))
    if location == "body_only" and title and \
            re.search(r"(?i)\b(fixes|closes|resolves)\s+#\d+", title):
        issues.append("closing keyword in title; repo wants it in the body")
    linked = any(re.search(r"(?i)\b%s\s+#\d+" % re.escape(v), haystack)
                 for v in allowed) or \
        bool(re.search(r"https?://\S+/(issues|pull)/\d+", haystack))
    if mode == "one_of":
        linked = linked or bool(re.search(
            r"(?i)(supported by\s+@|part of\s+#\d+)", haystack))
    if mode == "coordination":
        linked = linked or bool(re.search(r"https?://\S+", haystack))
    if issues:
        return _issues_check("issue_link", status, issues, "")
    if linked:
        if mode == "approved_assigned":
            return Check("issue_link", "WARN",
                         "issue linked; repo also requires it approved + "
                         "assigned to you, which pawlish cannot verify "
                         "locally",
                         "confirm approval/assignment before opening")
        return Check("issue_link", "PASS",
                     "issue linked with an allowed verb (%s)" % mode)
    return Check("issue_link", "WARN" if mode == "warn" else status,
                 "no issue link found (mode %s, allowed verbs %s)"
                 % (mode, allowed),
                 "add e.g. '%s #<issue>' to the PR body"
                 % (allowed[0].capitalize() if allowed else "Fixes"))


# ------------------------------------------------------------ branch
def _strip_remote(ref):
    return ref.split("/", 1)[1] if "/" in (ref or "") else (ref or "")


def check_target_branch(preset, base, title=None, labels=None,
                        changed_paths=None):
    cfg = preset.section("branch")
    status = _status(preset, "target_branch", "branch")
    if status is None:
        return Check("target_branch", "SKIP", "disabled by preset")
    expected = cfg.get("target") or preset.base_branch
    reason = "preset target"
    labels = labels or []
    # [branch_routing] label/type -> target table
    routing = preset.section("branch_routing")
    title_type = None
    if title:
        m = re.match(r"^([A-Za-z]+)(?:\([^)]+\))?!?:", title.strip())
        title_type = m.group(1).lower() if m else None
    for key, target in routing.items():
        if key in labels or (title_type and key == title_type):
            expected, reason = target, "routing rule %r" % key
            break
    # [[branch_routing_rules]] when_labels/when_globs/when_title_types
    for rule in preset.table_array("branch_routing_rules"):
        if (set(rule.get("when_labels", []) or []) & set(labels)) or \
                (title_type and title_type in
                 (rule.get("when_title_types", []) or [])) or \
                (changed_paths and any(
                    match_any(p, rule.get("when_globs", []) or [])
                    for p in changed_paths)):
            expected = rule.get("target", expected)
            reason = "routing rule %r" % (rule.get("label") or rule)
            break
    if not expected:
        return Check("target_branch", "SKIP", "no target branch configured")
    if _strip_remote(base) == _strip_remote(str(expected)):
        return Check("target_branch", "PASS",
                     "base %s matches %s (%s)" % (base, expected, reason))
    return Check("target_branch", status,
                 "base is %s but %s expects %s; wrong target branch "
                 "gets the PR bounced or cherry-picked wrongly"
                 % (base, reason, expected),
                 "rebase onto %s and set it as the PR base" % expected)


# ------------------------------------------------------------ changelog
def _changeset_issues(repo, paths):
    """Sampling 2026-12-26 (svelte #19957): a changeset file that
    exists but is malformed still bounces -- frontmatter must name
    packages with a patch/minor/major bump and carry a summary.
    Files not on disk (synthetic changed lists) are not judged."""
    issues = []
    for path in paths:
        full = os.path.join(repo or ".", path)
        try:
            with open(full, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            continue
        text = text.replace("\r\n", "\n")
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
        if not m:
            issues.append(
                "changeset %s has no frontmatter (expected "
                "---\\n'package': patch|minor|major\\n--- plus a "
                "summary)" % path)
            continue
        bumps = re.findall(r"(?m)^\s*['\"]?[^'\":\n]+['\"]?\s*:\s*"
                           r"(\S+)\s*$", m.group(1))
        if not bumps or any(b not in ("patch", "minor", "major")
                            for b in bumps):
            issues.append(
                "changeset %s frontmatter bump must be patch, "
                "minor or major per package (got %s)"
                % (path, ", ".join(bumps) or "none"))
        if not m.group(2).strip():
            issues.append(
                "changeset %s has no summary after the "
                "frontmatter; the summary becomes the changelog "
                "entry" % path)
    return issues


def _fragment_issues(preset, changed, title, body, labels,
                     repo=None):
    cfg = preset.section("pr_body")
    fragments = preset.table_array("fragments")
    changed_paths = list(changed)
    exempt = cfg.get("fragment_exempt_globs", []) or []
    if changed_paths and all(match_any(p, exempt) for p in changed_paths):
        return []
    exempt_labels = cfg.get("fragment_exempt_labels", []) or []
    if set(labels or []) & set(exempt_labels):
        return []
    issue_no = None
    m = re.search(r"(?:#|gh-)(\d+)", (title or "") + "\n" + (body or ""), re.I)
    if m:
        issue_no = m.group(1)
    issues = []
    if not fragments:
        # default fragment locations by mode
        mode = cfg.get("release_note")
        defaults = {
            "changeset": [".changeset/*.md"],
            "changie": [".changes/**/*.yaml", ".changes/**/*.yml"],
            "fragment": ["changelogs/current/**",
                         "Misc/NEWS.d/next/**", "newsfragments/**"],
        }
        globs = defaults.get(mode, [])
        found = [p for p in changed_paths if match_any(p, globs)
                 and not p.endswith("README.md")]
        if not found:
            issues.append("no changelog fragment found (expected one of "
                          "%s); add one or apply an exemption label"
                          % globs)
        elif mode == "changeset":
            issues += _changeset_issues(repo, found)
        return issues
    for frag in fragments:
        directory = (frag.get("dir") or "").rstrip("/")
        pattern = frag.get("pattern")
        candidates = [p for p in changed_paths
                      if not directory or p.startswith(directory + "/")]
        if pattern:
            matched = []
            for path in candidates:
                rel = path[len(directory) + 1:] if directory else path
                m = re.match(pattern, rel) or re.match(pattern, path)
                if m:
                    matched.append((path, m))
            if not matched:
                issues.append(
                    "no changelog fragment matching %r under %s/ "
                    "(candidates: %s)"
                    % (pattern, directory or ".",
                       ", ".join(candidates[:4]) or "none"))
                continue
            for path, m in matched:
                if frag.get("issue_must_match") and issue_no and \
                        m.groups() and m.group(1) != issue_no:
                    issues.append("fragment %s names issue %s but PR "
                                  "references #%s"
                                  % (path, m.group(1), issue_no))
                sections = frag.get("sections") or []
                if sections and directory:
                    rel = path[len(directory) + 1:]
                    section = rel.split("/")[0] if "/" in rel else ""
                    if section and section not in sections:
                        issues.append("fragment %s is in section %r, "
                                      "expected one of %s"
                                      % (path, section, sections))
        else:
            globs = frag.get("globs", []) or []
            if globs and not any(match_any(p, globs)
                                 for p in changed_paths):
                issues.append("no changelog fragment matching %s" % globs)
    return issues


def check_changelog(preset, repo, changed, title=None, body=None,
                    labels=None):
    cfg = preset.section("pr_body")
    mode = cfg.get("release_note", "none")
    status = _status(preset, "changelog", "pr_body")
    if status is None:
        return Check("changelog", "SKIP", "disabled by preset")
    if mode == "none" and not preset.table_array("fragments"):
        return Check("changelog", "SKIP",
                     "preset release_note=none: no changelog required")
    changed_paths = list(changed)
    issues = []
    forbid = cfg.get("forbid_changelog_paths")
    if forbid is None and mode in ("fragment", "changie", "changeset",
                                   "fenced_block", "changelog_block",
                                   "bot_generated_do_not_write"):
        forbid = ["CHANGELOG.md"]
    for path in changed_paths:
        if match_any(path, forbid or []):
            issues.append("direct edit of %s; this repo generates its "
                          "changelog -- use the %s mechanism instead"
                          % (path, mode))
    if mode == "bot_generated_do_not_write":
        # Never report a missing hand-written entry: the bot writes it.
        return _issues_check(
            "changelog", status, issues,
            "changelog is bot-generated; no hand-written entry expected "
            "(do not edit CHANGELOG.md)",
            "revert the CHANGELOG.md edit; the bot generates it")
    if mode in ("fragment", "changie", "changeset"):
        issues += _fragment_issues(preset, changed, title, body,
                                   labels, repo=repo)
        return _issues_check("changelog", status, issues,
                             "changelog fragment present and well-formed",
                             "add a fragment file per the repo convention")
    if body is None and mode != "label":
        return Check("changelog", "UNKNOWN",
                     "no PR body supplied; cannot check release note (%s)"
                     % mode,
                     "pawlish check --body-file pr-body.md")
    none_word = cfg.get("release_note_none", "NONE")
    types = cfg.get("release_note_types", []) or []
    if mode == "section":
        section = cfg.get("release_note_section", "Release notes")
        headings = {_normalize_heading(h): c for h, c in _sections(body)
                    if h}
        content = headings.get(_normalize_heading(section), "")
        if not content.strip():
            issues.append("release-note section %r missing or empty"
                          % section)
        elif content.strip().upper() != none_word.upper() and \
                len(content.strip()) < 10:
            issues.append("release-note section is too short to be an "
                          "entry (or write %s)" % none_word)
    elif mode in ("fenced_block", "changelog_block"):
        tag = "release-note" if mode == "fenced_block" else "changelog"
        m = re.search(r"```%s[^\n]*\n(.*?)```" % tag, body, re.S)
        if not m:
            # also accept the plural tag used by some repos
            m = re.search(r"```%ss[^\n]*\n(.*?)```" % tag, body, re.S)
        if not m:
            issues.append("missing ```%s fenced block (write %s inside "
                          "if not user-facing)" % (tag, none_word))
        else:
            content = m.group(1).strip()
            if not content:
                issues.append("release-note block is empty (write %s or "
                              "a real entry)" % none_word)
            elif content.upper() != none_word.upper():
                if types:
                    tm = re.match(r"\[([A-Z]+)\]", content)
                    if not tm or tm.group(1) not in types:
                        issues.append("release-note entry must start with "
                                      "one of %s or be %s"
                                      % (["[%s]" % t for t in types],
                                         none_word))
                if len(content) < 10:
                    issues.append("release-note entry too short: %r"
                                  % content[:60])
    elif mode == "label":
        wanted = cfg.get("release_note_labels_one_of", []) or []
        command = cfg.get("release_note_label_command")
        if labels is None:
            return Check("changelog", "UNKNOWN",
                         "release note is label-gated (%s) but no "
                         "--labels supplied" % wanted,
                         "pawlish check --labels 'release notes: x'  "
                         "# or add the label with: %s" % (command or ""))
        if wanted and not any(match_any(lbl, wanted) for lbl in labels):
            issues.append("none of the release-note labels %s present "
                          "(have: %s)" % (wanted, labels or "none"))
    return _issues_check("changelog", status, issues,
                         "release note OK (%s)" % mode,
                         "add/fix the release-note entry per repo rules")
