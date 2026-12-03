import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
FUNCTIONS = ROOT / "supabase" / "functions"
GATEWAY = FUNCTIONS / "mcp-gateway" / "index.ts"
SHARED = FUNCTIONS / "_shared" / "plugin_tokens.ts"
CORS = FUNCTIONS / "_shared" / "cors.ts"


class McpGatewayContractTests(unittest.TestCase):
    def test_sources_exist(self):
        self.assertTrue(GATEWAY.is_file(), f"missing {GATEWAY}")
        self.assertTrue(SHARED.is_file(), f"missing {SHARED}")
        self.assertTrue(CORS.is_file(), f"missing {CORS}")

    def test_reuses_shared_auth_and_cors(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertIn("verifyPluginToken", source)
        self.assertIn("bearerToken", source)
        self.assertIn("corsHeaders", source)
        self.assertIn("originAllowed", source)

    def test_only_post_is_accepted_and_options_returns_204(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertIn('request.method !== "POST"', source)
        self.assertIn('request.method === "OPTIONS"', source)
        self.assertIn("204", source)
        self.assertIn("405", source)
        self.assertIn("METHOD_NOT_ALLOWED", source)

    def test_unauthorized_returns_401_canonical_body(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertIn("401", source)
        self.assertRegex(source, r"code:\s*-32001")
        self.assertIn('"UNAUTHORIZED"', source)
        self.assertIn("id: null", source)
        self.assertIn('jsonrpc: "2.0"', source)

    def test_error_codes_cover_parse_method_params_and_upstream(self):
        source = GATEWAY.read_text(encoding="utf-8")
        for code, message in (
            (-32700, "PARSE_ERROR"),
            (-32601, "METHOD_NOT_FOUND"),
            (-32602, "INVALID_PARAMS"),
            (-32003, "MODEL_REQUIRED"),
            (-32004, "QUOTA_EXCEEDED"),
            (-32005, "UPSTREAM_ERROR"),
        ):
            self.assertIn(str(code), source)
            self.assertIn(f'"{message}"', source)

    def test_initialize_contract(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertIn('"initialize"', source)
        self.assertIn('"2024-11-05"', source)
        self.assertIn('protocolVersion', source)
        self.assertIn('tools: {}', source.replace("tools:{}", "tools: {}"))
        self.assertIn('"learning-workbench"', source)
        self.assertIn('"0.1.0"', source)

    def test_tools_list_exposes_five_tools(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertIn('"tools/list"', source)
        for name in ("list_courses", "ask_model", "make_cards", "review_queue", "open_workbench"):
            self.assertIn(f'name: "{name}"', source)
            self.assertIn(f'"' + name + '"', source)
        self.assertIn("inputSchema", source)
        self.assertIn("description", source)

    def test_tools_call_uses_mcp_content_envelope(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertIn('"tools/call"', source)
        self.assertIn('type: "text"', source)
        self.assertIn("isError: false", source)
        self.assertIn("JSON.stringify", source)

    def test_list_courses_returns_fixed_three_courses(self):
        source = GATEWAY.read_text(encoding="utf-8")
        for course_id, title in (("pharm", "药理学"), ("diag", "诊断学"), ("shanghan", "伤寒论")):
            self.assertIn(f'id: "{course_id}"', source)
            self.assertIn(f'title: "{title}"', source)
        self.assertIn("courses", source)

    def test_review_queue_and_open_workbench_payloads(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertRegex(source, r"items:\s*\[\s*\]")
        self.assertIn('Deno.env.get("WORKBENCH_URL")', source)
        self.assertIn("https://37l3kc09v678f6hb5gz.traesite.cn", source)

    def test_ask_model_calls_model_proxy_with_plugin_token(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertIn("/functions/v1/model-proxy", source)
        self.assertIn("SUPABASE_URL", source)
        self.assertIn('"apikey"', source)
        self.assertIn("SUPABASE_ANON_KEY", source)
        self.assertIn('"Content-Type": "application/json"', source)
        self.assertRegex(source, r'Authorization:\s*`Bearer\s*\$\{')
        self.assertIn("AbortSignal.timeout(30000)", source)
        self.assertIn("max_tokens", source)
        self.assertIn("messages", source)

    def test_model_id_resolves_argument_then_user_default(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertIn("model_id", source)
        self.assertIn('db.from("user_model_defaults")', source)
        self.assertRegex(source, r"\.eq\(\s*\"owner\"")
        self.assertIn("maybeSingle", source)

    def test_quota_and_upstream_failures_map_to_rpc_errors(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertIn("429", source)
        self.assertIn("-32004", source)
        self.assertIn("-32005", source)
        self.assertNotRegex(source, r"upstream_status|data\.error")
        self.assertNotRegex(source, r"detail:\s*(?:await\s+)?(?:upstream|res)\.")

    def test_make_cards_parses_strict_json_and_fails_with_upstream_error(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertIn('"make_cards"', source)
        self.assertIn("source_text", source)
        self.assertIn("cards", source)
        self.assertIn("JSON.parse", source)
        self.assertIn("UPSTREAM_ERROR", source)

    def test_body_limit_is_64kb(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertRegex(source, r"64\s*\*\s*1024|65536")
        self.assertIn("request.text()", source)
        self.assertIn("TextEncoder", source)

    def test_no_console_logging_of_tokens_or_upstream_bodies(self):
        source = GATEWAY.read_text(encoding="utf-8")
        self.assertNotRegex(source, r"console\.(?:log|error|warn|info|debug)")
        self.assertNotRegex(source, r"console\.(?:log|error|warn)\([^\n]*(?:token|body|raw|content)")


if __name__ == "__main__":
    unittest.main()
