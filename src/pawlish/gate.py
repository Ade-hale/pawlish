"""Hard gate (phase 1): structured declarations in .pawlish/gate.toml,
bound to the current head, checked deterministically.

Design contract (docs/manual.md "Hard gate"):
- Machine-verifiable declarations FAIL: proof spec vs preset spec,
  entry-matrix completeness (every entry point reaching the change
  proven or carried as an anchored residual), baseline diff
  (same input on main/old version vs branch, per entry; an
  unexplained behaviour change is a regression however green the
  new-expectation tests are), typecheck shards covering touched
  files actually run to completion (a timeout carried as residual
  is not a pass),
  residual anchors present in the PR body, exact review-trigger in a
  comment draft, dependency-patch coverage lost while narrowing,
  declaration completeness for edited-review re-read and saved-data
  compatibility, waiver shape (reason >= 20 chars, not expired),
  head binding (code moved -> re-sign).
- Heuristic shape detection (mock re-implementing production logic)
  is shadow-only WARN, never FAIL, until false-positive data says
  otherwise. House rule: heuristics warn, declarations fail.
- Waivers are per-check, reasoned, expiring, and always summarised
  in the gate check detail -- never silent.
- The gate file is local (.pawlish/gate.toml, not committed). The
  gate runs when --gate is passed, when the file exists, or when a
  preset sets [gate] mode = "required". Built-in presets ship
  mode = "opt-in" with their spec, so CI without a gate file is
  unchanged; the pre-push workflow passes --gate.
"""
import datetime
import fnmatch
import os
import re

from .checks import Check
from .gitutil import GitError, git_out, head_sha
from .presets import parse_toml
from .proof import load_records

WAIVABLE = ("proof_spec", "entry_matrix", "baseline_diff",
            "typecheck_shards", "residual_anchor",
            "review_trigger", "patch_narrowing", "mock_shape",
            "review_reread", "compat_decision")
MIN_WAIVER_REASON = 20

# Unicode script / class names whose loss from a dependency patch is
# a coverage regression, not a simplification (memos #6866: Bopomofo
# dropped when the patch narrowed to upstream's remaining gap).
SCRIPT_NAMES = (
    "Han", "Hiragana", "Katakana", "Hangul", "Bopomofo", "Latin",
    "Cyrillic", "Arabic", "Hebrew", "Greek", "Armenian", "Georgian",
    "Devanagari", "Bengali", "Tamil", "Telugu", "Kannada",
    "Malayalam", "Thai", "Lao", "Tibetan", "Mongolian", "Ethiopic",
    "Cherokee", "Runic", "Ogham", "Yi", "Khmer", "Myanmar",
    "Sinhala", "Gujarati", "Gurmukhi", "Oriya", "Hanunoo", "Tagalog",
    "Common", "Inherited")
_SCRIPT_RE = re.compile(r"\b(%s)\b" % "|".join(SCRIPT_NAMES))
_UNICODE_ESCAPE_RE = re.compile(r"\\p\{[^}]+\}")
_MOCK_FACTORY_RE = re.compile(
    r"\b(?:vi|jest)\.(?:mock|doMock|unstable_mockModule)\s*\(")
_MOCK_LOGIC_RE = re.compile(
    r"(\bif\s*\(|\bswitch\s*\(|\?[^:?]+:|\.(?:includes|filter|some|"
    r"every|find|map|reduce)\s*\()")
_TEST_PATH_RE = re.compile(
    r"(^|/)(tests?|__tests__|spec)(/|$)|\.(test|spec)\.[tj]sx?$|"
    r"_test\.go$|test_[^/]+\.py$|[^/]+_test\.py$")


def gate_path(repo, gate_file=None):
    if gate_file:
        if os.path.isabs(gate_file) or os.path.isfile(gate_file):
            return gate_file
        return os.path.join(repo, gate_file)
    return os.path.join(repo, ".pawlish", "gate.toml")


def gate_active(preset, explicit, path):
    if explicit:
        return True
    if preset.section("gate").get("mode") == "required":
        return True
    return os.path.isfile(path)


def _today(today=None):
    return today or datetime.date.today()


def _parse_date(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value).strip())
    except ValueError:
        return None


def _head_matches(declared, head):
    declared = str(declared or "").strip().lower()
    return bool(declared) and len(declared) >= 7 and \
        head is not None and head.lower().startswith(declared)


def _load_gate(path):
    """Return (data, error). Bad TOML is a clear FAIL, no traceback."""
    if not os.path.isfile(path):
        return None, "no gate file at %s" % path
    try:
        with open(path, encoding="utf-8") as fh:
            data = parse_toml(fh.read())
    except (OSError, ValueError) as exc:
        return None, "gate file unreadable: %s" % exc
    if not isinstance(data, dict):
        return None, "gate file top level must be a table"
    return data, None


def _waivers(data, today):
    """Return (valid {check: waiver}, problems [str])."""
    valid, problems = {}, []
    raw = data.get("waiver") or []
    if not isinstance(raw, list):
        return valid, ["[[waiver]] must be a table array"]
    for i, entry in enumerate(raw):
        if not isinstance(entry, dict):
            problems.append("waiver[%d] must be a table" % i)
            continue
        check = entry.get("check")
        reason = str(entry.get("reason") or "").strip()
        expires = _parse_date(entry.get("expires"))
        if check not in WAIVABLE:
            problems.append(
                "waiver[%d] check %r is not waivable (waivable: %s; "
                "gate head binding and waiver shape never are)"
                % (i, check, ", ".join(WAIVABLE)))
            continue
        if len(reason) < MIN_WAIVER_REASON:
            problems.append(
                "waiver for %s: reason must be at least %d characters "
                "(got %d) -- the cost of a waiver is writing why, for "
                "the reviewer who reads it later"
                % (check, MIN_WAIVER_REASON, len(reason)))
            continue
        if expires is None:
            problems.append("waiver for %s: expires must be a "
                            "YYYY-MM-DD date" % check)
            continue
        if expires < today:
            problems.append("waiver for %s expired %s; re-justify or "
                            "fix the check" % (check, expires))
            continue
        valid[check] = {"reason": reason, "expires": str(expires)}
    return valid, problems


