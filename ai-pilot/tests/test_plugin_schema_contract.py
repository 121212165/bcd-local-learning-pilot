import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / 'supabase' / 'migrations' / '20261203010000_plugin_tokens_and_plans.sql'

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


if __name__ == '__main__':
    unittest.main()
