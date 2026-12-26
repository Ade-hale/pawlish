"""pawlish CLI: check / record / proof.

Exit codes:
  check   0 = no FAIL (WARN/UNKNOWN/SKIP may exist; see summary)
          1 = at least one FAIL (with --strict, WARN/UNKNOWN also give 1)
          2 = usage / environment error (not a repo, base not found, ...)
  record  the recorded command's own exit code
  proof   0 = emitted, 1 = aborted at preview, 2 = usage error
"""
import argparse
import json
import os
import sys

from . import checks as C
from . import gate as G
from . import filechecks as F
from . import citriage as T
from . import messages as M
from . import scopechecks as S
from .gitutil import changed_files
from .gitutil import GitError, find_base, git_out, head_sha, is_repo
from .presets import builtin_names, builtin_presets, load_preset, preset_summary
from .proof import emit_proof, record as do_record

MARKS = {"PASS": "✓", "FAIL": "✗", "WARN": "!", "UNKNOWN": "?", "SKIP": "-"}


def _sarif(results, preset_name):
    """SARIF 2.1.0 log: FAIL=error, WARN/UNKNOWN=warning.

    Checks are branch-level, not line-level, so results carry no
    physical location; consumers that need one (GitHub code
    scanning) still ingest the run, and the exit code remains the
    gate. PASS/SKIP are omitted: SARIF reports findings.
    """
    levels = {"FAIL": "error", "WARN": "warning", "UNKNOWN": "warning"}
    rules, seen, sarif_results = [], set(), []
    for c in results:
        if c.status not in levels:
            continue
        if c.name not in seen:
            seen.add(c.name)
            rules.append({
                "id": c.name,
                "name": c.name,
                "shortDescription": {"text": "pawlish %s check" % c.name},
                "defaultConfiguration": {"level": levels[c.status]},
            })
        message = c.detail + (("\nfix: %s" % c.fix) if c.fix else "")
        sarif_results.append({
            "ruleId": c.name,
            "level": levels[c.status],
            "message": {"text": message},
            "partialFingerprints": {
                "pawlishCheck": "%s/%s" % (preset_name, c.name)},
            "properties": {"status": c.status, "preset": preset_name},
        })
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "pawlish",
                "version": "0.1.0",
                "informationUri": "https://github.com/Ade-hale/pawlish",
                "rules": rules,
            }},
            "results": sarif_results,
        }],
    }


def _annotation_escape(text, prop=False):
    text = text.replace("%", "%25").replace("\r", "%0D") \
        .replace("\n", "%0A")
    if prop:
        text = text.replace(":", "%3A").replace(",", "%2C")
    return text


def _annotations(results):
    """GitHub/Gitea/Forgejo workflow commands, one per finding."""
    kinds = {"FAIL": "error", "WARN": "warning", "UNKNOWN": "warning"}
    lines = []
    for c in results:
        if c.status not in kinds:
            continue
        message = c.detail + ((" fix: %s" % c.fix) if c.fix else "")
        lines.append("::%s title=%s::%s" % (
            kinds[c.status],
            _annotation_escape("pawlish %s" % c.name, prop=True),
            _annotation_escape(message)))
    return lines


def _overall(results, strict=False):
    statuses = [c.status for c in results]
    if "FAIL" in statuses:
        return "FAIL"
    if any(s in ("WARN", "UNKNOWN") for s in statuses):
        return "WARN"
    if statuses and all(s == "SKIP" for s in statuses):
        return "WARN"
    return "PASS"


def _repo_root(path):
    repo = os.path.abspath(path)
    if os.path.isdir(repo) and is_repo(repo):
        try:
            return git_out(repo, "rev-parse", "--show-toplevel").strip() or repo
        except GitError:
            return repo  # bare repo: no worktree root
    return repo


