import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui"


class SettingsContractTests(unittest.TestCase):
    def test_settings_page_has_four_sections_and_key_vault_is_deferred(self):
        html = (UI / "settings.html").read_text(encoding="utf-8")
        for section_id in ("account", "key", "model", "data"):
            with self.subTest(section_id=section_id):
                self.assertIn(f'id="{section_id}"', html)
        self.assertIn("助手仅在你确认调用后通过安全代理使用", html)
        self.assertNotIn('id="sessionKeyInput"', html)
        self.assertIn('id="vaultKey"', html)
        self.assertIn("云端加密保存", html)
        self.assertIn('id="persistentKeyButton"', html)
        self.assertNotRegex(html, r'id="persistentKeyButton"[^>]*disabled')
        self.assertIn("前端仅展示供应商、Key 末四位和更新时间，不回显明文", html)

    def test_key_is_session_only_and_persistent_vault_is_not_faked(self):
        script = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        for name in ("savePersistentKey", "deletePersistentKey", "listKeyMeta"):
            with self.subTest(interface=name):
                self.assertIn(name, script)
        self.assertNotIn("sessionStorage", script)
        self.assertNotIn("document.cookie", script)
        self.assertNotIn("postMessage", script)
        self.assertNotIn("BroadcastChannel", script)
        self.assertNotIn("console.", script)
        self.assertNotIn("sessionKey", script)
        self.assertNotIn("localStorage.setItem('lwb-byok-key'", script)
        self.assertNotIn("window.WB_SETTINGS", script)
        self.assertNotIn("lwb-byok-key", script)
        self.assertNotIn("BYOK_STORAGE", script)
        self.assertNotIn("保存成功", script)

    def test_settings_never_sends_connectivity_or_model_requests(self):
        script = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        self.assertNotIn("fetch(", script)
        self.assertNotIn("XMLHttpRequest", script)

    def test_assistant_does_not_collect_or_transfer_api_keys(self):
        html = (UI / "assistant-demo.html").read_text(encoding="utf-8")
        script = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        self.assertNotIn('id="byokKey"', html)
        self.assertNotIn("currentByokKey", script)
        self.assertNotIn("lwb-byok-key", script)
        self.assertNotIn("sessionStorage", script)
        self.assertNotIn("document.cookie", script)
        self.assertNotIn("postMessage", script)
        self.assertNotIn("BroadcastChannel", script)
        self.assertNotIn("WB_SETTINGS", script)
        self.assertNotIn("console.", script)
        self.assertNotIn("localStorage.setItem(BYOK_STORAGE", script)

    def test_legacy_key_page_redirects_to_settings_anchor(self):
        html = (UI / "set-key.html").read_text(encoding="utf-8")
        self.assertIn("settings.html#key", html)

    def test_settings_is_served_and_navigation_includes_it(self):
        server = (ROOT / "scripts" / "learning_server.py").read_text(encoding="utf-8")
        nav = (UI / "assets" / "nav.js").read_text(encoding="utf-8")
        self.assertIn("settings.html", server)
        self.assertIn("settings.html", nav)

    def test_model_client_uses_authenticated_supabase_functions_without_key_persistence(self):
        model = (UI / "assets" / "model.js").read_text(encoding="utf-8")
        for method in ("saveKey", "listKeys", "deleteKey", "chat"):
            self.assertIn(method, model)
        self.assertIn("byok-vault", model)
        self.assertIn("model-proxy", model)
        settings = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        self.assertIn("row.last4", settings)
        self.assertIn("row.updated_at", settings)
        self.assertNotIn("row.api_key", settings)
        self.assertIn("access_token", model)
        self.assertIn("apikey", model)
        self.assertNotIn("api_key", model.split("listKeys:", 1)[1])
        self.assertNotIn("localStorage", model)

    def test_settings_uses_vault_and_server_metadata_only(self):
        html = (UI / "settings.html").read_text(encoding="utf-8")
        script = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        self.assertIn('id="vaultProvider"', html)
        self.assertIn('id="vaultKey"', html)
        self.assertIn('src="assets/model.js"', html)
        self.assertIn("WB_MODEL.saveKey", script)
        self.assertIn("WB_MODEL.listKeys", script)
        self.assertIn("WB_MODEL.deleteKey", script)

    def test_assistant_never_calls_provider_directly_or_echoes_key(self):
        script = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        self.assertIn("WB_MODEL.chat", script)
        self.assertNotIn("Authorization: 'Bearer ' + key", script)
        self.assertNotIn("fetch(pending.url", script)
        self.assertNotIn("直连失败：HTTP ' + response.status + ' · ' + detail", script)

    def test_custom_base_url_travels_with_vault_key(self):
        settings = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        model = (UI / "assets" / "model.js").read_text(encoding="utf-8")
        self.assertIn("window.WB_MODEL.saveKey(provider, value, baseUrl)", settings)
        self.assertIn("payload.base_url", model)

    def test_byok_retry_reuses_paid_candidate(self):
        assistant = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        self.assertIn("pending.paid && !pending.candidate", assistant)
        self.assertIn("不会重复调用模型", assistant)
        self.assertIn("pending.savedId", assistant)

    def test_request_preview_matches_model_request_shape(self):
        assistant = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        self.assertIn("max_tokens: 2048", assistant)
        self.assertIn("showRequest({ method: 'POST', url: pending.url", assistant)

    def test_functions_csp_and_asset_registry(self):
        server = (ROOT / "scripts" / "learning_server.py").read_text(encoding="utf-8")
        self.assertIn("def build_csp(", server)
        self.assertIn("LWB_SUPABASE_URL", server)
        self.assertIn("script-src 'self'", server)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", server)
        self.assertNotIn("jgqvyupnjaktfydwrbwt", server)
        self.assertEqual(server.count("'/assets/model.js'"), 1)
        self.assertEqual(server.count("/assets/model.js"), 1)
        headers = (UI / "_headers").read_text(encoding="utf-8")
        self.assertIn("Content-Security-Policy", headers)
        self.assertIn("script-src 'self'", headers)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", headers)
        self.assertIn("frame-ancestors 'none'", headers)

    def test_assistant_loads_auth_config_and_model_before_client(self):
        html = (UI / "assistant-demo.html").read_text(encoding="utf-8")
        scripts = re.findall(r'<script defer src="([^"]+)"', html)
        self.assertLess(scripts.index("assets/supabase-config.js"), scripts.index("assets/model.js"))
        self.assertLess(scripts.index("assets/auth.js"), scripts.index("assets/model.js"))
        self.assertLess(scripts.index("assets/model.js"), scripts.index("assets/assistant.js"))

    def test_assistant_confirmation_routes_through_proxy_and_cancel_clears_pending(self):
        script = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        self.assertIn("window.WB_MODEL.chat", script)
        self.assertNotIn("fetch(pending.url", script)
        cancel = script.split("$('cancelBtn').addEventListener('click'", 1)[1].split("});", 1)[0]
        self.assertIn("api.pending = null", cancel)
        self.assertNotIn("WB_MODEL.chat", cancel)

    def test_model_error_codes_map_server_uppercase_codes(self):
        model = (UI / "assets" / "model.js").read_text(encoding="utf-8")
        for code in ("AUTH_REQUIRED", "AUTH_INVALID", "INVALID_PROVIDER", "KEY_NOT_FOUND", "RATE_LIMITED", "PROVIDER_ERROR", "PROXY_FAILED"):
            self.assertIn(code, model)
        self.assertNotIn("service_role", model)


if __name__ == "__main__":
    unittest.main()
