import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / "ui" / "assets" / "render.js"
SANDBOX = ROOT / "ui" / "sandbox.html"
DEMO = ROOT / "ui" / "assistant-demo.html"


class RenderSafetyTests(unittest.TestCase):
    def test_render_contract_and_hostile_input_filters(self):
        source = RENDER.read_text(encoding="utf-8")
        for token in (
            "function normalizeModelOutput(raw)",
            "function sanitizeHtml(html)",
            "function renderToDocument(html)",
            "function previewInto(iframe, html)",
            "JSON.parse(raw)",
            "typeof value.html !== 'string'",
            "const drop = new Set(['script', 'style', 'iframe', 'object', 'embed'",
            "name.startsWith('on')",
            "name === 'style'",
            "iframe.srcdoc = ''",
            "iframe.setAttribute('sandbox', '')",
            "mailto:|#",
            "img-src data:",
            "overflow-wrap:anywhere",
            "overflow-x:auto",
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)
        self.assertNotIn("url(", source)
        self.assertNotIn("https?:", source)
        self.assertTrue("javascript" not in source.lower() or "javascript:" in source.lower())

    def test_sandbox_is_restricted_and_demo_loads_modules_before_assistant(self):
        sandbox = SANDBOX.read_text(encoding="utf-8").lower()
        demo = DEMO.read_text(encoding="utf-8")
        for token in ("default-src 'none'", "connect-src 'none'", "font-src 'none'", "form-action 'none'"):
            with self.subTest(token=token):
                self.assertIn(token, sandbox)
        self.assertIn('sandbox=""', demo)
        self.assertLess(demo.index('src="assets/prompts.js"'), demo.index('src="assets/assistant.js"'))
        self.assertLess(demo.index('src="assets/render.js"'), demo.index('src="assets/assistant.js"'))
        self.assertIn('id="modelPreview"', demo)


if __name__ == "__main__":
    unittest.main()
