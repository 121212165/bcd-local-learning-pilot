# -*- coding: utf-8 -*-
"""E→C 适配器：只把 E 阶段的人工合成 ready 条目适配为合法 C sample。

约束：
- 只接受 processingState=ready、synthetic=true、provenance.originKind=synthetic_fixture 的条目；
  其它条目登记为 skipped，绝不进入 C 的 sourceDocs。
- 文本来源优先级：converted_text 工件 → local_text/exam_material 的相对路径；都不行则 missing_source。
- 不联网、不调用模型、不读取真实材料；文本原样保留，不做 strip 或改写。

命令：
  python -B scripts/ec_adapter.py build --import-run <import-run.json> --out <C-sample-input.generated.json> [--root-dir <E 输入根目录>] [--now <ISO 时间>]
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PILOT = Path(__file__).resolve().parents[1]
TZ = timezone(timedelta(hours=8))
INPUT_CONTRACT_PATH = PILOT / "input-pilot" / "scripts" / "input_contract.py"
C_SCHEMA_PATH = PILOT / "C-input-schema.json"
DEFAULT_OFFSET_ENCODING = "UTF-16 code units, zero-based, start inclusive, end exclusive"

TARGET_TYPE = "knowledge_explanation+common_mistake+single_choice"
REQUIRED_DRAFT_FIELDS = ["knowledgePoint", "explanation", "commonMistake", "mcq", "review"]
SYNTHETIC_NOTICE = "本样例由 E 阶段合成条目适配，仅供结构演示，不是课程原话或医学事实。"
CITATION_POLICY = "仅合成结构演示，不构成医学事实，不进入真实学习记录。"

_INPUT_CONTRACT = None


class AdapterError(Exception):
    """不可继续的适配失败；reason 为稳定原因码。"""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


def _input_contract():
    global _INPUT_CONTRACT
    if _INPUT_CONTRACT is None:
        spec = importlib.util.spec_from_file_location("ec_input_contract", INPUT_CONTRACT_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _INPUT_CONTRACT = module
    return _INPUT_CONTRACT


def _offset_encoding():
    try:
        schema = json.loads(C_SCHEMA_PATH.read_text(encoding="utf-8"))
        return schema["properties"]["sourceDocs"]["items"]["properties"]["offsetEncoding"]["const"]
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_OFFSET_ENCODING


def _sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sample_id(pairs):
    joined = "".join(item_id + "|" + digest for item_id, digest in pairs)
    return "ec-" + hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def _converted_text_artifact(item):
    for artifact in item.get("derivedArtifacts") or []:
        if isinstance(artifact, dict) and artifact.get("kind") == "converted_text":
            return artifact
    return None


def _read_artifact_text(artifact, out_root):
    relative = artifact.get("relativePath")
    if not isinstance(relative, str) or not relative.strip():
        return None
    try:
        candidate = (out_root / relative).resolve()
        candidate.relative_to(out_root)
    except (OSError, ValueError, RuntimeError):
        raise AdapterError("artifact_path_escape")
    if not candidate.is_file():
        return None
    try:
        data = candidate.read_bytes()
    except OSError:
        return None
    _, text = _input_contract().detect_text(data)
    return text


def _read_local_text(item, root_dir):
    locator = item.get("sourceLocator")
    if not isinstance(locator, str) or not locator.strip():
        return None
    if locator.startswith(("withheld:", "redacted:", "url:")):
        return None
    if root_dir is None:
        return None
    contract = _input_contract()
    path, error = contract.resolve_within_root(root_dir, locator)
    if error or path is None or not path.is_file():
        return None
    try:
        data = path.read_bytes()
    except OSError:
        return None
    _, text = contract.detect_text(data)
    return text


def _acquire_text(item, out_root, root_dir):
    artifact = _converted_text_artifact(item)
    if artifact is not None:
        return _read_artifact_text(artifact, out_root)
    if item.get("sourceType") not in ("local_text", "exam_material"):
        return None
    return _read_local_text(item, root_dir)


def _skip(skipped, item_id, reason):
    skipped.append({"itemId": item_id if isinstance(item_id, str) else "", "reason": reason})


def build_sample(run, out_dir, root_dir=None, now=None):
    """把 import-run 中可接受的合成条目转换为 C sample。

    成功返回 (sample, report)；没有任何可接受条目时返回 (None, report)。
    工件路径越界等致命问题抛出 AdapterError。
    """
    if not isinstance(run, dict) or not isinstance(run.get("items"), list):
        raise AdapterError("invalid_import_run")
    out_root = Path(out_dir).resolve()
    accepted, skipped = [], []
    for item in run["items"]:
        if not isinstance(item, dict):
            _skip(skipped, "", "not_ready")
            continue
        item_id = item.get("itemId")
        provenance = item.get("provenance") if isinstance(item.get("provenance"), dict) else {}
        if item.get("synthetic") is not True or provenance.get("originKind") != "synthetic_fixture":
            _skip(skipped, item_id, "real_input_not_permitted")
            continue
        if item.get("processingState") != "ready" or not isinstance(item_id, str) or not item_id:
            _skip(skipped, item_id, "not_ready")
            continue
        text = _acquire_text(item, out_root, root_dir)
        if not isinstance(text, str) or not text.strip():
            _skip(skipped, item_id, "missing_source")
            continue
        accepted.append((item_id, text))

    if not accepted:
        return None, {"accepted": 0, "skipped": skipped, "sampleId": None}

    accepted.sort(key=lambda pair: pair[0])
    docs = []
    for item_id, text in accepted:
        docs.append({
            "sourceId": "e-" + item_id,
            "docType": "synthetic_segment",
            "synthetic": True,
            "text": text,
            "sha256": _sha256_text(text),
            "offsetEncoding": _offset_encoding(),
            "allowedRefRange": {"start": 0, "end": _input_contract().u16_len(text)},
        })

    sample_id = _sample_id([(doc["sourceId"][2:], doc["sha256"]) for doc in docs])
    created_at = run.get("generatedAt")
    if not isinstance(created_at, str) or not created_at.strip():
        created_at = now if isinstance(now, str) and now.strip() else now_iso()
    sample = {
        "schemaVersion": "1.0",
        "schemaRef": "C-input-schema.json",
        "sampleId": sample_id,
        "synthetic": True,
        "syntheticNotice": SYNTHETIC_NOTICE,
        "createdAt": created_at,
        "sourceDocs": docs,
        "request": {
            "targetType": TARGET_TYPE,
            "requiredDraftFields": list(REQUIRED_DRAFT_FIELDS),
            "maxClaims": 6,
            "outputLanguage": "zh-CN",
        },
        "citationPolicy": CITATION_POLICY,
    }
    return sample, {"accepted": len(docs), "skipped": skipped, "sampleId": sample_id}


def main(argv=None):
    parser = argparse.ArgumentParser(description="E→C 适配器（仅合成来源）")
    sub = parser.add_subparsers(dest="command")
    build = sub.add_parser("build", help="从 import-run.json 生成 C sample")
    build.add_argument("--import-run", required=True)
    build.add_argument("--out", required=True)
    build.add_argument("--root-dir")
    build.add_argument("--now")
    args = parser.parse_args(argv)
    if args.command != "build":
        parser.print_help()
        return 2

    run_path = Path(args.import_run).resolve()
    try:
        run = json.loads(run_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": "unreadable_import_run", "detail": type(exc).__name__},
                         ensure_ascii=False))
        return 1
    try:
        sample, report = build_sample(run, run_path.parent, args.root_dir, args.now)
    except AdapterError as exc:
        print(json.dumps({"error": exc.reason, "accepted": 0, "skipped": []}, ensure_ascii=False))
        return 1
    if sample is None:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2

    out_path = Path(args.out).resolve()
    try:
        out_path.relative_to(run_path.parent)
    except ValueError:
        print(json.dumps({"error": "output_path_escape"}, ensure_ascii=False))
        return 1
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(sample, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"accepted": report["accepted"], "skipped": report["skipped"],
                      "sampleId": sample["sampleId"], "out": str(out_path)},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
