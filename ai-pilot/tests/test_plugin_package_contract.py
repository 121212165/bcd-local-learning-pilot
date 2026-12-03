import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "trae-plugin"
PLUGIN_JSON = PLUGIN / "plugin.json"
MCP_JSON = PLUGIN / ".mcp.json"
MAIN = PLUGIN / "server" / "main.mjs"
LOGIN = PLUGIN / "bin" / "login.mjs"

NODE = shutil.which("node")

SITE_URL = "https://37l3kc09v678f6hb5gz.traesite.cn/settings.html"
TOOL_NAMES = ["list_courses", "ask_model", "make_cards", "review_queue", "open_workbench"]


class _MockGatewayHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        self.server.requests.append(
            {"path": self.path, "headers": dict(self.headers), "body": raw}
        )
        if self.path.startswith("/plugin-auth") and "action=exchange" in self.path:
            payload = {
                "token": "lwb_TESTPLUGINTOKEN123456",
                "token_id": "tok-test-123",
                "owner_email": "owner@example.com",
            }
        else:
            request = json.loads(raw.decode("utf-8"))
            method = request.get("method")
            if method == "tools/call":
                payload = {
                    "jsonrpc": "2.0",
                    "id": request.get("id"),
                    "result": {"content": [{"type": "text", "text": "mock-ok"}]},
                }
            else:
                payload = {
                    "jsonrpc": "2.0",
                    "id": request.get("id"),
                    "result": {"echo": method},
                }
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class PluginPackageContractTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(NODE, "node executable is required for plugin package tests")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tmp_path = Path(self.tmp.name)
        self.cred_path = self.tmp_path / "credentials" / "plugin-token.json"

    def _start_mock(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _MockGatewayHandler)
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return server

    def _node_env(self, **extra):
        env = os.environ.copy()
        env.pop("WORKBENCH_GATEWAY_URL", None)
        env.pop("WORKBENCH_AUTH_URL", None)
        env["LEARNING_PILOT_TOKEN_PATH"] = str(self.cred_path)
        env.update(extra)
        return env

    # ---- 静态契约 ----

    def test_plugin_manifest_fields_are_fixed(self):
        self.assertTrue(PLUGIN_JSON.is_file(), f"missing {PLUGIN_JSON}")
        manifest = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
        self.assertEqual(manifest["id"], "learning-workbench")
        self.assertEqual(manifest["name"], "学习工作台")
        self.assertEqual(manifest["version"], "0.1.0")
        self.assertTrue(manifest["description"])
        self.assertEqual(
            manifest["skills"],
            ["skills/course-to-cards", "skills/exam-cram", "skills/daily-review"],
        )
        self.assertEqual(manifest["mcp"], {"config": ".mcp.json", "transport": "stdio"})
        self.assertEqual(
            manifest["interface"],
            {"displayName": "学习工作台", "entry": SITE_URL},
        )

    def test_mcp_config_points_to_local_stdio_entry_without_secrets(self):
        self.assertTrue(MCP_JSON.is_file(), f"missing {MCP_JSON}")
        config = json.loads(MCP_JSON.read_text(encoding="utf-8"))
        servers = config["mcpServers"]
        self.assertIn("learning-workbench", servers)
        server = servers["learning-workbench"]
        self.assertEqual(server["command"], "node")
        self.assertEqual(server["args"], ["server/main.mjs"])
        text = MCP_JSON.read_text(encoding="utf-8")
        self.assertNotIn("lwb_", text)
        self.assertNotIn("token", text.lower())
        self.assertNotIn("secret", text.lower())

    def test_no_plaintext_plugin_token_in_package(self):
        self.assertTrue(PLUGIN.is_dir(), f"missing {PLUGIN}")
        token_pattern = re.compile(r"lwb_[A-Za-z0-9_\-]{8,}")
        for path in PLUGIN.rglob("*"):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            self.assertIsNone(
                token_pattern.search(text), f"plaintext plugin token found in {path}"
            )

    def test_node_syntax_check_passes(self):
        for path in (MAIN, LOGIN):
            self.assertTrue(path.is_file(), f"missing {path}")
            completed = subprocess.run(
                [NODE, "--check", str(path)], capture_output=True, text=True, timeout=60
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)

    # ---- stdio MCP 真实执行 ----

    def test_stdio_server_initialize_list_and_forwarded_call(self):
        server = self._start_mock()
        gateway_url = f"http://127.0.0.1:{server.server_address[1]}/mcp-gateway"
        self.cred_path.parent.mkdir(parents=True, exist_ok=True)
        self.cred_path.write_text(
            json.dumps(
                {
                    "token": "lwb_TESTPLUGINTOKEN123456",
                    "token_id": "tok-test-123",
                    "owner_email": "owner@example.com",
                    "gateway_url": gateway_url,
                    "created_at": "2026-12-03T00:00:00.000Z",
                }
            ),
            encoding="utf-8",
        )
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "ask_model", "arguments": {"messages": [{"role": "user", "content": "hi"}]}},
            },
        ]
        completed = subprocess.run(
            [NODE, str(MAIN)],
            input="\n".join(json.dumps(item) for item in requests) + "\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            env=self._node_env(),
            cwd=str(PLUGIN),
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        lines = [line for line in completed.stdout.splitlines() if line.strip()]
        self.assertEqual(len(lines), 3, completed.stdout)
        responses = [json.loads(line) for line in lines]

        self.assertEqual(responses[0]["id"], 1)
        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "learning-workbench")

        tools = responses[1]["result"]["tools"]
        self.assertEqual(len(tools), 5)
        self.assertEqual([tool["name"] for tool in tools], TOOL_NAMES)
        for tool in tools:
            self.assertIn("inputSchema", tool)

        self.assertEqual(responses[2]["id"], 3)
        self.assertEqual(responses[2]["result"]["content"][0]["text"], "mock-ok")

        forwarded = [item for item in server.requests if item["path"] == "/mcp-gateway"]
        self.assertEqual(len(forwarded), 1)
        headers = {key.lower(): value for key, value in forwarded[0]["headers"].items()}
        self.assertEqual(headers["authorization"], "Bearer lwb_TESTPLUGINTOKEN123456")
        self.assertEqual(headers["content-type"], "application/json")
        body = json.loads(forwarded[0]["body"].decode("utf-8"))
        self.assertEqual(body["method"], "tools/call")
        self.assertEqual(body["params"]["name"], "ask_model")

        self.assertNotIn("lwb_TESTPLUGINTOKEN123456", completed.stdout + completed.stderr)

    def test_stdio_server_without_token_rejects_tool_call(self):
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "list_courses", "arguments": {}},
            },
        ]
        completed = subprocess.run(
            [NODE, str(MAIN)],
            input="\n".join(json.dumps(item) for item in requests) + "\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            env=self._node_env(),
            cwd=str(PLUGIN),
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        lines = [line for line in completed.stdout.splitlines() if line.strip()]
        self.assertEqual(len(lines), 3, completed.stdout)
        responses = [json.loads(line) for line in lines]
        self.assertIn("result", responses[0])
        self.assertEqual(len(responses[1]["result"]["tools"]), 5)
        self.assertEqual(responses[2]["error"]["code"], -32001)
        self.assertEqual(responses[2]["error"]["message"], "UNAUTHORIZED")

    # ---- login CLI 真实执行 ----

    def test_login_exchanges_ticket_and_writes_credentials(self):
        server = self._start_mock()
        gateway_url = f"http://127.0.0.1:{server.server_address[1]}/mcp-gateway"
        completed = subprocess.run(
            [NODE, str(LOGIN), "--ticket", "plt_test", "--gateway-url", gateway_url],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            env=self._node_env(),
            cwd=str(PLUGIN),
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertTrue(self.cred_path.is_file(), "credential file was not written")
        credentials = json.loads(self.cred_path.read_text(encoding="utf-8"))
        self.assertEqual(credentials["token"], "lwb_TESTPLUGINTOKEN123456")
        self.assertEqual(credentials["token_id"], "tok-test-123")
        self.assertEqual(credentials["owner_email"], "owner@example.com")
        self.assertEqual(credentials["gateway_url"], gateway_url)
        self.assertTrue(credentials["created_at"])

        exchanges = [item for item in server.requests if item["path"].startswith("/plugin-auth")]
        self.assertEqual(len(exchanges), 1)
        self.assertIn("action=exchange", exchanges[0]["path"])
        headers = {key.lower(): value for key, value in exchanges[0]["headers"].items()}
        self.assertEqual(headers["authorization"], "Bearer plt_test")

        output = completed.stdout + completed.stderr
        self.assertNotIn("lwb_TESTPLUGINTOKEN123456", output)
        self.assertNotIn("plt_test", output)
        self.assertIn("lwb_", completed.stdout)

    def test_login_rejects_invalid_ticket(self):
        server = self._start_mock()
        original = _MockGatewayHandler.do_POST

        def reject(handler):
            length = int(handler.headers.get("Content-Length") or 0)
            handler.rfile.read(length)
            body = json.dumps({"error": "TICKET_INVALID"}).encode("utf-8")
            handler.send_response(401)
            handler.send_header("Content-Type", "application/json")
            handler.send_header("Content-Length", str(len(body)))
            handler.end_headers()
            handler.wfile.write(body)

        _MockGatewayHandler.do_POST = reject
        try:
            gateway_url = f"http://127.0.0.1:{server.server_address[1]}/mcp-gateway"
            completed = subprocess.run(
                [NODE, str(LOGIN), "--ticket", "plt_bad", "--gateway-url", gateway_url],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                env=self._node_env(),
                cwd=str(PLUGIN),
            )
        finally:
            _MockGatewayHandler.do_POST = original
        self.assertNotEqual(completed.returncode, 0)
        self.assertFalse(self.cred_path.exists())
        self.assertNotIn("plt_bad", completed.stdout + completed.stderr)


if __name__ == "__main__":
    unittest.main()