def _residuals(data):
    raw = data.get("residual") or []
    rows, problems = [], []
    if not isinstance(raw, list):
        return rows, ["[[residual]] must be a table array"]
    seen = set()
    for i, entry in enumerate(raw):
        if not isinstance(entry, dict) or not str(
                entry.get("id") or "").strip():
            problems.append("residual[%d] needs an id" % i)
            continue
        rid = str(entry["id"]).strip()
        if rid in seen:
            problems.append("duplicate residual id %r" % rid)
            continue
        seen.add(rid)
        keywords = entry.get("keywords") or []
        if not isinstance(keywords, list) or not all(
                isinstance(k, str) for k in keywords):
            problems.append("residual %s: keywords must be a list of "
                            "strings" % rid)
            keywords = []
        rows.append({"id": rid, "keywords": keywords})
    return rows, problems


def _check_gate_file(data, error, head, waivers, waiver_problems,
                     residuals, residual_problems):
    problems = list(waiver_problems) + list(residual_problems)
    if error:
        problems.insert(0, error)
    elif not _head_matches(data.get("head"), head):
        problems.append(
            "gate head %r does not match current head %s -- code "
            "moved since signing; re-run the gate declarations "
            "against this head and update head"
            % (data.get("head"), (head or "?")[:12]))
    summary = "residuals: %s; waivers: %s" % (
        ", ".join(r["id"] for r in residuals) or "none",
        ", ".join("%s (expires %s)" % (k, v["expires"])
                  for k, v in sorted(waivers.items())) or "none")
    if problems:
        return Check("gate", "FAIL",
                     "; ".join(problems) + " [" + summary + "]",
                     "fix .pawlish/gate.toml (see manual 'Hard gate'); "
                     "waivers need a >=%d-char reason and a future "
                     "expires date" % MIN_WAIVER_REASON)
    return Check("gate", "PASS",
                 "gate declarations bound to head %s; %s"
                 % ((head or "?")[:12], summary))


def _evidence_ok(repo, head, evidence):
    evidence = str(evidence or "").strip()
    if not evidence:
        return "missing evidence"
    if evidence.startswith("record:"):
        label = evidence[len("record:"):].strip()
        for rec in load_records(repo):
            if rec.get("label") == label:
                if not _head_matches(rec.get("head"), head) and \
                        rec.get("head") != head:
                    return ("record %r is stale (recorded at %s, "
                            "head is %s)" % (label,
                                             str(rec.get("head"))[:12],
                                             (head or "?")[:12]))
                if rec.get("exit_code") != 0:
                    return "record %r exit_code=%s" % (
                        label, rec.get("exit_code"))
                return None
        return "no proof record labelled %r" % label
    path = evidence if os.path.isabs(evidence) else os.path.join(
        repo, evidence)
    if not os.path.isfile(path):
        return "evidence file not found: %s" % evidence
    return None


def _check_proof_spec(repo, head, preset, data, body, residuals):
    cfg = preset.section("gate")
    proof = (data or {}).get("proof")
    required = bool(cfg.get("proof_required"))
    if proof is None:
        if required:
            return Check("proof_spec", "FAIL",
                         "preset requires a [proof] declaration "
                         "(package/state_source/trigger/scenarios); "
                         "none in gate file",
                         "declare the proof spec in .pawlish/gate.toml")
        return Check("proof_spec", "SKIP",
                     "no [proof] declaration and preset does not "
                     "require one")
    if not isinstance(proof, dict):
        return Check("proof_spec", "FAIL", "[proof] must be a table")
    problems, notes = [], []
    for field in ("package", "state_source", "trigger", "endpoint"):
        if not str(proof.get(field) or "").strip():
            problems.append("proof.%s missing" % field)
    for field, preset_key in (("package", "proof_package"),
                              ("trigger", "proof_trigger"),
                              ("endpoint", "proof_endpoint")):
        want = cfg.get(preset_key)
        got = str(proof.get(field) or "").strip()
        if want and want != "any" and got and got != want:
            problems.append(
                "proof.%s=%r does not meet preset spec %r -- a "
                "weaker proof listed as residual is honest, a weaker "
                "proof presented as meeting spec is not"
                % (field, got, want))
    state_source = str(proof.get("state_source") or "")
    for bad in cfg.get("proof_state_source_forbidden") or []:
        if bad and bad.lower() in state_source.lower():
            problems.append(
                "proof.state_source %r contains %r, which the preset "
                "spec forbids (state must come from the old version "
                "itself, not a hand-built approximation)"
                % (state_source, bad))
    scenarios = proof.get("scenario") or []
    if not isinstance(scenarios, list):
        problems.append("[[proof.scenario]] must be a table array")
        scenarios = []
    seen = set()
    for i, entry in enumerate(scenarios):
        if not isinstance(entry, dict) or not str(
                entry.get("id") or "").strip():
            problems.append("proof.scenario[%d] needs an id" % i)
            continue
        sid = str(entry["id"]).strip()
        if sid in seen:
            problems.append("duplicate proof scenario id %r" % sid)
        seen.add(sid)
        if not str(entry.get("expect") or "").strip():
            problems.append("proof scenario %s: expect missing" % sid)
        err = _evidence_ok(repo, head, entry.get("evidence"))
        if err:
            problems.append("proof scenario %s: %s" % (sid, err))
    required_scenarios = list(proof.get("required_scenarios") or []) + \
        list(cfg.get("proof_required_scenarios") or [])
    for sid in required_scenarios:
        if sid not in seen:
            problems.append("required proof scenario %r missing "
                            "(reviewer-named scenarios are the spec)"
                            % sid)
    if required and not scenarios:
        problems.append("preset requires proof scenarios; none declared")
    # A spec miss may be carried openly as a residual anchored in the
    # body -- that is the honest path, not silence.
    spec_miss = [p for p in problems if "does not meet preset spec" in p
                 or "spec forbids" in p]
    if spec_miss and any(r["id"].startswith("proof")
                         for r in residuals):
        problems = [p for p in problems if p not in spec_miss]
        notes.append("spec miss carried as declared residual: "
                     + "; ".join(spec_miss))
    if problems:
        return Check("proof_spec", "FAIL", "; ".join(problems),
                     "meet the preset proof spec, or declare the gap "
                     "as a [[residual]] id starting 'proof' anchored "
                     "in the PR body")
    if body is not None:
        missing_words = [w for w in (proof.get("package"),
                                     proof.get("trigger"))
                         if w and str(w).split("-")[0].lower()
                         not in body.lower()]
        if missing_words:
            return Check("proof_spec", "WARN",
                         "proof declaration ok (%d scenarios) but PR "
                         "body never mentions %s -- declaration and "
                         "body should tell the same story"
                         % (len(scenarios), ", ".join(missing_words)))
    detail = "proof spec meets preset (%s, state: %s, %s, %s; " \
             "%d scenarios with evidence)" % (
                 proof.get("package"), state_source,
                 proof.get("trigger"), proof.get("endpoint"),
                 len(scenarios))
    if notes:
        detail += "; " + "; ".join(notes)
        return Check("proof_spec", "WARN", detail)
    return Check("proof_spec", "PASS", detail)


