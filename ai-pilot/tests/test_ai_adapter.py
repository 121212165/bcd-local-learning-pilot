# -*- coding: utf-8 -*-
"""阶段4 AI 适配层单元测试：全部离线，使用注入的假传输，不读取真实密钥。"""
import copy
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

PILOT = Path(__file__).resolve().parents[2]
MODULE = PILOT / "ai-pilot" / "scripts" / "ai_adapter.py"
SAMPLE_PATH = PILOT / "C-sample-input.json"
DRAFT_PATH = PILOT / "C-content-draft.json"

spec = importlib.util.spec_from_file_location("ai_adapter", MODULE)
ai = importlib.util.module_from_spec(spec)
sys.modules["ai_adapter"] = ai
spec.loader.exec_module(ai)

SECRET = "TEST-ONLY-DUMMY-CREDENTIAL-123"
GOOD_ENV = {
    "LWB_AI_PROVIDER": "openai_compatible",
    "LWB_AI_MODEL": "synthetic-model-v1",
    "LWB_AI_BASE_URL": "https://ai.example.invalid/v1",
    "LWB_AI_API_KEY": SECRET,
    "LWB_AI_TIMEOUT_SECONDS": "5",
    "LWB_AI_MAX_RETRIES": "2",
}


class FakeTransport:
    """返回预置响应或抛出预置异常，并记录每次调用。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def send(self, request):
        self.calls.append(request)
        item = self.responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def response(status=200, content=None, body=None, headers=None, usage=None):
    if body is None:
        payload = {"model": "synthetic-model-v1", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(content, ensure_ascii=False)}]}]}
        if usage is not None:
            payload["usage"] = {"input_tokens": usage.get("prompt_tokens", 0),
                                 "output_tokens": usage.get("completion_tokens", 0),
                                 "total_tokens": usage.get("total_tokens", 0)}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return ai.ProviderResponse(status=status, headers=headers or {}, body=body)


def candidate_from_draft(draft):
    return {
        "knowledgePoint": {
            "title": draft["knowledgePoint"]["title"],
            "claims": [
                {"text": c["text"], "support": c["support"], "sourceRef": copy.deepcopy(c["sourceRef"])}
                for c in draft["knowledgePoint"]["claims"]
            ],
        },
        "explanation": copy.deepcopy(draft["explanation"]),
        "commonMistake": copy.deepcopy(draft["commonMistake"]),
        "mcq": copy.deepcopy(draft["mcq"]),
        "unsupportedFields": [
            {"field": item["field"], "reason": item["reason"]} for item in draft["unsupportedFields"]
        ],
    }


def all_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


class Phase4AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
        cls.draft = json.loads(DRAFT_PATH.read_text(encoding="utf-8"))
        cls.candidate = candidate_from_draft(cls.draft)

    def config(self, require_key=True):
        return ai.load_config(dict(GOOD_ENV), require_key=require_key)

    # 1. 无配置时安全阻断
    def test_missing_config_blocks_without_network(self):
        transport = FakeTransport([])
        with self.assertRaises(ai.ConfigError) as ctx:
            ai.execute_run(self.sample, {}, transport, confirm_token="whatever", root=Path(tempfile.mkdtemp()))
        self.assertEqual("config_missing:LWB_AI_PROVIDER", ctx.exception.code)
        self.assertEqual([], transport.calls)

    def test_missing_key_blocks_call_but_preview_works(self):
        env = dict(GOOD_ENV)
        env.pop("LWB_AI_API_KEY")
        with self.assertRaises(ai.ConfigError) as ctx:
            ai.load_config(env, require_key=True)
        self.assertEqual("config_missing:LWB_AI_API_KEY", ctx.exception.code)
        preview = ai.build_preview(self.sample, ai.load_config(env, require_key=False))
        self.assertNotIn("apiKey", preview)
        self.assertTrue(preview["confirmationToken"])

    def test_responses_request_uses_openai_responses_contract(self):
        config = self.config()
        request = ai.build_request(config, {"synthetic": True})
        body = json.loads(request.body.decode("utf-8"))
        self.assertTrue(request.url.endswith("/v1/responses"))
        self.assertEqual({"model", "input", "text"}, set(body))
        self.assertEqual(config.model, body["model"])
        self.assertEqual("json_object", body["text"]["format"]["type"])
        self.assertEqual("POST", request.method)

    def test_chat_completions_request_contract(self):
        env = dict(GOOD_ENV)
        env["LWB_AI_PROTOCOL"] = "chat_completions"
        config = ai.load_config(env, require_key=True)
        request = ai.build_request(config, {"synthetic": True})
        body = json.loads(request.body.decode("utf-8"))
        self.assertTrue(request.url.endswith("/v1/chat/completions"))
        self.assertEqual({"model", "messages", "temperature", "response_format"}, set(body))
        self.assertEqual(0, body["temperature"])
        self.assertEqual({"type": "json_object"}, body["response_format"])
        self.assertEqual("POST", request.method)

    def test_chat_completions_output_is_parsed(self):
        content = json.dumps(self.candidate, ensure_ascii=False)
        body = json.dumps({"model": "deepseek-flash",
                           "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
                           "usage": {"prompt_tokens": 4, "completion_tokens": 8, "total_tokens": 12}},
                          ensure_ascii=False).encode("utf-8")
        result = ai._parse_success(body, {})
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.candidate, result["candidate"])
        self.assertEqual(12, result["metadata"]["usage"]["total_tokens"])
        self.assertEqual(4, result["metadata"]["usage"]["input_tokens"])
        self.assertEqual("deepseek-flash", result["metadata"]["modelReported"])

    def test_protocol_defaults_to_responses_and_rejects_unknown_value(self):
        self.assertEqual("responses", self.config().protocol)
        env = dict(GOOD_ENV)
        env["LWB_AI_PROTOCOL"] = "xml"
        with self.assertRaises(ai.ConfigError) as ctx:
            ai.load_config(env, require_key=True)
        self.assertEqual("config_invalid:LWB_AI_PROTOCOL", ctx.exception.code)

    def test_responses_output_text_and_usage_are_parsed(self):
        content = json.dumps(self.candidate, ensure_ascii=False)
        body = json.dumps({"model": "reported-model", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": content}]}], "usage": {
                "input_tokens": 4, "output_tokens": 8, "total_tokens": 12}}, ensure_ascii=False).encode()
        result = ai._parse_success(body, {})
        self.assertTrue(result["ok"])
        self.assertEqual(self.candidate, result["candidate"])
        self.assertEqual(12, result["metadata"]["usage"]["total_tokens"])

    # 2. 未确认发送时不发网络请求
    def test_unconfirmed_call_sends_nothing(self):
        transport = FakeTransport([response(content=self.candidate)])
        with tempfile.TemporaryDirectory() as tmp:
            report = ai.execute_run(self.sample, self.config(), transport, confirm_token="not-the-token", root=Path(tmp))
        self.assertEqual("blocked", report["status"])
        self.assertEqual("confirmation_required", report["errorCode"])
        self.assertEqual([], transport.calls)

    # 3. 请求仅含许可字段
    def test_payload_is_minimal_and_path_free(self):
        payload = ai.build_payload(self.sample)
        self.assertEqual({"task", "synthetic", "outputLanguage", "targetType", "maxClaims",
                          "requiredDraftFields", "citationPolicy", "sources"}, set(payload))
        self.assertEqual({"sourceId", "text", "allowedRefRange"}, set(payload["sources"][0]))
        self.assertEqual({"start", "end"}, set(payload["sources"][0]["allowedRefRange"]))
        dumped = all_text(payload)
        for forbidden in ("sha256", "createdAt", "schemaRef", "syntheticNotice", "C:\\", "http://", "https://"):
            self.assertNotIn(forbidden, dumped)
        self.assertNotIn(str(PILOT), dumped)

    def test_http_request_contains_only_payload_and_no_path(self):
        transport = FakeTransport([response(content=self.candidate, usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30})])
        config = self.config()
        token = ai.build_preview(self.sample, config)["confirmationToken"]
        with tempfile.TemporaryDirectory() as tmp:
            report = ai.execute_run(self.sample, config, transport, confirm_token=token, root=Path(tmp))
        self.assertEqual("ok", report["status"], report)
        request = transport.calls[0]
        body = json.loads(request.body.decode("utf-8"))
        self.assertEqual({"model", "input", "text"}, set(body))
        self.assertTrue(request.url.endswith("/v1/responses"))
        self.assertEqual("json_object", body["text"]["format"]["type"])
        joined = all_text(body)
        self.assertNotIn("C:\\", joined)
        self.assertNotIn("createdAt", joined)
        self.assertNotIn("sha256", joined)
        self.assertTrue(request.headers["Authorization"].startswith("Bearer "))

    # 4. 合法 JSON 通过结构与引用检查
    def test_valid_candidate_passes_validation(self):
        report = ai.validate_candidate(self.candidate, self.sample)
        self.assertEqual("pass", report["result"], report)
        self.assertEqual([], report["errors"])

    # 5. 缺字段、额外字段、畸形 JSON、错误引用、越界 UTF-16 偏移
    def test_missing_and_extra_fields_are_rejected(self):
        missing = copy.deepcopy(self.candidate)
        del missing["mcq"]
        self.assertEqual("rejected", ai.validate_candidate(missing, self.sample)["result"])
        extra = copy.deepcopy(self.candidate)
        extra["published"] = True
        result = ai.validate_candidate(extra, self.sample)
        self.assertEqual("rejected", result["result"])
        self.assertTrue(any(error.startswith("schema_extra") for error in result["errors"]))
        nested_extra = copy.deepcopy(self.candidate)
        nested_extra["mcq"]["answerKey"] = "B"
        self.assertEqual("rejected", ai.validate_candidate(nested_extra, self.sample)["result"])

    def test_malformed_provider_content_is_rejected_without_retry(self):
        transport = FakeTransport([response(body=json.dumps({"output": [{"type": "message", "content": [{"type": "output_text", "text": "{not json"}]}]}).encode("utf-8"))])
        config = self.config()
        token = ai.build_preview(self.sample, config)["confirmationToken"]
        with tempfile.TemporaryDirectory() as tmp:
            report = ai.execute_run(self.sample, config, transport, confirm_token=token, root=Path(tmp))
        self.assertEqual("failed", report["status"])
        self.assertEqual("response_content_not_json", report["errorCode"])
        self.assertEqual(1, len(transport.calls))

    def test_bad_references_are_rejected(self):
        cases = {}
        unknown = copy.deepcopy(self.candidate)
        unknown["knowledgePoint"]["claims"][0]["sourceRef"]["sourceId"] = "S404"
        cases["ref_unknown_source"] = unknown
        quote = copy.deepcopy(self.candidate)
        quote["knowledgePoint"]["claims"][0]["sourceRef"]["quote"] = "不存在的引文"
        cases["ref_quote_mismatch"] = quote
        out_of_range = copy.deepcopy(self.candidate)
        out_of_range["knowledgePoint"]["claims"][0]["sourceRef"]["end"] = 99999
        cases["ref_out_of_range"] = out_of_range
        empty_range = copy.deepcopy(self.candidate)
        empty_range["knowledgePoint"]["claims"][0]["sourceRef"]["end"] = empty_range["knowledgePoint"]["claims"][0]["sourceRef"]["start"]
        cases["ref_out_of_range"] = empty_range
        extra_ref = copy.deepcopy(self.candidate)
        extra_ref["knowledgePoint"]["claims"][0]["sourceRef"]["timestamp"] = 1.5
        cases["ref_extra_field"] = extra_ref
        for expected, case in cases.items():
            with self.subTest(expected=expected):
                result = ai.validate_candidate(case, self.sample)
                self.assertEqual("rejected", result["result"], result)
                self.assertTrue(result["errors"], result)

    def test_utf16_offsets_not_audio_timestamps(self):
        text = "合成😀样例：物质 A 转为 B。"
        sample = copy.deepcopy(self.sample)
        sample["sourceDocs"][0]["text"] = text
        sample["sourceDocs"][0]["sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        sample["sourceDocs"][0]["allowedRefRange"] = {"start": 0, "end": ai.u16_len(text)}
        quote = "😀样例"
        start = ai.u16_len(text[:text.index(quote)])
        ref = {"sourceId": "S1", "start": start, "end": start + ai.u16_len(quote), "quote": quote}
        candidate = {
            "knowledgePoint": {"title": "合成偏移测试", "claims": [
                {"text": "合成偏移测试断言。", "support": "supported", "sourceRef": copy.deepcopy(ref)}]},
            "explanation": {"text": "合成偏移测试解释。", "sourceRefs": [copy.deepcopy(ref)]},
            "commonMistake": {"text": "合成偏移测试易错点。", "sourceRefs": [copy.deepcopy(ref)]},
            "mcq": {"stem": "合成偏移测试题干？", "options": [
                {"key": key, "text": "选项" + key} for key in ("A", "B", "C", "D")],
                "answer": "A", "explanation": {"text": "合成偏移测试解析。", "sourceRefs": [copy.deepcopy(ref)]}},
            "unsupportedFields": [],
        }
        self.assertEqual("pass", ai.validate_candidate(candidate, sample)["result"])
        wrong = copy.deepcopy(candidate)
        wrong["knowledgePoint"]["claims"][0]["sourceRef"]["end"] = start + len(quote)
        self.assertEqual("rejected", ai.validate_candidate(wrong, sample)["result"])

    # 6. unsupported / 无证据内容不自动补全或发布
    def test_unsupported_content_blocks_without_fabrication(self):
        candidate = copy.deepcopy(self.candidate)
        candidate["knowledgePoint"]["claims"][0]["support"] = "unsupported"
        candidate["knowledgePoint"]["claims"][0]["sourceRef"] = None
        candidate["unsupportedFields"] = [{"field": "clinicalUse", "reason": "合成材料不含临床信息。"}]
        result = ai.validate_candidate(candidate, self.sample)
        self.assertEqual("blocked_pending_review", result["result"], result)
        self.assertTrue(result["pending"])
        draft = ai.assemble_draft(candidate, self.sample, "synthetic-model-v1", "run-test")
        self.assertEqual("needs_human_review", draft["draftStatus"])
        self.assertEqual("not_performed", draft["review"]["medicalReviewStatus"])
        self.assertIsNone(draft["review"]["reviewer"])
        self.assertIsNone(draft["knowledgePoint"]["claims"][0]["sourceRef"])
        self.assertEqual("unsupported", draft["unsupportedFields"][0]["support"])

    def test_supported_claim_without_ref_is_rejected(self):
        candidate = copy.deepcopy(self.candidate)
        candidate["knowledgePoint"]["claims"][0]["sourceRef"] = None
        self.assertEqual("rejected", ai.validate_candidate(candidate, self.sample)["result"])

    # 7. 超时、限流、服务错误的分类与有限重试
    def test_timeout_and_server_error_are_retried_then_succeed(self):
        transport = FakeTransport([
            TimeoutError("timed out"),
            response(status=503, body=b"busy"),
            response(content=self.candidate, headers={"x-request-id": "req-123"},
                     usage={"prompt_tokens": 7, "completion_tokens": 9, "total_tokens": 16}),
        ])
        config = self.config()
        token = ai.build_preview(self.sample, config)["confirmationToken"]
        sleeps = []
        with tempfile.TemporaryDirectory() as tmp:
            report = ai.execute_run(self.sample, config, transport, confirm_token=token, root=Path(tmp), sleep_fn=sleeps.append)
        self.assertEqual("ok", report["status"], report)
        self.assertEqual(3, len(transport.calls))
        self.assertEqual(2, len(sleeps))
        self.assertEqual(3, report["response"]["attempts"])
        self.assertEqual("req-123", report["response"]["requestId"])
        self.assertEqual(16, report["response"]["usage"]["total_tokens"])

    def test_auth_error_is_not_retried(self):
        transport = FakeTransport([response(status=401, body=b"denied"), response(content=self.candidate)])
        config = self.config()
        token = ai.build_preview(self.sample, config)["confirmationToken"]
        with tempfile.TemporaryDirectory() as tmp:
            report = ai.execute_run(self.sample, config, transport, confirm_token=token, root=Path(tmp))
        self.assertEqual("failed", report["status"])
        self.assertEqual("auth_failed", report["errorCode"])
        self.assertEqual(1, len(transport.calls))

    def test_retry_is_bounded(self):
        transport = FakeTransport([response(status=429, body=b"slow") for _ in range(5)])
        config = self.config()
        token = ai.build_preview(self.sample, config)["confirmationToken"]
        with tempfile.TemporaryDirectory() as tmp:
            report = ai.execute_run(self.sample, config, transport, confirm_token=token, root=Path(tmp), sleep_fn=lambda _s: None)
        self.assertEqual("failed", report["status"])
        self.assertEqual("retry_exhausted:rate_limited", report["errorCode"])
        self.assertEqual(3, len(transport.calls))

    # 8. 响应及异常不泄漏 API key 或完整敏感内容
    def test_no_key_or_raw_response_leakage(self):
        marker = "RAW-RESPONSE-MARKER-DO-NOT-LOG"
        transport = FakeTransport([response(status=401, body=marker.encode("utf-8"))])
        config = self.config()
        token = ai.build_preview(self.sample, config)["confirmationToken"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = ai.execute_run(self.sample, config, transport, confirm_token=token, root=root)
            files = [p for p in root.rglob("*") if p.is_file()]
            blobs = [p.read_text(encoding="utf-8", errors="replace") for p in files]
        self.assertEqual("failed", report["status"])
        for blob in blobs:
            self.assertNotIn(SECRET, blob)
            self.assertNotIn(marker, blob)
        self.assertNotIn(SECRET, all_text(report))
        self.assertNotIn(SECRET, repr(config))
        self.assertNotIn("apiKey", all_text(config.public()))

    # 9. 结果带输入 hash、模型、时间等必要来源元数据
    def test_metadata_records_hashes_and_model_without_content(self):
        transport = FakeTransport([response(content=self.candidate, headers={"x-request-id": "req-ok"},
                                             usage={"prompt_tokens": 5, "completion_tokens": 6, "total_tokens": 11})])
        config = self.config()
        token = ai.build_preview(self.sample, config)["confirmationToken"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = ai.execute_run(self.sample, config, transport, confirm_token=token, root=root)
            metadata = json.loads((root / report["artifacts"]["runDir"] / "response-metadata.json").read_text(encoding="utf-8"))
            preview = json.loads((root / report["artifacts"]["runDir"] / "request-preview.json").read_text(encoding="utf-8"))
        self.assertEqual(64, len(report["request"]["payloadSha256"]))
        self.assertEqual(64, len(metadata["outputSha256"]))
        self.assertEqual(report["request"]["payloadSha256"], metadata["inputSha256"])
        self.assertEqual("synthetic-model-v1", metadata["model"])
        self.assertTrue(metadata["startedAt"].endswith("+08:00") or metadata["startedAt"].endswith("Z"))
        self.assertNotIn("choices", all_text(metadata))
        self.assertNotIn("knowledgePoint", all_text(metadata))
        self.assertEqual("openai_compatible", preview["provider"])

    def test_task_recognition_blocks_general_and_uncertain_requests(self):
        self.assertEqual("draft_knowledge_content", ai.classify_task("根据给定合成材料整理学习知识点" )["taskType"])
        for text in ("帮我写一封投诉邮件", "帮我聊聊这个", "搜索更多临床指南", "整理学习知识点并写一封投诉邮件"):
            with self.subTest(text=text):
                self.assertEqual("blocked", ai.classify_task(text)["result"])

    def test_html_contract_accepts_safe_candidate_and_counts_suggestion_characters(self):
        html = "<!doctype html><html><body><h1>合成学习点</h1></body></html>"
        result = ai.validate_html_candidate({"html": html, "suggestion": "复习来源中的关键步骤。", "sourceRefs": [
            {"sourceId": "S1", "start": 0, "end": 3, "quote": ai.u16_slice(self.sample["sourceDocs"][0]["text"], 0, 3)}]}, self.sample)
        self.assertEqual("pass", result["result"], result)
        self.assertEqual("unicode_code_points", result["suggestionCountRule"])

    def test_html_contract_rejects_remote_tracking_and_overlong_suggestion(self):
        ref = {"sourceId": "S1", "start": 0, "end": 1, "quote": ai.u16_slice(self.sample["sourceDocs"][0]["text"], 0, 1)}
        unsafe = {"html": '<html><script src="https://tracker.invalid/a.js"></script></html>', "suggestion": "可以。", "sourceRefs": [ref]}
        too_long = {"html": "<html><body>候选</body></html>", "suggestion": "甲" * 501, "sourceRefs": [ref]}
        self.assertEqual("rejected", ai.validate_html_candidate(unsafe, self.sample)["result"])
        self.assertEqual("rejected", ai.validate_html_candidate(too_long, self.sample)["result"])

    def test_html_contract_rejects_inline_script_and_event_handlers_without_urls(self):
        ref = {"sourceId": "S1", "start": 0, "end": 1, "quote": ai.u16_slice(self.sample["sourceDocs"][0]["text"], 0, 1)}
        samples = [
            "<html><body><script>alert(1)</script></body></html>",
            "<html><body><img src=x onerror=alert(1)></body></html>",
            "<html><body><svg onload=alert(1)></svg></body></html>",
            '<html><body><a href="javascript:alert(1)">x</a></body></html>',
            '<html><body><iframe srcdoc="<script>alert(1)</script>"></iframe></body></html>',
        ]
        for html in samples:
            with self.subTest(html=html):
                result = ai.validate_html_candidate({"html": html, "suggestion": "可以。", "sourceRefs": [ref]}, self.sample)
                self.assertEqual("rejected", result["result"], result)
                self.assertIn("html_unsafe_content", result["errors"])

    def test_preview_confirmation_binds_prompt_version_and_exact_request(self):
        preview = ai.build_learning_preview(self.sample, "根据给定合成材料整理学习知识点", self.config())
        self.assertEqual("draft_knowledge_content", preview["taskType"])
        self.assertIn("system", preview["messages"][0]["role"])
        self.assertEqual("pass", preview["boundaryCheck"]["result"])
        changed = dict(preview)
        changed["promptVersion"] = "other-version"
        self.assertNotEqual(preview["confirmationToken"], ai.learning_confirmation_token(changed))

    # 10. 原始输入不覆盖，输出隔离
    def test_two_runs_never_overwrite_input_or_each_other(self):
        config = self.config()
        token = ai.build_preview(self.sample, config)["confirmationToken"]
        before = hashlib.sha256(SAMPLE_PATH.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = ai.execute_run(self.sample, config, FakeTransport([response(content=self.candidate)]), confirm_token=token, root=root)
            second = ai.execute_run(self.sample, config, FakeTransport([response(content=self.candidate)]), confirm_token=token, root=root)
            self.assertNotEqual(first["artifacts"]["runDir"], second["artifacts"]["runDir"])
            self.assertTrue((root / first["artifacts"]["runDir"] / "candidate-draft.json").is_file())
            self.assertTrue((root / second["artifacts"]["runDir"] / "candidate-draft.json").is_file())
        self.assertEqual(before, hashlib.sha256(SAMPLE_PATH.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
