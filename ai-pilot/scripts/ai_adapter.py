# -*- coding: utf-8 -*-
"""阶段4：本地 AI 适配层（单一 OpenAI 兼容提供商，默认离线、显式确认后才联网）。

边界：
- 只读 C 合成样例，不读取真实材料、凭据目录或平台账号。
- 密钥只从环境变量读取，不写入源码、配置、日志或报告。
- 默认只记录模型标识、时间、请求ID、耗时、token 用量、输入/输出哈希与状态；
  不保存 HTTP 响应原文。
- 生成内容一律 needs_human_review，不自动审校、不发布、不进入真实学习统计。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

TZ = timezone(timedelta(hours=8))
SCHEMA_VERSION = "1.0"
PHASE = "4-ai-pilot-synthetic"
PROVIDER = "openai_compatible"
PREVIEW_SCHEMA = "ai-pilot-preview-1.0"
DRAFT_TEMPLATE_VERSION = "ai-pilot-v1"
DEFAULT_TIMEOUT_SECONDS = 30
DEFAULT_MAX_RETRIES = 2
RETRY_CAP = 3
MAX_REQUEST_ID = 128
TEXT = {"type": "string", "minLength": 1}
INTEGER = {"type": "integer", "minimum": 0}
REF = {"type": "object", "required": ["sourceId", "start", "end", "quote"],
       "properties": {"sourceId": TEXT, "start": INTEGER, "end": INTEGER, "quote": TEXT},
       "additionalProperties": False}
EXPLANATION = {"type": "object", "required": ["text", "sourceRefs"],
               "properties": {"text": TEXT, "sourceRefs": {"type": "array", "items": REF, "minItems": 1}},
               "additionalProperties": False}
CLAIM = {"type": "object", "required": ["text", "support", "sourceRef"],
         "properties": {"text": TEXT, "support": {"enum": ["supported", "unsupported"]},
                        "sourceRef": {"type": ["object", "null"], "required": ["sourceId", "start", "end", "quote"],
                                      "properties": REF["properties"], "additionalProperties": False}},
         "additionalProperties": False}
CANDIDATE_SCHEMA = {
    "type": "object",
    "required": ["knowledgePoint", "explanation", "commonMistake", "mcq", "unsupportedFields"],
    "properties": {
        "knowledgePoint": {"type": "object", "required": ["title", "claims"],
                           "properties": {"title": TEXT,
                                          "claims": {"type": "array", "items": CLAIM, "minItems": 1}},
                           "additionalProperties": False},
        "explanation": EXPLANATION,
        "commonMistake": EXPLANATION,
        "mcq": {"type": "object", "required": ["stem", "options", "answer", "explanation"],
                "properties": {"stem": TEXT,
                               "options": {"type": "array", "minItems": 4, "maxItems": 4,
                                           "items": {"type": "object", "required": ["key", "text"],
                                                     "properties": {"key": TEXT, "text": TEXT},
                                                     "additionalProperties": False}},
                               "answer": TEXT, "explanation": EXPLANATION},
                "additionalProperties": False},
        "unsupportedFields": {"type": "array", "items": {"type": "object", "required": ["field", "reason"],
                                                         "properties": {"field": TEXT, "reason": TEXT},
                                                         "additionalProperties": False}},
    },
    "additionalProperties": False,
}
LEARNING_PROMPT_VERSION = "learning-html-v1"
LEARNING_SYSTEM_PROMPT = (
    "仅执行合成学习材料的内容整理或修改；只依据获准来源。输出严格 JSON 对象，字段仅为 html、suggestion、sourceRefs。"
    "html 必须是完整 HTML 文档；suggestion 为不超过500个 Unicode code point 的本次建议。"
    "sourceRefs 使用 sourceId/start/end/quote，偏移为来源文本 UTF-16 code unit 左闭右开，不是音频时间戳。"
    "不生成医疗、诊断、用药或临床建议，不输出来源外事实。"
)
SYSTEM_PROMPT = (
    "你是学习内容结构化助手。只依据用户提供的合成来源文本生成候选内容，不得补充来源之外的事实。"
    "输出必须是单个 JSON 对象，不要 Markdown、不要解释、不要额外字段。"
    "结构必须是：knowledgePoint{title,claims[{text,support,sourceRef}]}、"
    "explanation{text,sourceRefs}、commonMistake{text,sourceRefs}、"
    "mcq{stem,options[{key,text}](恰好4项),answer,explanation{text,sourceRefs}}、"
    "unsupportedFields[{field,reason}]。"
    "sourceRef 必须是 {sourceId,start,end,quote}；start/end 是 UTF-16 code unit 偏移（从0开始，左闭右开），"
    "不是音频时间戳；quote 必须与来源文本在该偏移处逐字一致。"
    "有来源的断言 support=supported；来源未覆盖的内容 support=unsupported 且 sourceRef=null，并在 unsupportedFields 登记，"
    "不得编造。不得从合成材料外推临床、诊断、用药或考试结论。"
)
RETRYABLE_CODES = {"timeout", "network_error", "rate_limited", "server_error", "provider_unavailable"}
STATUS_CODES = {400: "invalid_request", 401: "auth_failed", 403: "auth_failed", 404: "endpoint_not_found",
                408: "timeout", 422: "invalid_request", 429: "rate_limited",
                500: "server_error", 502: "provider_unavailable", 503: "provider_unavailable",
                504: "provider_unavailable"}


class ConfigError(Exception):
    """配置缺失或非法；code 为固定错误码，不包含密钥值。"""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class Config:
    provider: str
    model: str
    base_url: str
    timeout_seconds: int
    max_retries: int
    api_key: str = field(default="", repr=False)
    api_key_env: str = "LWB_AI_API_KEY"
    protocol: str = "responses"

    def public(self) -> dict:
        return {"provider": self.provider, "model": self.model, "baseUrl": self.base_url,
                "timeoutSeconds": self.timeout_seconds, "maxRetries": self.max_retries,
                "credentialSource": "environment_variable"}


@dataclass
class ProviderRequest:
    method: str
    url: str
    headers: dict
    body: bytes
    timeout: float


@dataclass
class ProviderResponse:
    status: int
    headers: dict
    body: bytes


class HttpTransport:
    """真实 HTTP 传输；只发送已构造好的最小请求。"""

    def send(self, request: ProviderRequest) -> ProviderResponse:
        req = urllib.request.Request(request.url, data=request.body, headers=request.headers,
                                     method=request.method)
        try:
            with urllib.request.urlopen(req, timeout=request.timeout) as resp:
                return ProviderResponse(resp.status, dict(resp.headers), resp.read())
        except urllib.error.HTTPError as exc:
            return ProviderResponse(exc.code, dict(exc.headers or {}), exc.read())


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def u16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def u16_slice(text: str, start: int, end: int) -> str:
    return text.encode("utf-16-le")[start * 2:end * 2].decode("utf-16-le")


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_config_file(path: str) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ConfigError("config_invalid:LWB_AI_CONFIG")
    if not isinstance(data, dict):
        raise ConfigError("config_invalid:LWB_AI_CONFIG")
    if any(key in data for key in ("apiKey", "api_key", "secret", "token")):
        raise ConfigError("config_inline_secret_forbidden")
    return data


def load_config(env: dict | None = None, require_key: bool = True) -> Config:
    """读取配置；缺失/非法时抛出带固定错误码的 ConfigError。

    密钥只从环境变量读取。可选 LWB_AI_CONFIG 指向一个不含密钥的 JSON。
    """
    env = dict(os.environ if env is None else env)
    source = env
    api_key_env = "LWB_AI_API_KEY"
    if env.get("LWB_AI_CONFIG"):
        source = _read_config_file(env["LWB_AI_CONFIG"])
        api_key_env = source.get("apiKeyEnv") or "LWB_AI_API_KEY"
    values = {
        "LWB_AI_PROVIDER": source.get("LWB_AI_PROVIDER") if source is env else source.get("provider"),
        "LWB_AI_MODEL": source.get("LWB_AI_MODEL") if source is env else source.get("model"),
        "LWB_AI_BASE_URL": source.get("LWB_AI_BASE_URL") if source is env else source.get("baseUrl"),
    }
    for name in ("LWB_AI_PROVIDER", "LWB_AI_MODEL", "LWB_AI_BASE_URL"):
        if not isinstance(values[name], str) or not values[name].strip():
            raise ConfigError("config_missing:" + name)
    provider = values["LWB_AI_PROVIDER"].strip()
    if provider != PROVIDER:
        raise ConfigError("provider_unsupported")
    model = values["LWB_AI_MODEL"].strip()
    base_url = values["LWB_AI_BASE_URL"].strip().rstrip("/")
    if not re.match(r"^https://[^\s]+$", base_url) and not re.match(r"^http://(localhost|127\.0\.0\.1)(:\d+)?(/|$)", base_url):
        raise ConfigError("config_invalid:LWB_AI_BASE_URL")
    timeout_raw = source.get("LWB_AI_TIMEOUT_SECONDS") if source is env else source.get("timeoutSeconds")
    retries_raw = source.get("LWB_AI_MAX_RETRIES") if source is env else source.get("maxRetries")
    protocol_raw = source.get("LWB_AI_PROTOCOL") if source is env else source.get("protocol")
    if protocol_raw is None or protocol_raw == "":
        protocol = "responses"
    elif isinstance(protocol_raw, str) and protocol_raw.strip() in ("responses", "chat_completions"):
        protocol = protocol_raw.strip()
    else:
        raise ConfigError("config_invalid:LWB_AI_PROTOCOL")
    timeout = _int_setting(timeout_raw, DEFAULT_TIMEOUT_SECONDS, 1, 120, "LWB_AI_TIMEOUT_SECONDS")
    retries = _int_setting(retries_raw, DEFAULT_MAX_RETRIES, 0, RETRY_CAP, "LWB_AI_MAX_RETRIES")
    api_key = ""
    if require_key:
        api_key = (env.get(api_key_env) or "").strip()
        if not api_key:
            raise ConfigError("config_missing:" + api_key_env)
    return Config(provider=provider, model=model, base_url=base_url, timeout_seconds=timeout,
                  max_retries=retries, api_key=api_key, api_key_env=api_key_env, protocol=protocol)


def _int_setting(raw, default: int, low: int, high: int, name: str) -> int:
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ConfigError("config_invalid:" + name)
    if value < low or value > high:
        raise ConfigError("config_invalid:" + name)
    return value


def build_payload(sample: dict) -> dict:
    """只提取完成任务所需字段；不含路径、URL、时间、哈希或个人标识。"""
    if not isinstance(sample, dict) or sample.get("synthetic") is not True:
        raise ValueError("sample_not_synthetic")
    docs = sample.get("sourceDocs")
    request = sample.get("request")
    if not isinstance(docs, list) or not docs or not isinstance(request, dict):
        raise ValueError("sample_structure_invalid")
    sources = []
    for doc in docs:
        if not isinstance(doc, dict) or doc.get("synthetic") is not True:
            raise ValueError("sample_source_not_synthetic")
        ref_range = doc.get("allowedRefRange") or {}
        sources.append({"sourceId": doc["sourceId"], "text": doc["text"],
                        "allowedRefRange": {"start": ref_range["start"], "end": ref_range["end"]}})
    return {"task": "draft_knowledge_content", "synthetic": True,
            "outputLanguage": request["outputLanguage"], "targetType": request["targetType"],
            "maxClaims": request["maxClaims"], "requiredDraftFields": list(request["requiredDraftFields"]),
            "citationPolicy": sample["citationPolicy"], "sources": sources}


def preview_token(payload: dict, model: str, provider: str = PROVIDER, base_url: str = "") -> str:
    return sha256_text(canonical({"schema": PREVIEW_SCHEMA, "provider": provider, "model": model,
                                  "baseUrl": base_url, "payload": payload}))


def build_preview(sample: dict, config: Config) -> dict:
    payload = build_payload(sample)
    return {"schemaVersion": SCHEMA_VERSION, "phase": PHASE, "provider": config.provider,
            "model": config.model, "purpose": "基于合成短文本生成候选知识点/解释/易错点/单选题，供人工审阅。",
            "synthetic": True, "payload": payload, "payloadSha256": sha256_text(canonical(payload)),
            "confirmationToken": preview_token(payload, config.model, config.provider, config.base_url),
            "fieldsSent": ["sourceId", "text", "allowedRefRange", "targetType", "requiredDraftFields",
                           "maxClaims", "outputLanguage", "citationPolicy"],
            "fieldsWithheld": ["sourceDocs[].sha256", "createdAt", "schemaRef", "syntheticNotice",
                               "local paths", "credentials", "account identifiers"],
            "estimatedCost": "unknown_until_provider_pricing_confirmed"}


def classify_task(text: str) -> dict:
    if not isinstance(text, str) or not text.strip():
        return {"result": "blocked", "taskType": None, "reason": "task_unrecognized"}
    allowed = ("整理学习知识点", "生成学习内容", "修改学习内容", "生成复习材料")
    out_of_scope = ("投诉", "搜索", "临床", "诊断", "用药", "写邮件", "写代码", "翻译", "通用聊天")
    if any(term in text for term in out_of_scope):
        return {"result": "blocked", "taskType": None, "reason": "task_out_of_scope"}
    if any(term in text for term in allowed):
        return {"result": "pass", "taskType": "draft_knowledge_content", "reason": None}
    return {"result": "blocked", "taskType": None, "reason": "task_out_of_scope"}


def learning_confirmation_token(preview: dict) -> str:
    return sha256_text(canonical({key: preview[key] for key in
                                  ("provider", "model", "purpose", "taskType", "promptVersion", "messages")}))


def build_learning_preview(sample: dict, instruction: str, config: Config) -> dict:
    recognition = classify_task(instruction)
    if recognition["result"] != "pass":
        return {"taskType": None, "promptVersion": None,
                "boundaryCheck": {"result": "blocked", "reason": recognition["reason"]}}
    payload = build_payload(sample)
    messages = [{"role": "system", "content": LEARNING_SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps({"instruction": instruction, "approvedInput": payload},
                                                          ensure_ascii=False, sort_keys=True)}]
    preview = {"provider": config.provider, "model": config.model,
               "purpose": "基于本次确认的合成输入生成HTML学习内容及简短建议。",
               "taskType": recognition["taskType"], "promptVersion": LEARNING_PROMPT_VERSION,
               "messages": messages,
               "inputSha256": sha256_text(canonical(payload)),
               "boundaryCheck": {"result": "pass", "syntheticOnly": True}}
    preview["confirmationToken"] = learning_confirmation_token(preview)
    return preview


def validate_html_candidate(candidate: dict, sample: dict) -> dict:
    errors = []
    if not isinstance(candidate, dict) or set(candidate) != {"html", "suggestion", "sourceRefs"}:
        return {"result": "rejected", "errors": ["contract_fields_invalid"]}
    html, suggestion, refs = candidate["html"], candidate["suggestion"], candidate["sourceRefs"]
    if not isinstance(html, str) or not re.search(r"(?is)<!doctype html>.*<html\b.*</html>\s*$", html):
        errors.append("html_document_invalid")
    if not isinstance(suggestion, str) or len(suggestion) > 500:
        errors.append("suggestion_too_long_or_invalid")
    if not isinstance(refs, list) or not refs:
        errors.append("source_refs_required")
    if isinstance(html, str) and re.search(
            r"(?is)<script\b|<iframe\b|<object\b|<embed\b|<form\b|<link\b|<img\b|<video\b|<audio\b|\son[a-z]+\s*=|javascript:|https?://|\bsrc\s*=|\bhref\s*=|srcdoc\s*=|</?svg\b", html):
        errors.append("html_unsafe_content")
    for index, ref in enumerate(refs if isinstance(refs, list) else []):
        _verify_ref(ref, {d["sourceId"]: d for d in sample["sourceDocs"]}, "sourceRefs[" + str(index) + "]", errors)
    return {"result": "rejected" if errors else "pass", "errors": errors,
            "suggestionCharacters": len(suggestion) if isinstance(suggestion, str) else None,
            "suggestionCountRule": "unicode_code_points"}


def _schema_errors(value, schema, path, errors):
    types = {"object": lambda x: isinstance(x, dict), "array": lambda x: isinstance(x, list),
             "string": lambda x: isinstance(x, str), "integer": lambda x: type(x) is int,
             "boolean": lambda x: type(x) is bool, "null": lambda x: x is None}
    allowed = schema.get("type")
    if allowed is not None:
        allowed = allowed if isinstance(allowed, list) else [allowed]
        if not any(t in types and types[t](value) for t in allowed):
            errors.append("schema_type:" + path)
            return
    if "const" in schema and value != schema["const"]:
        errors.append("schema_const:" + path)
    if "enum" in schema and value not in schema["enum"]:
        errors.append("schema_enum:" + path)
    if isinstance(value, str):
        if "minLength" in schema and (len(value) < schema["minLength"] or not value.strip()):
            errors.append("schema_minLength:" + path)
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append("schema_maxLength:" + path)
    if type(value) in (int, float):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append("schema_minimum:" + path)
        if "maximum" in schema and value > schema["maximum"]:
            errors.append("schema_maximum:" + path)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        errors.extend("schema_missing:" + path + "." + key for key in schema.get("required", []) if key not in value)
        for key, item in value.items():
            if key in props:
                _schema_errors(item, props[key], path + "." + key, errors)
            elif schema.get("additionalProperties") is False:
                errors.append("schema_extra:" + path + "." + key)
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append("schema_minItems:" + path)
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append("schema_maxItems:" + path)
        if "items" in schema:
            for index, item in enumerate(value):
                _schema_errors(item, schema["items"], path + "[" + str(index) + "]", errors)


def _verify_ref(ref, sources, path, errors):
    local = []
    _schema_errors(ref, REF, path, local)
    if local:
        errors.extend("ref_invalid:" + path for _ in local)
        return
    doc = sources.get(ref["sourceId"])
    if doc is None:
        errors.append("ref_unknown_source:" + path)
        return
    start, end = ref["start"], ref["end"]
    allowed = doc["allowedRefRange"]
    if start < allowed["start"] or end > allowed["end"] or start >= end:
        errors.append("ref_out_of_range:" + path)
        return
    try:
        actual = u16_slice(doc["text"], start, end)
    except UnicodeError:
        errors.append("ref_invalid_boundary:" + path)
        return
    if actual != ref["quote"]:
        errors.append("ref_quote_mismatch:" + path)


def validate_candidate(candidate, sample: dict) -> dict:
    """严格结构 + 引用校验；不判断医学正确性。

    unsupportedFields 只登记“未生成内容的缺口”，与 C 阶段约定一致，不作为待审断言；
    只有 knowledgePoint.claims 中 support=unsupported 的实际断言才进入 pending。
    """
    errors: list[str] = []
    if not isinstance(candidate, dict):
        return {"result": "rejected", "errors": ["malformed_candidate"], "pending": [], "gaps": []}
    _schema_errors(candidate, CANDIDATE_SCHEMA, "$", errors)
    if errors:
        return {"result": "rejected", "errors": errors, "pending": [], "gaps": []}
    sources = {doc["sourceId"]: doc for doc in sample["sourceDocs"]}
    pending: list[str] = []
    gaps: list[str] = []
    claims = candidate["knowledgePoint"]["claims"]
    if len(claims) > sample["request"]["maxClaims"]:
        errors.append("max_claims_exceeded")
    for index, claim in enumerate(claims):
        path = "claims[" + str(index) + "]"
        if claim["support"] == "supported":
            if claim["sourceRef"] is None:
                errors.append("supported_without_ref:" + path)
            else:
                _verify_ref(claim["sourceRef"], sources, path, errors)
        else:
            if claim["sourceRef"] is not None:
                errors.append("unsupported_with_ref:" + path)
            pending.append("unsupported_claim:" + path)
    for name in ("explanation", "commonMistake"):
        for index, ref in enumerate(candidate[name]["sourceRefs"]):
            _verify_ref(ref, sources, name + "[" + str(index) + "]", errors)
    for index, ref in enumerate(candidate["mcq"]["explanation"]["sourceRefs"]):
        _verify_ref(ref, sources, "mcq.explanation[" + str(index) + "]", errors)
    keys = [option["key"] for option in candidate["mcq"]["options"]]
    if len(set(keys)) != len(keys):
        errors.append("mcq_option_keys_duplicate")
    if candidate["mcq"]["answer"] not in keys:
        errors.append("mcq_answer_not_in_options")
    for index, item in enumerate(candidate["unsupportedFields"]):
        gaps.append("unsupported_field:" + item["field"] + "@" + str(index))
    if errors:
        return {"result": "rejected", "errors": errors, "pending": pending, "gaps": gaps}
    return {"result": "blocked_pending_review" if pending else "pass", "errors": [], "pending": pending,
            "gaps": gaps}


def assemble_draft(candidate: dict, sample: dict, model: str, run_id: str) -> dict:
    claims = [{"claimId": "ai-c" + str(index + 1), "text": claim["text"], "support": claim["support"],
               "sourceRef": claim["sourceRef"]}
              for index, claim in enumerate(candidate["knowledgePoint"]["claims"])]
    return {
        "draftId": "ai-draft-" + run_id,
        "sampleId": sample["sampleId"],
        "synthetic": True,
        "draftStatus": "needs_human_review",
        "templateVersion": DRAFT_TEMPLATE_VERSION,
        "generator": {"mode": "external_model", "modelCalled": True, "model": model,
                      "note": "外部模型候选内容；未经人工审校，不得发布或计入真实学习统计。"},
        "knowledgePoint": {"id": "ai-kp-" + run_id, "title": candidate["knowledgePoint"]["title"],
                           "claims": claims},
        "explanation": candidate["explanation"],
        "commonMistake": candidate["commonMistake"],
        "mcq": candidate["mcq"],
        "unsupportedFields": [{"claimId": "ai-u" + str(index + 1), "field": item["field"],
                               "support": "unsupported", "reason": item["reason"]}
                              for index, item in enumerate(candidate["unsupportedFields"])],
        "review": {"required": True, "reviewer": None, "reviewedAt": None,
                   "medicalReviewStatus": "not_performed"},
    }


def build_messages(payload: dict) -> list[dict]:
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True)}]


def build_request(config: Config, payload: dict) -> ProviderRequest:
    if config.protocol == "chat_completions":
        body = {"model": config.model, "messages": build_messages(payload),
                "temperature": 0, "response_format": {"type": "json_object"}}
        url = config.base_url + "/chat/completions"
    else:
        body = {"model": config.model, "input": build_messages(payload),
                "text": {"format": {"type": "json_object"}}}
        url = config.base_url + "/responses"
    return ProviderRequest("POST", url,
                           {"Content-Type": "application/json; charset=utf-8",
                            "Authorization": "Bearer " + config.api_key},
                           json.dumps(body, ensure_ascii=False).encode("utf-8"),
                           config.timeout_seconds)


def _header(headers: dict, name: str):
    for key, value in headers.items():
        if key.lower() == name.lower():
            return value
    return None


def _error(code: str, metadata: dict) -> dict:
    return {"ok": False, "errorCode": code, "candidate": None, "metadata": metadata}


def _extract_text(envelope) -> str | None:
    """同时支持 Responses（output[].content[].text）与 Chat Completions（choices[].message.content）。"""
    if not isinstance(envelope, dict):
        return None
    outputs = envelope.get("output")
    if isinstance(outputs, list):
        content = "".join(item["text"] for output in outputs
                          if isinstance(output, dict) and output.get("type") == "message"
                          for item in output.get("content", [])
                          if isinstance(item, dict) and item.get("type") == "output_text"
                          and isinstance(item.get("text"), str))
        if content.strip():
            return content
    choices = envelope.get("choices")
    if isinstance(choices, list) and choices:
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str) and content.strip():
            return content
    return None


def _usage_metadata(usage):
    if not isinstance(usage, dict):
        return None
    if "prompt_tokens" in usage or "completion_tokens" in usage:
        mapping = {"input_tokens": "prompt_tokens", "output_tokens": "completion_tokens",
                   "total_tokens": "total_tokens"}
    else:
        mapping = {key: key for key in ("input_tokens", "output_tokens", "total_tokens")}
    return {key: usage[source] for key, source in mapping.items() if type(usage.get(source)) is int}


def _parse_success(body: bytes, metadata: dict) -> dict:
    try:
        envelope = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return _error("response_not_json", metadata)
    content = _extract_text(envelope)
    if content is None:
        return _error("response_shape_invalid", metadata)
    metadata["outputSha256"] = sha256_text(content)
    model = envelope.get("model")
    if isinstance(model, str) and model.strip():
        metadata["modelReported"] = model.strip()[:120]
    usage = _usage_metadata(envelope.get("usage"))
    if usage is not None:
        metadata["usage"] = usage
    try:
        candidate = json.loads(content)
    except ValueError:
        return _error("response_content_not_json", metadata)
    return {"ok": True, "errorCode": None, "candidate": candidate, "metadata": metadata}


def call_provider(config: Config, payload: dict, transport, sleep_fn=time.sleep,
                  clock_fn=time.monotonic) -> dict:
    """调用一次模型；仅对安全错误做有限重试。"""
    request = build_request(config, payload)
    metadata = {"provider": config.provider, "model": config.model, "attempts": 0,
                "startedAt": now_iso(), "inputSha256": sha256_text(canonical(payload)),
                "httpStatus": None, "requestId": None, "durationMs": None,
                "usage": {}, "outputSha256": None, "modelReported": None}
    last_code = None
    for attempt in range(1, config.max_retries + 2):
        metadata["attempts"] = attempt
        started = clock_fn()
        status = None
        try:
            response = transport.send(request)
        except TimeoutError:
            code, retryable = "timeout", True
        except (urllib.error.URLError, OSError):
            code, retryable = "network_error", True
        else:
            status = response.status
            metadata["httpStatus"] = status
            request_id = _header(response.headers, "x-request-id")
            if isinstance(request_id, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,%d}" % MAX_REQUEST_ID, request_id):
                metadata["requestId"] = request_id
            if 200 <= status < 300:
                metadata["durationMs"] = round((clock_fn() - started) * 1000, 1)
                return _parse_success(response.body, metadata)
            code = STATUS_CODES.get(status, "provider_rejected" if 400 <= status < 500 else "server_error")
            retryable = code in RETRYABLE_CODES
        metadata["durationMs"] = round((clock_fn() - started) * 1000, 1)
        last_code = code
        if not retryable:
            return _error(code, metadata)
        if attempt > config.max_retries:
            break
        sleep_fn(min(0.5 * (2 ** (attempt - 1)), 4.0))
    return _error("retry_exhausted:" + str(last_code), metadata)


def _unique_run_dir(root: Path) -> tuple[str, Path]:
    base = datetime.now(TZ).strftime("%Y%m%d-%H%M%S-%f")
    candidate = base
    suffix = 1
    while (root / "runs" / candidate).exists():
        suffix += 1
        candidate = base + "-" + str(suffix)
    path = root / "runs" / candidate
    path.mkdir(parents=True, exist_ok=False)
    return candidate, path


def _append_log(path: Path, lines: list[str]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def execute_run(sample: dict, config, transport, confirm_token: str, root: Path,
                run_id: str | None = None, sleep_fn=time.sleep) -> dict:
    """执行一次“确认→调用→校验→留档”；所有输出写入新的隔离运行目录。"""
    if not isinstance(config, Config):
        config = load_config(config, require_key=True)
    if not config.api_key:
        raise ConfigError("config_missing:" + config.api_key_env)
    root = Path(root)
    preview = build_preview(sample, config)
    run_id, run_dir = _unique_run_dir(root)
    rel_dir = str(Path("runs") / run_id)
    preview_path = run_dir / "request-preview.json"
    write_json(preview_path, preview)
    log_path = run_dir / "run.log"
    _append_log(log_path, ["event=preview provider=" + preview["provider"] + " model=" + preview["model"]
                           + " payload_sha256=" + preview["payloadSha256"]])
    report = {"schemaVersion": SCHEMA_VERSION, "phase": PHASE, "synthetic": True, "runId": run_id,
              "provider": config.provider, "model": config.model, "status": "blocked", "errorCode": None,
              "request": {"payloadSha256": preview["payloadSha256"],
                          "confirmationToken": preview["confirmationToken"], "confirmed": False},
              "response": None, "validation": None,
              "review": {"draftStatus": "needs_human_review", "medicalReviewStatus": "not_performed",
                         "publishable": False},
              "artifacts": {"runDir": rel_dir, "preview": rel_dir + "/request-preview.json",
                            "metadata": None, "candidate": None, "validation": None,
                            "log": rel_dir + "/run.log"},
              "limits": ["仅合成材料；结构/引用校验不证明医学正确性、学习效果或模型可靠性。",
                         "模型输出默认 needs_human_review，不自动发布、不进入真实学习统计。",
                         "不保存 HTTP 响应原文；只保留哈希、模型标识、状态与用量。"]}
    if confirm_token != preview["confirmationToken"]:
        report["errorCode"] = "confirmation_required"
        write_json(run_dir / "run.json", report)
        _append_log(log_path, ["event=call_blocked error=confirmation_required network_requests=0"])
        return report
    report["request"]["confirmed"] = True
    _append_log(log_path, ["event=call_confirmed network_requests=1"])
    result = call_provider(config, preview["payload"], transport, sleep_fn=sleep_fn)
    metadata = result["metadata"]
    report["response"] = metadata
    metadata_path = run_dir / "response-metadata.json"
    write_json(metadata_path, metadata)
    report["artifacts"]["metadata"] = rel_dir + "/response-metadata.json"
    if not result["ok"]:
        report["status"] = "failed"
        report["errorCode"] = result["errorCode"]
        write_json(run_dir / "run.json", report)
        _append_log(log_path, ["event=call_end status=failed error=" + str(result["errorCode"])
                               + " attempts=" + str(metadata["attempts"])
                               + " duration_ms=" + str(metadata["durationMs"])])
        return report
    validation = validate_candidate(result["candidate"], sample)
    report["validation"] = validation
    validation_path = run_dir / "validation-report.json"
    write_json(validation_path, validation)
    report["artifacts"]["validation"] = rel_dir + "/validation-report.json"
    if validation["result"] == "rejected":
        report["status"] = "failed"
        report["errorCode"] = "response_validation_failed"
        write_json(run_dir / "run.json", report)
        _append_log(log_path, ["event=validation result=rejected errors=" + ",".join(validation["errors"])])
        return report
    draft = assemble_draft(result["candidate"], sample, config.model, run_id)
    candidate_path = run_dir / "candidate-draft.json"
    write_json(candidate_path, draft)
    report["artifacts"]["candidate"] = rel_dir + "/candidate-draft.json"
    report["status"] = "ok" if validation["result"] == "pass" else "blocked"
    report["errorCode"] = None if validation["result"] == "pass" else "pending_human_review"
    write_json(run_dir / "run.json", report)
    _append_log(log_path, ["event=validation result=" + validation["result"]
                           + " pending=" + str(len(validation["pending"]))
                           + " draft_status=needs_human_review"])
    return report


def write_preview_run(sample: dict, config: Config, root: Path, configuration_status: str = "configured") -> dict:
    """只生成发送预览，不联网；无需密钥。"""
    preview = build_preview(sample, config)
    run_id, run_dir = _unique_run_dir(Path(root))
    rel_dir = str(Path("runs") / run_id)
    write_json(run_dir / "request-preview.json", preview)
    report = {"schemaVersion": SCHEMA_VERSION, "phase": PHASE, "runId": run_id, "status": "preview_only",
              "configurationStatus": configuration_status, "provider": config.provider, "model": config.model,
              "networkRequests": 0, "confirmationToken": preview["confirmationToken"],
              "payloadSha256": preview["payloadSha256"],
              "artifacts": {"runDir": rel_dir, "preview": rel_dir + "/request-preview.json"}}
    write_json(run_dir / "run.json", report)
    _append_log(run_dir / "run.log", ["event=preview_only network_requests=0 payload_sha256="
                                      + preview["payloadSha256"]])
    return report


def _cli_sample(path: str | None) -> dict:
    target = Path(path) if path else Path(__file__).resolve().parents[2] / "C-sample-input.json"
    return json.loads(target.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    command = args[0] if args else "help"
    root = Path(__file__).resolve().parents[1]
    try:
        if command == "status":
            try:
                config = load_config(require_key=False)
                public = config.public()
                public["credentialPresent"] = bool(os.environ.get(config.api_key_env))
                print(json.dumps({"configured": True, **public}, ensure_ascii=False, indent=2))
            except ConfigError as exc:
                print(json.dumps({"configured": False, "blocking": exc.code,
                                  "credentialPresent": bool(os.environ.get("LWB_AI_API_KEY"))},
                                 ensure_ascii=False, indent=2))
            return 0
        if command == "preview":
            sample_path = args[args.index("--sample") + 1] if "--sample" in args else None
            try:
                config = load_config(require_key=False)
                configuration_status = "configured"
            except ConfigError as exc:
                config = Config(provider=PROVIDER, model="unconfigured-model", base_url="",
                                timeout_seconds=DEFAULT_TIMEOUT_SECONDS, max_retries=DEFAULT_MAX_RETRIES)
                configuration_status = exc.code
            report = write_preview_run(_cli_sample(sample_path), config, root, configuration_status)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        if command == "call":
            if "--confirm" not in args:
                print(json.dumps({"status": "blocked", "errorCode": "confirmation_required",
                                  "networkRequests": 0}, ensure_ascii=False, indent=2))
                return 2
            token = args[args.index("--confirm") + 1]
            sample_path = args[args.index("--sample") + 1] if "--sample" in args else None
            config = load_config(require_key=True)
            report = execute_run(_cli_sample(sample_path), config, HttpTransport(), token, root)
            print(json.dumps({key: report[key] for key in
                              ("runId", "status", "errorCode", "validation", "response", "artifacts")},
                             ensure_ascii=False, indent=2))
            return 0 if report["status"] in ("ok", "blocked") else 1
    except ConfigError as exc:
        print(json.dumps({"status": "blocked", "errorCode": exc.code, "networkRequests": 0},
                         ensure_ascii=False, indent=2))
        return 2
    print(json.dumps({"commands": ["status", "preview [--sample <path>]",
                                   "call --confirm <token> [--sample <path>]"],
                      "note": "默认离线；call 需要显式确认令牌并读取环境变量密钥。"},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