def _norm_entry(name):
    return re.sub(r"[-_]+", " ", str(name or "").strip().lower())


# Real-run method classes for entry evidence. The class is the
# first token of method ("built-gateway-natural-timer"); anything
# else (unit, vitest, mock, source, simulated...) is not a real
# run of that entry, however green.
REAL_RUN_METHODS = ("built", "live", "real", "e2e", "integration")
_UNIT_COMMAND_RE = re.compile(
    r"\b(vitest|jest|pytest|unittest|mocha|ava|tap)\b"
    r"|\b(pnpm|npm|yarn|bun)\s+(run\s+)?test\b"
    r"|\b(go|cargo|mvn|gradle|make)\s+test\b")


def _entry_evidence_problem(repo, head, name, entry):
    """Evidence must exist, be fresh, and not be a unit-test run
    dressed as a real entry run."""
    err = _evidence_ok(repo, head, entry.get("evidence"))
    if err:
        return "proof entry %s: %s" % (name, err)
    evidence = str(entry.get("evidence") or "").strip()
    if evidence.startswith("record:"):
        label = evidence[len("record:"):].strip()
        for rec in load_records(repo):
            if rec.get("label") == label:
                command = str(rec.get("command") or "")
                if _UNIT_COMMAND_RE.search(command):
                    return ("proof entry %s: evidence record %r is "
                            "a unit-test run (%r) -- every entry "
                            "must be really run (built/real "
                            "environment); unit evidence does not "
                            "count, waive entry_matrix with reason "
                            "+ expiry if it truly cannot run"
                            % (name, label, command))
                break
    return None


