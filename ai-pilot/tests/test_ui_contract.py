import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "ui"
PAGES = ("workbench-demo.html", "library.html", "quiz.html", "wrongbook.html",
         "review.html", "search.html", "assistant-demo.html", "versions-demo.html")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


class UiContractTests(unittest.TestCase):
    def test_index_is_single_entry_redirect(self):
        html = (UI / "index.html").read_text(encoding="utf-8")
        self.assertIn("workbench-demo.html", html)
        self.assertNotIn("/api/", html)  # 入口页不再内嵌旧合成工作台实现


class PageBackendFallbackTests(unittest.TestCase):
    def test_pages_support_backend_with_local_fallback(self):
        for page in ("workbench-demo.html", "versions-demo.html"):
            with self.subTest(page=page):
                html = (UI / page).read_text(encoding="utf-8") + (UI / "assets" / {"workbench-demo.html":"workbench.js", "versions-demo.html":"versions.js"}[page]).read_text(encoding="utf-8")
                self.assertIn("localStorage", html)  # 本机工作台记录可用
        versions = (UI / "assets" / "versions.js").read_text(encoding="utf-8")
        self.assertIn("rest/v1/versions", versions)


class SyncWiringTests(unittest.TestCase):
    def test_write_pages_load_cloud_and_sync(self):
        for page in ("quiz.html", "wrongbook.html", "review.html", "workbench-demo.html", "versions-demo.html"):
            html = (UI / page).read_text(encoding="utf-8")
            with self.subTest(page=page):
                self.assertIn("assets/cloud.js", html)
                self.assertIn("assets/sync.js", html)

    def test_login_confirm_field_hidden_in_login_mode(self):
        shell = (UI / "assets" / "shell.css").read_text(encoding="utf-8")
        login = (UI / "login.html").read_text(encoding="utf-8")
        self.assertIn(".auth-field[hidden] { display: none; }", shell)
        self.assertIn('id="confirmField" hidden', login)

    def test_assistant_request_uses_saved_model_id_and_not_provider(self):
        script = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        self.assertIn("model_id:", script)
        self.assertNotIn("provider: providerSelect.value", script)
        self.assertIn("WB_MODEL.chat", script)

    def test_assistant_offline_badge_is_cloud_aware(self):
        script = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        for value in ("cloudReady()", "云端代理模式 · 本地服务未连接", "真实模型经云端安全代理调用"):
            with self.subTest(value=value):
                self.assertIn(value, script)

    def test_settings_connectivity_uses_saved_model_id_proxy(self):
        script = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        self.assertIn("window.WB_MODEL.testModel(row.id)", script)
        self.assertIn("测试失败：", script)

    def test_assistant_preset_rows_anchor_inside_composer(self):
        script = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        self.assertIn("closest('.composer-box')", script)

    def test_library_lists_cloud_materials_and_supports_upload(self):
        html = (UI / "library.html").read_text(encoding="utf-8")
        script = (UI / "assets" / "library.js").read_text(encoding="utf-8")
        self.assertIn('id="myMaterials"', html)
        self.assertIn('id="materialFile"', html)
        self.assertIn("versions-demo.html?id=", script)
        self.assertIn("WB_CLOUD.get('versions'", script)
        self.assertIn("is_seed=eq.false", script)

    def test_every_page_declares_csp_meta(self):
        for page in UI.glob("*.html"):
            if page.name == "sandbox.html":
                continue
            html = page.read_text(encoding="utf-8")
            with self.subTest(page=page.name):
                self.assertIn('http-equiv="Content-Security-Policy"', html)
                self.assertIn("script-src 'self'", html)


class SupabaseReadTests(unittest.TestCase):
    """版本页云端只读契约。"""

    def setUp(self):
        self.html = (UI / "versions-demo.html").read_text(encoding="utf-8") + (UI / "assets/versions.js").read_text(encoding="utf-8")

    def test_versions_page_reads_supabase(self):
        for keyword in ("WB_SUPABASE_CONFIG", "rest/v1/versions", "apikey"):
            with self.subTest(keyword=keyword):
                self.assertIn(keyword, self.html)
        self.assertNotIn("jgqvyupnjaktfydwrbwt", self.html)
        self.assertIn("localStorage", self.html)  # 云端为空或不可达时回落本地

    def test_versions_page_has_no_service_key(self):
        self.assertNotIn("service_role", self.html)
        self.assertNotIn("sb_secret_", self.html)

    def test_stable_id_provenance_and_safe_body_diff_contract(self):
        for value in ("/api/version-provenance?version_id=", "stableId", "source:local?(row.source||'local-server'):'unknown'", "versionId:version.id", "version:version.version", "textContent", "splitSentences", "WB_RENDER.previewInto"):
            with self.subTest(value=value):
                self.assertIn(value, self.html)
        self.assertIn("/^\\d+$/.test(String(version.stableId))", self.html)
        self.assertNotIn("if(version.source==='unknown')return", self.html)
        self.assertIn('id="versionBody"', self.html)
        self.assertIn('id="htmlPreview"', self.html)
        self.assertIn('sandbox=""', self.html)


