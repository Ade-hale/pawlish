"""Zero-dependency MCP server over stdio (JSON-RPC 2.0).

Exposes pawlish check / presets / proof as MCP tools so any MCP host
(Claude Code, Codex, Cursor, Copilot, ...) can call the deterministic
engine directly instead of shelling out and scraping text.

Deliberately not exposed: `record`. Recording executes a command;
an MCP tool that runs arbitrary commands on a model's say-so is a
footgun. Agents run tests with their own shell tool, then record via
the CLI where a human can see the command.

Protocol notes: newline-delimited JSON on stdin/stdout, logs (none by
default) would go to stderr. Supports the initialize handshake used
by spec revisions up to 2025-11-25 and also answers tools/list and
tools/call without a prior handshake, so newer stateless clients work
too.
"""
import contextlib
import io
import json
import os
import sys
import tempfile

SUPPORTED_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26",
                      "2024-11-05")
SERVER_INFO = {"name": "pawlish", "version": "0.1.0"}

TOOLS = [
    {
        "name": "pawlish_check",
        "description": (
            "Deterministic PR branch pre-flight check: DCO, signature "
            "headers, behind-base, conflicts, leaked secrets, commit "
            "grammar, PR title/body rules, AI-disclosure polarity, "
            "changelog form and proof freshness, gated by a "
            "per-repository preset. Read-only; never executes branch "
            "code, comments, or pushes. Fix every FAIL before opening "
            "the PR; never report UNKNOWN as passed."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string",
                         "description": "Path to the git repository "
                                        "(default: current directory)"},
                "preset": {"type": "string",
                           "description": "Built-in preset name; see "
                                          "pawlish_presets"},
                "base": {"type": "string",
                         "description": "Base ref to compare against"},
                "branch": {"type": "string",
                           "description": "Branch/ref to check "
                                          "(default HEAD)"},
                "title": {"type": "string",
                          "description": "Proposed PR title"},
                "body": {"type": "string",
                         "description": "Proposed PR body (Markdown)"},
                "labels": {"type": "string",
                           "description": "Comma-separated PR labels"},
                "strict": {"type": "boolean",
                           "description": "Treat WARN/UNKNOWN as "
                                          "failure too"},
            },
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "pawlish_presets",
        "description": "List the built-in per-repository presets "
                       "(legal mode, title grammar, AI policy, "
                       "changelog form, target branch).",
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "pawlish_proof",
        "description": (
            "Emit the Markdown proof block from recorded test runs "
            "(.pawlish/records.jsonl), bound to HEAD; stale records "
            "are marked STALE. Review before pasting into a PR body; "
            "never fabricate or reuse proof from another commit."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string"},
                "branch": {"type": "string"},
            },
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
]


def _tool_result(text, is_error=False):
    return {"content": [{"type": "text", "text": text}],
            "isError": is_error}


def _call_check(arguments):
    from . import cli

    class Args:
        pass

    args = Args()
    args.repo = arguments.get("repo") or "."
    args.base = arguments.get("base")
    args.branch = arguments.get("branch") or "HEAD"
    args.preset = arguments.get("preset")
    args.preset_file = None
    args.title = arguments.get("title")
    args.labels = arguments.get("labels")
    args.pr = None
    args.base_max_age_days = 7.0
    args.strict = bool(arguments.get("strict"))
    args.json = True
    args.markdown = False
    args.sarif = False
    args.annotations = False
    body_file = None
    if arguments.get("body") is not None:
        fd, body_file = tempfile.mkstemp(prefix="pawlish-body-",
                                         suffix=".md")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(arguments["body"])
    args.body_file = body_file
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = cli.run_check(args)
    finally:
        if body_file:
            os.unlink(body_file)
    text = out.getvalue().strip()
    if code == 2:
        return _tool_result(err.getvalue().strip() or text or
                            "pawlish check: usage error", is_error=True)
    # A FAIL verdict is a successful tool call with a negative
    # result, not a tool error: the model must read and fix it.
    return _tool_result(text)


def _call_presets(_arguments):
    from .presets import builtin_presets, preset_summary
    rows = [preset_summary(p) for p in builtin_presets()]
    return _tool_result(json.dumps(rows, indent=2, ensure_ascii=False))


def _call_proof(arguments):
    from .cli import _repo_root
    from .gitutil import is_repo
    from .proof import emit_proof
    repo = _repo_root(arguments.get("repo") or ".")
    if not is_repo(repo):
        return _tool_result("error: %s is not a git repository" % repo,
                            is_error=True)
    text = emit_proof(repo, branch=arguments.get("branch") or "HEAD",
                      assume_yes=True)
    if text is None:
        return _tool_result("proof aborted", is_error=True)
    return _tool_result(text)


_CALLS = {"pawlish_check": _call_check,
          "pawlish_presets": _call_presets,
          "pawlish_proof": _call_proof}


def handle(request):
    """One JSON-RPC request dict -> response dict or None (notification)."""
    method = request.get("method")
    req_id = request.get("id")
    params = request.get("params") or {}

    def result(value):
        return {"jsonrpc": "2.0", "id": req_id, "result": value}

    def error(code, message):
        return {"jsonrpc": "2.0", "id": req_id,
                "error": {"code": code, "message": message}}

    if method == "initialize":
        wanted = params.get("protocolVersion")
        version = wanted if wanted in SUPPORTED_VERSIONS \
            else SUPPORTED_VERSIONS[0]
        return result({
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
            "instructions": (
                "Run pawlish_check before opening or updating a pull "
                "request. Fix FAIL, judge WARN, never report UNKNOWN "
                "as passed, and paste only fresh pawlish_proof "
                "output. A green run says branch state and proof are "
                "in order, not that the code is good."),
        })
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return result({})
    if method == "server/discover":
        return result({
            "supportedVersions": list(SUPPORTED_VERSIONS),
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        })
    if method == "tools/list":
        return result({"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        fn = _CALLS.get(name)
        if fn is None:
            return error(-32602, "unknown tool: %s" % name)
        try:
            return result(fn(params.get("arguments") or {}))
        except Exception as exc:  # tool errors are results, not crashes
            return result(_tool_result("error: %s" % exc, is_error=True))
    if req_id is None:
        return None  # unknown notification: ignore
    return error(-32601, "method not found: %s" % method)


def serve(stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError:
            response = {"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700,
                                  "message": "parse error"}}
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()
            continue
        if isinstance(request, list):  # batches removed from MCP
            continue
        response = handle(request)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0