def _check_entry_matrix(repo, head, preset, data, body, residuals):
    """Entry-point completeness of the proof declaration.

    Lesson (#229990, three rounds): the gate verified the declared
    proof against the spec, but the declaration itself was narrow --
    built package, then old-version state, then event/stream entry
    were each added only after review named them. Proving the
    mechanism is not proving every entry point that reaches it.
    So [proof] must enumerate entries: name / expect / method /
    evidence, or a residual id carried openly in the body. A preset
    may require the dimension (entries_required) and/or name a
    required-entry vocabulary (proof_required_entries); the author
    may add reviewer-named entries via proof.required_entries.
    Which entries exist is change-specific, so no entry names are
    hardcoded here or in generic -- completeness of the declared
    matrix is checked, truth of the enumeration is signed.
    House rule (2026-12-25): every entry must be really run.
    Entry evidence must be a real-run class (method built-* /
    live-* / real-* / e2e-* / integration-*); a unit-test record
    or a residual anchor does not count as tested. The only way
    past an unrun entry is a reasoned, expiring waiver on
    entry_matrix -- visible, never silent.
    Body alignment is WARN-level: an entry the PR body never
    mentions means declaration and body tell different stories
    (the payloads.md promise wider than the entry table)."""
    cfg = preset.section("gate")
    proof = (data or {}).get("proof")
    proof = proof if isinstance(proof, dict) else {}
    entries = proof.get("entry")
    required = [str(n).strip() for n in
                list(proof.get("required_entries") or []) +
                list(cfg.get("proof_required_entries") or [])
                if str(n).strip()]
    if not cfg.get("entries_required") and not entries and \
            not required:
        return Check("entry_matrix", "SKIP",
                     "preset does not require an entry matrix and "
                     "none declared")
    if not isinstance(entries, list) or not entries:
        return Check(
            "entry_matrix", "FAIL",
            "no [[proof.entry]] entry matrix declared -- enumerate "
            "every entry point that can reach the changed code "
            "(name/expect/method/evidence, or residual id); "
            "proving one entry and letting review name the rest "
            "one round at a time is the failure this closes",
            "add [[proof.entry]] rows to .pawlish/gate.toml; "
            "every entry really run, or waived with reason + "
            "expiry -- a residual anchor alone does not pass")
    residual_ids = {r["id"] for r in residuals}
    problems, notes, seen = [], [], {}
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            problems.append("proof.entry[%d] must be a table" % i)
            continue
        name = str(entry.get("name") or entry.get("id") or "").strip()
        if not name:
            problems.append("proof.entry[%d] needs a name" % i)
            continue
        key = _norm_entry(name)
        if key in seen:
            problems.append("duplicate proof entry %r" % name)
        seen[key] = entry
        if not str(entry.get("expect") or "").strip():
            problems.append("proof entry %s: expect missing "
                            "(expected behaviour at this entry)"
                            % name)
        evidence = str(entry.get("evidence") or "").strip()
        residual = str(entry.get("residual") or "").strip()
        method = str(entry.get("method") or "").strip()
        if evidence:
            if not method:
                problems.append("proof entry %s: method missing "
                                "(real-run class first: %s-*)"
                                % (name, "/".join(REAL_RUN_METHODS)))
            elif re.split(r"[-_ ]", method.lower())[0] \
                    not in REAL_RUN_METHODS:
                problems.append(
                    "proof entry %s: method %r is not a real-run "
                    "class (%s-*) -- every entry must be really "
                    "run in a built/real environment; unit-test "
                    "or simulated evidence does not count"
                    % (name, method, "/".join(REAL_RUN_METHODS)))
            err = _entry_evidence_problem(repo, head, name, entry)
            if err:
                problems.append(err)
        if residual and not evidence:
            # A residual anchor is honesty, not a test. It does not
            # pass an entry; only a reasoned expiring waiver does.
            if residual not in residual_ids:
                problems.append(
                    "proof entry %s: residual %r is not a declared "
                    "[[residual]] id" % (name, residual))
            problems.append(
                "proof entry %s: carried only as residual %s -- "
                "a residual anchor is not a real run and does "
                "not count as tested; really run this entry, or "
                "waive entry_matrix with a >=%d-char reason and "
                "expiry" % (name, residual, MIN_WAIVER_REASON))
        if not evidence and not residual:
            problems.append(
                "proof entry %s: no evidence -- every entry must "
                "be really run (built/real environment), or "
                "waived with reason + expiry" % name)
    for name in required:
        if _norm_entry(name) not in seen:
            problems.append(
                "required proof entry %r missing from the entry "
                "matrix (preset/reviewer-named entries are the "
                "spec; add the row, proven or as residual)" % name)
    if problems:
        return Check("entry_matrix", "FAIL", "; ".join(problems),
                     "complete the [[proof.entry]] matrix: every "
                     "entry really run with evidence at this "
                     "head, or waive entry_matrix with a reason "
                     "and expiry")
    # Body alignment (WARN): declaration and body, same story.
    if body is None:
        notes.append("no PR body supplied; entry/body alignment "
                     "not checked")
    else:
        body_norm = _norm_entry(body)
        unmentioned = []
        for key, entry in seen.items():
            keywords = entry.get("body_keywords") or [key]
            if not any(_norm_entry(k) in body_norm
                       for k in keywords if str(k).strip()):
                unmentioned.append(
                    str(entry.get("name") or entry.get("id")))
        if unmentioned:
            notes.append(
                "PR body never mentions entr%s %s -- documented "
                "promise and entry table should cover the same "
                "entries (add body_keywords if the body uses "
                "other words)"
                % ("y" if len(unmentioned) == 1 else "ies",
                   ", ".join(unmentioned)))
    detail = "entry matrix complete: %d entr%s (%s)" % (
        len(seen), "y" if len(seen) == 1 else "ies",
        ", ".join(sorted(seen)))
    if notes:
        return Check("entry_matrix", "WARN",
                     detail + "; " + "; ".join(notes))
    return Check("entry_matrix", "PASS",
                 detail + ", each really run with evidence at "
                 "this head")


BASELINE_VERDICTS = ("unchanged", "intended-change")


def _norm_behaviour(value):
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def _record_problem(repo, label, check_head, head):
    """Proof-record evidence: exists, exit 0, not a unit-test run.
    Baseline records legitimately carry the old version's head, so
    head freshness is only enforced when check_head is set."""
    for rec in load_records(repo):
        if rec.get("label") == label:
            if rec.get("exit_code") != 0:
                return "record %r exit_code=%s" % (
                    label, rec.get("exit_code"))
            command = str(rec.get("command") or "")
            if _UNIT_COMMAND_RE.search(command):
                return ("evidence record %r is a unit-test run "
                        "(%r) -- baseline/typecheck evidence must "
                        "come from really running the entry / "
                        "shard, not from a unit suite"
                        % (label, command))
            if check_head and not _head_matches(rec.get("head"),
                                                head) and \
                    rec.get("head") != head:
                return ("record %r is stale (recorded at %s, "
                        "head is %s)" % (label,
                                         str(rec.get("head"))[:12],
                                         (head or "?")[:12]))
            return None
    return "no proof record labelled %r" % label


def _declared_evidence_problem(repo, head, evidence, check_head):
    evidence = str(evidence or "").strip()
    if not evidence:
        return "missing evidence"
    if evidence.startswith("record:"):
        return _record_problem(repo, evidence[len("record:"):].strip(),
                               check_head, head)
    path = evidence if os.path.isabs(evidence) else os.path.join(
        repo, evidence)
    if not os.path.isfile(path):
        return "evidence file not found: %s" % evidence
    return None


