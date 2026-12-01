import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
FUNCTIONS = ROOT / "supabase" / "functions"


class ModelProxyContractTests(unittest.TestCase):
    def test_provider_catalog_contains_secure_endpoints_and_defaults(self):
        source = (FUNCTIONS / "_shared" / "providers.ts").read_text(encoding="utf-8")
        for host in ("api.deepseek.com", "dashscope.aliyuncs.com", "ark.cn-beijing.volces.com", "api.moonshot.cn", "open.bigmodel.cn"):
            self.assertIn(host, source)
        self.assertIn("custom", source)
        self.assertIn("https:", source)
        self.assertRegex(source, r"localhost|private|127\.0\.0\.1")

    def test_vault_and_audit_schema_keep_only_encrypted_key_material(self):
        sql = (ROOT / "supabase" / "migrations" / "20261129020000_v62_key_vault.sql").read_text(encoding="utf-8").lower()
        for field in ("ciphertext", "iv", "key_version", "last4", "prompt_chars", "response_chars", "latency_ms"):
            self.assertIn(field, sql)
        self.assertIn("revoke all", sql)
        self.assertIn("from anon, authenticated", sql)
        self.assertNotRegex(sql, r"(?:prompt|response)_body|api_key\s+text")

    def test_crypto_uses_aes_gcm_and_runtime_master_key(self):
        source = (FUNCTIONS / "_shared" / "crypto.ts").read_text(encoding="utf-8")
        self.assertIn("AES-GCM", source)
        self.assertIn("BYOK_MASTER_KEY", source)
        self.assertRegex(source, r"getRandomValues")

    def test_proxy_enforces_size_timeout_and_atomic_hourly_limit(self):
        source = (FUNCTIONS / "model-proxy" / "index.ts").read_text(encoding="utf-8")
        self.assertRegex(source, r"65536|64\s*\*\s*1024")
        self.assertIn("2048", source)
        self.assertIn("AbortSignal.timeout", source)
        self.assertIn("model_calls", source)
        self.assertIn("429", source)
        self.assertIn("client_ip", source)

    def test_quota_reservation_is_atomic_rpc(self):
        proxy = (FUNCTIONS / "model-proxy" / "index.ts").read_text(encoding="utf-8")
        sql = (ROOT / "supabase" / "migrations" / "20261129040000_v63_hardening.sql").read_text(encoding="utf-8")
        self.assertIn('db.rpc("reserve_model_call"', proxy)
        self.assertIn("reserve_model_call", sql)
        self.assertIn("pg_advisory_xact_lock", sql)
        self.assertIn("interval '24 hours'", sql)
        self.assertNotIn("ownerCount", proxy)

    def test_custom_endpoint_blocks_private_dns_and_redirects(self):
        providers = (FUNCTIONS / "_shared" / "providers.ts").read_text(encoding="utf-8")
        proxy = (FUNCTIONS / "model-proxy" / "index.ts").read_text(encoding="utf-8")
        self.assertIn("Deno.resolveDns", providers)
        self.assertIn("isPublicIp", providers)
        self.assertIn("resolvesToPublicHost", providers)
        self.assertIn("resolvesToPublicHost", proxy)
        self.assertIn('redirect: "manual"', proxy)
        self.assertIn("clientIp", proxy)

    def test_provider_maps_use_own_property_checks(self):
        providers = (FUNCTIONS / "_shared" / "providers.ts").read_text(encoding="utf-8")
        proxy = (FUNCTIONS / "model-proxy" / "index.ts").read_text(encoding="utf-8")
        vault = (FUNCTIONS / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        self.assertIn("Object.hasOwn", providers)
        for source in (proxy, vault):
            self.assertIn("isKnownProvider", source)
        self.assertNotIn("provider in PROVIDERS", proxy)

    def test_vault_persists_custom_base_url(self):
        source = (FUNCTIONS / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        self.assertIn("base_url", source)
        self.assertIn('provider === "custom"', source)
        self.assertIn("validCustomUrl", source)

    def test_proxy_resolves_model_and_owner_scoped_credential(self):
        source = (FUNCTIONS / "model-proxy" / "index.ts").read_text(encoding="utf-8")
        self.assertIn('body?.model_id', source)
        self.assertIn('db.from("user_models")', source)
        self.assertIn('.eq("owner", owner)', source)
        self.assertIn('db.from("user_api_credentials")', source)
        self.assertIn('MODEL_NOT_FOUND', source)
        self.assertNotIn('db.from("user_api_keys")', source)
        self.assertNotIn('provider = typeof body?.provider', source)
        self.assertNotRegex(source, r'console\\.(?:log|error|warn)')

    def test_provider_error_does_not_expose_upstream_detail(self):
        source = (FUNCTIONS / "model-proxy" / "index.ts").read_text(encoding="utf-8")
        self.assertIn('response({ error: "PROVIDER_ERROR", upstream_status: upstream.status }, 502, cors)', source)
        self.assertNotRegex(source, r'upstream_status:\s*upstream\.status,\s*detail')

    def test_secrets_never_echoed_and_frontend_has_no_service_role(self):
        source = "\n".join(p.read_text(encoding="utf-8") for p in FUNCTIONS.rglob("*.ts"))
        self.assertIn("auth.getUser", source)
        self.assertNotRegex(source, r"console\.(?:log|error|warn)\([^\n]*(?:api_key|token|error\.message)")
        ui = ROOT / "ai-pilot" / "ui"
        for path in ui.rglob("*"):
            if path.is_file() and path.suffix in {".js", ".html", ".css"}:
                self.assertNotIn("service_role", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