class AssistantBackendWiringTests(unittest.TestCase):
    def setUp(self):
        self.html = (UI / "assistant-demo.html").read_text(encoding="utf-8") + (UI / "assets/assistant.js").read_text(encoding="utf-8")

    def test_page_keeps_only_auxiliary_local_backend_calls(self):
        self.assertIn("/api/session", self.html)
        self.assertNotIn("/api/providers", self.html)
        self.assertNotIn("/api/preview", self.html)
        self.assertNotIn("/api/confirm", self.html)

    def test_assistant_has_no_provider_setup_or_request_json_preview(self):
        self.assertNotIn('id="providerSelect"', self.html)
        self.assertNotIn('id="requestJson"', self.html)
        self.assertIn('id="modelPreview"', self.html)
        self.assertIn("配置模型", self.html)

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
    """前端仅通过安全代理访问真实供应商。"""

    def setUp(self):
        self.html = (UI / "assistant-demo.html").read_text(encoding="utf-8") + (UI / "assets/assistant.js").read_text(encoding="utf-8")
        self.settings = (UI / "settings.html").read_text(encoding="utf-8") + (UI / "assets/settings.js").read_text(encoding="utf-8")

    def test_assistant_has_no_provider_key_input_or_direct_fetch(self):
        self.assertNotIn('id="byokKey"', self.html)
        self.assertNotIn("sessionByokKey", self.html)
        self.assertNotIn("api.deepseek.com", self.html)
        self.assertNotIn("/chat/completions", self.html)
        self.assertIn("WB_MODEL.chat", self.html)
        self.assertIn("cancelBtn", self.html)

    def test_settings_saves_cloud_vault(self):
        self.assertIn('id="vaultKey"', self.settings)
        self.assertIn("savePersistentKey", self.settings)
        self.assertNotIn('href="assistant-demo.html"', self.settings)
        self.assertIn("row.last4", self.settings)
        self.assertIn("row.updated_at", self.settings)
        self.assertNotIn("row.api_key", self.settings)

    def test_assistant_uses_chat_selection_then_default_without_course_selection(self):
        script = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        html = (UI / "assistant-demo.html").read_text(encoding="utf-8")
        self.assertIn('id="modelSelect"', script + html)
        self.assertIn("model_id:", script)
        self.assertIn("$('modelSelect').value || catalog.default_model_id", script)
        self.assertNotIn("course_selections", script + html)
        self.assertNotIn("courseSelection", script + html)
        self.assertNotIn("courseId", script + html)
        self.assertNotIn("data-course-id", html)
        self.assertNotIn("course_id: courseId", script)
        self.assertIn("catalog.default_model_id", script)
        self.assertIn("请先前往个人设置配置", script)
        self.assertIn("模型调用失败", script)
        self.assertNotIn("localPreview(value || task)", script)
        self.assertNotIn("provider: providerSelect.value", script)

    def test_model_candidate_is_sanitized_preview_and_saved_with_provenance(self):
        for contract in ("WB_RENDER", "normalize", "sanitize", "previewInto", "/api/versions", "/api/version-provenance", "origin_kind", "template_id", "prompt_id"):
            with self.subTest(contract=contract):
                self.assertIn(contract, self.html)
        self.assertIn("WB_MODEL.chat", self.html)
        self.assertIn("body: candidate.html", self.html)
        self.assertIn("version_id", self.html)
        for requirement in ("normalizeModelOutput", "sanitizeHtml", "previewInto($(\'modelPreview\')", "composePrompt", "promptSelect", "templateSelect", "selectVersion(nextId, true)", "versionData[nextId]"):
            with self.subTest(requirement=requirement):
                self.assertIn(requirement, self.html)
        self.assertNotIn("template_id: 'learning-html-v1'", self.html)
        self.assertNotIn("prompt_id: 'assistant-byok-v1'", self.html)
        self.assertIn("正文已保存，但来源信息保存失败", self.html)
        self.assertIn("refreshVersions", self.html)
        self.assertIn("provenance.id", self.html)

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

    def test_each_page_reaches_all_five_features(self):
        for page in ("library.html", "quiz.html", "wrongbook.html", "review.html", "search.html"):
            with self.subTest(page=page):
                html = (UI / page).read_text(encoding="utf-8")
                self.assertIn('id="appSide"', html)