def _check_baseline_diff(repo, head, preset, data, body):
    """Baseline (oracle) diff per entry.

    Lesson (#229990, 2026-12-25): every entry was really run and
    the suite was green, yet P1 shipped -- interactive prompts
    with a backticked `$skill` reference expanded on the base and
    went literal on the branch, because the tests encoded the
    new expectation and vouched for their own assumption. Testing
    "new behaviour matches what we intended" never catches
    "old behaviour changed". So each entry needs same-input rows:
    what main / the old version actually did (baseline), what the
    branch does, and a verdict. baseline != branch with verdict
    missing or "unchanged" FAILs; "intended-change" needs a
    reason a reviewer can judge. Rows must align both ways with
    the entry matrix: a baseline row for an undeclared entry, or
    a declared entry with no baseline row, FAILs. Evidence must
    be a real run record / file, never a unit-test record.
    Which inputs matter is change-specific and signed by the
    author; completeness and internal consistency are checked."""
    cfg = preset.section("gate")
    proof = (data or {}).get("proof")
    proof = proof if isinstance(proof, dict) else {}
    rows = proof.get("baseline")
    if not cfg.get("baseline_required") and not rows:
        return Check("baseline_diff", "SKIP",
                     "preset does not require a baseline diff and "
                     "none declared")
    if not isinstance(rows, list) or not rows:
        return Check(
            "baseline_diff", "FAIL",
            "no [[proof.baseline]] rows declared -- run the same "
            "inputs on main / the old version and on the branch, "
            "per entry, and diff; tests written against the new "
            "expectation vouch for their own assumption and "
            "cannot catch an old-behaviour regression",
            "add [[proof.baseline]] rows (entry/input/baseline/"
            "branch/verdict/evidence) to .pawlish/gate.toml, or "
            "waive baseline_diff with reason + expiry")
    entries = proof.get("entry")
    entry_keys = {}
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict):
                name = str(entry.get("name") or
                           entry.get("id") or "").strip()
                if name:
                    entry_keys[_norm_entry(name)] = name
    problems, seen, covered = [], set(), set()
    intended = 0
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            problems.append("proof.baseline[%d] must be a table" % i)
            continue
        entry = str(row.get("entry") or "").strip()
        label = entry or "baseline[%d]" % i
        for field in ("entry", "input", "baseline", "branch",
                      "verdict"):
            if not str(row.get(field) or "").strip():
                problems.append("baseline %s: %s missing"
                                % (label, field))
        if entry:
            key = _norm_entry(entry)
            covered.add(key)
            if entry_keys and key not in entry_keys:
                problems.append(
                    "baseline entry %r is not in the entry matrix "
                    "(%s) -- baseline rows and [[proof.entry]] "
                    "must name the same entries"
                    % (entry, ", ".join(sorted(entry_keys.values()))))
            dup = (key, _norm_behaviour(row.get("input")))
            if dup in seen:
                problems.append("duplicate baseline row for entry "
                                "%s input %r"
                                % (entry, row.get("input")))
            seen.add(dup)
        verdict = str(row.get("verdict") or "").strip().lower()
        baseline = _norm_behaviour(row.get("baseline"))
        branch = _norm_behaviour(row.get("branch"))
        if verdict and verdict not in BASELINE_VERDICTS:
            problems.append("baseline %s: verdict %r must be one "
                            "of %s" % (label, verdict,
                                       "/".join(BASELINE_VERDICTS)))
        elif baseline and branch and baseline != branch:
            if verdict == "unchanged":
                problems.append(
                    "baseline %s: behaviour changed (%r -> %r) "
                    "but verdict is 'unchanged' -- an unexplained "
                    "diff against the old version is a "
                    "regression; fix it, or declare "
                    "verdict = \"intended-change\" with a reason "
                    "the reviewer can judge"
                    % (label, row.get("baseline"),
                       row.get("branch")))
            elif verdict == "intended-change":
                intended += 1
                reason = str(row.get("reason") or "").strip()
                if len(reason) < 10:
                    problems.append(
                        "baseline %s: intended-change needs a "
                        "reason of at least 10 characters (why "
                        "the old behaviour should change)"
                        % label)
        elif baseline and branch and baseline == branch and \
                verdict == "intended-change":
            problems.append(
                "baseline %s: verdict is 'intended-change' but "
                "baseline and branch behaviour are identical "
                "(%r) -- declare 'unchanged', or record the "
                "behaviour that actually differs"
                % (label, row.get("baseline")))
        err = _declared_evidence_problem(
            repo, head, row.get("evidence"), check_head=False)
        if err:
            problems.append("baseline %s: %s" % (label, err))
    if cfg.get("baseline_required") and not entry_keys:
        problems.append(
            "baseline diff declared but no [[proof.entry]] "
            "matrix to align it with -- enumerate the entries "
            "first, then diff each against the baseline")
    for key, name in sorted(entry_keys.items()):
        if key not in covered:
            problems.append(
                "entry %r has no baseline row -- every entry in "
                "the matrix needs a same-input old-vs-branch "
                "diff, not only a new-expectation run" % name)
    if problems:
        return Check("baseline_diff", "FAIL", "; ".join(problems),
                     "complete the [[proof.baseline]] diff: every "
                     "entry, same input on old version and "
                     "branch, verdict per row, intended changes "
                     "reasoned; or waive baseline_diff with a "
                     "reason and expiry")
    detail = ("baseline diff complete: %d row(s) across %d "
              "entr%s, %d intended change(s) reasoned, no "
              "unexplained diff" % (len(rows), len(covered),
                                    "y" if len(covered) == 1
                                    else "ies", intended))
    if body is not None and "baseline" not in body.lower():
        return Check("baseline_diff", "WARN",
                     detail + "; PR body never mentions the "
                     "baseline diff -- declaration and body "
                     "should tell the same story")
    return Check("baseline_diff", "PASS", detail)


