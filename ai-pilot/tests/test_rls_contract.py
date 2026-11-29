import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT.parent / 'supabase' / 'migrations'
UI = ROOT / 'ui'

RLS_TABLES = {
    'versions', 'learning_answers', 'learning_masters', 'learning_reviews',
    'learning_versions', 'user_api_keys', 'model_calls', 'version_provenance',
}
LEARNING_TABLES = {'learning_answers', 'learning_masters', 'learning_reviews', 'learning_versions'}
SERVICE_ONLY = {'user_api_keys', 'model_calls', 'version_provenance'}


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
