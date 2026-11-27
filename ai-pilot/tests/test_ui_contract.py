import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "ui"
PAGES = ("workbench-demo.html", "library.html", "quiz.html", "wrongbook.html",
         "review.html", "search.html", "assistant-demo.html", "versions-demo.html")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import provider_catalog


class UiContractTests(unittest.TestCase):
    def test_index_is_single_entry_redirect(self):
        html = (UI / "index.html").read_text(encoding="utf-8")
        self.assertIn("workbench-demo.html", html)
        self.assertNotIn("/api/", html)  # 入口页不再内嵌旧合成工作台实现


class PageBackendFallbackTests(unittest.TestCase):
    def test_pages_support_backend_with_local_fallback(self):
        for page in ("workbench-demo.html", "versions-demo.html"):
            with self.subTest(page=page):
                html = (UI / page).read_text(encoding="utf-8")
                self.assertIn("/api/versions", html)
                self.assertIn("localStorage", html)  # 无后端时必须仍可用


class SupabaseReadTests(unittest.TestCase):
    """版本页云端只读契约。"""

    def setUp(self):
        self.html = (UI / "versions-demo.html").read_text(encoding="utf-8")

    def test_versions_page_reads_supabase(self):
        for keyword in ("jgqvyupnjaktfydwrbwt.supabase.co", "rest/v1/versions", "apikey"):
            with self.subTest(keyword=keyword):
                self.assertIn(keyword, self.html)
        self.assertIn("localStorage", self.html)  # 云端为空或不可达时回落本地

    def test_versions_page_has_no_service_key(self):
        self.assertNotIn("service_role", self.html)
        self.assertNotIn("sb_secret_", self.html)


