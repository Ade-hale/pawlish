"""Mainstream-platform adaptation: MCP, SARIF, annotations,
plugin manifests, agent rule templates, CI examples."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from pawlish import cli, mcp  # noqa: E402
from pawlish.checks import Check  # noqa: E402


def make_repo(test):
    tmp = tempfile.mkdtemp(prefix="pawlish-adapt-")
    test.addCleanup(lambda: subprocess.run(["rm", "-rf", tmp]))

    def git(*args, **kw):
        subprocess.run(["git", "-C", tmp] + list(args), check=True,
                       capture_output=True, text=True, **kw)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "Tester")
    with open(os.path.join(tmp, "a.txt"), "w") as fh:
        fh.write("hello\n")
    git("add", ".")
    git("commit", "-qm", "base")
    git("checkout", "-qb", "feature")
    with open(os.path.join(tmp, "a.txt"), "a") as fh:
        fh.write("more\n")
    git("commit", "-qam", "feat: more")
    return tmp


class TestMcp(unittest.TestCase):
    def rpc(self, lines):
        out = io.StringIO()
        mcp.serve(stdin=io.StringIO("\n".join(
            json.dumps(x) for x in lines) + "\n"), stdout=out)
        return [json.loads(ln) for ln in out.getvalue().splitlines()]

    def test_handshake_and_tools_list(self):
        resp = self.rpc([
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18",
                        "capabilities": {}, "clientInfo": {}}},
            {"jsonrpc": "2.0",
             "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ])
        self.assertEqual(len(resp), 2)
        self.assertEqual(resp[0]["result"]["protocolVersion"],
                         "2025-06-18")
        names = [t["name"] for t in resp[1]["result"]["tools"]]
        self.assertEqual(names, ["pawlish_check", "pawlish_presets",
                                 "pawlish_proof"])
        for tool in resp[1]["result"]["tools"]:
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertTrue(tool["annotations"]["readOnlyHint"])

    def test_tools_call_check_real_repo(self):
        repo = make_repo(self)
        resp = self.rpc([
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "pawlish_check",
                        "arguments": {"repo": repo, "base": "main",
                                      "preset": "generic"}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "pawlish_presets", "arguments": {}}},
        ])
        result = resp[0]["result"]
        self.assertFalse(result["isError"])
        payload = json.loads(result["content"][0]["text"])
        self.assertIn(payload["result"], ("PASS", "WARN", "FAIL"))
        self.assertTrue(payload["checks"])
        presets = json.loads(resp[1]["result"]["content"][0]["text"])
        self.assertGreaterEqual(len(presets), 16)

    def test_unknown_tool_and_method_and_parse_error(self):
        resp = self.rpc([
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "nope", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 2, "method": "bogus/method"},
        ])
        self.assertEqual(resp[0]["error"]["code"], -32602)
        self.assertEqual(resp[1]["error"]["code"], -32601)
        out = io.StringIO()
        mcp.serve(stdin=io.StringIO("not json\n"), stdout=out)
        self.assertEqual(json.loads(out.getvalue())["error"]["code"],
                         -32700)

    def test_record_is_not_exposed(self):
        names = [t["name"] for t in mcp.TOOLS]
        self.assertNotIn("pawlish_record", names)


class TestSarifAnnotations(unittest.TestCase):
    def results(self):
        return [Check("secrets", "FAIL", "leaked token in a.py",
                      "rotate it"),
                Check("proof", "WARN", "no proof recorded"),
                Check("worktree", "PASS", "clean"),
                Check("cla", "SKIP", "n/a")]

    def test_sarif_structure(self):
        doc = cli._sarif(self.results(), "generic")
        self.assertEqual(doc["version"], "2.1.0")
        run = doc["runs"][0]
        self.assertEqual(run["tool"]["driver"]["name"], "pawlish")
        self.assertEqual(len(run["results"]), 2)  # findings only
        first = run["results"][0]
        self.assertEqual(first["ruleId"], "secrets")
        self.assertEqual(first["level"], "error")
        self.assertIn("rotate it", first["message"]["text"])
        rule_ids = [r["id"] for r in run["tool"]["driver"]["rules"]]
        self.assertEqual(rule_ids, ["secrets", "proof"])
        json.dumps(doc)  # serializable

    def test_annotations_escape(self):
        lines = cli._annotations(
            [Check("secrets", "FAIL", "100% bad\nline2", "fix: it")])
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("::error title="))
        self.assertIn("100%25 bad%0Aline2", lines[0])
        self.assertNotIn("\n", lines[0])


class TestPlatformFiles(unittest.TestCase):
    def read(self, *parts):
        with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
            return fh.read()

    def test_plugin_manifests_valid(self):
        plugin = json.loads(self.read(".claude-plugin", "plugin.json"))
        self.assertEqual(plugin["name"], "pawlish")
        market = json.loads(self.read(".claude-plugin",
                                      "marketplace.json"))
        self.assertEqual(market["plugins"][0]["name"], "pawlish")
        mcp_cfg = json.loads(self.read(".mcp.json"))
        self.assertEqual(
            mcp_cfg["mcpServers"]["pawlish"]["args"], ["mcp"])

    def test_skill_copies_in_sync(self):
        self.assertEqual(self.read("SKILL.md"),
                         self.read("skills", "pawlish", "SKILL.md"))
        self.assertEqual(
            self.read("references", "checks.md"),
            self.read("skills", "pawlish", "references", "checks.md"))

    def test_agent_templates_carry_hard_rules(self):
        for name in ("AGENTS.md", "CLAUDE.md"):
            self.assertIn("pawlish", self.read(name).lower())
        for name in ("AGENTS-pawlish.md", "cursor-pawlish.mdc",
                     "copilot-instructions.md", "windsurf-pawlish.md",
                     "cline-pawlish.md"):
            text = self.read("examples", "agents", name)
            self.assertIn("Never fabricate proof", text, name)
            self.assertIn("UNKNOWN", text, name)
        cursor = self.read("examples", "agents", "cursor-pawlish.mdc")
        self.assertIn("alwaysApply: false", cursor)
        windsurf = self.read("examples", "agents",
                             "windsurf-pawlish.md")
        self.assertIn("trigger: model_decision", windsurf)

    def test_ci_examples_parse(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("pyyaml not available")
        for name in ("gitlab-ci.yml", "bitbucket-pipelines.yml",
                     "azure-pipelines.yml", "forgejo-pawlish.yml",
                     "pawlish.yml"):
            doc = yaml.safe_load(self.read("examples", name))
            self.assertIsInstance(doc, dict, name)

    def test_dockerfile_entrypoint(self):
        text = self.read("Dockerfile")
        self.assertIn('ENTRYPOINT ["pawlish"]', text)
        self.assertIn("git", text)


if __name__ == "__main__":
    unittest.main()
