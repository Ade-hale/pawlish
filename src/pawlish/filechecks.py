"""Schema-v2 file-obligation checks (M4): companion files, generated
pairs, forbidden/frozen paths, lockfile sync, test pairing, license
headers, command proof coverage, PR size, media evidence, breaking
change cross-check, process reminders.

All heuristic checks default to WARN. command_coverage NEVER executes
preset commands -- it only reads .pawlish/records.jsonl. A preset is
untrusted input from a repository; executing it would be a supply-chain
hole in a tool whose whole point is pre-PR safety.
"""
import os
import re

from .checks import Check, _body_headings, _normalize_heading
from .gitutil import diff_stats, git_out, head_sha, match_any
from .messages import _issues_check
from .proof import load_records

TEST_PATH = re.compile(
    r"(?i)(^|/)(tests?|__tests__|fixtures?|testdata|spec|e2e)(/|$)"
    r"|\.(test|spec)([.-][a-z]+)?\.[a-z]+$|_test\.[a-z]+$|test_[^/]+$")
CODE_EXT = (".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".java", ".rs",
            ".c", ".cc", ".cpp", ".h", ".rb", ".php", ".swift", ".kt",
            ".scala", ".cs")


def _entry_status(preset, check, section, entry=None, default="warn"):
    if entry and entry.get("severity"):
        sev = entry["severity"]
        return None if sev == "off" else ("FAIL" if sev in
                                           ("fail", "required") else "WARN")
    return preset.status_for(check, section=section, default=default)


def check_companion(preset, changed, body=None):
    entries = preset.table_array("companion")
    if not entries:
        return Check("companion", "SKIP", "no companion rules configured")
    paths = list(changed)
    issues, status = [], "WARN"
    for entry in entries:
        when = entry.get("when_globs", []) or []
        if not any(match_any(p, when) for p in paths):
            continue
        require = entry.get("require_globs", []) or []
        satisfied = any(match_any(p, require) for p in paths)
        link = entry.get("require_body_link")
        if not satisfied and link and body and re.search(link, body):
            satisfied = True
        if not satisfied:
            sev = _entry_status(preset, "companion", None, entry)
            if sev is None:
                continue
            if sev == "FAIL":
                status = "FAIL"
            issues.append("%s: changed %s but none of %s changed%s"
                          % (entry.get("label") or "companion",
                             ", ".join(p for p in paths
                                       if match_any(p, when))[:80],
                             require,
                             " and no body link matches %r" % link
                             if link else ""))
    return _issues_check("companion", status, issues,
                         "companion file obligations satisfied",
                         "add the companion change (or link it in the body)")


def check_generated(preset, changed):
    entries = preset.table_array("generated")
    if not entries:
        return Check("generated", "SKIP", "no generated-pair rules")
    paths = list(changed)
    issues, status = [], "WARN"
    for entry in entries:
        source = entry.get("source_globs", []) or []
        generated = entry.get("generated_globs", []) or []
        src_hit = [p for p in paths if match_any(p, source)]
        gen_hit = [p for p in paths if match_any(p, generated)]
        sev = _entry_status(preset, "generated", None, entry)
        if sev is None:
            continue
        if sev == "FAIL":
            status = "FAIL"
        regen = entry.get("regen_command")
        hint = ("; run `%s` and include the output" % regen) if regen else ""
        if src_hit and not gen_hit:
            issues.append("source changed (%s) but generated output %s "
                          "did not%s" % (", ".join(src_hit[:3]), generated,
                                         hint))
        elif gen_hit and not src_hit:
            issues.append("generated file edited directly (%s) without "
                          "its source %s; hand edits will be overwritten%s"
                          % (", ".join(gen_hit[:3]), source, hint))
    return _issues_check("generated", status, issues,
                         "generated/source pairs are in sync",
                         "regenerate instead of hand-editing generated files")