class AssistantBackendWiringTests(unittest.TestCase):
    def setUp(self):
        self.html = (UI / "assistant-demo.html").read_text(encoding="utf-8")

    def test_page_calls_backend_endpoints(self):
        for endpoint in ("/api/session", "/api/providers", "/api/preview", "/api/confirm"):
            with self.subTest(endpoint=endpoint):
                self.assertIn(endpoint, self.html)

    def test_page_has_provider_selector(self):
        self.assertIn('id="providerSelect"', self.html)
        self.assertIn("callable", self.html)          # 不可调用项据 callable 置灰
        self.assertIn("合成模式", self.html)          # 默认合成模式的选项文案
        self.assertIn("将真实调用", self.html)
        self.assertIn("仅本地合成", self.html)

    def test_page_is_two_step_without_auto_send(self):
        self.assertIn('id="confirmBtn"', self.html)
        self.assertIn('id="cancelBtn"', self.html)
        self.assertIn("X-CSRF-Token", self.html)
        self.assertIn("离线演示模式", self.html)
        self.assertIn("需人工复核", self.html)

    def test_page_has_no_api_key_literal(self):
        found = re.search(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{8,}", self.html)
        self.assertIsNone(found, f"页面疑似包含密钥字面量：{found.group(0) if found else ''}")

    def test_page_sends_only_contract_tasks(self):
        self.assertIn('id="taskSelect"', self.html)
        for task in ("整理学习知识点", "生成学习内容", "修改学习内容", "生成复习材料"):
            with self.subTest(task=task):
                self.assertIn(f'value="{task}"', self.html)


class _ProviderSelectParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_select = False
        self.options = {}  # value -> (attrs, 文本)
        self._attrs = None
        self._text = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "select" and a.get("id") == "providerSelect":
            self.in_select = True
        elif tag == "option" and self.in_select:
            self._attrs = a
            self._text = []

    def handle_data(self, data):
        if self._attrs is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "option" and self._attrs is not None:
            self.options[self._attrs.get("value", "")] = (self._attrs, "".join(self._text))
            self._attrs = None
        elif tag == "select" and self.in_select:
            self.in_select = False


def _provider_options(html):
    parser = _ProviderSelectParser()
    parser.feed(html)
    return {value: (attrs, text) for value, (attrs, text) in parser.options.items() if value != "synthetic"}


class ByokPageTests(unittest.TestCase):
    """BYOK（访客自带 Key 直连）契约。"""

    def setUp(self):
        self.html = (UI / "assistant-demo.html").read_text(encoding="utf-8")

    def test_byok_key_input_and_storage(self):
        self.assertIn('id="byokKey"', self.html)
        self.assertIn("lwb-byok-key", self.html)
        self.assertIn('type="password"', self.html)

    def test_all_providers_are_selectable(self):
        self.assertIn("api.deepseek.com", self.html)
        self.assertIn("deepseek-flash", self.html)
        provider_ids = [item[0] for item in provider_catalog._PROVIDERS]
        self.assertGreater(len(provider_ids), 0)
        options = _provider_options(self.html)
        self.assertEqual(set(provider_ids), set(options), "供应商选项应与目录 id 完全一致")
        for provider_id, (attrs, label) in options.items():
            with self.subTest(provider=provider_id):
                self.assertNotIn("disabled", attrs, "所有供应商都应可选中")
                if provider_id == "deepseek":
                    self.assertIn("DeepSeek · 已验证", label)
                else:
                    self.assertIn("· 未验证", label)
                    self.assertNotIn("不可调用", label)

    def test_custom_endpoint_inputs(self):
        self.assertIn('id="byokBaseUrl"', self.html)
        self.assertIn('id="byokModel"', self.html)
        self.assertIn("未验证供应商", self.html)
        self.assertIn("https://api.example.com/v1", self.html)
        self.assertIn("deepseek-chat", self.html)

    def test_endpoint_join_is_safe(self):
        self.assertIn("/chat/completions", self.html)
        self.assertIn("endsWith", self.html)

    def test_byok_privacy_notice(self):
        for keyword in ("只存在", "低额度", "localStorage", "你填写的服务器"):
            with self.subTest(keyword=keyword):
                self.assertIn(keyword, self.html)

    def test_no_key_literal(self):
        found = re.search(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{8,}", self.html)
        self.assertIsNone(found, f"页面疑似包含密钥字面量：{found.group(0) if found else ''}")


class _Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.hrefs, self.files = set(), [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("href"):
            href = a["href"]
            if href.startswith("#"):
                self.hrefs.append(href[1:])
            else:
                self.files.append(href)


def _parse(name):
    p = _Anchors()
    p.feed((UI / name).read_text(encoding="utf-8"))
    return p


class _NavItems(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []  # [(文本, 属性字典), ...]
        self._attrs = None
        self._text = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._attrs = dict(attrs)
            self._text = []

    def handle_data(self, data):
        if self._attrs is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._attrs is not None:
            self.items.append(("".join(self._text).strip(), self._attrs))
            self._attrs = None


class NavTargetTests(unittest.TestCase):
    def test_every_anchor_resolves(self):
        for page in PAGES:
            with self.subTest(page=page):
                p = _parse(page)
                missing = [h for h in p.hrefs if h and h not in p.ids]
                self.assertEqual([], missing)
                for href in p.files:
                    local = href.split("#")[0].split("?")[0]
                    if not local or local.startswith(("http://", "https://", "mailto:")):
                        continue
                    with self.subTest(page=page, href=href):
                        self.assertTrue((UI / local).exists(), f"{page} 指向不存在的文件 {href}")

    def test_sidebar_has_no_unimplemented_items(self):
        html = (UI / "workbench-demo.html").read_text(encoding="utf-8")
        sidebar = re.search(r'<aside class="side">.*?</aside>', html, re.S)
        self.assertIsNotNone(sidebar)
        nav = _NavItems()
        nav.feed(sidebar.group(0))
        anchors = nav.items
        for label, target in (
            ("今日", "workbench-demo.html"),
            ("课程与资料", "library.html"),
            ("自测", "quiz.html"),
            ("错题本", "wrongbook.html"),
            ("复习单", "review.html"),
            ("版本管理", "versions-demo.html"),
            ("搜索资料", "search.html"),
        ):
            with self.subTest(label=label):
                matched = [(text, attrs) for text, attrs in anchors if label in text]
                self.assertTrue(matched, f"侧栏缺少「{label}」")
                for _, attrs in matched:
                    self.assertNotIn("data-unimplemented", attrs)
                    self.assertNotIn("nav-disabled", attrs.get("class", ""))
                    self.assertEqual(target, attrs.get("href", "").split("?")[0])

    def test_each_page_reaches_all_five_features(self):
        for page in ("library.html", "quiz.html", "wrongbook.html", "review.html", "search.html"):
            with self.subTest(page=page):
                html = (UI / page).read_text(encoding="utf-8")
                for target in ("library.html", "quiz.html", "wrongbook.html", "review.html", "versions-demo.html", "search.html"):
                    self.assertIn('href="' + target + '"', html)
