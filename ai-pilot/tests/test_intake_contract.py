import http.client
import json
import pathlib
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from learning_server import create_server

UI = Path(__file__).resolve().parents[1] / 'ui'
ASSETS = UI / 'assets'
VENDOR = UI / 'vendor' / 'pdf'


class IntakeContractTests(unittest.TestCase):
    def test_assets_expose_parser_branches_and_limits(self):
        intake = (ASSETS / 'intake.js').read_text(encoding='utf-8')
        for contract in ('DecompressionStream', 'deflate-raw', 'DOMParser', 'word/document.xml', '100 * 1024', '10 * 1024 * 1024', '100', '2 * 1024 * 1024', '5 * 1024 * 1024'):
            with self.subTest(contract=contract):
                self.assertIn(contract, intake)
        self.assertIn('addFile', intake)
        self.assertIn('getContext', intake)
        self.assertIn('MAX_XML_OUTPUT', intake)
        self.assertIn('解压内容超过限制', intake)
        self.assertIn('MAX_CONTEXT_BYTES', intake)

    def test_link_platform_registry_covers_required_hosts(self):
        source = (ASSETS / 'links.js').read_text(encoding='utf-8')
        for host in ('bilibili.com', 'youtube.com', 'zhihu.com', 'mp.weixin.qq.com', 'dedao.cn', 'd.dedao.cn', 'biji.com', 'iflyrec.com', 'xfyun.cn', 'voicecloud.cn', 'tingwu.aliyun.com', 'tongyi.aliyun.com', 'qianwen.com', 'feishu.cn', 'meeting.tencent.com', 'xiaoyuzhoufm.com', 'ximalaya.com'):
            with self.subTest(host=host):
                self.assertIn(host.replace('.', r'\.'), source)

    def test_assistant_has_link_and_file_intake_controls(self):
        html = (UI / 'assistant-demo.html').read_text(encoding='utf-8')
        js = (ASSETS / 'assistant.js').read_text(encoding='utf-8')
        self.assertIn('type="file"', html)
        self.assertIn('id="linkInput"', html)
        self.assertIn('getContext()', js)
        self.assertIn('/api/link', js)

    def test_vendored_pdf_is_local_and_loaded_lazily(self):
        for name in ('pdf.min.mjs', 'pdf.worker.min.mjs', 'LICENSE'):
            with self.subTest(name=name):
                self.assertTrue((VENDOR / name).is_file(), name + ' 缺失')
                self.assertGreater((VENDOR / name).stat().st_size, 1000)
        package = json.loads((VENDOR / 'package.json').read_text(encoding='utf-8'))
        self.assertGreaterEqual(tuple(int(part) for part in package['version'].split('.')[:3]), (4, 2, 67))
        intake = (ASSETS / 'intake.js').read_text(encoding='utf-8')
        self.assertIn("import('../vendor/pdf/pdf.min.mjs')", intake)
        self.assertIn("workerSrc = '../vendor/pdf/pdf.worker.min.mjs'", intake)
        self.assertIn('isEvalSupported: false', intake)
        html = (UI / 'assistant-demo.html').read_text(encoding='utf-8')
        self.assertNotIn('vendor/pdf/pdf.min.js', html)
        self.assertLess(html.index('assets/links.js'), html.index('assets/intake.js'))
        self.assertLess(html.index('assets/intake.js'), html.index('assets/assistant.js'))
        server = (Path(__file__).resolve().parents[1] / 'scripts' / 'learning_server.py').read_text(encoding='utf-8')
        for contract in ("'/vendor/pdf/pdf.min.mjs'", "'/vendor/pdf/pdf.worker.min.mjs'", "'/api/link'", 'worker-src'):
            with self.subTest(contract=contract):
                self.assertIn(contract, server)


class IntakeServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = create_server(pathlib.Path(self.tmp.name) / 'test.db', port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.csrf = self.request('GET', '/api/session')[2]['csrf']

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.tmp.cleanup()

    def request(self, method, path, data=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
        body = None if data is None else json.dumps(data)
        headers = {'Content-Type': 'application/json', 'Origin': 'http://127.0.0.1:' + str(self.server.server_port),
                   'X-CSRF-Token': getattr(self, 'csrf', ''), 'Cookie': 'csrf=' + getattr(self, 'csrf', '')}
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        raw = response.read()
        conn.close()
        if 'application/json' in response.getheader('Content-Type', ''):
            return response.status, dict(response.getheaders()), json.loads(raw)
        return response.status, dict(response.getheaders()), raw

    def test_serves_vendored_pdf_assets_same_origin(self):
        for path in ('/vendor/pdf/pdf.min.mjs', '/vendor/pdf/pdf.worker.min.mjs', '/assets/intake.js', '/assets/links.js'):
            with self.subTest(path=path):
                status, headers, body = self.request('GET', path)
                self.assertEqual(status, 200)
                self.assertIn('javascript', headers['Content-Type'])
                self.assertGreater(len(body), 500)

    def test_link_route_blocks_private_targets(self):
        status, _, payload = self.request('POST', '/api/link', {'url': 'http://127.0.0.1/'})
        self.assertEqual(status, 400)
        self.assertEqual(payload['error'], 'private_address_blocked')
        status, _, payload = self.request('POST', '/api/link', {'url': 'http://[::1]/', 'extra': True})
        self.assertEqual(status, 400)


if __name__ == '__main__':
    unittest.main()