def check_path_rules(preset, changed, repo=None, merge_base=None,
                     branch=None):
    cfg = preset.section("path_rules")
    status = preset.status_for("path_rules", section="path_rules")
    if status is None:
        return Check("path_rules", "SKIP", "disabled by preset")
    paths = list(changed)
    issues = []
    for path in paths:
        if match_any(path, cfg.get("forbidden_paths", []) or []):
            issues.append("forbidden path changed: %s" % path)
        if match_any(path, cfg.get("frozen_paths", []) or []):
            issues.append("frozen path changed: %s (released API/history "
                          "must not be edited)" % path)
    # lockfile pairs: manifest without lock (or vice versa)
    pairs = list(cfg.get("lockfile_pairs", []) or [])
    for entry in preset.table_array("lockfile"):
        if entry.get("manifest") and entry.get("lockfile"):
            pairs.append([entry["manifest"], entry["lockfile"]])
    for pair in pairs:
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
            continue
        a, b = pair
        a_hit = any(match_any(p, [a]) for p in paths)
        b_hit = any(match_any(p, [b]) for p in paths)
        if a_hit != b_hit:
            issues.append("lockfile out of sync: %s changed but %s did "
                          "not (or vice versa)" % (a, b))
    # test pairing (heuristic, WARN unless preset says required)
    pairing = cfg.get("test_pairing", "off")
    if pairing != "off":
        source_globs = cfg.get("source_globs") or \
            ["**/*" + ext for ext in CODE_EXT]
        code = [p for p in paths if match_any(p, source_globs)
                and not TEST_PATH.search(p)]
        tests = [p for p in paths if TEST_PATH.search(p)
                 or match_any(p, cfg.get("test_globs", []) or [])]
        if code and not tests:
            issues.append("code changed (%s) with no test change; repos "
                          "bounce untested changes" % ", ".join(code[:3]))
            if pairing == "required":
                status = "FAIL"
    # Coverage balance (lesson 2026-12, grpc-java codecov/patch red
    # while tests were green): test files changing is not enough --
    # new production lines need test lines in proportion. Heuristic
    # WARN only; a real coverage report remains the authority.
    ratio_min = cfg.get("test_line_ratio_min")
    if ratio_min and repo and merge_base and branch:
        prod_added = test_added = 0
        try:
            numstat = git_out(repo, "diff", "--numstat", "--no-renames",
                              "%s...%s" % (merge_base, branch))
        except Exception:
            numstat = ""
        for line in numstat.splitlines():
            parts = line.split("\t")
            if len(parts) < 3 or not parts[0].isdigit():
                continue
            added, path = int(parts[0]), parts[-1].strip().strip('"')
            if TEST_PATH.search(path):
                test_added += added
            elif any(path.endswith(ext) for ext in CODE_EXT):
                prod_added += added
        gate = cfg.get("coverage_gate", "warn")
        if gate != "off" and prod_added >= 20 and \
                test_added < prod_added * float(ratio_min):
            if gate == "required":
                status = "FAIL"
            issues.append(
                "coverage balance: %d production line(s) added vs %d "
                "test line(s) (min ratio %.2f); coverage gate here is "
                "%s%s -- cover every new branch"
                % (prod_added, test_added, float(ratio_min), gate,
                   " (codecov/patch bounces this even when tests pass)"
                   if gate == "required" else
                   " (warning-only in this repo; still state uncovered "
                   "branches in the proof)"))
    return _issues_check("path_rules", status, issues,
                         "path rules OK (forbidden/frozen/lockfile/tests)",
                         "fix the path issues listed above")


def _header_matches(head, template):
    if template:
        pattern = re.escape(template).replace(
            re.escape("{year}"), r"\d{4}(?:\s*[-–]\s*\d{4})?")
        return bool(re.search(pattern, head, re.I))
    return bool(re.search(r"(?i)copyright|spdx-license-identifier|"
                          r"licensed under", head))


