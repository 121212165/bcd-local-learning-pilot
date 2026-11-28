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
        self.assertIn("会话 Key 在助手页输入，仅本次会话有效", html)
        self.assertNotIn('id="sessionKeyInput"', html)
        self.assertIn('href="assistant-demo.html"', html)
        self.assertIn("云端加密保存", html)
        self.assertIn("P3B 提供", html)
        self.assertRegex(html, r'(?is)云端加密保存.{0,160}disabled|disabled.{0,160}云端加密保存')
        self.assertIn("服务端加密保存，前端不回显明文", html)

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

    def test_assistant_key_is_memory_only_without_cross_page_transfer(self):
        html = (UI / "assistant-demo.html").read_text(encoding="utf-8")
        script = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        self.assertIn('id="byokKey"', html)
        self.assertIn("sessionByokKey", script)
        self.assertNotIn("lwb-byok-key", script)
        self.assertNotIn("sessionStorage", script)
        self.assertNotIn("document.cookie", script)
        self.assertNotIn("postMessage", script)
        self.assertNotIn("BroadcastChannel", script)
        self.assertNotIn("WB_SETTINGS", script)
        self.assertNotIn("console.", script)
        self.assertNotIn("localStorage.setItem(BYOK_STORAGE", script)
        self.assertNotIn("lwb-byok-key", script)

    def test_legacy_key_page_redirects_to_settings_anchor(self):
        html = (UI / "set-key.html").read_text(encoding="utf-8")
        self.assertIn("settings.html#key", html)

    def test_settings_is_served_and_navigation_includes_it(self):
        server = (ROOT / "scripts" / "learning_server.py").read_text(encoding="utf-8")
        nav = (UI / "assets" / "nav.js").read_text(encoding="utf-8")
        self.assertIn("settings.html", server)
        self.assertIn("settings.html", nav)


if __name__ == "__main__":
    unittest.main()