def run_check(args):
    repo = _repo_root(args.repo)
    if not os.path.isdir(repo) or not is_repo(repo):
        print("error: %s is not a git repository" % repo, file=sys.stderr)
        return 2
    if head_sha(repo, args.branch) is None:
        print("error: branch/ref %r has no commit (empty repo?)"
              % args.branch, file=sys.stderr)
        return 2
    try:
        preset = load_preset(args.preset, args.preset_file)
    except (ValueError, OSError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    requested_base = args.base or preset.base_branch
    base, found = find_base(repo, requested_base)
    if not found:
        print("error: base ref %r not found in this repo (try --base)"
              % base, file=sys.stderr)
        return 2
    try:
        merge_base = git_out(repo, "merge-base", base, args.branch).strip()
    except GitError as exc:
        print("error: cannot find merge-base of %s and %s: %s"
              % (base, args.branch, exc), file=sys.stderr)
        return 2

    body, title = None, args.title
    if args.body_file:
        try:
            with open(args.body_file, encoding="utf-8") as fh:
                body = fh.read()
        except OSError as exc:
            print("error: cannot read --body-file: %s" % exc, file=sys.stderr)
            return 2
    comment = None
    if getattr(args, "comment_file", None):
        try:
            with open(args.comment_file, encoding="utf-8") as fh:
                comment = fh.read()
        except OSError as exc:
            print("error: cannot read --comment-file: %s" % exc,
                  file=sys.stderr)
            return 2
    pr_note = None
    if args.pr is not None:
        pr_body, pr_title, err = C.fetch_pr_body(args.pr)
        if err:
            pr_note = "gh could not read PR #%d: %s" % (args.pr, err)
        else:
            body = pr_body if body is None else body
            title = title or pr_title

    commits = C._commits(repo, merge_base, args.branch)
    labels = [ln.strip() for ln in (args.labels or "").split(",")
              if ln.strip()] if args.labels is not None else None
    changed = changed_files(repo, merge_base, args.branch)
    changed_paths = list(changed)
    legal = preset.section("legal")
    results = []
    def add(name, fn):
        if preset.mode(name) != "off":
            results.append(fn())
    add("worktree", lambda: C.check_worktree(repo))
    # [legal] mode=dco activates the DCO check even without [checks]
    if preset.mode("dco") != "off" or legal.get("mode") == "dco":
        results.append(C.check_dco(
            commits, preset.mode("dco")
            if preset.mode("dco") != "off" else "required",
            exemptions=preset.table_array("author_exemptions")))
    add("verified", lambda: C.check_verified(repo, commits,
                                             preset.mode("verified")))
    add("behind", lambda: C.check_behind(repo, base, args.branch,
                                         preset.mode("behind"),
                                         args.base_max_age_days))
    add("conflicts", lambda: C.check_conflicts(repo, base, args.branch,
                                               preset.mode("conflicts"),
                                               args.base_max_age_days))
    add("secrets", lambda: C.check_secrets(repo, merge_base, args.branch,
                                           preset.mode("secrets")))
    # --- schema v2 checks: configuring the section activates the check;
    # generic presets configure none of them and stay silent.
    if preset.has_section("title") or preset.has_section("commits") \
            or preset.mode("commit_message") != "off":
        results.append(M.check_commit_message(
            repo, merge_base, args.branch, preset, title=title, body=body,
            changed_paths=changed_paths))
    # Title/template/disclosure/issue-link also run when the user explicitly
    # supplied the input, even if the preset leaves them off.
    if preset.mode("title") != "off" or title:
        results.append(M.check_title_v2(title, preset, changed_paths))
    pr_body = preset.section("pr_body")
    semantic_keys = {"checklist_must_check", "checklist_required_first_n",
                     "exactly_one_groups",
                     "placeholders", "forbidden_sections",
                     "min_description_words", "required_commands",
                     "required_sections"}
    if preset.mode("template") != "off" or (body is not None and not (
            semantic_keys & set(pr_body))):
        results.append(C.check_template(repo, body,
                                        preset.mode("template")
                                        if preset.mode("template") != "off"
                                        else "warn"))
    if preset.mode("body_semantics") != "off" or \
            semantic_keys & set(pr_body) or \
            preset.table_array("conditional_sections") or \
            any(k.startswith(("command_values_", "field_enums_"))
                for k in pr_body):
        results.append(M.check_body_semantics(preset, body, title))
    if preset.has_section("ai") or preset.mode("ai_disclosure") != "off":
        results.append(M.check_ai_policy(
            preset, body, commits,
            legacy_mode=preset.mode("ai_disclosure")))
    if preset.mode("issue_link") != "off" or body is not None \
            or pr_body.get("issue_link_mode"):
        results.append(M.check_issue_link_v2(
            preset, body, title,
            legacy_mode=preset.mode("issue_link")
            if preset.mode("issue_link") != "off" else "warn"))
    if preset.has_section("branch") or preset.table_array(
            "branch_routing_rules") or preset.mode("target_branch") != "off":
        results.append(M.check_target_branch(
            preset, base, title=title, labels=labels,
            changed_paths=changed_paths))
    if pr_body.get("release_note", "none") != "none" \
            or preset.table_array("fragments") \
            or preset.mode("changelog") != "off":
        results.append(M.check_changelog(
            preset, repo, changed, title=title, body=body, labels=labels))
    if pr_body.get("homu_ignore"):
        results.append(S.check_homu_ignore(preset, body))
    if preset.section("path_rules").get("lockfile_scope", "off") \
            != "off":
        results.append(S.check_lockfile_scope(
            preset, repo, changed, merge_base, args.branch))
    if preset.table_array("companion"):
        results.append(F.check_companion(preset, changed, body))
    if preset.table_array("generated"):
        results.append(F.check_generated(preset, changed))
    if preset.has_section("path_rules") or preset.table_array("lockfile"):
        results.append(F.check_path_rules(preset, changed, repo,
                                          merge_base, args.branch))
    if legal.get("license_header", "off") != "off" \
            or preset.table_array("license_header"):
        results.append(F.check_license_header(preset, repo, changed))
    if preset.table_array("commands"):
        results.append(F.check_command_coverage(
            preset, repo, args.branch, changed))
    process = preset.section("process")
    if any(k in process for k in ("size_warn_lines", "size_warn_files",
                                  "size_fail_lines", "size_fail_files",
                                  "stack_max", "scope_warn_dirs",
                                  "trivial_pr")) \
            or preset.mode("pr_size") != "off":
        results.append(F.check_pr_size(
            preset, repo, merge_base, args.branch, changed, len(commits)))
    if pr_body.get("screenshots_when_globs"):
        results.append(F.check_media_evidence(preset, changed, body))
    if pr_body.get("api_globs") or process.get("breaking_api_globs") \
            or preset.section("path_rules").get("api_globs") \
            or preset.mode("breaking_change") != "off":
        results.append(F.check_breaking_change(
            preset, changed, title, body, commits))
    if process.get("design_gate", "none") != "none" \
            or process.get("draft_policy") in ("forbidden", "no_triage") \
            or process.get("external_pr") in ("closed",
                                              "collaborator_only",
                                              "help_wanted_only") \
            or process.get("occupancy_recheck") \
            or process.get("new_contributor_pr_cap") \
            or process.get("ok_to_test_gate") \
            or process.get("cla_label_may_conflict") \
            or process.get("review_trigger") \
            or process.get("perf_benchmark_trigger") \
            or process.get("review_platform") \
            or process.get("external_ci") \
            or process.get("stale_after_days") \
            or process.get("sibling_implementations") \
            or process.get("negative_control_matrix") \
            or process.get("perf_size_evidence") \
            or process.get("fixup_commits") \
            or process.get("ci_skip_title_prefix") \
            or process.get("pr_stack_max") \
            or process.get("backport_title") \
            or process.get("backport_by_maintainer") \
            or process.get("pr_body_hint") \
            or process.get("ai_title_marker") \
            or process.get("edited_review_reread") \
            or process.get("reuse_existing_parser") \
            or process.get("mock_keep_production_path") \
            or process.get("proof_spec_table") \
            or process.get("saved_data_compat_decision") \
            or process.get("sibling_char_class_matrix") \
            or process.get("patch_narrowing_coverage") \
            or process.get("conflict_resolution_route") \
            or process.get("first_contributor_ci_approval") \
            or any("/patches/" in ("/" + x) and x.endswith(".patch")
                   for x in changed_paths) \
            or process.get("labels_suggest"):
        results.append(F.check_process_reminders(
            preset, changed, len(commits), title))
    add("proof", lambda: C.check_proof(repo, args.branch,
                                       preset.mode("proof"),
                                       preset=preset, body=body))
    # Hard gate phase 1: runs on --gate, when .pawlish/gate.toml
    # exists, or when the preset forces it ([gate] mode="required").
    # A supplied comment draft always gets the trigger check.
    gate_summary = None
    gate_file = getattr(args, "gate_file", None)
    if G.gate_active(preset, getattr(args, "gate", False),
                     G.gate_path(repo, gate_file)):
        gate_checks, gate_summary = G.run_gate_checks(
            repo, args.branch, merge_base, changed, preset, body,
            comment, gate_file=gate_file)
        results.extend(gate_checks)
    elif comment is not None and \
            preset.section("process").get("review_trigger"):
        results.append(G._check_review_trigger(preset, comment))
    if getattr(args, "ci_failures_file", None):
        try:
            with open(args.ci_failures_file, encoding="utf-8") as fh:
                ci_lines = fh.read().splitlines()
            results.append(T.check_ci_triage(ci_lines, changed_paths))
        except OSError as exc:
            results.append(C.Check("ci-triage", "UNKNOWN",
                                   "cannot read --ci-failures-file: %s" % exc,
                                   "point it at a file of failing test names"))
    # CLA: typed legal modes drive the reminder; legal=none/dco silences
    # it even if an old preset left checks.cla on.
    legal_mode = legal.get("mode")
    if legal_mode in ("cla", "cla_dual", "originality"):
        names = legal.get("cla_names") or [legal_mode]
        url = legal.get("cla_url")
        results.append(C.Check(
            "cla", "WARN",
            "repo requires %s%s; pawlish cannot verify signing status "
            "locally%s" % (", ".join(names),
                           " (dual CLA: both bots must pass)"
                           if legal_mode == "cla_dual" else "",
                           "; author email must match the CLA signature"
                           if legal.get("email_must_match") else ""),
            "sign via %s before opening the PR" % (url or "the CLA bot")))
    elif legal_mode is None:
        add("cla", lambda: C.check_cla(preset))
    for warning in preset.warnings:
        results.append(C.Check("preset", "WARN",
                               "preset %s: %s" % (preset.source, warning),
                               "fix the preset file; unknown fields are "
                               "ignored, not guessed"))
    if pr_note:
        results.append(C.Check("pr-body", "UNKNOWN", pr_note,
                               "install/auth gh, or use --body-file"))

    overall = _overall(results)
    counts = {s: sum(1 for c in results if c.status == s)
              for s in ("PASS", "FAIL", "WARN", "UNKNOWN", "SKIP")}
    if args.json:
        print(json.dumps({
            "repo": repo, "base": base, "branch": args.branch,
            "merge_base": merge_base,
            "preset": {"name": preset.name, "source": preset.source,
                       "last_verified": preset.last_verified},
            "checks": [c.as_dict() for c in results],
            "gate": gate_summary,
            "summary": counts, "result": overall,
        }, indent=2, ensure_ascii=False))
    elif getattr(args, "sarif", False):
        print(json.dumps(_sarif(results, preset.name),
                         indent=2, ensure_ascii=False))
    elif getattr(args, "annotations", False):
        for line in _annotations(results):
            print(line)
        print("result: %s (%s)" % (
            overall, ", ".join("%d %s" % (v, k.lower())
                               for k, v in counts.items() if v)))
    elif args.markdown:
        print("## pawlish check (preset: %s, base: %s)\n"
              % (preset.name, base))
        print("| | check | detail |")
        print("|---|---|---|")
        for c in results:
            detail = c.detail.replace("|", "\\|")
            if c.fix:
                detail += "<br>fix: `%s`" % c.fix.replace("|", "\\|")
            print("| %s %s | %s | %s |" % (MARKS[c.status], c.status,
                                           c.name, detail))
        print("\nresult: **%s** (%s)" % (
            overall, ", ".join("%d %s" % (v, k.lower())
                               for k, v in counts.items() if v)))
    else:
        print("pawlish: %s (preset %s, base %s, merge-base %s)"
              % (repo, preset.name, base, merge_base[:7]))
        for c in results:
            print("[%s] %-14s %s" % (MARKS[c.status], c.name, c.detail))
            if c.fix and c.status != "PASS":
                print("               fix: %s" % c.fix)
        print("result: %s (%s)" % (
            overall, ", ".join("%d %s" % (v, k.lower())
                               for k, v in counts.items() if v)))
    if overall == "FAIL":
        return 1
    if args.strict and overall == "WARN":
        return 1
    return 0


def run_triage_ci(args):
    lines = list(args.failure or [])
    if args.failures_file:
        try:
            with open(args.failures_file, encoding="utf-8") as fh:
                lines += fh.read().splitlines()
        except OSError as exc:
            print("error: cannot read --failures-file: %s" % exc,
                  file=sys.stderr)
            return 2
    if not lines and not sys.stdin.isatty():
        lines = sys.stdin.read().splitlines()
    lines = [ln for ln in lines if ln.strip()]
    if not lines:
        print("error: no failure lines (use --failure, --failures-file, "
              "or stdin)", file=sys.stderr)
        return 2
    changed = list(args.changed or [])
    if not changed:
        repo = _repo_root(args.repo)
        if not os.path.isdir(repo) or not is_repo(repo):
            print("error: %s is not a git repository "
                  "(or pass --changed)" % repo, file=sys.stderr)
            return 2
        base, found = find_base(repo, args.base or "origin/HEAD")
        if not found:
            print("error: base ref %r not found (try --base/--changed)"
                  % base, file=sys.stderr)
            return 2
        try:
            merge_base = git_out(repo, "merge-base", base,
                                 args.branch).strip()
        except GitError as exc:
            print("error: cannot find merge-base: %s" % exc,
                  file=sys.stderr)
            return 2
        changed = list(changed_files(repo, merge_base, args.branch))
    report = T.triage_failures(lines, changed)
    draft = T.comment_draft(report)
    if args.json:
        print(json.dumps(dict(report, comment_draft=draft),
                         indent=2, ensure_ascii=False))
    elif args.markdown:
        print("## pawlish ci-triage\n")
        for r in report["failures"]:
            print("- **%s** `%s`" % (r["verdict"], r["failure"]))
            for ev in r["evidence"]:
                print("  - %s" % ev)
            print("  - suggestion: %s" % r["suggestion"])
        if draft:
            print("\n### PR comment draft\n\n" + draft)
    else:
        for r in report["failures"]:
            print("[%s] %s" % (r["verdict"], r["failure"]))
            for ev in r["evidence"]:
                print("  evidence: %s" % ev)
            print("  suggestion: %s" % r["suggestion"])
        c = report["summary"]
        print("summary: %d related, %d unrelated, %d unknown, %d skipped"
              % (c["related"], c["unrelated"], c["unknown"],
                 c.get("skipped", 0)))
        if draft:
            print("\nPR comment draft:\n" + draft)
    return 1 if report["summary"]["related"] else 0


def run_list_presets(args):
    rows = [preset_summary(p) for p in builtin_presets()]
    if getattr(args, "json", False):
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return 0
    print("built-in presets (%d):" % len(rows))
    for r in rows:
        print("  %-18s legal=%-18s title=%-22s ai=%-18s changelog=%-28s "
              "target=%-8s verified=%s" % (
                  r["name"], r["legal"], r["title_grammar"], r["ai_mode"],
                  r["changelog"], r["target_branch"] or "-",
                  r["last_verified"]))
        if r["description"]:
            print("  %-18s %s" % ("", r["description"]))
    print("use: pawlish check --preset <name>   "
          "(custom: --preset-file <path.toml>)")
    return 0


def run_record(args):
    repo = _repo_root(args.repo)
    if not is_repo(repo):
        print("error: %s is not a git repository" % repo, file=sys.stderr)
        return 2
    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("error: record needs a command: pawlish record -- <cmd>",
              file=sys.stderr)
        return 2
    rec, code = do_record(
        repo, command, label=args.label,
        kind="negative_control" if args.negative_control else "test",
        not_tested=args.not_tested)
    print("recorded: %s -> exit %d in %.2fs at %s (.pawlish/records.jsonl)"
          % (rec["command"], code, rec["duration_s"],
             (rec["head"] or "no-commit")[:7]))
    if code != 0:
        print("note: recorded command failed; proof will show FAIL",
              file=sys.stderr)
    return code


def run_proof(args):
    repo = _repo_root(args.repo)
    if not is_repo(repo):
        print("error: %s is not a git repository" % repo, file=sys.stderr)
        return 2
    text = emit_proof(repo, branch=args.branch, assume_yes=args.yes,
                      output=args.output)
    if text is None:
        return 1
    if not args.output:
        print(text)
    else:
        print("proof written to %s (review before pasting)" % args.output,
              file=sys.stderr)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="pawlish",
        description="Pawlish (一把过): polish it before the bot pounces — "
                    "deterministic PR branch pre-flight checks plus proof "
                    "recording.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="run branch-state checks")
    p.add_argument("--repo", default=".")
    p.add_argument("--base", default=None,
                   help="base ref (default: preset base, else origin/HEAD, "
                        "else origin/main|master|dev)")
    p.add_argument("--branch", default="HEAD")
    p.add_argument("--preset", default=None,
                   help="built-in preset: %s" % ", ".join(builtin_names()))
    p.add_argument("--preset-file", default=None,
                   help="path to a custom preset TOML")
    p.add_argument("--title", default=None, help="proposed PR title")
    p.add_argument("--body-file", default=None,
                   help="file containing the proposed PR body")
    p.add_argument("--labels", default=None,
                   help="comma-separated PR labels (for label-gated "
                        "release notes / branch routing)")
    p.add_argument("--pr", type=int, default=None,
                   help="read title/body from PR number N via gh (optional)")
    p.add_argument("--base-max-age-days", type=float, default=7.0,
                   help="remote base older than this (by last fetch) is stale")
    p.add_argument("--ci-failures-file", default=None,
                   help="file of CI failing test names, one per line; "
                        "adds ci-triage (related vs upstream flaky)")
    p.add_argument("--strict", action="store_true",
                   help="WARN/UNKNOWN also exit 1")
    p.add_argument("--gate", action="store_true",
                   help="run the hard gate: .pawlish/gate.toml "
                        "declarations bound to head (proof spec, "
                        "residual anchors, patch coverage, waivers)")
    p.add_argument("--gate-file", default=None,
                   help="gate declaration file (default: "
                        "<repo>/.pawlish/gate.toml)")
    p.add_argument("--comment-file", default=None,
                   help="draft PR comment file; checked for the "
                        "preset's exact review trigger")
    fmt = p.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true")
    fmt.add_argument("--markdown", action="store_true")
    fmt.add_argument("--sarif", action="store_true",
                     help="SARIF 2.1.0 findings (GitHub code scanning, "
                          "GitLab/Azure SARIF ingestion)")
    fmt.add_argument("--annotations", action="store_true",
                     help="GitHub/Gitea/Forgejo workflow-command "
                          "annotations")
    p.set_defaults(fn=run_check)

    p = sub.add_parser("triage-ci",
                       help="judge CI failures against the change scope "
                            "(related vs unrelated upstream flaky)")
    p.add_argument("--repo", default=".")
    p.add_argument("--base", default=None)
    p.add_argument("--branch", default="HEAD")
    p.add_argument("--failure", action="append",
                   help="one failing test identifier (repeatable)")
    p.add_argument("--failures-file", default=None,
                   help="file of failing test names, one per line")
    p.add_argument("--changed", action="append",
                   help="changed file path (repeatable; overrides git diff)")
    fmt = p.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true")
    fmt.add_argument("--markdown", action="store_true")
    p.set_defaults(fn=run_triage_ci)

    p = sub.add_parser("record", help="run a test command and record proof")
    p.add_argument("--repo", default=".")
    p.add_argument("--label", default=None)
    p.add_argument("--negative-control", action="store_true",
                   help="record a negative control (repro/control run "
                        "that should fail or stay clean without the fix)")
    p.add_argument("--not-tested", default=None,
                   help="declare what was not tested; rendered in proof")
    p.add_argument("command", nargs=argparse.REMAINDER,
                   help="command after --")
    p.set_defaults(fn=run_record)

    p = sub.add_parser("proof", help="emit Markdown proof block")
    p.add_argument("--repo", default=".")
    p.add_argument("--branch", default="HEAD")
    p.add_argument("--yes", action="store_true",
                   help="skip preview confirmation (still review it)")
    p.add_argument("--output", default=None)
    p.set_defaults(fn=run_proof)

    p = sub.add_parser("mcp", help="serve pawlish as an MCP server "
                                   "(stdio JSON-RPC)")
    p.set_defaults(fn=lambda args: __import__(
        "pawlish.mcp", fromlist=["serve"]).serve())

    p = sub.add_parser("config", help="validate configuration")
    config_sub = p.add_subparsers(dest="config_cmd", required=True)
    pv = config_sub.add_parser(
        "validate", help="validate a custom preset/config TOML "
                         "against the schema and locked safety "
                         "boundaries")
    pv.add_argument("file", help="path to the preset TOML file")
    pv.add_argument("--json", action="store_true")
    pv.set_defaults(fn=lambda args: __import__(
        "pawlish.configgov", fromlist=["run_config_validate"]
    ).run_config_validate(args))

    p = sub.add_parser("presets", help="list built-in presets")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=run_list_presets)
    p = sub.add_parser("list-presets", help="list built-in presets")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=run_list_presets)

    if argv is None:
        argv = sys.argv[1:]
    if "--list-presets" in argv:
        class _A:
            json = "--json" in argv
        return run_list_presets(_A())
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
