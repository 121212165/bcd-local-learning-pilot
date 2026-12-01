import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT.parent / 'supabase' / 'migrations'
UI = ROOT / 'ui'

RLS_TABLES = {
    'versions', 'learning_answers', 'learning_masters', 'learning_reviews',
    'learning_versions', 'user_api_keys', 'model_calls', 'version_provenance',
    'user_api_credentials', 'user_models', 'user_model_defaults',
}
LEARNING_TABLES = {'learning_answers', 'learning_masters', 'learning_reviews', 'learning_versions'}
SERVICE_ONLY = {'user_api_keys', 'model_calls', 'version_provenance', 'user_api_credentials', 'user_models', 'user_model_defaults'}


class RlsContractTests(unittest.TestCase):
    def setUp(self):
        self.sql = '\n'.join(path.read_text(encoding='utf-8') for path in sorted(MIGRATIONS.glob('*.sql')))

    def test_every_table_enables_row_level_security(self):
        for table in sorted(RLS_TABLES):
            with self.subTest(table=table):
                self.assertRegex(self.sql, r'alter table public\.' + re.escape(table) + r'\s+enable row level security')

    def test_owner_policies_cover_versions_and_learning_state(self):
        for table in sorted({'versions'} | LEARNING_TABLES):
            with self.subTest(table=table):
                self.assertRegex(self.sql, r'create policy \w+ on public\.' + re.escape(table))
        for policy in ('versions_seed_read', 'versions_owner_read', 'versions_owner_insert',
                       'versions_owner_update', 'versions_owner_delete'):
            with self.subTest(policy=policy):
                self.assertIn(policy, self.sql)
        for table in sorted(LEARNING_TABLES):
            with self.subTest(table=table):
                self.assertIn(table + '_owner_all', self.sql)

    def test_service_only_tables_revoke_client_access(self):
        for table in sorted(SERVICE_ONLY):
            with self.subTest(table=table):
                self.assertRegex(self.sql, r'revoke all on public\.' + re.escape(table) + r' from anon, authenticated')
                self.assertRegex(self.sql, r'grant [^;]*on public\.' + re.escape(table) + r' to service_role')

    def test_multi_key_schema_and_legacy_migration_contract(self):
        sql = (MIGRATIONS / '20261130010000_multi_model_key_vault.sql').read_text(encoding='utf-8')
        for column in ('owner', 'label', 'provider', 'ciphertext', 'iv', 'key_version', 'last4', 'base_url', 'created_at', 'updated_at'):
            with self.subTest(column=column):
                self.assertRegex(sql, r'\b' + column + r'\b')
        self.assertIn('create table if not exists public.user_api_credentials', sql)
        self.assertIn('legacy_provider text', sql)
        self.assertIn('unique (owner, legacy_provider)', sql.lower())
        self.assertIn('unique (id, owner)', sql.lower())
        self.assertIn('credential_id', sql)
        self.assertIn('foreign key (credential_id, owner)', sql.lower())
        self.assertIn('user_model_defaults', sql)
        self.assertNotIn('course_model_selections', sql)
        self.assertRegex(sql, r'insert into public\.user_api_credentials\s*\(id, owner, legacy_provider, label, provider, ciphertext, iv, key_version, last4, base_url, created_at, updated_at\)')
        self.assertRegex(sql, r'md5\(owner::text\s*\|\|\s*\':\'\s*\|\|\s*provider\)::uuid')
        self.assertRegex(sql, r'from public\.user_api_credentials as current\s+left join public\.user_api_keys as old\s+on old\.owner = current\.owner\s+and old\.provider = current\.legacy_provider')
        self.assertRegex(sql, r'where current\.legacy_provider is not null\s+and \(old\.owner is null\s+or current\.id <> md5\(old\.owner::text\s*\|\|\s*\':\'\s*\|\|\s*old\.provider\)::uuid\)')
        self.assertRegex(sql, r'if exists \([\s\S]*?old\.owner is null[\s\S]*?raise exception')
        self.assertRegex(sql, r'from public\.user_api_keys as old\s+left join public\.user_api_credentials as current\s+on current\.owner = old\.owner\s+and current\.legacy_provider = old\.provider\s+where current\.id is null\s+or current\.id <> md5\(old\.owner::text\s*\|\|\s*\':\'\s*\|\|\s*old\.provider\)::uuid[\s\S]*?raise exception')
        self.assertRegex(sql, r'from public\.user_api_keys\s+on conflict \(owner, legacy_provider\) do update set')
        self.assertNotRegex(sql, r'on conflict \(owner, legacy_provider\) do update set\s*id\s*=')
        self.assertNotRegex(sql, r'where public\.user_api_credentials\.id\s*=\s*excluded\.id')
        for column in ('ciphertext', 'iv', 'key_version', 'last4', 'base_url', 'created_at', 'updated_at'):
            with self.subTest(mapped_column=column):
                self.assertRegex(sql, r'insert into public\.user_api_credentials\s*\([^)]*\b' + re.escape(column) + r'\b[^)]*\)\s*select[\s\S]*?\b' + re.escape(column) + r'\b')
                self.assertIn(column + ' = excluded.' + column, sql)
        self.assertNotRegex(sql, r'on conflict\s+do nothing')
        self.assertNotRegex(sql, r'drop table[^;]*user_api_keys')
        self.assertEqual(len(re.findall(r'alter table public\.(?:user_api_credentials|user_models|user_model_defaults) enable row level security', sql)), 3)
        self.assertIn('revoke all on public.user_api_credentials from anon, authenticated', sql)
        self.assertIn('grant all on public.user_api_credentials to service_role', sql)

    def test_frontend_never_references_service_role(self):
        pattern = re.compile(r'service[_-]?role', re.I)
        files = [path for path in list(UI.rglob('*.js')) + list(UI.rglob('*.html')) if 'vendor' not in path.parts]
        self.assertTrue(files)
        for path in files:
            with self.subTest(file=str(path.relative_to(UI))):
                self.assertNotRegex(path.read_text(encoding='utf-8', errors='ignore'), pattern)

    def test_seed_versions_do_not_rely_on_null_owner(self):
        sql = (MIGRATIONS / '20261129040000_v63_hardening.sql').read_text(encoding='utf-8')
        self.assertIn('is_seed', sql)
        self.assertIn('using (is_seed = true)', sql)
        tail = sql.split('drop policy if exists versions_seed_read', 1)[1]
        self.assertNotIn('owner is null', tail)
        self.assertIn('client_ip', sql)

    def test_auth_hardening_defaults(self):
        config = (ROOT.parent / 'supabase' / 'config.toml').read_text(encoding='utf-8')
        self.assertIn('enable_confirmations = true', config)
        self.assertIn('minimum_password_length = 10', config)
        self.assertIn('password_requirements = "lower_upper_letters_digits"', config)
        self.assertIn('sign_in_sign_ups = 10', config)

    def test_final_policy_state_has_no_permissive_true_or_all_without_check(self):
        policies = {}
        for path in sorted(MIGRATIONS.glob('*.sql')):
            for statement in re.split(r';\s*(?:\n|$)', path.read_text(encoding='utf-8')):
                dropped = re.search(r'drop policy if exists\s+(\w+)', statement, re.I)
                if dropped:
                    policies.pop(dropped.group(1), None)
                created = re.search(r'create policy\s+(\w+)\s+on\s+public\.(\w+)(.*)', statement, re.I | re.S)
                if created:
                    policies[created.group(1)] = (created.group(2), created.group(3))
        self.assertTrue(policies)
        for name, (table, body) in policies.items():
            with self.subTest(policy=name):
                self.assertNotRegex(body, r'using\s*\(\s*true\s*\)')
                if not re.search(r'\bfor\s+(select|insert|update|delete)\b', body, re.I):
                    self.assertIn('using', body.lower())
                    self.assertIn('with check', body.lower())


if __name__ == '__main__':
    unittest.main()
