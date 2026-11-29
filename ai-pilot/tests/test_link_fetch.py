import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import link_fetch


class LinkFetchContractTests(unittest.TestCase):
    def test_blocks_non_public_literal_addresses(self):
        for url in ('http://127.0.0.1/', 'http://10.0.0.1/', 'http://169.254.169.254/latest/meta-data/', 'file:///etc/passwd'):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    link_fetch.fetch_link(url)

    def test_fetch_returns_title_and_text_for_public_response(self):
        result = link_fetch.extract_html('<html><head><title>Page</title></head><body><script>bad()</script><p>Hello</p></body></html>')
        self.assertEqual({'title': 'Page', 'text': 'Hello'}, result)


if __name__ == '__main__':
    unittest.main()