def check_license_header(preset, repo, changed):
    legal = preset.section("legal")
    entries = preset.table_array("license_header")
    mode = legal.get("license_header", "off")
    if mode == "off" and not entries:
        return Check("license_header", "SKIP",
                     "no license-header rule configured")
    status = preset.status_for("license_header", section="legal",
                               default="warn" if mode == "warn" else "fail")
    if status is None:
        return Check("license_header", "SKIP", "disabled by preset")
    rules = []
    if mode != "off":
        rules.append({
            "paths": legal.get("license_header_paths") or ["**/*"],
            "extensions": legal.get("license_header_extensions") or [],
            "template": legal.get("license_header_template"),
        })
    rules += entries
    issues = []
    for path, change in sorted(changed.items()):
        if change != "A":
            continue  # only new files; old files keep their header/year
        for rule in rules:
            exts = rule.get("extensions") or []
            if exts and not any(path.endswith(e) for e in exts):
                continue
            if not match_any(path, rule.get("paths") or ["**/*"]):
                continue
            full = os.path.join(repo, path)
            try:
                with open(full, encoding="utf-8", errors="replace") as fh:
                    head = "".join(fh.readline() for _ in range(30))
            except OSError:
                continue
            if not _header_matches(head, rule.get("template")):
                issues.append("new file %s lacks the required license/"
                              "copyright header" % path)
            break
    return _issues_check("license_header", status, issues,
                         "new files carry the required license header",
                         "add the repo license header to new files")


def check_command_coverage(preset, repo, branch, changed):
    """Verify preset-declared commands were recorded at HEAD.
    NEVER executes them: a preset is untrusted repository input."""
    entries = preset.table_array("commands")
    if not entries:
        return Check("command_coverage", "SKIP",
                     "no preset commands declared")
    status = preset.status_for("command_coverage", default="warn")
    if status is None:
        return Check("command_coverage", "SKIP", "disabled by preset")
    paths = list(changed)
    records = load_records(repo)
    head = head_sha(repo, branch)
    issues = []
    for entry in entries:
        when = entry.get("when_globs", []) or []
        if when and not any(match_any(p, when) for p in paths):
            continue
        command = entry.get("command") or entry.get("name") or ""
        name = entry.get("name") or command
        match = None
        for rec in records:
            recorded = rec.get("command", "")
            if recorded == command or command in recorded or \
                    rec.get("label") == name:
                match = rec  # keep latest
        if match is None:
            issues.append("no recorded proof for %r (%s); run it via "
                          "pawlish record so the proof is bound to HEAD"
                          % (name, command))
        elif head and match.get("head") != head:
            issues.append("recorded %r is stale (at %s, HEAD %s); re-run"
                          % (name, (match.get("head") or "?")[:7],
                             head[:7]))
        elif match.get("exit_code") not in (0, None):
            issues.append("recorded %r failed (exit %s)"
                          % (name, match.get("exit_code")))
    return _issues_check(
        "command_coverage", status, issues,
        "all preset commands have fresh recorded proof at HEAD "
        "(pawlish only reads records; it never executes preset commands)",
        "pawlish record -- <command> for each missing/stale command")


def check_pr_size(preset, repo, merge_base, branch, changed,
                  commit_count):
    cfg = preset.section("process")
    status = preset.status_for("pr_size", section="process", default="warn")
    if status is None:
        return Check("pr_size", "SKIP", "disabled by preset")
    files, added, deleted = diff_stats(repo, merge_base, branch)
    lines = added + deleted
    issues = []
    warn_lines = cfg.get("size_warn_lines")
    fail_lines = cfg.get("size_fail_lines")
    warn_files = cfg.get("size_warn_files")
    fail_files = cfg.get("size_fail_files")
    if fail_lines and lines > int(fail_lines):
        issues.append("PR is %d changed lines (repo limit %d); split it"
                      % (lines, int(fail_lines)))
        status = "FAIL"
    elif warn_lines and lines > int(warn_lines):
        issues.append("PR is %d changed lines (warn over %d); large PRs "
                      "get bounced or stall in review"
                      % (lines, int(warn_lines)))
    if fail_files and files > int(fail_files):
        issues.append("PR touches %d files (repo limit %d)"
                      % (files, int(fail_files)))
        status = "FAIL"
    elif warn_files and files > int(warn_files):
        issues.append("PR touches %d files (warn over %d)"
                      % (files, int(warn_files)))
    stack_max = cfg.get("stack_max")
    if stack_max is not None and commit_count > int(stack_max):
        issues.append("stack of %d commits exceeds repo max %d"
                      % (commit_count, int(stack_max)))
    scope_dirs = cfg.get("scope_warn_dirs")
    if scope_dirs:
        tops = {p.split("/")[0] for p in changed}
        if len(tops) > int(scope_dirs):
            issues.append("PR spans %d top-level directories (%s); "
                          "single-scope PRs review faster"
                          % (len(tops), ", ".join(sorted(tops)[:6])))
    if cfg.get("trivial_pr") == "discouraged":
        trivial_max = int(cfg.get("trivial_max_lines") or 5)
        if 0 < lines <= trivial_max and files <= 2:
            issues.append("trivial-size change (%d lines); this repo "
                          "discourages trivial/typo-only PRs and may "
                          "close it" % lines)
    return _issues_check(
        "pr_size", status, issues,
        "PR size OK (%d files, +%d/-%d lines, %d commits)"
        % (files, added, deleted, commit_count),
        "split the PR or add a review guide for large changes")


