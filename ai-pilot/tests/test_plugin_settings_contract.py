import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui"
HTML = UI / "settings.html"
PLUGIN_JS = UI / "assets" / "plugin.js"
SETTINGS_JS = UI / "assets" / "settings.js"

NODE = shutil.which("node")


class PluginSettingsContractTests(unittest.TestCase):
    def test_settings_page_has_plugin_section_and_elements(self):
        html = HTML.read_text(encoding="utf-8")
        self.assertIn('id="plugin"', html)
        for element_id in (
            "pluginUsage",
            "createPluginToken",
            "pluginTokenSecret",
            "pluginTokenValue",
            "pluginTokenList",
            "pluginStatus",
        ):
            with self.subTest(element_id=element_id):
                self.assertIn(f'id="{element_id}"', html)
        self.assertIn("TRAE 插件", html)

    def test_settings_page_exposes_one_time_login_ticket(self):
        html = HTML.read_text(encoding="utf-8")
        for element_id in ("createPluginTicket", "pluginTicketSecret", "pluginTicketValue"):
            with self.subTest(element_id=element_id):
                self.assertIn(f'id="{element_id}"', html)
        self.assertIn("login.mjs", html)
        self.assertIn("一次性票据", html)

    def test_plugin_client_creates_ticket_without_exchanging(self):
        script = PLUGIN_JS.read_text(encoding="utf-8")
        match = re.search(r"function createTicket\(\)[\s\S]*?\n  \}", script)
        self.assertIsNotNone(match, "createTicket 未定义")
        body = match.group(0)
        self.assertIn("?action=ticket", body)
        self.assertNotIn("exchange", body)
        self.assertIn("pluginTicketValue", body)
        self.assertIn("pluginTicketSecret", body)
        self.assertRegex(script, r"createTicket\s*:\s*createTicket")
        self.assertIn("$('createPluginTicket')", script)

    def test_plugin_script_loads_before_settings_script(self):
        html = HTML.read_text(encoding="utf-8")
        self.assertIn("assets/plugin.js", html)
        self.assertLess(
            html.index("assets/plugin.js"),
            html.index("assets/settings.js"),
            "plugin.js 必须在 settings.js 之前加载",
        )

    def test_plugin_client_covers_all_actions_and_usage_rpc(self):
        script = PLUGIN_JS.read_text(encoding="utf-8")
        for action in ("action=ticket", "action=exchange", "action=tokens", "action=tokens&id="):
            with self.subTest(action=action):
                self.assertIn(action, script)
        self.assertIn("model_call_usage", script)
        self.assertIn("/rest/v1/rpc/", script)
        self.assertIn("Bearer", script)
        self.assertIn("apikey", script)

    def test_plugin_client_renders_with_text_content_only(self):
        script = PLUGIN_JS.read_text(encoding="utf-8")
        self.assertIn("textContent", script)
        self.assertNotIn("innerHTML", script)
        self.assertNotIn("insertAdjacentHTML", script)
        self.assertNotIn("console.log", script)
        self.assertNotIn("token_hash", script)
        self.assertNotIn("service_role", script)

    def test_plaintext_token_is_shown_once_and_never_persisted(self):
        script = PLUGIN_JS.read_text(encoding="utf-8")
        self.assertIn("仅显示一次", script)
        self.assertNotIn("localStorage", script)
        self.assertNotIn("sessionStorage", script)
        self.assertNotIn("document.cookie", script)
        self.assertNotIn("history.pushState", script)

    def test_refresh_is_exposed_and_auto_triggered(self):
        script = PLUGIN_JS.read_text(encoding="utf-8")
        self.assertIn("window.WB_PLUGIN", script)
        self.assertIn("refresh", script)
        settings = SETTINGS_JS.read_text(encoding="utf-8")
        self.assertIn("window.WB_PLUGIN.refresh", settings)

    def test_usage_fallback_text_exists(self):
        script = PLUGIN_JS.read_text(encoding="utf-8")
        self.assertIn("用量暂不可用", script)
        self.assertIn("未使用", script)

    def test_settings_js_keeps_existing_exports(self):
        settings = SETTINGS_JS.read_text(encoding="utf-8")
        self.assertIn("window.savePersistentKey", settings)
        self.assertIn("window.listKeyMeta", settings)

    @unittest.skipUnless(NODE, "node 不可用")
    def test_javascript_syntax_is_valid(self):
        for path in (PLUGIN_JS, SETTINGS_JS):
            with self.subTest(path=path.name):
                completed = subprocess.run(
                    [NODE, "--check", str(path)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()
