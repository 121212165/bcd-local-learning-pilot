import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import link_fetch


class LinkFetchContractTests(unittest.TestCase):
    def test_blocks_non_public_literal_addresses(self):
        for url in ('http://127.0.0.1/', 'http://10.0.0.1/', 'http://169.254.169.254/latest/meta-data/', 'file:///etc/passwd'):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    link_fetch.fetch_link(url)

    def test_blocks_multicast_unspecified_and_ipv6_internal(self):
        for url in ('http://0.0.0.0/', 'http://224.0.0.1/', 'http://[::1]/',
                    'http://[fe80::1]/', 'http://[fc00::1]/', 'http://[::ffff:127.0.0.1]/'):
            with self.subTest(url=url):
                with self.assertRaises(ValueError) as ctx:
                    link_fetch.fetch_link(url)
                self.assertIn(ctx.exception.args[0], {'private_address_blocked', 'invalid_url'})

    def test_dns_answer_is_revalidated(self):
        fake = [(2, 1, 6, '', ('10.0.0.5', 80))]
        with mock.patch('socket.getaddrinfo', return_value=fake):
            with self.assertRaises(ValueError) as ctx:
                link_fetch._resolve_public('evil.example', 80)
        self.assertEqual('private_address_blocked', ctx.exception.args[0])

    def test_connect_rechecks_connected_peer(self):
        class FakeSocket:
            def __init__(self):
                self.closed = False
            def getpeername(self):
                return ('127.0.0.1', 80)
            def close(self):
                self.closed = True

        sock = FakeSocket()
        with mock.patch('socket.create_connection', return_value=sock):
            with self.assertRaises(ValueError):
                link_fetch._connect('93.184.216.34', 80)
        self.assertTrue(sock.closed)

    def test_fetch_returns_title_and_text_for_public_response(self):
        result = link_fetch.extract_html('<html><head><title>Page</title></head><body><script>bad()</script><p>Hello</p></body></html>')
        self.assertEqual({'title': 'Page', 'text': 'Hello'}, result)

    def _request_with(self, response):
        class FakeConnection:
            def __init__(self, *args, **kwargs): pass
            def request(self, *args, **kwargs): pass
            def getresponse(self): return response
            def close(self): pass
        parsed, port = link_fetch._validate('http://example.com/file')
        with mock.patch('http.client.HTTPConnection', FakeConnection), \
                mock.patch.object(link_fetch, '_connect', return_value=object()):
            return link_fetch._request(parsed, port, '93.184.216.34')

    def test_redirect_is_not_followed(self):
        class Response:
            status = 302
            headers = {}
        with self.assertRaises(ValueError) as ctx:
            self._request_with(Response())
        self.assertEqual('redirect_not_allowed', ctx.exception.args[0])

    def test_pdf_placeholder_and_body_read_cap(self):
        import email.message
        class Response:
            status = 200
            def __init__(self):
                self.headers = email.message.Message()
                self.headers['Content-Type'] = 'application/pdf'
                self.read_args = []
            def read(self, amount):
                self.read_args.append(amount)
                return b'%PDF-1.7'
        response = Response()
        result = self._request_with(response)
        self.assertEqual('file', result['title'])
        self.assertIn('PDF', result['text'])
        self.assertEqual([link_fetch.MAX_BYTES], response.read_args)


if __name__ == '__main__':
    unittest.main()
