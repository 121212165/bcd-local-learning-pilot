"""端到端集成测试：插件登录 → 本地 MCP → 网关 → 模型 → 配额。

链路用真实 Node 脚本（login.mjs / server/main.mjs）对接本地 mock HTTP 服务，
不访问外网；另含前端脚本语法、自托管 compose、插件清单与技能索引、源码链路的静态校验。
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "trae-plugin"
PLUGIN_JSON = PLUGIN / "plugin.json"
LOGIN = PLUGIN / "bin" / "login.mjs"
MAIN = PLUGIN / "server" / "main.mjs"
SETTINGS_JS = ROOT / "ai-pilot" / "ui" / "assets" / "settings.js"
PLUGIN_JS = ROOT / "ai-pilot" / "ui" / "assets" / "plugin.js"
PLUGIN_AUTH = ROOT / "supabase" / "functions" / "plugin-auth" / "index.ts"
MCP_GATEWAY = ROOT / "supabase" / "functions" / "mcp-gateway" / "index.ts"
MODEL_PROXY = ROOT / "supabase" / "functions" / "model-proxy" / "index.ts"

NODE = shutil.which("node")

TOOL_NAMES = ["list_courses", "ask_model", "make_cards", "review_queue", "open_workbench"]
COURSE_TITLES = ["药理学", "诊断学", "伤寒论"]
PLUGIN_TOKEN = "lwb_integrationtoken"


def _tool_result(request_id, payload):
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "result": {
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            "isError": False,
        },
    }


def _rpc_error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


class _MockHandler(BaseHTTPRequestHandler):
    """模拟 plugin-auth 与 mcp-gateway 的最小 HTTP 行为。"""

    def _authorization(self):
        return self.headers.get("Authorization") or ""

    def _send(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        self.server.requests.append(
            {
                "path": self.path,
                "headers": {key.lower(): value for key, value in self.headers.items()},
                "body": raw,
            }
        )
        parsed = urlparse(self.path)
        action = (parse_qs(parsed.query).get("action") or [""])[0]

        if parsed.path == "/plugin-auth":
            if action == "ticket":
                if self._authorization() != "Bearer test-jwt":
                    return self._send(401, {"error": "AUTH_REQUIRED"})
                return self._send(
                    200,
                    {"ticket": "plt_integration", "expires_at": "2026-12-03T00:00:00.000Z"},
                )
            if action == "exchange":
                if self._authorization() != "Bearer plt_integration":
                    return self._send(401, {"error": "TICKET_INVALID"})
                return self._send(
                    200,
                    {
                        "token": PLUGIN_TOKEN,
                        "token_id": "11111111-1111-1111-1111-111111111111",
                        "owner_email": "student@example.com",
                    },
                )
            return self._send(400, {"error": "INVALID_ACTION"})

        if parsed.path == "/mcp-gateway":
            try:
                request = json.loads(raw.decode("utf-8"))
            except ValueError:
                return self._send(400, _rpc_error(None, -32700, "PARSE_ERROR"))
            method = request.get("method")
            request_id = request.get("id")
            params = request.get("params") or {}
            if method == "initialize":
                return self._send(
                    200,
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "learning-workbench", "version": "0.1.0"},
                        },
                    },
                )
            if method == "tools/list":
                tools = [{"name": name, "description": "", "inputSchema": {}} for name in TOOL_NAMES]
                return self._send(
                    200, {"jsonrpc": "2.0", "id": request_id, "result": {"tools": tools}}
                )
            if method == "tools/call":
                name = params.get("name")
                arguments = params.get("arguments") or {}
                if name == "list_courses":
                    return self._send(
                        200, _tool_result(request_id, {"courses": COURSE_TITLES})
                    )
                if name == "ask_model":
                    if arguments.get("model_id") == "quota-model":
                        return self._send(200, _rpc_error(request_id, -32004, "QUOTA_EXCEEDED"))
                    return self._send(
                        200,
                        _tool_result(
                            request_id,
                            {
                                "content": "mock answer",
                                "usage": {"total_tokens": 3},
                                "model": "mock-model",
                            },
                        ),
                    )
                return self._send(200, _rpc_error(request_id, -32602, "INVALID_PARAMS"))
            return self._send(200, _rpc_error(request_id, -32601, "METHOD_NOT_FOUND"))

        return self._send(404, {"error": "NOT_FOUND"})

    def log_message(self, *args):
        pass


class PluginLoginToMcpFlowTests(unittest.TestCase):
    """真实执行 login.mjs 与 server/main.mjs，串起登录与 MCP 转发链路。"""

    def setUp(self):
        if not NODE:
            self.skipTest("node 不可用")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cred_path = Path(self.tmp.name) / "credentials" / "plugin-token.json"

    def _start_mock(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _MockHandler)
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return server

    def _node_env(self, **extra):
        env = os.environ.copy()
        for key in ("WORKBENCH_GATEWAY_URL", "WORKBENCH_AUTH_URL", "WORKBENCH_SITE_URL"):
            env.pop(key, None)
        env["LEARNING_PILOT_TOKEN_PATH"] = str(self.cred_path)
        env.update(extra)
        return env

    def test_login_then_mcp_round_trip(self):
        server = self._start_mock()
        gateway_url = f"http://127.0.0.1:{server.server_address[1]}/mcp-gateway"

        login = subprocess.run(
            [NODE, str(LOGIN), "--ticket", "plt_integration", "--gateway-url", gateway_url],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            env=self._node_env(),
            cwd=str(PLUGIN),
        )
        self.assertEqual(login.returncode, 0, login.stderr)
        self.assertTrue(self.cred_path.is_file(), "login 未写入凭据文件")
        credentials = json.loads(self.cred_path.read_text(encoding="utf-8"))
        self.assertEqual(credentials["token"], PLUGIN_TOKEN)
        self.assertEqual(credentials["token_id"], "11111111-1111-1111-1111-111111111111")
        self.assertEqual(credentials["gateway_url"], gateway_url)

        exchanges = [item for item in server.requests if item["path"].startswith("/plugin-auth")]
        self.assertEqual(len(exchanges), 1)
        self.assertIn("action=exchange", exchanges[0]["path"])
        self.assertEqual(exchanges[0]["headers"].get("authorization"), "Bearer plt_integration")

        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "list_courses", "arguments": {}},
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "ask_model",
                    "arguments": {"messages": [{"role": "user", "content": "复习药理学"}]},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "ask_model",
                    "arguments": {
                        "messages": [{"role": "user", "content": "hi"}],
                        "model_id": "quota-model",
                    },
                },
            },
        ]
        completed = subprocess.run(
            [NODE, str(MAIN)],
            input="\n".join(json.dumps(item, ensure_ascii=False) for item in requests) + "\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            env=self._node_env(WORKBENCH_GATEWAY_URL=gateway_url),
            cwd=str(PLUGIN),
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        lines = [line for line in completed.stdout.splitlines() if line.strip()]
        self.assertEqual(len(lines), 5, completed.stdout)
        responses = [json.loads(line) for line in lines]

        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "learning-workbench")

        tools = responses[1]["result"]["tools"]
        self.assertEqual(len(tools), 5)
        self.assertEqual([tool["name"] for tool in tools], TOOL_NAMES)

        courses_payload = json.loads(responses[2]["result"]["content"][0]["text"])
        self.assertEqual(courses_payload["courses"], COURSE_TITLES)

        answer = json.loads(responses[3]["result"]["content"][0]["text"])
        self.assertEqual(answer["content"], "mock answer")
        self.assertEqual(answer["usage"]["total_tokens"], 3)
        self.assertEqual(answer["model"], "mock-model")

        self.assertEqual(responses[4]["error"]["code"], -32004)
        self.assertEqual(responses[4]["error"]["message"], "QUOTA_EXCEEDED")

        forwarded = [
            item for item in server.requests if urlparse(item["path"]).path == "/mcp-gateway"
        ]
        self.assertEqual(len(forwarded), 3)
        for item in forwarded:
            with self.subTest(method=json.loads(item["body"].decode("utf-8")).get("method")):
                self.assertEqual(item["headers"].get("authorization"), f"Bearer {PLUGIN_TOKEN}")


class FrontendSyntaxTests(unittest.TestCase):
    def test_javascript_files_pass_node_check(self):
        if not NODE:
            self.skipTest("node 不可用")
        for path in (SETTINGS_JS, PLUGIN_JS, MAIN, LOGIN):
            with self.subTest(path=path.name):
                self.assertTrue(path.is_file(), f"missing {path}")
                completed = subprocess.run(
                    [NODE, "--check", str(path)],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                self.assertEqual(completed.returncode, 0, completed.stderr)


class ComposeConfigTests(unittest.TestCase):
    def test_docker_compose_config_is_valid(self):
        docker = shutil.which("docker")
        if not docker:
            self.skipTest("docker 不存在，跳过 compose 校验")
        completed = subprocess.run(
            [docker, "compose", "config", "-q"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)


class PluginManifestTests(unittest.TestCase):
    def test_skills_list_has_three_existing_directories(self):
        manifest = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
        skills = manifest.get("skills")
        self.assertIsInstance(skills, list)
        self.assertEqual(len(skills), 3)
        for relative in skills:
            with self.subTest(skill=relative):
                skill_dir = PLUGIN / relative
                self.assertTrue(skill_dir.is_dir(), f"缺少技能目录 {skill_dir}")
                self.assertTrue((skill_dir / "SKILL.md").is_file(), f"缺少 {skill_dir / 'SKILL.md'}")


class SourceChainTests(unittest.TestCase):
    def test_plugin_auth_covers_ticket_exchange_tokens_and_delete(self):
        text = PLUGIN_AUTH.read_text(encoding="utf-8")
        for fragment in (
            'action === "ticket"',
            'action === "exchange"',
            'action === "tokens"',
            'request.method === "DELETE"',
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, text)

    def test_mcp_gateway_calls_model_proxy_and_maps_quota_errors(self):
        text = MCP_GATEWAY.read_text(encoding="utf-8")
        self.assertIn("functions/v1/model-proxy", text)
        self.assertIn("-32003", text)
        self.assertIn("-32004", text)
        for name in TOOL_NAMES:
            with self.subTest(tool=name):
                self.assertIn(f'name: "{name}"', text)

    def test_model_proxy_checks_quota_before_reserve_and_returns_429(self):
        text = MODEL_PROXY.read_text(encoding="utf-8")
        self.assertIn("checkQuota", text)
        self.assertIn("429", text)
        self.assertIn("QUOTA_EXCEEDED", text)
        self.assertLess(text.index("checkQuota"), text.index("reserve_model_call"))

    def test_settings_page_reads_model_call_usage(self):
        self.assertIn("model_call_usage", PLUGIN_JS.read_text(encoding="utf-8"))


class DenoTests(unittest.TestCase):
    def test_edge_function_type_check(self):
        deno = shutil.which("deno")
        if not deno:
            self.skipTest("deno CLI not installed; edge function type check not executed")
        completed = subprocess.run(
            [deno, "check", str(PLUGIN_AUTH), str(MCP_GATEWAY), str(MODEL_PROXY)],
            capture_output=True,
            text=True,
            timeout=300,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()
