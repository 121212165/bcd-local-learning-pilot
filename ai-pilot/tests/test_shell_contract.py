import re
import unittest
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "ui"
PAGES = ("workbench-demo.html", "library.html", "quiz.html", "wrongbook.html",
         "review.html", "search.html", "versions-demo.html", "assistant-demo.html")
# 助手页是独立工作区（左栏为任务/历史面板），不挂载全局导航；设置页共用全局导航。
NAV_PAGES = tuple(page for page in PAGES if page != "assistant-demo.html") + ("settings.html",)
TARGETS = {
    "workbench-demo.html", "library.html", "quiz.html", "wrongbook.html",
    "review.html", "versions-demo.html", "search.html", "settings.html",
}


class ShellContractTests(unittest.TestCase):
    def test_pages_have_no_inline_scripts(self):
        for page in PAGES:
            with self.subTest(page=page):
                html = (UI / page).read_text(encoding="utf-8")
                self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)[^>]*>")

    def test_nav_pages_have_single_shell_mount(self):
        for page in NAV_PAGES:
            with self.subTest(page=page):
                html = (UI / page).read_text(encoding="utf-8")
                self.assertEqual(1, html.count('id="appSide"'))
                self.assertIn('id="appMobile"', html)

    def test_assistant_keeps_workspace_panel(self):
        html = (UI / "assistant-demo.html").read_text(encoding="utf-8")
        self.assertIn('<aside class="left">', html)
        self.assertNotIn('id="appSide"', html)
        self.assertNotIn('assets/nav.js', html)

    def test_navigation_targets_existing_pages_without_page_markup_duplicates(self):
        nav = (UI / "assets/nav.js").read_text(encoding="utf-8")
        targets = set(re.findall(r"'([^']+\.html)'", nav))
        self.assertEqual(TARGETS, targets)
        for target in targets:
            self.assertTrue((UI / target).exists())
        for page in NAV_PAGES:
            html = (UI / page).read_text(encoding="utf-8")
            side = re.search(r'<aside[^>]*id="appSide"[^>]*>.*?</aside>', html, re.S)
            self.assertIsNotNone(side)
            self.assertNotIn('href="', side.group(0))

    def test_scripts_are_external_and_deferred(self):
        for page in NAV_PAGES:
            with self.subTest(page=page):
                html = (UI / page).read_text(encoding="utf-8")
                self.assertRegex(html, r'<script defer src="assets/auth.js"></script>')
                auth_position = html.index('assets/auth.js')
                nav_position = html.index('assets/nav.js')
                self.assertLess(auth_position, nav_position)
                self.assertRegex(html, r'<script defer src="assets/nav.js"></script>')
                self.assertRegex(html, r'<script defer src="assets/[^\"]+\.js"></script>')
        assistant = (UI / "assistant-demo.html").read_text(encoding="utf-8")
        self.assertRegex(assistant, r'<script defer src="assets/assistant.js"></script>')


if __name__ == "__main__":
    unittest.main()
