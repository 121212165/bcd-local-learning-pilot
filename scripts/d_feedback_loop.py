# -*- coding: utf-8 -*-
"""D 阶段：合成学习事件 → 反馈闭环的确定性派生与校验。

两条命令：
  build    生成 D-synthetic-events.json（全合成事件，显式绑定阶段 A 知识点）
  validate 派生 D-feedback-loop.json，执行正向检查、4 个负例与重复运行确定性检查

约束：
- 只使用合成事件；不读取真实学习记录，不调用模型或外部接口。
- 题目只做 pointer_only 关联：不复述医学事实，不复制逐字稿原文。
- 只写试点目录内文件；无来源/未核验映射时只给缺口，不生成虚构建议。
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PILOT = Path(__file__).resolve().parents[1]
ROOT = PILOT.parent
TZ = timezone(timedelta(hours=8))

PHASE_A_REL = "source-mapping-phase-a/source-map.json"
C_DRAFT_REL = "bcd-local-pilot/C-content-draft.json"
EVENTS_NAME = "D-synthetic-events.json"
FEEDBACK_NAME = "D-feedback-loop.json"

MASTERY_RULE = "同一题目连续答对 ≥2 次视为已掌握；任一次错答重置连续计数。"
DEDUPE_POLICY = "按 eventId 去重并保留首次出现；所有字段（含 note 及扩展字段）均参与规范 JSON 负载比较；完全一致才丢弃，冲突则拒绝整次派生且不输出反馈。时间按带时区时间戳升序，同时间保留首次输入顺序。"
VERIFIED_LOCATOR = "verified_on_bound_hash"
_C_SPEC = importlib.util.spec_from_file_location("c_pipeline", Path(__file__).resolve().with_name("c_pipeline.py"))
_C_PIPELINE = importlib.util.module_from_spec(_C_SPEC)
_C_SPEC.loader.exec_module(_C_PIPELINE)


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def canonical(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load_phase_map() -> tuple[dict, str]:
    path = ROOT / "source-mapping-phase-a" / "source-map.json"
    data = load_json(path)
    return data, sha256_file(path)


def load_c_draft() -> tuple[dict, str]:
    path = PILOT / "C-content-draft.json"
    return load_json(path), sha256_file(path)


def c_review_errors(draft: dict) -> list[str]:
    review = draft.get("review")
    if not isinstance(review, dict):
        return ["c_draft_review_invalid:review_object"]
    expected_hash = _C_PIPELINE.content_sha256(draft)
    if (draft.get("draftStatus") not in _C_PIPELINE.PUBLISH_STATUSES
            or review.get("medicalReviewStatus") != "passed"
            or not isinstance(review.get("contentSha256"), str)
            or not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip()
            or not _C_PIPELINE.valid_review_date(review.get("reviewedAt"))
            or review.get("required") is not True
            or review.get("contentSha256") != expected_hash):
        return ["c_draft_review_invalid:publish_review_or_content_hash"]
    return []


def item_index(phase_map: dict) -> dict:
    return {it.get("mappingId"): it for it in phase_map.get("items") or []}


def build() -> None:
    phase_map, map_sha = load_phase_map()
    c_draft, c_sha = load_c_draft()
    items = item_index(phase_map)
    base = datetime.now(TZ).replace(microsecond=0)
    frozen = base.isoformat(timespec="seconds")

    def occurred(seconds: int) -> str:
        return (base + timedelta(seconds=seconds)).isoformat(timespec="seconds")

    def qref(mapping_id: str) -> list[dict]:
        return [{
            "artifact": PHASE_A_REL,
            "pointer": f"items[{mapping_id}]",
            "sha256": map_sha,
            "support": "pointer_only",
        }]

    k01 = items["c01-k01"]["knowledgeId"]
    k03 = items["c01-k03"]["knowledgeId"]

    doc = {
        "schemaVersion": "1.0",
        "phase": "D",
        "synthetic": True,
        "syntheticNotice": "全部题目、事件与时间为人工合成，仅演示反馈闭环结构；不对应真实学习者、真实学习记录或真实考题内容。",
        "frozenAt": frozen,
        "contentBindings": {
            "cDraftReview": {
                "status": "verified" if not c_review_errors(c_draft) else "blocked",
                "errors": c_review_errors(c_draft),
            },
            "phaseAMap": {
                "path": PHASE_A_REL,
                "schemaVersion": phase_map.get("schemaVersion"),
                "sha256": map_sha,
                "usage": "只引用映射 ID、knowledgeId 与定位状态，不复制逐字稿原文。",
            },
            "cDraft": {
                "path": C_DRAFT_REL,
                "draftId": c_draft.get("draftId"),
                "templateVersion": c_draft.get("templateVersion"),
                "sha256": c_sha,
                "usage": "仅引用已发布且内容哈希匹配的 C 模板；本结构校验不代替医学审校。",
            },
        },
        "questions": [
            {
                "questionId": "dq-001",
                "synthetic": True,
                "contentMode": "pointer_only",
                "stemPlaceholder": "【合成占位题干】仅用于反馈链路演示，不构成真实考题内容。",
                "deliveryStatus": "placeholder_not_for_delivery",
                "linkedMappingId": "c01-k01",
                "knowledgeId": k01,
                "mappingLocatorStatus": items["c01-k01"]["review"]["transcriptLocator"],
                "contentVersion": c_draft.get("templateVersion"),
                "sourceRefs": qref("c01-k01"),
            },
            {
                "questionId": "dq-002",
                "synthetic": True,
                "contentMode": "pointer_only",
                "stemPlaceholder": "【合成占位题干】仅用于反馈链路演示，不构成真实考题内容。",
                "deliveryStatus": "placeholder_not_for_delivery",
                "linkedMappingId": "c01-k03",
                "knowledgeId": k03,
                "mappingLocatorStatus": items["c01-k03"]["review"]["transcriptLocator"],
                "contentVersion": c_draft.get("templateVersion"),
                "sourceRefs": qref("c01-k03"),
            },
            {
                "questionId": "dq-003",
                "synthetic": True,
                "contentMode": "pointer_only",
                "stemPlaceholder": "【合成占位题干】仅用于反馈链路演示，不构成真实考题内容。",
                "deliveryStatus": "placeholder_not_for_delivery",
                "linkedMappingId": None,
                "knowledgeId": None,
                "unmappedReason": "合成题刻意不关联阶段 A 知识点，用于验证无来源映射分支。",
                "contentVersion": c_draft.get("templateVersion"),
                "sourceRefs": [],
            },
        ],
        "events": [
            {
                "eventId": "evt-001",
                "synthetic": True,
                "sessionId": "synth-session-01",
                "questionId": "dq-001",
                "result": "incorrect",
                "errorCode": "synthetic_concept_confusion",
                "occurredAt": occurred(10),
            },
            {
                "eventId": "evt-002",
                "synthetic": True,
                "sessionId": "synth-session-01",
                "questionId": "dq-001",
                "result": "incorrect",
                "errorCode": "synthetic_concept_confusion",
                "occurredAt": occurred(40),
            },
            {
                "eventId": "evt-001",
                "synthetic": True,
                "sessionId": "synth-session-01",
                "questionId": "dq-001",
                "result": "incorrect",
                "errorCode": "synthetic_concept_confusion",
                "occurredAt": occurred(10),
            },
            {
                "eventId": "evt-003",
                "synthetic": True,
                "sessionId": "synth-session-01",
                "questionId": "dq-001",
                "result": "correct",
                "errorCode": None,
                "occurredAt": occurred(70),
            },
            {
                "eventId": "evt-004",
                "synthetic": True,
                "sessionId": "synth-session-01",
                "questionId": "dq-001",
                "result": "correct",
                "errorCode": None,
                "occurredAt": occurred(100),
            },
            {
                "eventId": "evt-005",
                "synthetic": True,
                "sessionId": "synth-session-02",
                "questionId": "dq-002",
                "result": "incorrect",
                "errorCode": "synthetic_mixed_up_source",
                "occurredAt": occurred(130),
            },
            {
                "eventId": "evt-006",
                "synthetic": True,
                "sessionId": "synth-session-02",
                "questionId": "dq-003",
                "result": "incorrect",
                "errorCode": "synthetic_unknown_knowledge",
                "occurredAt": occurred(160),
            },
        ],
    }
    (PILOT / EVENTS_NAME).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "output": str(PILOT / EVENTS_NAME),
        "questions": len(doc["questions"]),
        "events": len(doc["events"]),
        "synthetic": True,
    }, ensure_ascii=False, indent=2))


# ---------- 派生 ----------

ERROR_LABELS = {
    "synthetic_concept_confusion": "合成错因占位：概念混淆（非医学诊断）",
    "synthetic_mixed_up_source": "合成错因占位：来源混淆（非医学诊断）",
    "synthetic_unknown_knowledge": "合成错因占位：知识点未建立映射（非医学诊断）",
}


def locator_verified(status: str | None) -> bool:
    return status == VERIFIED_LOCATOR


def retest_for(status: str) -> dict:
    if status == "actionable":
        return {
            "status": "ready",
            "minNewAttempts": 2,
            "requireConsecutiveCorrect": 2,
            "note": "完成复习后重新作答；连续答对 2 次视为掌握，错答则回到可执行复习。",
        }
    if status == "no_action_required":
        return {
            "status": "maintain",
            "minNewAttempts": 1,
            "requireConsecutiveCorrect": 2,
            "note": "保持连续答对；一旦出现错答即转为可执行复习。",
        }
    if status == "blocked_unverified_source":
        return {
            "status": "blocked_pending_source_verification",
            "minNewAttempts": None,
            "requireConsecutiveCorrect": None,
            "note": "阶段 A 定位未核验，核验通过后才生成复测条件。",
        }
    return {
        "status": "blocked_pending_mapping",
        "minNewAttempts": None,
        "requireConsecutiveCorrect": None,
        "note": "补齐知识点映射与来源后才生成复测条件。",
    }


def rejected(errors: list[str]) -> dict:
    return {"errors": errors, "cDraftReview": None, "dedupe": {"policy": DEDUPE_POLICY, "receivedEvents": 0, "uniqueEvents": 0, "duplicateEventIds": [], "droppedEntries": 0}, "questionAggregates": [], "knowledgeAggregates": [], "feedback": [], "summary": {"receivedEvents": 0, "uniqueEvents": 0, "feedbackEntries": 0, "allSynthetic": False, "allTraceable": False}}


def nonempty(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def timestamp(value) -> datetime:
    if not isinstance(value, str) or 'T' not in value:
        raise ValueError("invalid timestamp")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timezone required")
    return parsed


def input_errors(doc, phase_map) -> list[str]:
    errors = []
    if not isinstance(doc, dict):
        return ["document_not_object"]
    if doc.get('schemaVersion') != '1.0' or doc.get('phase') != 'D' or doc.get('synthetic') is not True or not nonempty(doc.get('syntheticNotice')):
        errors.append('document_schema_invalid')
    try:
        timestamp(doc.get('frozenAt'))
    except (ValueError, TypeError):
        errors.append('frozenAt_invalid')
    bindings = doc.get('contentBindings')
    if not isinstance(bindings, dict):
        return errors + ['bindings_invalid']
    loaded = {}
    for name, rel, fields in [('phaseAMap', PHASE_A_REL, ('schemaVersion',)), ('cDraft', C_DRAFT_REL, ('draftId', 'templateVersion'))]:
        binding = bindings.get(name)
        try:
            path = ROOT / rel
            raw = path.read_bytes()
            actual = json.loads(raw.decode('utf-8'))
            if not isinstance(actual, dict) or not isinstance(binding, dict):
                raise ValueError('object required')
            if binding.get('path') != rel:
                errors.append(f'binding_path_mismatch:{name}')
            if binding.get('sha256') != hashlib.sha256(raw).hexdigest():
                errors.append(f'binding_bytes_mismatch:{name}')
            for field in fields:
                if not nonempty(actual.get(field)) or binding.get(field) != actual.get(field):
                    errors.append(f'binding_metadata_mismatch:{name}:{field}')
            loaded[name] = actual
        except (OSError, ValueError, UnicodeError, TypeError):
            errors.append(f'binding_unavailable:{name}')
    actual_map = loaded.get('phaseAMap')
    if not isinstance(phase_map, dict) or actual_map != phase_map:
        errors.append('phase_map_not_bound')
    items = actual_map.get('items') if isinstance(actual_map, dict) else None
    if not isinstance(items, list) or any(not isinstance(i, dict) or not nonempty(i.get('mappingId')) or not nonempty(i.get('knowledgeId')) or not isinstance(i.get('review'), dict) for i in items):
        return errors + ['phase_map_malformed']
    index = {i['mappingId']: i for i in items}
    if len(index) != len(items):
        errors.append('mapping_id_duplicate')
    questions, events = doc.get('questions'), doc.get('events')
    if not isinstance(questions, list) or not questions or not isinstance(events, list) or not events:
        return errors + ['collections_invalid']
    qids = set()
    for q in questions:
        if not isinstance(q, dict):
            errors.append('question_not_object'); continue
        qid = q.get('questionId')
        if not nonempty(qid):
            errors.append('question_id_invalid'); continue
        if qid in qids:
            errors.append(f'question_id_duplicate:{qid}')
        qids.add(qid)
        if q.get('synthetic') is not True or q.get('contentMode') != 'pointer_only' or q.get('deliveryStatus') != 'placeholder_not_for_delivery' or not nonempty(q.get('stemPlaceholder')):
            errors.append(f'question_schema_invalid:{qid}')
        if not all(k in q for k in ('linkedMappingId', 'knowledgeId', 'sourceRefs', 'contentVersion')) or q.get('contentVersion') != loaded.get('cDraft', {}).get('templateVersion'):
            errors.append(f'question_version_invalid:{qid}')
        mid, kid = q.get('linkedMappingId'), q.get('knowledgeId')
        if mid is None:
            if kid is not None or q.get('sourceRefs') != [] or not nonempty(q.get('unmappedReason')):
                errors.append(f'unmapped_inconsistent:{qid}')
            continue
        if not nonempty(mid) or mid not in index:
            errors.append(f'mapping_not_found:{qid}:{mid}'); continue
        item = index[mid]
        if kid != item.get('knowledgeId'):
            errors.append(f'knowledge_id_mismatch:{qid}')
        if q.get('mappingLocatorStatus') != item['review'].get('transcriptLocator') or not nonempty(q.get('mappingLocatorStatus')):
            errors.append(f'locator_status_mismatch:{qid}')
        refs = q.get('sourceRefs')
        expected = {'artifact': PHASE_A_REL, 'pointer': f'items[{mid}]', 'sha256': bindings.get('phaseAMap', {}).get('sha256'), 'support': 'pointer_only'}
        if refs != [expected]:
            errors.append(f'source_refs_invalid:{qid}')
    seen = {}
    for e in events:
        if not isinstance(e, dict):
            errors.append('event_not_object'); continue
        eid = e.get('eventId')
        if not nonempty(eid):
            errors.append('event_id_invalid'); continue
        if e.get('synthetic') is not True:
            errors.append(f'event_not_synthetic:{eid}')
        qid = e.get('questionId')
        if not nonempty(qid) or qid not in qids:
            errors.append(f'question_not_found:{eid}:{qid}')
        if not nonempty(e.get('sessionId')) or e.get('result') not in ('correct', 'incorrect') or ('note' in e and not isinstance(e['note'], str)):
            errors.append(f'event_schema_invalid:{eid}')
        if 'errorCode' not in e or (e.get('result') == 'correct' and e.get('errorCode') is not None) or (e.get('result') == 'incorrect' and (not isinstance(e.get('errorCode'), str) or e.get('errorCode') not in ERROR_LABELS)):
            errors.append(f'error_code_invalid:{eid}')
        try:
            timestamp(e.get('occurredAt'))
        except (ValueError, TypeError):
            errors.append(f'event_time_invalid:{eid}')
        payload = canonical(e)
        if eid in seen and seen[eid] != payload:
            errors.append(f'conflicting_duplicate:{eid}')
        seen[eid] = payload
    return errors


def evaluate(doc: dict, phase_map: dict) -> dict:
    errors = input_errors(doc, phase_map)
    try:
        c_draft, _ = load_c_draft()
        review_errors = c_review_errors(c_draft)
    except (OSError, ValueError, UnicodeError, TypeError):
        c_draft = {}
        review_errors = ["c_draft_review_invalid:unavailable"]
    allowed_binding_errors = ('binding_bytes_mismatch:cDraft', 'binding_path_mismatch:cDraft')
    if errors and (not review_errors or any(error not in allowed_binding_errors for error in errors)):
        return rejected(errors)
    binding_errors = errors.copy()
    errors = []
    doc = dict(doc, events=sorted(doc['events'], key=lambda e: timestamp(e['occurredAt'])))
    questions = doc.get("questions") or []
    events = doc.get("events") or []
    items = item_index(phase_map)
    qmap = {q.get("questionId"): q for q in questions}

    if doc.get("synthetic") is not True:
        errors.append("doc_not_synthetic")
    if not questions:
        errors.append("questions_empty")
    if not events:
        errors.append("events_empty")

    for q in questions:
        qid = q.get("questionId", "?")
        if q.get("synthetic") is not True:
            errors.append(f"question_not_synthetic:{qid}")
        mid = q.get("linkedMappingId")
        kid = q.get("knowledgeId")
        if mid is None:
            if kid is not None:
                errors.append(f"unmapped_inconsistent:{qid}")
            continue
        item = items.get(mid)
        if item is None:
            errors.append(f"mapping_not_found:{qid}:{mid}")
        elif item.get("knowledgeId") != kid:
            errors.append(f"knowledge_id_mismatch:{qid}")

    seen: dict[str, str] = {}
    unique: list[dict] = []
    duplicates: list[str] = []
    for idx, e in enumerate(events):
        eid = e.get("eventId")
        if not eid:
            errors.append(f"event_missing_id:{idx}")
            continue
        if e.get("synthetic") is not True:
            errors.append(f"event_not_synthetic:{eid}")
        qid = e.get("questionId")
        if qid not in qmap:
            errors.append(f"question_not_found:{eid}:{qid}")
        payload = canonical(e)
        if eid in seen:
            if payload != seen[eid]:
                errors.append(f"conflicting_duplicate:{eid}")
            else:
                duplicates.append(eid)
            continue
        seen[eid] = payload
        unique.append(e)

    unique.sort(key=lambda e: timestamp(e['occurredAt']))
    sequences: dict[str, list[dict]] = {qid: [] for qid in qmap}
    for e in unique:
        if e.get("questionId") in sequences:
            sequences[e["questionId"]].append(e)

    mastery_after: dict[str, bool] = {}
    aggregates = []
    for q in questions:
        qid = q.get("questionId")
        seq = sequences.get(qid, [])
        trailing = 0
        for e in seq:
            if e.get("result") == "correct":
                trailing += 1
            else:
                trailing = 0
            mastery_after[e.get("eventId")] = trailing >= 2
        mastered = trailing >= 2
        q_status = "blocked_missing_mapping"
        if q.get("knowledgeId") is not None:
            q_status = "blocked_unverified_source" if not locator_verified(q.get("mappingLocatorStatus")) else (
                "actionable" if any(e.get("result") == "incorrect" for e in seq) else "no_action_required"
            )
        aggregates.append({
            "questionId": qid,
            "linkedMappingId": q.get("linkedMappingId"),
            "knowledgeId": q.get("knowledgeId"),
            "mappingLocatorStatus": q.get("mappingLocatorStatus"),
            "attempts": len(seq),
            "incorrect": sum(1 for e in seq if e.get("result") == "incorrect"),
            "correct": sum(1 for e in seq if e.get("result") == "correct"),
            "consecutiveCorrect": trailing,
            "mastered": mastered,
            "feedbackStatus": ("actionable" if seq and seq[-1].get("result") == "incorrect" else "no_action_required" if mastered else "in_progress") if q_status in ("actionable", "no_action_required") else q_status,
        })

    feedback = []
    for e in unique:
        q = qmap.get(e.get("questionId"))
        eid = e.get("eventId")
        if q is None:
            continue
        kid = q.get("knowledgeId")
        mid = q.get("linkedMappingId")
        wrong = e.get("result") == "incorrect"
        gaps = []
        review_content = []
        if kid is None:
            status = "blocked_missing_mapping"
            gaps = [
                {"code": "no_phase_a_mapping", "text": "该合成题未关联阶段 A 知识点，无法建立题目→知识点链路。"},
                {"code": "no_source_material", "text": "无关联来源，未生成任何复习建议或事实性内容。"},
            ]
            material_ref = None
            suggestion = None
        elif not locator_verified(q.get("mappingLocatorStatus")):
            status = "blocked_unverified_source"
            gaps = [{
                "code": "phase_a_locator_unverified",
                "text": "阶段 A 将该条标记为 unverified_locator：偏移窗口未通过精确复核，需人工重新定位后才可复习。",
            }]
            material_ref = f"{PHASE_A_REL}#items[{mid}]"
            suggestion = None
        else:
            status = "actionable" if wrong else ("no_action_required" if mastery_after.get(eid, False) else "in_progress")
            material_ref = f"{PHASE_A_REL}#items[{mid}]"
            if wrong:
                item = items[mid]
                tr = item.get("transcript") or {}
                review_content = [
                    {
                        "itemId": f"rv-{eid}-1",
                        "text": f"回到阶段 A 映射条目 {mid} 的已核验逐字稿窗口（{tr.get('start')}–{tr.get('end')}）回读原文后再复习。",
                        "support": "pointer_only",
                        "sourceRef": {
                            "artifact": PHASE_A_REL,
                            "pointer": f"items[{mid}].transcript",
                            "sha256": doc["contentBindings"]["phaseAMap"]["sha256"],
                            "support": "pointer_only",
                        },
                    },
                    {
                        "itemId": f"rv-{eid}-2",
                        "text": f"按 C 阶段模板 {q.get('contentVersion')} 的 explanation/commonMistake 结构重组复习；该模板已绑定有效审校内容摘要。",
                        "support": "pointer_only",
                        "sourceRef": {
                            "artifact": C_DRAFT_REL,
                            "pointer": "templateVersion",
                            "sha256": doc["contentBindings"]["cDraft"]["sha256"],
                            "support": "pointer_only",
                        },
                    },
                ]
                suggestion = "先回读已核验原文，再按模板整理错因；复习后按 2 连对复测。仅为结构建议，不含医学结论。"
            elif mastery_after.get(eid, False):
                suggestion = "本事件后已连续答对至少 2 次，当前达到掌握标准；继续保持。"
            else:
                suggestion = "本事件后尚未掌握；继续练习，错答会重置连续计数。"

        if review_errors and kid is not None and locator_verified(q.get("mappingLocatorStatus")):
            status = "blocked_c_draft_review"
            review_content = []
            material_ref = f"{PHASE_A_REL}#items[{mid}]" if mid is not None else None
            gaps.append({"code": "c_draft_review_invalid", "text": "C 内容未满足发布、医学审校人和审校内容哈希要求，已阻断 C 模板复习内容。"})
            suggestion = None

        error_cause = None
        if wrong:
            code = e.get("errorCode")
            error_cause = {
                "code": code,
                "label": ERROR_LABELS.get(code, "未登记的合成错因代码"),
                "basis": "来自合成事件的 errorCode 字段，未由模型推断",
                "synthetic": True,
            }

        feedback.append({
            "eventId": eid,
            "questionId": q.get("questionId"),
            "knowledgeId": kid,
            "result": e.get("result"),
            "occurredAt": e.get("occurredAt"),
            "masteryAfterEvent": mastery_after.get(eid, False),
            "feedbackStatus": status,
            "trace": {
                "event": eid,
                "question": q.get("questionId"),
                "knowledge": kid,
                "mapping": mid,
                "source": material_ref,
            },
            "errorCause": error_cause,
            "reviewContent": review_content,
            "suggestion": suggestion,
            "retestConditions": ({"status": "mastered", "minNewAttempts": 0, "requireConsecutiveCorrect": 2, "note": "本事件后已连续答对至少 2 次。"} if mastery_after.get(eid, False) and kid is not None and locator_verified(q.get("mappingLocatorStatus")) else ({"status": "in_progress", "minNewAttempts": 1, "requireConsecutiveCorrect": 2, "note": "本事件后尚未掌握；继续练习，错答会重置连续计数。"} if status == "in_progress" else retest_for(status))),
            "gaps": gaps,
        })

    for f in feedback:
        if f["knowledgeId"] is None:
            if f["feedbackStatus"] != "blocked_missing_mapping":
                errors.append(f"unmapped_not_blocked:{f['eventId']}")
            if f["reviewContent"]:
                errors.append(f"unmapped_review_content:{f['eventId']}")
        elif not locator_verified(qmap[f["questionId"]].get("mappingLocatorStatus")):
            if f["feedbackStatus"] != "blocked_unverified_source":
                errors.append(f"unverified_not_blocked:{f['eventId']}")
            if f["reviewContent"]:
                errors.append(f"unverified_source_advice:{f['eventId']}")
        elif f["feedbackStatus"] == "blocked_c_draft_review":
            if f["reviewContent"] or f["suggestion"] is not None:
                errors.append(f"invalid_c_review_advice:{f['eventId']}")
        elif f["result"] == "incorrect" and not f["reviewContent"]:
            errors.append(f"missing_review_content:{f['eventId']}")

    knowledge_aggs = []
    for q in questions:
        if q.get("knowledgeId") is None:
            continue
        seq = sequences.get(q.get("questionId"), [])
        knowledge_aggs.append({
            "knowledgeId": q.get("knowledgeId"),
            "mappingId": q.get("linkedMappingId"),
            "mappingLocatorStatus": q.get("mappingLocatorStatus"),
            "questionIds": [q.get("questionId")],
            "attempts": len(seq),
            "incorrect": sum(1 for e in seq if e.get("result") == "incorrect"),
            "mastered": any(a["questionId"] == q.get("questionId") and a["mastered"] for a in aggregates),
        })

    summary = {
        "receivedEvents": len(events),
        "uniqueEvents": len(unique),
        "feedbackEntries": len(feedback),
        "actionable": sum(1 for f in feedback if f["feedbackStatus"] == "actionable"),
        "noActionRequired": sum(1 for f in feedback if f["feedbackStatus"] == "no_action_required"),
        "blocked": sum(1 for f in feedback if f["feedbackStatus"].startswith("blocked")),
        "masteredQuestions": sum(1 for a in aggregates if a["mastered"]),
        "unmappedQuestions": sum(1 for q in questions if q.get("knowledgeId") is None),
        "allSynthetic": all(q.get("synthetic") is True for q in questions) and all(e.get("synthetic") is True for e in events),
        "allTraceable": all(
            f["trace"]["event"] and f["trace"]["question"]
            and (f["trace"]["knowledge"] is not None or any(g["code"] == "no_phase_a_mapping" for g in f["gaps"]))
            and (f["trace"]["source"] is not None or any(g["code"] == "no_source_material" for g in f["gaps"]))
            and bool(f["retestConditions"]["status"])
            for f in feedback
        ),
    }

    return {
        "errors": errors + binding_errors,
        "cDraftReview": {"status": "blocked" if review_errors else "verified", "errors": review_errors},
        "dedupe": {
            "policy": DEDUPE_POLICY,
            "receivedEvents": len(events),
            "uniqueEvents": len(unique),
            "duplicateEventIds": sorted(set(duplicates)),
            "droppedEntries": len(duplicates),
        },
        "questionAggregates": aggregates,
        "knowledgeAggregates": knowledge_aggs,
        "feedback": feedback,
        "summary": summary,
    }


# ---------- 校验 ----------

def row(check_id: str, rule: str, expected, actual, detail: list[str]) -> dict:
    return {
        "checkId": check_id,
        "rule": rule,
        "expected": expected,
        "actual": actual,
        "passed": actual == expected,
        "detail": detail,
    }


def validate() -> None:
    events_doc = load_json(PILOT / EVENTS_NAME)
    phase_map, map_sha = load_phase_map()
    c_draft, c_sha = load_c_draft()

    result = evaluate(events_doc, phase_map)
    derived = {k: result[k] for k in ("dedupe", "questionAggregates", "knowledgeAggregates", "feedback", "summary")}
    first_hash = hashlib.sha256(canonical(derived).encode("utf-8")).hexdigest()
    second = evaluate(copy.deepcopy(events_doc), phase_map)
    second_hash = hashlib.sha256(canonical({k: second[k] for k in derived}).encode("utf-8")).hexdigest()

    agg = {a["questionId"]: a for a in result["questionAggregates"]}
    fb = {f["eventId"]: f for f in result["feedback"]}
    dq1_seq = [e for e in events_doc["events"] if e.get("questionId") == "dq-001"]
    prefix: list[bool] = []
    trailing = 0
    for e in dq1_seq:
        trailing = trailing + 1 if e.get("result") == "correct" else 0
        prefix.append(trailing >= 2)

    unmapped_fb = [f for f in result["feedback"] if f["knowledgeId"] is None]
    unverified_fb = [f for f in result["feedback"] if f["knowledgeId"] is not None and f["feedbackStatus"] == "blocked_unverified_source"]

    positive = [
        row("D-P1", "全部题目与事件均声明 synthetic，文档级声明完整", "pass",
            "pass" if events_doc.get("synthetic") is True and result["summary"]["allSynthetic"]
            and bool(events_doc.get("syntheticNotice")) else "fail", []),
        row("D-P2", "事件→题目→阶段 A knowledgeId 引用一致，未映射题显式标记", "pass",
            "pass" if not result["errors"] else "fail", result["errors"]),
        row("D-P3", "重复事件去重、按题计数语义正确", "pass",
            "pass" if result["dedupe"]["receivedEvents"] == 7 and result["dedupe"]["uniqueEvents"] == 6
            and result["dedupe"]["duplicateEventIds"] == ["evt-001"]
            and agg["dq-001"]["attempts"] == 4 and agg["dq-001"]["incorrect"] == 2
            and agg["dq-001"]["correct"] == 2 else "fail",
            [f'received={result["dedupe"]["receivedEvents"]}',
             f'unique={result["dedupe"]["uniqueEvents"]}',
             f'dup={result["dedupe"]["duplicateEventIds"]}',
             f'dq-001 attempts={agg["dq-001"]["attempts"]}']),
        row("D-P4", "掌握状态按 2 连对判定，首答对不立即掌握", "pass",
            "pass" if agg["dq-001"]["mastered"] is True and agg["dq-002"]["mastered"] is False
            and agg["dq-003"]["mastered"] is False and prefix[3] is False and prefix[4] is True else "fail",
            [f'dq-001={agg["dq-001"]["mastered"]}', f'dq-002={agg["dq-002"]["mastered"]}',
             f'dq-003={agg["dq-003"]["mastered"]}', f'prefix={prefix}']),
        row("D-P5", "无来源/未核验映射只给缺口且不生成复习建议", "pass",
            "pass" if len(unmapped_fb) == 1 and unmapped_fb[0]["feedbackStatus"] == "blocked_missing_mapping"
            and not unmapped_fb[0]["reviewContent"] and unmapped_fb[0]["suggestion"] is None
            and {g["code"] for g in unmapped_fb[0]["gaps"]} == {"no_phase_a_mapping", "no_source_material"}
            and len(unverified_fb) == 1 and not unverified_fb[0]["reviewContent"]
            and unverified_fb[0]["feedbackStatus"] == "blocked_unverified_source" else "fail",
            [f'unmapped={len(unmapped_fb)}', f'unverified={len(unverified_fb)}']),
        row("D-P6", "相同输入重复派生得到完全一致的结果", "pass",
            "pass" if first_hash == second_hash else "fail", [first_hash[:16], second_hash[:16]]),
    ]

    negatives = []
    n1 = copy.deepcopy(events_doc)
    n1["events"][2]["result"] = "correct"
    negatives.append(("D-N1", "同一 eventId 重复投递但内容冲突", "rejected", "conflicting_duplicate:evt-001", n1))
    n2 = copy.deepcopy(events_doc)
    n2["events"][5]["questionId"] = "dq-999"
    negatives.append(("D-N2", "事件引用不存在的题目", "rejected", "question_not_found:evt-005:dq-999", n2))
    n3 = copy.deepcopy(events_doc)
    n3["questions"][1]["linkedMappingId"] = "c99-k99"
    negatives.append(("D-N3", "题目关联阶段 A 中不存在的映射", "rejected", "mapping_not_found:dq-002:c99-k99", n3))
    n4 = copy.deepcopy(events_doc)
    n4["events"][6]["synthetic"] = False
    negatives.append(("D-N4", "事件未声明 synthetic", "rejected", "event_not_synthetic:evt-006", n4))

    negative_rows = []
    for cid, mutation, expected, expected_error, case in negatives:
        outcome = evaluate(case, phase_map)
        actual = "rejected" if outcome["errors"] else "pass"
        negative_rows.append({
            "caseId": cid,
            "mutation": mutation,
            "expected": expected,
            "actual": actual,
            "passed": actual == expected and expected_error in outcome["errors"],
            "errors": outcome["errors"],
        })

    inputs = [
        {"path": EVENTS_NAME, "sha256": sha256_file(PILOT / EVENTS_NAME)},
        {"path": PHASE_A_REL, "sha256": map_sha},
        {"path": C_DRAFT_REL, "sha256": c_sha},
        {"path": "bcd-local-pilot/scripts/d_feedback_loop.py", "sha256": sha256_file(Path(__file__))},
    ]

    all_passed = all(r["passed"] for r in positive) and all(r["passed"] for r in negative_rows)
    report = {
        "schemaVersion": "1.0",
        "phase": "D",
        "synthetic": True,
        "asOf": events_doc.get("frozenAt"),
        "notice": "本文件全部来自合成事件；只演示事件→题目→知识点→来源→建议的链结构与结构校验，不代表真实学习效果、模型能力或医学正确性。",
        "contentBindings": events_doc.get("contentBindings"),
        "dedupe": result["dedupe"],
        "questionAggregates": result["questionAggregates"],
        "knowledgeAggregates": result["knowledgeAggregates"],
        "feedback": result["feedback"],
        "summary": result["summary"],
        "qa": {
            "inputs": inputs,
            "positiveChecks": positive,
            "negativeCases": negative_rows,
            "determinism": {
                "runs": 2,
                "payloadSha256": first_hash,
                "identical": first_hash == second_hash,
            },
            "summary": {
                "positivePassed": sum(1 for r in positive if r["passed"]),
                "positiveTotal": len(positive),
                "negativeAsExpected": sum(1 for r in negative_rows if r["passed"]),
                "negativeTotal": len(negative_rows),
                "allPassed": all_passed,
            },
        },
        "limits": [
            "全部题目、事件与时间为人工合成；不对应任何真实学习者或真实学习记录，不构成学习效果证据。",
            "题目为 pointer_only 占位题干，不复述医学内容；未调用任何模型，不能作为模型质量或教学能力证据。",
            "阶段 A 的教材核验与医学审校均为 0；本闭环只验证结构可追溯，不验证医学正确性。",
            "c01-k03 的定位仍为 unverified_locator，c01-k01 虽定位通过但医学事实未经独立复核；相关反馈只到流程层。",
            "无来源映射（dq-003）只输出缺口，不生成复习建议。",
        ],
    }
    out = PILOT / FEEDBACK_NAME
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "allPassed": all_passed,
        "positive": f'{report["qa"]["summary"]["positivePassed"]}/{len(positive)}',
        "negative": f'{report["qa"]["summary"]["negativeAsExpected"]}/{len(negative_rows)}',
        "deterministic": first_hash == second_hash,
        "output": str(out),
    }, ensure_ascii=False, indent=2))
    if not all_passed:
        sys.exit(1)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "validate"
    if cmd == "build":
        build()
    elif cmd == "validate":
        validate()
    else:
        sys.exit(f"未知命令：{cmd}（可用 build / validate）")
