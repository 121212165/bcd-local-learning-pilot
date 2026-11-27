import importlib
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'scripts'))
import provider_catalog


class ProviderCatalogTests(unittest.TestCase):
    def test_only_deepseek_is_callable(self):
        data = provider_catalog.list_providers()
        callable_ids = [item['id'] for item in data['providers'] if item['callable']]
        self.assertEqual(['deepseek'], callable_ids)
        for item in data['providers']:
            if item['id'] == 'deepseek':
                note = item.get('verifiedNote') or ''
                self.assertIn('https://api-docs.deepseek.com/zh-cn/', note)
                self.assertIn('deepseek-flash', note)
                self.assertIn('2026-11-27', note)
            else:
                self.assertNotIn('verifiedNote', item)
                self.assertNotIn('api-docs.deepseek.com', json.dumps(item, ensure_ascii=False))

    def test_status_is_data_not_runtime(self):
        provider_catalog.set_status('zhipu', 'api_verified')
        reloaded = importlib.reload(provider_catalog)
        item = next(p for p in reloaded.list_providers()['providers'] if p['id'] == 'deepseek')
        self.assertEqual('api_verified', item['status'])
        self.assertTrue(item['callable'])
        zhipu = next(p for p in reloaded.list_providers()['providers'] if p['id'] == 'zhipu')
        self.assertEqual('unverified', zhipu['status'])

    def test_unknown_provider_still_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            provider_catalog.set_status('not-exist', 'api_verified')
        self.assertEqual('provider_not_found', str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
