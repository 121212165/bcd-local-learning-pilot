import http.client
import json
import pathlib
import sqlite3
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'scripts'))
from learning_server import create_server
from test_learning_workflow import sample


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = create_server(pathlib.Path(self.tmp.name) / 'test.db', port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.origin = 'http://127.0.0.1:' + str(self.server.server_port)
        self.csrf = self.request('GET', '/api/session')[2]['csrf']

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.tmp.cleanup()

    def request(self, method, path, data=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        body = None if data is None else json.dumps(data)
        defaults = {'Origin': self.origin, 'Content-Type': 'application/json', 'X-CSRF-Token': getattr(self, 'csrf', ''),
                    'Cookie': 'csrf=' + getattr(self, 'csrf', '')}
        defaults.update(headers or {})
        defaults = {key: value for key, value in defaults.items() if value is not None}
        conn.request(method, path, body=body, headers=defaults)
        response = conn.getresponse()
        raw = response.read().decode()
        result = (response.status, dict(response.getheaders()), json.loads(raw) if 'application/json' in response.getheader('Content-Type', '') else raw)
        conn.close()
        return result

    def test_http_full_flow(self):
        status, headers, page = self.request('GET', '/')
        self.assertEqual(status, 200)
        self.assertIn('workbench-demo.html', page)
        self.assertIn('Content-Security-Policy', headers)
        self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
        status, _, p = self.request('POST', '/api/preview', {'sample': sample(), 'instruction': '生成学习内容'})
        self.assertEqual(status, 200)
        payload = {'session': p['session'], 'approval': p['approval']}
        status, _, node = self.request('POST', '/api/confirm', payload)
        self.assertEqual(status, 200)
        self.assertEqual(node['status'], 'pending_review')
        payload['candidate'] = node['content']
        self.assertEqual(self.request('POST', '/api/edit', payload)[0], 200)
        payload['status'] = 'rejected'
        self.assertEqual(self.request('POST', '/api/review', payload)[2]['status'], 'rejected')
        payload['target_id'] = node['id']
        self.assertEqual(self.request('POST', '/api/rollback', payload)[2]['kind'], 'rollback')
        history = self.request('POST', '/api/history', payload)[2]
        self.assertEqual(len(history['nodes']), 5)
        self.assertEqual(self.request('POST', '/api/confirm', payload)[0], 400)

    def test_security_and_fixed_routes(self):
        for headers in ({'Host': 'evil.example'}, {'Origin': 'https://evil.example'}, {'Origin': 'null'}):
            self.assertEqual(self.request('GET', '/api/session', headers=headers)[0], 403)
        payload = {'sample': sample(), 'instruction': '生成学习内容'}
        self.assertEqual(self.request('POST', '/api/preview', payload, {'X-CSRF-Token': 'wrong'})[0], 403)
        self.assertEqual(self.request('POST', '/api/preview', payload, {'Cookie': 'csrf=wrong'})[0], 403)
        self.assertEqual(self.request('POST', '/api/preview', payload, {'Origin': None})[0], 403)
        self.assertEqual(self.request('POST', '/api/preview', payload, {'Content-Type': 'text/plain'})[0], 415)
        self.assertEqual(self.request('POST', '/api/preview', {'padding': 'x' * 65536})[0], 413)
        self.assertEqual(self.request('GET', '/../learning_store.py')[0], 404)
        self.assertEqual(self.request('POST', '/api/unknown', {})[0], 404)
        self.assertEqual(self.request('GET', '/api/confirm')[0], 404)
        status, _, error = self.request('POST', '/api/preview', {})
        self.assertEqual(status, 400)
        self.assertNotIn('Traceback', json.dumps(error))

    def test_provider_catalog_lists_domestic_vendors_and_callable_status(self):
        status, _, catalog = self.request('GET', '/api/providers')
        self.assertEqual(status, 200)
        ids = {item['id'] for item in catalog['providers']}
        self.assertTrue({'deepseek', 'zhipu', 'qwen', 'minimax', 'kimi', 'doubao', 'hunyuan', 'siliconflow'} <= ids)
        self.assertEqual(['deepseek'], [item['id'] for item in catalog['providers'] if item['callable']])
        self.assertTrue(all(item['sourceUrl'].startswith('https://') for item in catalog['providers']))

    def test_cancel(self):
        p = self.request('POST', '/api/preview', {'sample': sample(), 'instruction': '生成学习内容'})[2]
        payload = {'session': p['session'], 'approval': p['approval']}
        self.assertTrue(self.request('POST', '/api/cancel', payload)[2]['cancelled'])
        self.assertEqual(self.request('POST', '/api/confirm', payload)[0], 400)

    def test_versions_roundtrip(self):
        created = self.request('POST', '/api/versions', {'version': 'v1', 'title': '药物代谢', 'body': '示例正文'})
        self.assertEqual(201, created[0])
        listed = self.request('GET', '/api/versions')
        self.assertEqual(200, listed[0])
        self.assertEqual('药物代谢', listed[2]['items'][0]['title'])
        self.assertEqual('示例正文', listed[2]['items'][0]['body'])

    def test_versions_rejects_extra_fields(self):
        status = self.request('POST', '/api/versions',
                              {'version': 'v1', 'title': '药物代谢', 'body': '示例正文', 'extra': 'x'})[0]
        self.assertEqual(400, status)
        self.assertEqual([], self.request('GET', '/api/versions')[2]['items'])

    def test_version_provenance_read_write_contract(self):
        version = self.request('POST', '/api/versions', {'version':'v1','title':'标题','body':'正文'})[2]
        version_id = version['id']
        saved = self.request('POST', '/api/version-provenance', {
            'version_id': version_id, 'origin_kind': 'generated', 'template_id': 'card-v1',
            'prompt_id': 'recall', 'model': 'm1', 'provider': 'deepseek', 'status': 'draft'})
        self.assertEqual(201, saved[0])
        self.assertEqual(version_id, saved[2]['version_id'])
        listed = self.request('GET', '/api/version-provenance?version_id=' + str(version_id))
        self.assertEqual(200, listed[0])
        self.assertEqual([saved[2]], listed[2]['items'])
        self.assertEqual(400, self.request('GET', '/api/version-provenance?version_id=invalid')[0])
        self.assertEqual(400, self.request('POST', '/api/version-provenance', {
            'version_id': version_id, 'origin_kind': 'generated', 'api_key': 'never-accepted'})[0])

    def test_version_provenance_get_storage_error_is_sanitized(self):
        original = self.server.workflow.store.list_version_provenance
        self.server.workflow.store.list_version_provenance = lambda _version_id: (_ for _ in ()).throw(sqlite3.OperationalError('storage detail'))
        try:
            status, _, body = self.request('GET', '/api/version-provenance?version_id=1')
        finally:
            self.server.workflow.store.list_version_provenance = original
        self.assertEqual(502, status)
        self.assertEqual({'error': 'storage_error'}, body)

    def test_config_error_returns_json_and_keeps_approval_retryable(self):
        from unittest import mock
        import ai_adapter
        preview = self.request('POST', '/api/preview', {
            'sample': sample(), 'instruction': '生成学习内容', 'provider': 'deepseek'})[2]
        payload = {'session': preview['session'], 'approval': preview['approval']}
        with mock.patch.object(ai_adapter, 'load_config',
                               side_effect=ai_adapter.ConfigError('config_missing:LWB_AI_API_KEY')):
            status, _, body = self.request('POST', '/api/confirm', payload)
        self.assertEqual(503, status)
        self.assertEqual({'error': 'config_missing:LWB_AI_API_KEY', 'retryable': True}, body)
        self.assertTrue(self.request('POST', '/api/cancel', payload)[2]['cancelled'])

    def test_session_route_accepts_query_and_cookie_whitespace(self):
        status, _, payload = self.request('GET', '/api/session?refresh=1')
        self.assertEqual(200, status)
        self.assertTrue(payload['csrf'])
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        conn.request('GET', '/api/session', headers={
            'Origin': self.origin,
            'Cookie': 'theme=dark;  csrf=' + self.csrf + ' ;other=1'})
        response = conn.getresponse()
        response.read()
        conn.close()
        self.assertEqual(200, response.status)

    def test_oversized_body_rejected_before_read(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        conn.putrequest('POST', '/api/preview')
        conn.putheader('Origin', self.origin)
        conn.putheader('Content-Type', 'application/json')
        conn.putheader('X-CSRF-Token', self.csrf)
        conn.putheader('Cookie', 'csrf=' + self.csrf)
        conn.putheader('Content-Length', str(65537))
        conn.endheaders()
        response = conn.getresponse()
        response.read()
        conn.close()
        self.assertEqual(413, response.status)


if __name__ == '__main__':
    unittest.main()
