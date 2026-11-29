import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui"
REPO = ROOT.parent
JWT_PREFIX = "eyJhbGciOiJIUzI1NiIs"


class AuthContractTests(unittest.TestCase):
    def test_auth_client_exposes_required_endpoints_and_single_flight_refresh(self):
        auth = (UI / "assets" / "auth.js").read_text(encoding="utf-8")
        for required in (
            "/auth/v1/signup", "grant_type=password", "grant_type=refresh_token",
            "/auth/v1/logout", "/auth/v1/user", "lwb:auth:v1", "refreshPromise",
        ):
            with self.subTest(required=required):
                self.assertIn(required, auth)

    def test_auth_client_reads_runtime_config_not_hardcoded_key(self):
        auth = (UI / "assets" / "auth.js").read_text(encoding="utf-8")
        # 密钥必须来自运行时注入的 window.WB_SUPABASE_CONFIG，不得写死
        self.assertIn("WB_SUPABASE_CONFIG", auth)
        self.assertNotIn(JWT_PREFIX, auth)
        # 缺失配置时不应崩溃，需给出可读错误码
        self.assertIn("configError", auth)
        self.assertIn("not_configured", auth)

    def test_config_generator_exists_and_carries_no_secret(self):
        script = (ROOT / "scripts" / "gen_supabase_config.py").read_text(encoding="utf-8")
        self.assertIn("supabase-config.js", script)
        self.assertIn("WB_SUPABASE_CONFIG", script)
        self.assertNotIn(JWT_PREFIX, script)

    def test_generated_config_file_is_gitignored(self):
        ignored = (REPO / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("supabase-config.js", ignored)

    def test_login_page_has_required_controls_without_inline_script(self):
        html = (UI / "login.html").read_text(encoding="utf-8")
        for element_id in ("authForm", "email", "password", "confirm", "submitBtn", "status", "toggleMode", "formTitle"):
            with self.subTest(element_id=element_id):
                self.assertIn(f'id="{element_id}"', html)
        self.assertIn("assets/supabase-config.js", html)
        self.assertIn("assets/auth.js", html)
        self.assertIn("assets/login.js", html)
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)[^>]*>")
        self.assertNotIn(JWT_PREFIX, html)

    def test_navigation_mounts_account(self):
        nav = (UI / "assets" / "nav.js").read_text(encoding="utf-8")
        self.assertIn("mountAccount", nav)

    def test_migration_declares_isolation_policies_and_grants(self):
        sql = (REPO / "supabase" / "migrations" / "20261129000000_v62_auth_isolation.sql").read_text(encoding="utf-8")
        for value in ("versions_seed_read", "versions_owner_read", "versions_owner_insert", "versions_owner_update",
                      "versions_owner_delete", "grant select", "grant insert, update, delete", "grant usage, select"):
            with self.subTest(value=value):
                self.assertIn(value, sql)

    def test_expired_sessions_are_cleared_and_model_retries_once(self):
        auth = (UI / "assets" / "auth.js").read_text(encoding="utf-8")
        model = (UI / "assets" / "model.js").read_text(encoding="utf-8")
        self.assertIn("!value.expires_at", auth)
        self.assertIn("clearSession()", auth)
        self.assertIn("forceRefresh", auth)
        self.assertIn("response.status === 401", model)
        self.assertIn("forceRefresh", model)
        self.assertIn("AUTH_INVALID", model)

    def test_frontend_never_contains_service_role(self):
        for path in UI.rglob("*"):
            if path.is_file() and path.suffix in (".js", ".html", ".css"):
                with self.subTest(path=path):
                    self.assertNotIn("service_role", path.read_text(encoding="utf-8"))

    def test_verification_scripts_accept_anon_and_service_keys(self):
        for name in ("verify_auth_isolation.py", "verify_rls.py"):
            source = (ROOT / "scripts" / name).read_text(encoding="utf-8")
            with self.subTest(script=name):
                self.assertIn("'--anon-key'", source)
                self.assertIn("'--service-key'", source)
                self.assertIn("args.anon_key", source)


if __name__ == "__main__":
    unittest.main()
