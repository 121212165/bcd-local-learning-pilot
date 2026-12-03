import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
FUNCTIONS = ROOT / "supabase" / "functions"
QUOTA = FUNCTIONS / "_shared" / "quota.ts"
PROXY = FUNCTIONS / "model-proxy" / "index.ts"
MIGRATION = ROOT / "supabase" / "migrations" / "20261203020000_quota_usage.sql"


class QuotaContractTests(unittest.TestCase):
    def test_sources_exist(self):
        self.assertTrue(QUOTA.is_file(), f"missing {QUOTA}")
        self.assertTrue(PROXY.is_file(), f"missing {PROXY}")
        self.assertTrue(MIGRATION.is_file(), f"missing {MIGRATION}")

    def test_shared_quota_module_exports_defaults_and_checker(self):
        source = QUOTA.read_text(encoding="utf-8")
        self.assertIn('export const DEFAULT_PLAN = "free";', source)
        self.assertIn("export const DEFAULT_QUOTA = 1000;", source)
        self.assertIn("export async function checkQuota(owner: string, db: any)", source)
        self.assertIn("Promise<{ allowed: boolean; plan: string; quota: number; used: number; unavailable: boolean }>", source)

    def test_checker_reads_user_plans_and_counts_month_calls(self):
        source = QUOTA.read_text(encoding="utf-8")
        self.assertIn('db.from("user_plans")', source)
        self.assertIn("monthly_call_quota", source)
        self.assertRegex(source, r'\.eq\(\s*"owner"\s*,\s*owner\s*\)')
        self.assertIn('db.from("model_calls")', source)
        self.assertRegex(source, r'count:\s*"exact"')
        self.assertRegex(source, r"head:\s*true")
        self.assertIn("created_at", source)
        self.assertRegex(source, r"getUTCFullYear|getFullYear|date_trunc|startOfMonth|monthStart")

    def test_quota_defaults_and_allow_boundary_are_explicit(self):
        source = QUOTA.read_text(encoding="utf-8")
        self.assertRegex(source, r"used\s*>=\s*quota")
        self.assertIn("DEFAULT_PLAN", source)
        self.assertIn("DEFAULT_QUOTA", source)
        self.assertIn("allowed", source)

    def test_proxy_enforces_quota_before_reservation(self):
        source = PROXY.read_text(encoding="utf-8")
        self.assertIn('import { checkQuota } from "../_shared/quota.ts";', source)
        self.assertIn("await checkQuota(owner, db)", source)
        quota_index = source.index("await checkQuota(owner, db)")
        reserve_index = source.index('db.rpc("reserve_model_call"')
        self.assertLess(quota_index, reserve_index, "quota check must run before reserve_model_call")

    def test_proxy_returns_429_quota_exceeded_with_plan_and_quota(self):
        source = PROXY.read_text(encoding="utf-8")
        self.assertRegex(source, r'error:\s*"QUOTA_EXCEEDED"')
        self.assertIn("plan", source)
        self.assertIn("quota", source)
        self.assertRegex(source, r"QUOTA_EXCEEDED[\s\S]{0,200}?429|429[\s\S]{0,200}?QUOTA_EXCEEDED")
        self.assertRegex(source, r"quota\.allowed|!quota\.allowed")
        self.assertRegex(source, r"quota\.plan")
        self.assertRegex(source, r"quota\.quota")

    def test_checker_fails_closed_when_plan_or_count_unavailable(self):
        source = QUOTA.read_text(encoding="utf-8")
        self.assertIn("unavailable: boolean", source)
        self.assertEqual(source.count("unavailable: true"), 2, "plan and count errors must both flag unavailable")
        self.assertIn("unavailable: false", source)
        error_branches = re.findall(r"return\s*\{[^}]*unavailable:\s*true[^}]*\}", source)
        self.assertEqual(len(error_branches), 2)
        for branch in error_branches:
            self.assertIn("allowed: false", branch, "unavailable quota checks must not fail open")
        self.assertNotRegex(source, r"(?:planError|countError)[^;]{0,200}?allowed:\s*true")

    def test_proxy_returns_503_when_quota_check_is_unavailable(self):
        source = PROXY.read_text(encoding="utf-8")
        self.assertIn('"QUOTA_UNAVAILABLE"', source)
        self.assertRegex(source, r"quota\.unavailable")
        start = source.index("if (!quota.allowed)")
        end = source.index("let provider =", start)
        block = source[start:end]
        self.assertIn('"QUOTA_UNAVAILABLE"', block)
        self.assertIn("503", block)
        self.assertIn('"QUOTA_EXCEEDED"', block)
        self.assertIn("429", block)
        self.assertLess(block.index("QUOTA_UNAVAILABLE"), block.index("QUOTA_EXCEEDED"))

    def test_proxy_accepts_plugin_tokens_after_service_db_creation(self):
        source = PROXY.read_text(encoding="utf-8")
        self.assertIn('verifyPluginToken', source)
        self.assertIn('"lwb_"', source)
        self.assertRegex(source, r"startsWith\(\s*[\"']lwb_")
        self.assertIn('"AUTH_INVALID"', source)
        self.assertIn("auth.getUser", source)
        self.assertRegex(source, r"verifyPluginToken[\s\S]{0,300}?owner|owner[\s\S]{0,300}?verifyPluginToken")
        db_index = source.index("createClient(url, service)")
        plugin_index = source.index("await verifyPluginToken(")
        self.assertLess(db_index, plugin_index, "service db must be created before plugin token verification")
        self.assertIn("401", source)

    def test_proxy_allows_originless_plugin_calls_but_keeps_forbidden(self):
        source = PROXY.read_text(encoding="utf-8")
        self.assertIn("if (origin !== null && !originAllowed(origin))", source)
        self.assertIn('"ORIGIN_FORBIDDEN"', source)
        self.assertIn("403", source)

    def test_usage_rpc_migration_exposes_plan_quota_used_period(self):
        sql = MIGRATION.read_text(encoding="utf-8").lower()
        self.assertIn("create or replace function public.model_call_usage()", sql)
        self.assertIn("security definer", sql)
        self.assertIn("set search_path = public", sql)
        for field in ("plan", "quota", "used", "period_start"):
            self.assertIn(field, sql)
        self.assertIn("auth.uid()", sql)
        self.assertIn("date_trunc('month', now())", sql)
        self.assertIn("coalesce", sql)
        self.assertIn("'free'", sql)
        self.assertIn("1000", sql)

    def test_usage_rpc_grants_only_authenticated(self):
        sql = MIGRATION.read_text(encoding="utf-8").lower()
        self.assertIn("revoke all on function public.model_call_usage() from public", sql)
        self.assertIn("revoke all on function public.model_call_usage() from anon", sql)
        self.assertIn("grant execute on function public.model_call_usage() to authenticated", sql)

    def test_proxy_emits_no_console_output(self):
        source = PROXY.read_text(encoding="utf-8")
        self.assertNotRegex(source, r"console\.(?:log|error|warn|info|debug)")
        self.assertNotRegex(source, r"token_hash|console[^\n]*token")


if __name__ == "__main__":
    unittest.main()