def check_media_evidence(preset, changed, body):
    cfg = preset.section("pr_body")
    globs = cfg.get("screenshots_when_globs", []) or []
    if not globs:
        return Check("media_evidence", "SKIP",
                     "no screenshot rule configured")
    status = preset.status_for("media_evidence", section="pr_body",
                               default="warn")
    if status is None:
        return Check("media_evidence", "SKIP", "disabled by preset")
    hits = [p for p in changed if match_any(p, globs)]
    if not hits:
        return Check("media_evidence", "PASS",
                     "no UI paths changed; no screenshot needed")
    if body is None:
        return Check("media_evidence", "UNKNOWN",
                     "UI paths changed (%s) but no PR body supplied"
                     % ", ".join(hits[:3]),
                     "pawlish check --body-file pr-body.md")
    images = re.findall(r"!\[[^\]]*\]\([^)]+\)|<img\s|"
                        r"https?://\S+\.(?:png|jpe?g|gif|webp|mp4|mov)",
                        body, re.I)
    variants = cfg.get("screenshot_variants", []) or []
    issues = []
    if not images:
        issues.append("UI change (%s) with no screenshot/video in body"
                      % ", ".join(hits[:3]))
    for variant in variants:
        if variant.lower() not in body.lower():
            issues.append("missing %s-mode screenshot (repo wants %s)"
                          % (variant, "/".join(variants)))
    if variants and images and len(images) < len(variants):
        issues.append("only %d image(s) for %d required variants (%s)"
                      % (len(images), len(variants), "/".join(variants)))
    return _issues_check("media_evidence", status, issues,
                         "UI change carries screenshot evidence",
                         "attach before/after screenshots to the PR body")


def check_breaking_change(preset, changed, title, body, commits):
    cfg = preset.section("pr_body")
    process = preset.section("process")
    path_cfg = preset.section("path_rules")
    api_globs = (cfg.get("api_globs") or process.get("breaking_api_globs")
                 or path_cfg.get("api_globs") or [])
    status = preset.status_for("breaking_change", section="pr_body",
                               default="warn")
    if status is None:
        return Check("breaking_change", "SKIP", "disabled by preset")
    title_breaking = bool(title and re.match(
        r"^[A-Za-z]+(\([^)]+\))?!:", title.strip()))
    footer = any("BREAKING CHANGE:" in c["body"] or
                 "BREAKING-CHANGE:" in c["body"] for c in commits or [])
    section = bool(body) and "breaking changes" in _body_headings(body)
    declared = footer or section
    api_hit = [p for p in changed if match_any(p, api_globs)]
    issues = []
    if title_breaking and not declared:
        issues.append("title marks breaking (!) but no BREAKING CHANGE "
                      "footer or breaking-changes section explains it")
    if api_hit and cfg.get("breaking_section_required_when_api_changed") \
            and not declared:
        issues.append("public API paths changed (%s) with no breaking-"
                      "change declaration; state compatibility impact"
                      % ", ".join(api_hit[:3]))
    if not issues and not (api_hit or title_breaking):
        return Check("breaking_change", "SKIP",
                     "no API/breaking signal in this change")
    return _issues_check("breaking_change", status, issues,
                         "breaking-change impact is declared",
                         "add BREAKING CHANGE footer/section or state "
                         "that the change is compatible")


