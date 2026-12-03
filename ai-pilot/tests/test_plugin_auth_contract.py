import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
FUNCTIONS = ROOT / "supabase" / "functions"
AUTH_FN = FUNCTIONS / "plugin-auth" / "index.ts"
SHARED = FUNCTIONS / "_shared" / "plugin_tokens.ts"


class PluginAuthContractTests(unittest.TestCase):
    def test_sources_exist(self):
        self.assertTrue(AUTH_FN.is_file(), f"missing {AUTH_FN}")
        self.assertTrue(SHARED.is_file(), f"missing {SHARED}")

    def test_shared_module_declares_prefixes_and_opaque_token_format(self):
        source = SHARED.read_text(encoding="utf-8")
        self.assertIn('export const TOKEN_PREFIX = "lwb_";', source)
        self.assertIn('export const TICKET_PREFIX = "plt_";', source)
        self.assertIn("export function createOpaqueToken", source)
        self.assertIn("32", source)
        self.assertRegex(source, r"getRandomValues\(\s*new Uint8Array\(32\)")
        self.assertRegex(source, r"base64url|replace\(/\\\+/g")

    def test_shared_module_hashes_with_sha256_hex(self):
        source = SHARED.read_text(encoding="utf-8")
        self.assertIn("SHA-256", source)
        self.assertIn("export async function hashToken", source)
        self.assertRegex(source, r"toString\(16\)")

    def test_shared_module_exports_required_api(self):
        source = SHARED.read_text(encoding="utf-8")
        self.assertIn("export function bearerToken", source)
        self.assertIn("export async function createTicket", source)
        self.assertIn("export async function verifyPluginToken", source)
        self.assertIn("function verifyPluginToken", source)
        self.assertIn("revoked_at", source)
        self.assertIn("last_used_at", source)

    def test_ticket_ttl_is_five_minutes(self):
        source = SHARED.read_text(encoding="utf-8")
        self.assertRegex(source, r"\b300\b|5\s*\*\s*60")
        self.assertIn("expires_at", source)
        self.assertIn("plugin_login_tickets", source)
        self.assertIn("ticket_hash", source)

    def test_auth_function_exposes_four_actions_with_expected_methods(self):
        source = AUTH_FN.read_text(encoding="utf-8")
        for action in ("ticket", "exchange", "tokens"):
            self.assertIn(f'"{action}"', source)
        for method in ('"POST"', '"GET"', '"DELETE"'):
            self.assertIn(method, source)
        self.assertIn('searchParams.get("action")', source)
        self.assertIn('db.from("plugin_tokens")', source)

    def test_ticket_action_validates_supabase_jwt(self):
        source = AUTH_FN.read_text(encoding="utf-8")
        self.assertIn("auth.getUser", source)
        self.assertIn("AUTH_REQUIRED", source)
        self.assertIn("AUTH_INVALID", source)

    def test_exchange_marks_ticket_used_atomically_and_returns_owner_email(self):
        source = AUTH_FN.read_text(encoding="utf-8")
        self.assertRegex(source, r"\.update\(\{\s*used_at")
        self.assertIn('.is("used_at", null)', source)
        self.assertIn('.gt("expires_at"', source)
        self.assertIn("maybeSingle", source)
        self.assertIn("token_id", source)
        self.assertIn("owner_email", source)
        self.assertIn("TICKET_INVALID", source)

    def test_token_list_never_selects_hash(self):
        source = AUTH_FN.read_text(encoding="utf-8")
        selects = re.findall(r"\.select\(\s*([\"'`])(.*?)\1", source)
        self.assertTrue(selects, "expected at least one select projection")
        for projection in selects:
            self.assertNotIn("token_hash", projection)

    def test_delete_revokes_instead_of_physically_deleting(self):
        source = AUTH_FN.read_text(encoding="utf-8")
        self.assertRegex(source, r"\.update\(\{\s*revoked_at")
        self.assertIn("TOKEN_NOT_FOUND", source)
        self.assertIn("revoked: true", source.replace("revoked:true", "revoked: true"))
        self.assertNotIn(".delete(", source)

    def test_shared_error_and_cors_codes_are_used(self):
        source = AUTH_FN.read_text(encoding="utf-8")
        for code in (
            "SERVER_CONFIG_ERROR",
            "METHOD_NOT_ALLOWED",
            "INVALID_ACTION",
            "ORIGIN_FORBIDDEN",
            "TICKET_INVALID",
            "TOKEN_NOT_FOUND",
        ):
            self.assertIn(code, source)
        self.assertIn("corsHeaders", source)
        self.assertIn("originAllowed", source)

    def test_no_plaintext_or_console_logging(self):
        for path in (AUTH_FN, SHARED):
            source = path.read_text(encoding="utf-8")
            self.assertNotRegex(source, r"console\.(?:log|error|warn|info|debug)")
            self.assertNotRegex(source, r"console\.(?:log|error|warn)\([^\n]*(?:token|ticket)")


if __name__ == "__main__":
    unittest.main()
