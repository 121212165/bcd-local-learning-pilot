import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / 'supabase' / 'migrations' / '20261203010000_plugin_tokens_and_plans.sql'
LOCKDOWN_MIGRATION = ROOT / 'supabase' / 'migrations' / '20261203030000_quota_retention_and_plan_lockdown.sql'

TABLES = ('plugin_tokens', 'plugin_login_tickets', 'user_plans')


class PluginSchemaContractTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(MIGRATION.exists(), f'missing migration: {MIGRATION}')
        self.sql = MIGRATION.read_text(encoding='utf-8')
        self.lower = self.sql.lower()

    def table_block(self, table):
        match = re.search(
            r'create table if not exists public\.' + re.escape(table) + r'\s*\((.*?)\n\)\s*;',
            self.lower, re.S)
        self.assertIsNotNone(match, f'create table if not exists public.{table} not found')
        return match.group(1)

    def test_tables_are_created_with_if_not_exists(self):
        for table in TABLES:
            with self.subTest(table=table):
                self.assertIn(f'create table if not exists public.{table}', self.lower)

    def test_every_table_enables_row_level_security(self):
        for table in TABLES:
            with self.subTest(table=table):
                self.assertRegex(
                    self.lower,
                    r'alter table public\.' + re.escape(table) + r'\s+enable row level security')

    def test_owner_policies_use_auth_uid_for_tokens_and_plans(self):
        for table in ('plugin_tokens', 'user_plans'):
            with self.subTest(table=table):
                policies = re.findall(
                    r'create policy (\w+) on public\.' + re.escape(table) + r'([^;]*);',
                    self.lower)
                self.assertTrue(policies, f'{table} has no policy')
                self.assertTrue(any(name.startswith(table + '_owner') for name, _ in policies))
                self.assertTrue(
                    any('using (auth.uid() = owner)' in body and 'with check (auth.uid() = owner)' in body
                        for _, body in policies),
                    f'{table} owner policy must use/auth check auth.uid() = owner')

    def test_plugin_tokens_cannot_be_deleted_and_supports_revocation(self):
        self.assertNotRegex(self.lower, r'create policy \w+ on public\.plugin_tokens[^;]*for delete')
        self.assertRegex(self.table_block('plugin_tokens'), r'revoked_at timestamptz')
        self.assertNotRegex(self.lower, r'grant\s+[^;]*delete[^;]*on public\.plugin_tokens')

    def test_token_hash_is_unique_and_never_plaintext(self):
        block = self.table_block('plugin_tokens')
        self.assertRegex(block, r'token_hash text not null unique')
        self.assertNotRegex(self.lower, r'\btoken\s+text\b')
        self.assertNotIn('plaintext', self.lower)

    def test_login_tickets_are_hashed_and_expire(self):
        block = self.table_block('plugin_login_tickets')
        self.assertRegex(block, r'ticket_hash text not null unique')
        self.assertIn('expires_at timestamptz not null', block)
        self.assertRegex(block, r'used_at timestamptz')

    def test_login_tickets_allow_only_insert_for_authenticated(self):
        self.assertRegex(
            self.lower,
            r'create policy \w+ on public\.plugin_login_tickets[^;]*for insert[^;]*auth\.uid\(\) = owner')
        self.assertNotRegex(self.lower, r'create policy \w+ on public\.plugin_login_tickets[^;]*for select')
        self.assertNotRegex(self.lower, r'create policy \w+ on public\.plugin_login_tickets[^;]*for update')
        self.assertNotRegex(self.lower, r'create policy \w+ on public\.plugin_login_tickets[^;]*for delete')

    def test_user_plans_carries_plan_and_quota(self):
        block = self.table_block('user_plans')
        self.assertRegex(block, r'plan text not null default \'free\'')
        self.assertRegex(block, r'monthly_call_quota integer not null default 1000')
        self.assertRegex(block, r'period_start date not null')

    def test_grants_follow_least_privilege(self):
        self.assertIn('grant select, insert, update on public.plugin_tokens to authenticated', self.lower)
        self.assertIn('grant select, insert, update on public.user_plans to authenticated', self.lower)
        self.assertIn('grant insert on public.plugin_login_tickets to authenticated', self.lower)
        for table in TABLES:
            with self.subTest(table=table):
                self.assertRegex(self.lower, r'grant all on public\.' + re.escape(table) + r' to service_role')


class PlanLockdownMigrationTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(LOCKDOWN_MIGRATION.is_file(), f'missing migration: {LOCKDOWN_MIGRATION}')
        self.sql = LOCKDOWN_MIGRATION.read_text(encoding='utf-8')
        self.lower = self.sql.lower()

    def test_user_plans_cannot_be_written_by_authenticated(self):
        self.assertIn('revoke insert, update on public.user_plans from authenticated', self.lower)
        self.assertIn('drop policy if exists user_plans_owner_insert on public.user_plans', self.lower)
        self.assertIn('drop policy if exists user_plans_owner_update on public.user_plans', self.lower)
        self.assertNotIn('grant insert on public.user_plans to authenticated', self.lower)
        self.assertNotIn('grant update on public.user_plans to authenticated', self.lower)
        self.assertNotRegex(self.lower, r'create policy user_plans_owner_(?:insert|update)')

    def test_user_plans_read_access_is_kept(self):
        self.assertIn('grant select on public.user_plans to authenticated', self.lower)
        self.assertIn('drop policy if exists user_plans_owner_read on public.user_plans', self.lower)
        self.assertIn('create policy user_plans_owner_read on public.user_plans', self.lower)

    def test_plugin_tokens_grants_are_column_scoped(self):
        self.assertIn('revoke all on public.plugin_tokens from authenticated', self.lower)
        self.assertIn(
            'grant select (id, owner, name, last_used_at, created_at, revoked_at) '
            'on public.plugin_tokens to authenticated', self.lower)
        self.assertIn(
            'grant insert (owner, name, token_hash, scopes) '
            'on public.plugin_tokens to authenticated', self.lower)
        self.assertIn(
            'grant update (name, revoked_at) on public.plugin_tokens to authenticated', self.lower)
        self.assertNotRegex(
            self.lower, r'grant select[^;\n]*token_hash[^;\n]*on public\.plugin_tokens to authenticated')

    def test_reserve_model_call_keeps_monthly_rows(self):
        self.assertIn('create or replace function public.reserve_model_call(', self.lower)
        self.assertIn("interval '40 days'", self.lower)
        self.assertNotIn("interval '24 hours'", self.lower)
        self.assertIn('pg_advisory_xact_lock', self.lower)
        self.assertIn('security definer', self.lower)
        self.assertIn('set search_path = public', self.lower)
        self.assertIn("interval '1 hour'", self.lower)
        self.assertIn('>= 20', self.lower)
        self.assertIn('>= 60', self.lower)
        self.assertIn(
            'revoke all on function public.reserve_model_call(uuid, text, text, text, int) from public',
            self.lower)
        self.assertIn(
            'revoke all on function public.reserve_model_call(uuid, text, text, text, int) from anon, authenticated',
            self.lower)
        self.assertIn(
            'grant execute on function public.reserve_model_call(uuid, text, text, text, int) to service_role',
            self.lower)


if __name__ == '__main__':
    unittest.main()