def check_process_reminders(preset, changed, commit_count, title=None):
    cfg = preset.section("process")
    status = preset.status_for("process_reminders", section="process",
                               default="warn")
    if status is None:
        return Check("process_reminders", "SKIP", "disabled by preset")
    notes = []
    gate = cfg.get("design_gate", "none")
    if gate != "none":
        notes.append("design gate: %s must precede this PR (pawlish "
                     "cannot verify it locally; missing it can mean "
                     "automatic close)" % gate)
    if cfg.get("draft_policy") == "forbidden":
        notes.append("repo forbids Draft PRs; open ready-for-review only")
    elif cfg.get("draft_policy") == "no_triage":
        notes.append("draft PRs are not triaged in this repo")
    external = cfg.get("external_pr")
    if external in ("closed", "collaborator_only"):
        notes.append("external PRs are %s in this repo; do not open a "
                     "fix PR -- route via issue/maintainer instead "
                     "(policy verified in preset, re-check CONTRIBUTING)"
                     % external.replace("_", " "))
    elif external == "help_wanted_only":
        notes.append("external PRs only for help-wanted issues; confirm "
                     "the label before starting")
    if cfg.get("occupancy_recheck"):
        notes.append("occupancy recheck before starting AND before "
                     "pushing: closed_by_pull_requests incl. forks, "
                     "PR search by issue number and by keywords, issue "
                     "body in full (self-claims hide at the end), every "
                     "comment (a complete patch in comments = taken), "
                     "assignee and no-new-fix-pr labels; a claim "
                     "comment means taken even with no PR")
    cap = cfg.get("new_contributor_pr_cap")
    if cap:
        notes.append("new-contributor PR cap applies%s; check your open "
                     "PR count in this repo before opening another -- "
                     "excess PRs can be auto-closed"
                     % ((" (max %s)" % cap) if isinstance(cap, int)
                        and not isinstance(cap, bool) else ""))
    if cfg.get("ok_to_test_gate"):
        notes.append("ok-to-test gate: CI may not run until a member "
                     "comments /ok-to-test; skipped/pending checks are "
                     "not failures -- ask for the gate, do not chase "
                     "phantom reds")
    if cfg.get("cla_label_may_conflict"):
        notes.append("CLA label can contradict the CLA bot; trust the "
                     "bot status (refresh via its command) over the "
                     "label alone")
    trigger = cfg.get("review_trigger")
    if trigger:
        notes.append("re-review is bot-triggered: comment exactly "
                     "'%s' after pushing a new head; plain wording "
                     "like 'Please re-review' does not trigger it, "
                     "and stale ready/proof labels drop until the "
                     "bot re-reviews the new head" % trigger)
    # Sampling 2026-12-23 (rust #168031, go #84266, node #68394,
    # react #37191): platform process the local check cannot see.
    perf = cfg.get("perf_benchmark_trigger")
    if perf:
        notes.append("perf benchmark gate: comment '%s' for a try "
                     "build + benchmark run; regressions in the "
                     "report must be justified per benchmark, a "
                     "green test suite alone does not clear them"
                     % perf)
    platform = cfg.get("review_platform")
    if platform:
        notes.append("review happens on %s, not GitHub: do not "
                     "discuss on the GitHub PR thread, and a "
                     "closed GitHub PR may mean the change merged "
                     "there -- closed is not rejected" % platform)
    ext_ci = cfg.get("external_ci")
    if ext_ci:
        notes.append("CI runs externally (%s): green GitHub checks "
                     "are not the full CI result, only "
                     "collaborators/triagers may be able to start "
                     "a run, and flaky platform failures must be "
                     "inspected before blaming this change" % ext_ci)
    stale = cfg.get("stale_after_days")
    if stale:
        close = cfg.get("stale_close_days")
        notes.append("stale auto-close: %s days of inactivity marks "
                     "the PR stale%s; a comment keeps it alive, "
                     "silence closes it even if still relevant"
                     % (stale, (" and %s more days closes it" % close)
                        if close else ""))
    # Sampling 2026-12-24 (vue #16761, angular #72234,
    # pytorch #198391, cpython #164442).
    if cfg.get("perf_size_evidence"):
        notes.append("perf/size evidence: a perf or hot-path change "
                     "needs benchmark numbers and the bundle-size "
                     "delta in the PR body, dev-only code stays in "
                     "__DEV__ branches, and a niche fix must justify "
                     "its size/perf cost")
    if cfg.get("fixup_commits"):
        notes.append("fixup commits: address review feedback as "
                     "'fixup! <original subject>' commits so the "
                     "reviewer sees only the delta; the merge script "
                     "autosquashes them -- do not amend/force-push "
                     "the original commit each round")
    ci_skip = cfg.get("ci_skip_title_prefix")
    if ci_skip:
        if title and title.strip().startswith(ci_skip):
            notes.append("title starts with %s: CI is disabled and a "
                         "check job fails to block merging without "
                         "CI; remove the prefix and push (or rerun) "
                         "before asking for merge" % ci_skip)
        else:
            notes.append("CI-skip title prefix %s disables CI while "
                         "iterating (adding it does not cancel a "
                         "running run); it must be removed before "
                         "merge" % ci_skip)
    stack_max_prs = cfg.get("pr_stack_max")
    if stack_max_prs:
        notes.append("PR stacks stay small: at most %s PRs in a "
                     "stack, land the bottom before adding more on "
                     "top, and put the CI-skip prefix on PRs that do "
                     "not need CI yet" % stack_max_prs)
    backport = cfg.get("backport_title")
    if backport:
        notes.append("backport PRs (against a release branch, not "
                     "the default branch) are titled %s -- the "
                     "trailing number is the original PR number, "
                     "not the issue" % backport)
    # Sampling 2026-12-25 (elasticsearch #171542, spring-framework
    # #37552, next.js #102507, liquibase #7708).
    if cfg.get("backport_by_maintainer"):
        notes.append("backports are maintainer-side: open the PR "
                     "against the default branch only and do not "
                     "open your own backport/cherry-pick PRs -- "
                     "maintainers backport accepted changes (or "
                     "record the fix version) themselves")
    body_hint = cfg.get("pr_body_hint")
    if body_hint:
        notes.append("PR body form: %s" % body_hint)
    # Sampling 2026-12-26 (terraform #39578 + CONTRIBUTING AI
    # usage): agent submissions self-disclose with a title marker;
    # AI use is disclosed in the body and the description itself
    # must be human-crafted. Pawlish cannot tell who wrote the PR,
    # so this stays a conditional reminder, never a verdict.
    marker = cfg.get("ai_title_marker")
    if marker:
        if title and marker in title:
            notes.append("AI title marker present (%s): keep the "
                         "AI-use disclosure in the body and the "
                         "description human-crafted" % marker)
        else:
            notes.append("AI submission marker: if an LLM agent "
                         "submits this PR, put %s in the title for "
                         "expedited processing; disclose AI use in "
                         "the body either way, and keep the "
                         "description human-crafted (reason + "
                         "end-user impact, not a code retelling)"
                         % marker)
    # Lessons 2026-12-24 (openclaw #229990/#206542, memos #6866):
    # review/proof/test-shape failures a local diff check cannot see.
    if cfg.get("edited_review_reread"):
        notes.append("edited bot review: the blocking reasons may "
                     "live only in an edited review comment -- "
                     "unchanged comment count/labels do not mean "
                     "unreviewed; if re-review completes but "
                     "ready/proof labels do not return, re-read the "
                     "edited review in full, and read the rating "
                     "tier (silver/gold/diamond) separately from "
                     "the status label")
    if cfg.get("reuse_existing_parser"):
        notes.append("reuse the repo's existing parser for "
                     "Markdown/code-region scanning instead of a "
                     "hand-rolled scanner (a hand-rolled one missed "
                     "tilde fences and triple-backtick inline "
                     "spans); boundary matrix must cross fence kind "
                     "(backtick/tilde) x run length (1/2/3+) x "
                     "unclosed x escaped delimiters")
    if cfg.get("mock_keep_production_path"):
        notes.append("mock shape: a test double that re-implements "
                     "production logic (candidate check, allowlist, "
                     "catalog loading) tests a fake -- keep the real "
                     "helper in the path and replace only the inputs "
                     "below it; mock-isolation annotations being "
                     "complete does not prove the real path ran")
    if cfg.get("proof_spec_table"):
        notes.append("proof spec table: check the reviewer's proof "
                     "requirements item by item (built package vs "
                     "source run, old-version state copy vs fresh "
                     "store, saved job natural trigger vs manual "
                     "run/new job); listing residuals in the body "
                     "does not make a weaker proof meet the spec")
    if cfg.get("saved_data_compat_decision"):
        notes.append("saved-data compatibility: when a behaviour "
                     "change touches saved jobs/data and author "
                     "intent is unrecoverable (e.g. a bare token "
                     "that may be prose), frame it up front as a "
                     "maintainer either/or -- preserve old behaviour "
                     "with upgrade proof, or accept the change and "
                     "document how to mark the literal form -- "
                     "instead of letting review dig it out")
    if cfg.get("sibling_char_class_matrix"):
        notes.append("sibling character-class matrix: when two "
                     "implementations classify characters (Go/web), "
                     "compare class by class on both sides -- "
                     "Unicode Script vs Script_Extensions (e.g. "
                     "the long-vowel mark), Bopomofo, iteration "
                     "marks, halfwidth kana -- one side fixed does "
                     "not mean the classes agree")
    if cfg.get("patch_narrowing_coverage"):
        notes.append("patch narrowing: shrinking a dependency "
                     "patch to what upstream still lacks inherits "
                     "upstream's omissions; diff the narrowed patch "
                     "against the old patch's coverage -- anything "
                     "the old patch handled that upstream does not "
                     "is a regression, not a simplification")
    if cfg.get("conflict_resolution_route"):
        notes.append("conflicted branch has no Update-branch "
                     "button: resolve conflicts on the web taking "
                     "the main side to land the merge commit, then "
                     "overwrite whole files with the tested merged "
                     "tree; pushing the full tree diff instead "
                     "cannot carry workflow files or binaries and "
                     "pollutes history with a fake merge")
    if cfg.get("first_contributor_ci_approval"):
        notes.append("first-contributor CI gate: workflows may "
                     "sit at 'awaiting maintainer approval' and "
                     "mergeable=blocked with zero check runs -- "
                     "that is not a red CI; report it as waiting "
                     "on approval, never as failing checks")
    if cfg.get("sibling_implementations"):
        # memos #6866: the editor fix left the Go snippet parser with
        # the same bug; one implementation fixed != bug fixed.
        notes.append("sibling implementations: search for the same "
                     "logic in other languages/paths (frontend parser, "
                     "backend snippet/render, serializer round-trip, "
                     "webhook payload) and fix or explicitly scope "
                     "each one -- fixing one copy leaves the bug "
                     "alive in the others")
    if cfg.get("negative_control_matrix"):
        # memos #6866: treating CJK globally as punctuation fixed
        # the issue cases and 652 spec examples, yet broke mixed
        # Latin adjacency and intraword underscore; the side-aware
        # fix then broke mixed-length delimiter matches via the
        # rule of three (both caught by CodeRabbit).
        notes.append("negative-control matrix: a broad "
                     "reclassification must keep unchanged-behaviour "
                     "cases green (mixed-script adjacency both "
                     "directions, intraword delimiters, opening and "
                     "closing sides, mixed-length delimiter runs); "
                     "when widening match eligibility, keep legacy "
                     "match adjudication (e.g. the rule of three) on "
                     "the original eligibility; a spec corpus with "
                     "no cases in the new domain proves nothing "
                     "about it")
    paths = list(changed) if isinstance(changed, dict) else list(changed or [])
    if any("/patches/" in ("/" + x) and x.endswith(".patch")
           for x in paths):
        # memos #6866: parser lived in an external package, so the
        # fix landed as a pnpm patch; maintainer may prefer the
        # upstream fix + version bump instead.
        notes.append("dependency patch in diff: state why the fix "
                     "cannot land in-repo (code lives in an external "
                     "package), that a maintainer may prefer fixing "
                     "upstream and bumping the dependency, and "
                     "regenerate the lockfile patch hash; a huge "
                     "patch file from a minified bundle should say "
                     "the real change is small")
    labels = cfg.get("labels_suggest", []) or []
    if labels:
        notes.append("suggested labels: %s" % ", ".join(labels))
    if not notes:
        return Check("process_reminders", "SKIP",
                     "no process reminders configured")
    # Reminders are WARN at most: they are not locally decidable facts.
    return Check("process_reminders", "WARN", "; ".join(notes),
                 "confirm the process prerequisites before opening")