def _check_typecheck_shards(repo, head, preset, data, changed):
    """Typecheck shards covering touched files must run to pass.

    Lesson (#229990, 2026-12-25): the services-cron tsgo shard
    timed out locally, was carried as a residual ("CI covers
    it"), and the fixture type error inside that shard shipped
    to review. A residual is not a typecheck. Each declared
    shard needs result = "pass" with evidence at this head;
    timeout / residual / skipped / fail FAILs. The only way
    past a shard that truly cannot run is a reasoned, expiring
    waiver on typecheck_shards. Optional covers = [globs]
    makes the touched-file mapping checkable: when any row
    declares covers, every changed code file must match one."""
    cfg = preset.section("gate")
    proof = (data or {}).get("proof")
    proof = proof if isinstance(proof, dict) else {}
    rows = proof.get("typecheck")
    if not cfg.get("typecheck_required") and not rows:
        return Check("typecheck_shards", "SKIP",
                     "preset does not require typecheck shard "
                     "declarations and none declared")
    if not isinstance(rows, list) or not rows:
        return Check(
            "typecheck_shards", "FAIL",
            "no [[proof.typecheck]] rows declared -- the "
            "typecheck shard(s) covering the touched files must "
            "be run to completion (split the shard if it times "
            "out); carrying an unrun shard as a residual for CI "
            "is how fixture type errors reach review",
            "add [[proof.typecheck]] rows (shard/result/"
            "evidence, optional covers) to .pawlish/gate.toml, "
            "or waive typecheck_shards with reason + expiry")
    problems, seen, cover_globs = [], set(), []
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            problems.append("proof.typecheck[%d] must be a table"
                            % i)
            continue
        shard = str(row.get("shard") or "").strip()
        label = shard or "typecheck[%d]" % i
        if not shard:
            problems.append("proof.typecheck[%d] needs a shard "
                            "name" % i)
        elif _norm_entry(shard) in seen:
            problems.append("duplicate typecheck shard %r" % shard)
        seen.add(_norm_entry(shard))
        result = str(row.get("result") or "").strip().lower()
        if not result:
            problems.append("typecheck %s: result missing" % label)
        elif result != "pass":
            problems.append(
                "typecheck %s: result %r is not \"pass\" -- an "
                "unfinished shard (timeout/residual/skipped/"
                "fail) does not count; split it and run it to "
                "completion, or waive typecheck_shards with a "
                ">=%d-char reason and expiry"
                % (label, result, MIN_WAIVER_REASON))
        err = _declared_evidence_problem(
            repo, head, row.get("evidence"), check_head=True)
        if err:
            problems.append("typecheck %s: %s" % (label, err))
        covers = row.get("covers") or []
        if covers:
            if not isinstance(covers, list) or not all(
                    isinstance(c, str) and c.strip()
                    for c in covers):
                problems.append("typecheck %s: covers must be a "
                                "list of path globs" % label)
            else:
                cover_globs.extend(c.strip() for c in covers)
    if cover_globs and changed:
        code_ext = (".ts", ".tsx", ".js", ".jsx", ".mts", ".cts",
                    ".py", ".go", ".java")
        uncovered = [p for p in sorted(changed)
                     if p.endswith(code_ext) and not any(
                         fnmatch.fnmatch(p, g)
                         for g in cover_globs)]
        if uncovered:
            problems.append(
                "changed code file(s) not covered by any "
                "declared typecheck shard covers glob: %s -- "
                "the shard covering touched files is the one "
                "that must pass" % ", ".join(uncovered))
    if problems:
        return Check("typecheck_shards", "FAIL",
                     "; ".join(problems),
                     "run every shard covering touched files to "
                     "pass with evidence at this head, or waive "
                     "typecheck_shards with a reason and expiry")
    return Check("typecheck_shards", "PASS",
                 "typecheck shard(s) passed with evidence at "
                 "this head: %s" % ", ".join(sorted(seen)))


def _check_residual_anchor(residuals, body):
    if not residuals:
        return Check("residual_anchor", "PASS",
                     "no residuals declared")
    if body is None:
        return Check("residual_anchor", "FAIL",
                     "%d residual(s) declared (%s) but no PR body "
                     "supplied to anchor them in"
                     % (len(residuals),
                        ", ".join(r["id"] for r in residuals)),
                     "pass --body-file; residuals belong in the PR "
                     "body, not only in the local report")
    missing = []
    for r in residuals:
        anchor = "<!-- pawlish:residual %s -->" % r["id"]
        if anchor in body:
            continue
        if r["keywords"] and all(k.lower() in body.lower()
                                 for k in r["keywords"]):
            continue
        missing.append(r["id"])
    if missing:
        return Check("residual_anchor", "FAIL",
                     "residual(s) not anchored in PR body: %s"
                     % ", ".join(missing),
                     "add '<!-- pawlish:residual <id> -->' next to "
                     "the residual text in the body, or declare "
                     "keywords that all appear there")
    return Check("residual_anchor", "PASS",
                 "all %d residual(s) anchored in PR body"
                 % len(residuals))


def _check_review_trigger(preset, comment):
    trigger = preset.section("process").get("review_trigger")
    if not trigger:
        return Check("review_trigger", "SKIP",
                     "preset declares no review trigger")
    if comment is None:
        return Check("review_trigger", "SKIP",
                     "no --comment-file supplied; trigger %r not "
                     "checked" % trigger)
    if trigger in comment:
        return Check("review_trigger", "PASS",
                     "comment draft contains exact trigger %r"
                     % trigger)
    return Check("review_trigger", "FAIL",
                 "comment draft does not contain exact trigger %r "
                 "-- plain wording like 'Please re-review' does not "
                 "re-run the bot and stale labels drop" % trigger,
                 "put %r verbatim in the comment" % trigger)


def _patch_coverage_tokens(text):
    """Coverage tokens from a patch file's added lines: Unicode
    property escapes and script/class names. Deliberately narrow --
    minified-bundle identifiers churn every version and would drown
    the signal; class coverage is what narrowing loses."""
    tokens = set()
    for line in text.splitlines():
        if not line.startswith("+") or line.startswith("+++"):
            continue
        tokens.update(_UNICODE_ESCAPE_RE.findall(line))
        tokens.update(_SCRIPT_RE.findall(line))
    return tokens


