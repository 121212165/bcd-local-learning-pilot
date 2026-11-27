# -*- coding: utf-8 -*-
"""C：仅 stdlib、合成模板；build 构建，validate 运行结构与对抗 QA。"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

PILOT = Path(__file__).resolve().parents[1]
TZ = timezone(timedelta(hours=8))
REQUIRED_DRAFT_FIELDS = ["draftId", "sampleId", "synthetic", "draftStatus", "templateVersion", "generator", "knowledgePoint", "explanation", "commonMistake", "mcq", "unsupportedFields", "review"]
SOURCE_TEXT = ("【合成样例·非医学事实】虚构资料把物质 A 到物质 B 的转化写成两步。"
               "第一步由一个称为“调节环节甲”的环节控制，第二步不改变物质总量。"
               "虚构资料还称，物质 B 会通过“清除环节乙”被移除，且这个过程与时间无关。"
               "以上名称、步骤和关系都是结构演示，不对应任何真实药物、受体或人体过程。")
Q1 = "虚构资料把物质 A 到物质 B 的转化写成两步。"
Q2 = "第一步由一个称为“调节环节甲”的环节控制"
Q3 = "物质 B 会通过“清除环节乙”被移除"
TEXT = {"type": "string", "minLength": 1}
INTEGER = {"type": "integer", "minimum": 0}
CONTENT_FIELDS = ["draftId", "sampleId", "synthetic", "templateVersion", "knowledgePoint",
                  "explanation", "commonMistake", "mcq", "unsupportedFields"]
PUBLISH_STATUSES = {"published", "released", "可发布"}
HEX64 = re.compile(r"[0-9a-f]{64}")


def obj(properties, required=None):
    return {"type": "object", "required": list(properties) if required is None else required,
            "properties": properties, "additionalProperties": False}


def array(items, minimum=0):
    return {"type": "array", "items": items, "minItems": minimum}


REF = obj({"sourceId": TEXT, "start": INTEGER, "end": INTEGER, "quote": TEXT})
EXPLANATION = obj({"text": TEXT, "sourceRefs": array(REF, 1)})
CLAIM = obj({"claimId": TEXT, "text": TEXT, "support": {"enum": ["supported", "unsupported"]},
             "sourceRef": {"type": ["object", "null"], "properties": REF["properties"],
                           "required": REF["required"], "additionalProperties": False}})
SCHEMA = obj({
    "schemaVersion": {"const": "1.0"}, "schemaRef": {"type": "string", "minLength": 1},
    "sampleId": TEXT, "synthetic": {"const": True}, "syntheticNotice": TEXT, "createdAt": TEXT,
    "sourceDocs": array(obj({"sourceId": TEXT, "docType": {"enum": ["synthetic_segment"]},
                            "synthetic": {"const": True}, "text": TEXT,
                            "sha256": {"type": "string", "minLength": 64, "maxLength": 64},
                            "offsetEncoding": {"const": "UTF-16 code units, zero-based, start inclusive, end exclusive"},
                            "allowedRefRange": obj({"start": INTEGER, "end": INTEGER})}), 1),
    "request": obj({"targetType": {"enum": ["knowledge_explanation+common_mistake+single_choice"]},
                    "requiredDraftFields": array(TEXT, 1), "maxClaims": {"type": "integer", "minimum": 1},
                    "outputLanguage": {"enum": ["zh-CN"]}}), "citationPolicy": TEXT})
SCHEMA.update({"schemaId": "c-input-schema-1.0", "version": "1.0",
               "dialect": "JSON Schema draft-07 子集：type/required/properties/items/const/minLength/maxLength/minItems/maxItems/enum/minimum/maximum/additionalProperties；非完整实现"})
DRAFT_SCHEMA = obj({
    "draftId": TEXT, "sampleId": TEXT, "synthetic": {"const": True},
    "draftStatus": {"enum": ["needs_human_review", "published", "released", "可发布"]},
    "templateVersion": TEXT,
    "generator": obj({"mode": {"const": "deterministic_template"}, "modelCalled": {"const": False},
                      "model": {"type": "null"}, "note": TEXT}),
    "knowledgePoint": obj({"id": TEXT, "title": TEXT, "claims": array(CLAIM, 1)}),
    "explanation": EXPLANATION, "commonMistake": EXPLANATION,
    "mcq": obj({"stem": TEXT, "options": array(obj({"key": TEXT, "text": TEXT}), 4),
                "answer": TEXT, "explanation": EXPLANATION}),
    "unsupportedFields": array(obj({"claimId": TEXT, "field": TEXT, "support": {"const": "unsupported"}, "reason": TEXT})),
    "review": obj({"required": {"const": True}, "reviewer": {"type": ["string", "null"], "minLength": 1},
                   "reviewedAt": {"type": ["string", "null"], "minLength": 1},
                   "medicalReviewStatus": {"enum": ["not_performed", "pending", "failed", "passed"]},
                   "contentSha256": {"type": ["string", "null"]}},
                  required=["required", "reviewer", "reviewedAt", "medicalReviewStatus"])})


def now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


def u16_len(text):
    return len(text.encode("utf-16-le")) // 2


def u16_slice(text, start, end):
    return text.encode("utf-16-le")[start * 2:end * 2].decode("utf-16-le")


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def content_sha256(draft):
    """对审校内容字段做 canonical JSON 后取 sha256；供 C 门禁与 D 阶段复用。"""
    if not isinstance(draft, dict):
        raise TypeError("draft_must_be_object")
    payload = json.dumps({key: draft.get(key) for key in CONTENT_FIELDS},
                         ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_text(payload)


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def make_ref(quote):
    start = u16_len(SOURCE_TEXT[:SOURCE_TEXT.index(quote)])
    return {"sourceId": "S1", "start": start, "end": start + u16_len(quote), "quote": quote}


def build():
    sample = {"schemaVersion": "1.0", "schemaRef": "C-input-schema.json", "sampleId": "c-sample-001",
              "synthetic": True, "syntheticNotice": "全部文本为人工合成的结构演示，不是课程原话或医学事实。",
              "createdAt": now_iso(), "sourceDocs": [{"sourceId": "S1", "docType": "synthetic_segment",
              "synthetic": True, "text": SOURCE_TEXT, "sha256": sha256_text(SOURCE_TEXT),
              "offsetEncoding": SCHEMA["properties"]["sourceDocs"]["items"]["properties"]["offsetEncoding"]["const"],
              "allowedRefRange": {"start": 0, "end": u16_len(SOURCE_TEXT)}}],
              "request": {"targetType": "knowledge_explanation+common_mistake+single_choice",
                          "requiredDraftFields": ["knowledgePoint", "explanation", "commonMistake", "mcq", "review"],
                          "maxClaims": 6, "outputLanguage": "zh-CN"},
              "citationPolicy": "所有内容必须有有效引用；unsupported 实际断言即使登记仍待审且不可发布；未生成内容的缺口仅登记。"}
    draft = {"draftId": "c-draft-001", "sampleId": sample["sampleId"], "synthetic": True,
             "draftStatus": "needs_human_review", "templateVersion": "c-sample-template-v1",
             "generator": {"mode": "deterministic_template", "modelCalled": False, "model": None,
                           "note": "本地确定性合成模板，未调用模型。"},
             "knowledgePoint": {"id": "synth-kp-001", "title": "示例物质 A 到 B 的两步转化（结构演示）",
                "claims": [{"claimId": "synth-c" + str(i), "text": text, "support": "supported", "sourceRef": make_ref(quote)}
                           for i, text, quote in [(1, "虚构资料把物质 A 到物质 B 描述为两步转化。", Q1),
                           (2, "第一步由“调节环节甲”控制。", Q2), (3, "物质 B 通过“清除环节乙”被移除。", Q3)]]},
             "explanation": {"text": "合成样例把转化写成两步，第一步由“调节环节甲”控制。", "sourceRefs": [make_ref(Q1), make_ref(Q2)]},
             "commonMistake": {"text": "易错点：把“调节环节甲”误当成清除环节。", "sourceRefs": [make_ref(Q2), make_ref(Q3)]},
             "mcq": {"stem": "合成样例中，控制第一步转化的是？", "options": [
                {"key": key, "text": text} for key, text in [("A", "清除环节乙"), ("B", "调节环节甲"), ("C", "物质总量"), ("D", "时间因素")]],
                "answer": "B", "explanation": {"text": "第一步由调节环节甲控制；清除环节乙负责移除物质 B。", "sourceRefs": [make_ref(Q2), make_ref(Q3)]}},
             "unsupportedFields": [{"claimId": "synth-clinical", "field": "clinicalUse", "support": "unsupported",
                                    "reason": "合成样例不含临床信息；不生成无来源的临床用途断言。"}],
             "review": {"required": True, "reviewer": None, "reviewedAt": None, "medicalReviewStatus": "not_performed"}}
    for name, value in [("C-input-schema.json", SCHEMA), ("C-sample-input.json", sample), ("C-content-draft.json", draft)]:
        write_json(PILOT / name, value)
    print("built: C-input-schema.json, C-sample-input.json, C-content-draft.json")


SENTENCE_DELIMITERS = "。！？；"


def _u16_offsets(text):
    offsets, total = [0], 0
    for char in text:
        total += 2 if ord(char) > 0xFFFF else 1
        offsets.append(total)
    return offsets


def _sentence_spans(text):
    spans, start = [], 0
    for index, char in enumerate(text):
        if char in "\r\n":
            if text[start:index].strip():
                spans.append((start, index))
            start = index + 1
        elif char in SENTENCE_DELIMITERS:
            end = index + 1
            if text[start:end].strip():
                spans.append((start, end))
            start = end
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans


def sample_sentences(sample):
    """按句切分 sourceDocs，返回带精确 UTF-16 偏移与原文引用的句子列表。"""
    sentences = []
    for doc in sample["sourceDocs"]:
        text = doc["text"]
        offsets = _u16_offsets(text)
        for start, end in _sentence_spans(text):
            sentences.append({"sourceId": doc["sourceId"], "start": offsets[start],
                              "end": offsets[end], "quote": text[start:end]})
    return sentences


def draft_for_sample(sample):
    """从任意合法合成 sample 确定性生成 draft；不调用模型、不做语义推断。"""
    sentences = sample_sentences(sample)
    if not sentences:
        raise ValueError("sample_has_no_sentence")
    limit = min(6, len(sentences), sample["request"]["maxClaims"])
    claims = [{"claimId": "ec-c" + str(index), "text": sentence["quote"], "support": "supported",
               "sourceRef": dict(sentence)}
              for index, sentence in enumerate(sentences[:limit], 1)]
    first = dict(sentences[0])
    second = dict(sentences[1] if len(sentences) > 1 else sentences[0])
    return {
        "draftId": "ec-draft-001", "sampleId": sample["sampleId"], "synthetic": True,
        "draftStatus": "needs_human_review", "templateVersion": "ec-template-v1",
        "generator": {"mode": "deterministic_template", "modelCalled": False, "model": None,
                      "note": "本地确定性模板按原句切分生成，未调用模型。"},
        "knowledgePoint": {"id": "ec-kp-001", "title": "合成样例结构要点（结构演示）", "claims": claims},
        "explanation": {"text": "合成样例的核心陈述见引用第 1 句，未做任何改写。", "sourceRefs": [dict(first)]},
        "commonMistake": {"text": "易错点：需回到引用第 2 句核对原表述，避免脱离原文推断。",
                          "sourceRefs": [dict(second)]},
        "mcq": {"stem": "下列哪一项直接摘自合成样例原文？", "options": [
            {"key": "A", "text": first["quote"]},
            {"key": "B", "text": "合成干扰项（结构演示）乙"},
            {"key": "C", "text": "合成干扰项（结构演示）丙"},
            {"key": "D", "text": "合成干扰项（结构演示）丁"}],
            "answer": "A", "explanation": {"text": "选项 A 与引用第 1 句原样一致。",
                                          "sourceRefs": [dict(first)]}},
        "unsupportedFields": [],
        "review": {"required": True, "reviewer": None, "reviewedAt": None,
                   "medicalReviewStatus": "not_performed", "contentSha256": None},
    }


def build_from_sample(sample_path, out_dir):
    """校验 sample 后把 sample 与确定性 draft 写入 out_dir。返回 (sample, draft, errors)。"""
    sample = json.loads(Path(sample_path).read_text(encoding="utf-8"))
    errors = check_sample(sample)
    if errors:
        return sample, None, errors
    draft = draft_for_sample(sample)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "C-sample-input.json", sample)
    write_json(out / "C-content-draft.json", draft)
    return sample, draft, []


def same_json(left, right):
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    return left == right


def schema_errors(value, schema, path="$"):
    errors = []
    types = {"object": lambda x: isinstance(x, dict), "array": lambda x: isinstance(x, list),
             "string": lambda x: isinstance(x, str), "integer": lambda x: type(x) is int,
             "number": lambda x: type(x) in (int, float), "boolean": lambda x: type(x) is bool,
             "null": lambda x: x is None}
    allowed = schema.get("type")
    if allowed is not None:
        allowed = allowed if isinstance(allowed, list) else [allowed]
        if not any(t in types and types[t](value) for t in allowed):
            return [f"schema_type:{path}"]
    if "const" in schema and not same_json(value, schema["const"]):
        errors.append(f"schema_const:{path}")
    if "enum" in schema and not any(same_json(value, item) for item in schema["enum"]):
        errors.append(f"schema_enum:{path}")
    if isinstance(value, str):
        if "minLength" in schema and (len(value) < schema["minLength"] or not value.strip()):
            errors.append(f"schema_minLength:{path}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"schema_maxLength:{path}")
    if type(value) in (int, float):
        for keyword, invalid in [("minimum", lambda a, b: a < b), ("maximum", lambda a, b: a > b)]:
            if keyword in schema and invalid(value, schema[keyword]):
                errors.append(f"schema_{keyword}:{path}")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        errors += [f"schema_required:{path}.{key}" for key in schema.get("required", []) if key not in value]
        for key, item in value.items():
            if key in props:
                errors += schema_errors(item, props[key], f"{path}.{key}")
            elif schema.get("additionalProperties") is False:
                errors.append(f"schema_additional_properties:{path}.{key}")
            elif isinstance(schema.get("additionalProperties"), dict):
                errors += schema_errors(item, schema["additionalProperties"], f"{path}.{key}")
    if isinstance(value, list):
        for keyword, invalid in [("minItems", lambda a, b: a < b), ("maxItems", lambda a, b: a > b)]:
            if keyword in schema and invalid(len(value), schema[keyword]):
                errors.append(f"schema_{keyword}:{path}")
        for i, item in enumerate(value):
            if "items" in schema:
                errors += schema_errors(item, schema["items"], f"{path}[{i}]")
    return errors


def check_sample(sample, schema=None):
    try:
        if schema is None:
            schema = json.loads((PILOT / "C-input-schema.json").read_text(encoding="utf-8"))
        if not isinstance(schema, dict) or schema.get("type") != "object" or "properties" not in schema:
            return ["invalid_input_schema"]
        errors = schema_errors(sample, schema)
        # Enforce the local safety contract even when a disk schema is weakened.
        errors += schema_errors(sample, SCHEMA)
        if errors:
            return errors
        ids = []
        for doc in sample["sourceDocs"]:
            ids.append(doc["sourceId"])
            if sha256_text(doc["text"]) != doc["sha256"]:
                errors.append("source_hash_mismatch:" + doc["sourceId"])
            if doc["allowedRefRange"] != {"start": 0, "end": u16_len(doc["text"])}:
                errors.append("source_range_mismatch:" + doc["sourceId"])
        if len(ids) != len(set(ids)):
            errors.append("duplicate_source_id")
        if any(key not in REQUIRED_DRAFT_FIELDS for key in sample["request"]["requiredDraftFields"]):
            errors.append("request_unknown_required_draft_field")
        return errors
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return ["invalid_sample_or_schema"]


def check_refs(draft, sample):
    errors = []
    sources = {doc["sourceId"]: doc for doc in sample["sourceDocs"]}
    def verify(ref, where):
        if not isinstance(ref, dict) or schema_errors(ref, REF):
            errors.append("invalid_ref:" + where)
            return
        doc = sources.get(ref["sourceId"])
        if doc is None:
            errors.append("source_not_found:" + where)
            return
        start, end = ref["start"], ref["end"]
        if start < doc["allowedRefRange"]["start"] or end > doc["allowedRefRange"]["end"] or start >= end:
            errors.append("ref_out_of_range:" + where)
            return
        try:
            if u16_slice(doc["text"], start, end) != ref["quote"]:
                errors.append("quote_mismatch:" + where)
        except UnicodeError:
            errors.append("invalid_utf16_boundary:" + where)
    for claim in draft["knowledgePoint"]["claims"]:
        if claim["support"] == "supported" or claim["sourceRef"] is not None:
            verify(claim["sourceRef"], claim["claimId"])
    for name, section in [("explanation", draft["explanation"]), ("commonMistake", draft["commonMistake"]),
                          ("mcq.explanation", draft["mcq"]["explanation"])]:
        for ref in section["sourceRefs"]:
            verify(ref, name)
    return errors


def check_mcq(draft):
    options = draft["mcq"]["options"]
    keys = [item["key"] for item in options]
    errors = []
    if len(set(keys)) != len(keys):
        errors.append("mcq_option_keys_duplicate")
    if draft["mcq"]["answer"] not in keys:
        errors.append("mcq_answer_not_in_options")
    return errors


def check_unsupported(draft):
    pending = ["unsupported_claim:" + claim["claimId"] for claim in draft["knowledgePoint"]["claims"] if claim["support"] == "unsupported"]
    ids = [claim["claimId"] for claim in draft["knowledgePoint"]["claims"]]
    errors = ["duplicate_claim_id"] if len(ids) != len(set(ids)) else []
    # Registry-only entries describe omitted content, not generated factual claims.
    return errors, pending


def valid_review_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})", value):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.utcoffset() is not None and parsed <= datetime.now(TZ)
    except ValueError:
        return False


def check_publish_gate(draft):
    review = draft.get("review")
    if not isinstance(review, dict):
        return ["invalid_review"]
    errors = []
    if review.get("reviewedAt") is not None and not valid_review_date(review["reviewedAt"]):
        errors.append("invalid_review_date")
    complete = (isinstance(review.get("reviewer"), str) and bool(review["reviewer"].strip())
                and valid_review_date(review.get("reviewedAt")) and review.get("medicalReviewStatus") == "passed"
                and review.get("required") is True)
    expected = content_sha256(draft)
    claimed = review.get("contentSha256")
    if claimed is not None and not isinstance(claimed, str):
        return ["review_content_hash_invalid"]
    mismatch = claimed is not None and not (isinstance(claimed, str) and HEX64.fullmatch(claimed)
                                            and claimed == expected)
    if mismatch:
        errors.append("review_content_hash_mismatch")
    if draft.get("draftStatus") in PUBLISH_STATUSES or review.get("medicalReviewStatus") == "passed":
        if not complete:
            errors.append("publish_without_human_medical_review")
        if not mismatch and claimed != expected:
            errors.append("review_content_hash_required")
    return errors


def evaluate(draft, sample, schema=None):
    errors = check_sample(sample, schema)
    try:
        errors += schema_errors(draft, DRAFT_SCHEMA)
        if errors:
            return {"result": "rejected", "errors": errors, "pending": []}
        for key in sample["request"]["requiredDraftFields"]:
            if key not in draft or draft[key] is None:
                errors.append("draft_missing_requested:" + key)
        if draft["sampleId"] != sample["sampleId"]:
            errors.append("draft_sample_id_mismatch")
        if len(draft["knowledgePoint"]["claims"]) > sample["request"]["maxClaims"]:
            errors.append("max_claims_exceeded")
        errors += check_refs(draft, sample) + check_mcq(draft) + check_publish_gate(draft)
        extra, pending = check_unsupported(draft)
        errors += extra
        if pending and draft["draftStatus"] in PUBLISH_STATUSES:
            errors.append("publish_with_unsupported_claim")
        return {"result": "rejected" if errors else ("blocked_pending_review" if pending else "pass"), "errors": errors, "pending": pending}
    except (TypeError, ValueError, KeyError, AttributeError, RecursionError):
        return {"result": "rejected", "errors": ["malformed_structure"], "pending": []}


def validate():
    started, clock = now_iso(), time.perf_counter()
    sample = json.loads((PILOT / "C-sample-input.json").read_text(encoding="utf-8"))
    draft = json.loads((PILOT / "C-content-draft.json").read_text(encoding="utf-8"))
    outcome = evaluate(draft, sample)
    test_path = PILOT / "tests" / "test_c_pipeline.py"
    spec = importlib.util.spec_from_file_location("c_qa", test_path)
    qa = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(qa)
    negative = []
    for name, case, case_sample, expected in qa.cases(draft, sample):
        actual = evaluate(case, case_sample)
        negative.append({"caseId": name, "expected": expected, "actual": actual["result"],
                         "passed": actual["result"] == expected, "errors": actual["errors"], "pending": actual["pending"]})
    positive = [{"checkId": "C-P1", "rule": "合成模板完整且来源可解析，缺口登记不生成内容", "expected": "pass",
                 "actual": outcome["result"], "passed": outcome["result"] == "pass", "detail": outcome["errors"]}]
    reviewed = copy.deepcopy(draft)
    reviewed["draftStatus"] = "published"
    reviewed["review"] = {"required": True, "reviewer": "synthetic-reviewer", "reviewedAt": started,
                          "medicalReviewStatus": "passed", "contentSha256": content_sha256(reviewed)}
    actual = evaluate(reviewed, sample)
    positive.append({"checkId": "C-P2", "rule": "合成审校字段门禁正例（不是真实医学审校）", "expected": "pass", "actual": actual["result"], "passed": actual["result"] == "pass", "detail": actual["errors"]})
    all_rows = positive + negative
    report = {"reportVersion": "2.0", "phase": "C", "startedAt": started, "generatedAt": now_iso(),
              "durationSeconds": round(time.perf_counter() - clock, 6), "sampleId": sample.get("sampleId"),
              "templateVersion": draft.get("templateVersion"), "validator": {"id": "c-validator-2.0", "deterministic": True, "modelCalls": 0},
              "inputs": [{"path": name, "sha256": sha256_file(PILOT / name)} for name in
                         ["C-input-schema.json", "C-sample-input.json", "C-content-draft.json", "scripts/c_pipeline.py", "tests/test_c_pipeline.py"]],
              "positiveChecks": positive, "negativeCases": negative,
              "summary": {"positiveChecks": len(positive), "positivePassed": sum(r["passed"] for r in positive),
                          "negativeCases": len(negative), "negativeAsExpected": sum(r["passed"] for r in negative),
                          "caseCount": len(all_rows), "passed": sum(r["passed"] for r in all_rows),
                          "failed": sum(not r["passed"] for r in all_rows), "allPassed": all(r["passed"] for r in all_rows),
                          "draftStatus": draft.get("draftStatus"), "publishable": outcome["result"] == "pass" and draft.get("draftStatus") in PUBLISH_STATUSES},
              "limits": ["仅 stdlib 和合成数据；无网络、模型调用或依赖安装。",
                         "仅实现声明的 JSON Schema 子集及本地安全约束，不是完整 draft-07 验证器；文本 minLength 另拒绝纯空白。",
                         "引用精确匹配与结构校验不证明语义蕴含、医学正确性、教学效果或临床可用。MCQ 题干/选项由必填解析引用承载，非逐选项语义核验。",
                         "审校门禁校验人工姓名、带时区合法且非未来日期、医学 passed 字段，并要求 review.contentSha256 绑定被审校内容；内容修改后哈希不符即失效，但不能认证真实审校身份或审校事实。",
                         "maxClaims 限定 knowledgePoint.claims 数量；封闭结构禁止隐藏字段，未对自由文本中的多断言做 NLP 计数。",
                         f"本次内置 QA 为 {len(positive)} 正例与 {len(negative)} 对抗变体，仅单条合成模板，不代表全学科覆盖。"]}
    stamp = datetime.now(TZ).strftime("%Y%m%d-%H%M%S-%f")
    output = PILOT / ("C-quality-report-" + stamp + ".json")
    write_json(output, report)
    write_json(PILOT / "C-quality-report.json", report)
    print(json.dumps({"output": str(output), "summary": report["summary"]}, ensure_ascii=False, indent=2))
    if not report["summary"]["allPassed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "validate"
    if cmd == "build":
        build()
    elif cmd == "validate":
        validate()
    elif cmd == "build-from-sample":
        parser = argparse.ArgumentParser(prog="c_pipeline.py build-from-sample")
        parser.add_argument("--sample", required=True)
        parser.add_argument("--out-dir", required=True)
        args = parser.parse_args(sys.argv[2:])
        try:
            sample, draft, errors = build_from_sample(args.sample, args.out_dir)
        except (OSError, ValueError) as exc:
            print(json.dumps({"error": "unreadable_sample", "detail": type(exc).__name__},
                             ensure_ascii=False))
            raise SystemExit(1)
        if errors:
            print(json.dumps({"error": "invalid_sample", "errors": errors},
                             ensure_ascii=False, indent=2))
            raise SystemExit(1)
        print(json.dumps({"sampleId": sample["sampleId"], "draftId": draft["draftId"],
                          "evaluation": evaluate(draft, sample)["result"],
                          "written": [str(Path(args.out_dir) / "C-sample-input.json"),
                                      str(Path(args.out_dir) / "C-content-draft.json")]},
                         ensure_ascii=False, indent=2))
    else:
        raise SystemExit("可用命令：build / validate / build-from-sample")