def _git_show(repo, ref, path):
    try:
        return git_out(repo, "show", "%s:%s" % (ref, path))
    except GitError:
        return None


def _worktree_or_ref(repo, branch, path):
    full = os.path.join(repo, path)
    if os.path.isfile(full):
        try:
            with open(full, encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            pass
    return _git_show(repo, branch, path)


def _is_patch(path):
    return path.endswith(".patch") and "/patches/" in "/" + path


def _check_patch_narrowing(repo, merge_base, branch, changed, body):
    changed = changed or {}
    modified = [p for p, s in changed.items()
                if _is_patch(p) and s == "M"]
    deleted = [p for p, s in changed.items()
               if _is_patch(p) and s == "D"]
    added = [p for p, s in changed.items()
             if _is_patch(p) and s == "A"]
    pairs = [(p, p) for p in modified]
    # Version-bump rename: old patch deleted, new patch added in the
    # same directory. Pair by longest common basename prefix.
    remaining = list(added)
    for old in deleted:
        same_dir = [p for p in remaining
                    if os.path.dirname(p) == os.path.dirname(old)]
        if not same_dir:
            continue
        def common(p):
            a, b = os.path.basename(old), os.path.basename(p)
            n = 0
            for x, y in zip(a, b):
                if x != y:
                    break
                n += 1
            return n
        new = max(same_dir, key=common)
        remaining.remove(new)
        pairs.append((old, new))
    if not pairs:
        return Check("patch_narrowing", "SKIP",
                     "no dependency patch modified or renamed")
    lost_all, explained = [], []
    for old, new in pairs:
        old_text = _git_show(repo, merge_base, old)
        new_text = _worktree_or_ref(repo, branch, new)
        if old_text is None or new_text is None:
            continue
        lost = _patch_coverage_tokens(old_text) - \
            _patch_coverage_tokens(new_text)
        for token in sorted(lost):
            # "\p{scx=Bopomofo}" is explained by naming Bopomofo in
            # the body; authors should not have to paste the escape.
            names = _SCRIPT_RE.findall(token)
            if body and (token.lower() in body.lower() or
                         (names and all(n.lower() in body.lower()
                                        for n in names))):
                explained.append("%s (%s -> %s)" % (token, old, new))
            else:
                lost_all.append("%s (%s -> %s)" % (token, old, new))
    if lost_all:
        return Check("patch_narrowing", "FAIL",
                     "patch narrowing dropped coverage token(s): %s "
                     "-- the old patch handled these, the new one "
                     "does not; inheriting upstream's omission is a "
                     "regression, not a simplification"
                     % "; ".join(lost_all),
                     "restore the coverage in the new patch, or name "
                     "each dropped token in the PR body with why "
                     "dropping it is safe")
    detail = "no patch coverage tokens lost across %d patch pair(s)" \
        % len(pairs)
    if explained:
        detail += "; dropped but explained in body: " + \
            "; ".join(explained)
    return Check("patch_narrowing", "PASS", detail)


def _added_lines(repo, merge_base, branch):
    """[(path, lineno, text)] for added lines, committed + worktree."""
    rows = []
    for args in (("diff", "--unified=0", "--no-renames",
                  "%s...%s" % (merge_base, branch)),
                 ("diff", "--unified=0", "--no-renames", "--cached"),
                 ("diff", "--unified=0", "--no-renames")):
        try:
            diff = git_out(repo, *args)
        except GitError:
            continue
        path, lineno = None, 0
        for line in diff.splitlines():
            if line.startswith("+++ b/"):
                path = line[len("+++ b/"):].strip()
            elif line.startswith("@@"):
                m = re.search(r"\+(\d+)", line)
                lineno = int(m.group(1)) if m else 0
            elif line.startswith("+") and not line.startswith("+++"):
                if path:
                    rows.append((path, lineno, line[1:]))
                lineno += 1
            elif line.startswith("-") and not line.startswith("---"):
                pass
            elif path:
                lineno += 1
    return rows


def _check_mock_shape(repo, merge_base, branch):
    """Shadow only: a mock factory whose body branches / filters /
    re-derives decisions is re-implementing production logic. WARN
    with evidence; never FAIL in phase 1."""
    rows = [r for r in _added_lines(repo, merge_base, branch)
            if _TEST_PATH_RE.search(r[0])]
    hits, factories = [], 0
    i = 0
    while i < len(rows):
        path, lineno, text = rows[i]
        if not _MOCK_FACTORY_RE.search(text):
            i += 1
            continue
        factories += 1
        # Factory region: following added lines in same file until
        # parens balance or 60 lines, whichever first.
        depth = text.count("(") - text.count(")")
        region = [(lineno, text)]
        j = i + 1
        while j < len(rows) and rows[j][0] == path and \
                len(region) < 60 and depth > 0:
            region.append((rows[j][1], rows[j][2]))
            depth += rows[j][2].count("(") - rows[j][2].count(")")
            j += 1
        for ln, body_line in region[1:]:
            m = _MOCK_LOGIC_RE.search(body_line)
            if m:
                hits.append("%s:%d mock factory contains decision "
                            "logic %r" % (path, ln, m.group(1).strip()))
                break
        i = max(j, i + 1)
    if hits:
        return Check("mock_shape", "WARN",
                     "shadow: " + "; ".join(hits[:5]) +
                     " -- a double that re-implements production "
                     "logic tests a fake; keep the real helper in "
                     "the path and replace only inputs below it "
                     "(shadow check, not a FAIL; waive with reason "
                     "if the fake is legitimate)",
                     "move the seam below the production helper, or "
                     "waive mock_shape in gate.toml with a reason")
    if factories:
        return Check("mock_shape", "PASS",
                     "%d mock factor%s in added test lines, no "
                     "decision-logic shape (shadow)"
                     % (factories, "y" if factories == 1 else "ies"))
    return Check("mock_shape", "SKIP",
                 "no mock factory in added test lines (shadow)")


def _declaration_section(data, name, preset_flag, head=None,
                         body=None):
    """Shared completeness shape for review_reread / compat."""
    if not preset_flag:
        return Check(name, "SKIP",
                     "preset does not require this declaration")
    section = (data or {}).get(name)
    if not isinstance(section, dict):
        return Check(name, "FAIL",
                     "preset requires a [%s] declaration in gate "
                     "file (applies=true with fields, or "
                     "applies=false with a reason)" % name,
                     "declare [%s] in .pawlish/gate.toml" % name)
    if section.get("applies") is False:
        reason = str(section.get("reason") or "").strip()
        if len(reason) < 10:
            return Check(name, "FAIL",
                         "[%s] applies=false needs a reason of at "
                         "least 10 characters" % name)
        return Check(name, "PASS",
                     "[%s] declared not applicable: %s"
                     % (name, reason))
    problems = []
    if name == "review_reread":
        if not _head_matches(section.get("head"), head):
            problems.append("review_reread.head %r != current head "
                            "%s" % (section.get("head"),
                                    (head or "?")[:12]))
        if not str(section.get("comment_id") or "").strip():
            problems.append("review_reread.comment_id missing (the "
                            "edited review comment that was re-read)")
        if not str(section.get("edited_at") or "").strip():
            problems.append("review_reread.edited_at missing")
        items = section.get("blocking_items")
        if not isinstance(items, list):
            problems.append("review_reread.blocking_items must be a "
                            "list (empty only if the edited review "
                            "blocks on nothing)")
    else:  # compat_decision
        options = section.get("options")
        if not isinstance(options, list) or len(
                [o for o in options if str(o).strip()]) < 2:
            problems.append("compat_decision.options must list at "
                            "least two options for the maintainer "
                            "(including preserving saved-data "
                            "semantics, not only flavours of the new "
                            "behaviour)")
        if not str(section.get("recommended") or "").strip():
            problems.append("compat_decision.recommended missing")
        if not str(section.get("awaiting") or "").strip():
            problems.append("compat_decision.awaiting missing (who "
                            "picks: maintainer/author)")
        keywords = section.get("body_keywords") or ["compatib"]
        if body is None:
            problems.append("no PR body supplied to check the "
                            "compat decision is stated there")
        elif not all(str(k).lower() in body.lower()
                     for k in keywords):
            problems.append("PR body does not state the compat "
                            "decision (missing keyword(s): %s)"
                            % ", ".join(
                                str(k) for k in keywords
                                if str(k).lower() not in body.lower()))
    if problems:
        return Check(name, "FAIL", "; ".join(problems),
                     "complete the [%s] declaration; content truth "
                     "is signed by the author, completeness is "
                     "checked here" % name)
    return Check(name, "PASS",
                 "[%s] declaration complete (truth signed by "
                 "author, completeness checked)" % name)


def run_gate_checks(repo, branch, merge_base, changed, preset, body,
                    comment, gate_file=None, today=None):
    """Return (checks, summary dict). Caller decides activation."""
    today = _today(today)
    head = head_sha(repo, branch)
    path = gate_path(repo, gate_file)
    data, error = _load_gate(path)
    waivers, waiver_problems = ({}, []) if data is None else \
        _waivers(data, today)
    residuals, residual_problems = ([], []) if data is None else \
        _residuals(data)
    process = preset.section("process")
    checks = [
        _check_gate_file(data, error, head, waivers, waiver_problems,
                         residuals, residual_problems),
        _check_proof_spec(repo, head, preset, data, body, residuals),
        _check_entry_matrix(repo, head, preset, data, body,
                            residuals),
        _check_baseline_diff(repo, head, preset, data, body),
        _check_typecheck_shards(repo, head, preset, data,
                                changed),
        _check_residual_anchor(residuals, body),
        _check_review_trigger(preset, comment),
        _check_patch_narrowing(repo, merge_base, branch, changed,
                               body),
        _check_mock_shape(repo, merge_base, branch),
        _declaration_section(data, "review_reread",
                             bool(process.get("edited_review_reread")),
                             head=head),
        _declaration_section(data, "compat_decision",
                             bool(process.get(
                                 "saved_data_compat_decision")),
                             body=body),
    ]
    # Apply valid waivers: FAIL/WARN becomes WARN with the reason on
    # the record. The gate check itself is never waivable.
    for check in checks:
        waiver = waivers.get(check.name)
        if waiver and check.status in ("FAIL", "WARN"):
            check.detail += " [waived until %s: %s]" % (
                waiver["expires"], waiver["reason"])
            check.status = "WARN"
            check.fix = None
    proof = (data or {}).get("proof")
    entries = proof.get("entry") if isinstance(proof, dict) else None
    baselines = proof.get("baseline") \
        if isinstance(proof, dict) else None
    typechecks = proof.get("typecheck") \
        if isinstance(proof, dict) else None
    summary = {
        "gate_file": path,
        "head": head,
        "entries": [str(e.get("name") or e.get("id"))
                    for e in entries or []
                    if isinstance(e, dict)
                    and (e.get("name") or e.get("id"))],
        "baseline": [
            {"entry": str(r.get("entry")),
             "verdict": str(r.get("verdict"))}
            for r in baselines or [] if isinstance(r, dict)],
        "typecheck": [str(r.get("shard"))
                      for r in typechecks or []
                      if isinstance(r, dict) and r.get("shard")],
        "residuals": [r["id"] for r in residuals],
        "waivers": [{"check": k, "reason": v["reason"],
                     "expires": v["expires"]}
                    for k, v in sorted(waivers.items())],
    }
    return checks, summary
