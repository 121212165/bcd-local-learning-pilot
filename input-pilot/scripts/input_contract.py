# -*- coding: utf-8 -*-
"""E 阶段：输入契约校验与本地元数据导入（仅合成样例）。

范围与硬约束：
- 只处理 build-fixtures 生成的人工合成 fixture；真实用户资料默认拒绝。
- 不访问网络、不播放/解码音频、不做 OCR、不调用外部模型、不转写。
- 原件只读；派生文件只写入 out_dir/artifacts；日志不记录 URL scheme/query、令牌或正文。

命令：
  build-fixtures   生成确定性合成 fixture 与 MANIFEST
  import           按请求文件导入并写出 import-run.json / registry.json / run.log
  validate         校验最近一次 import-run.json
  acceptance       全流程验收并写出 E-input-acceptance-report.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

BASE = Path(__file__).resolve().parents[1]
CONTRACT_DIR = BASE / "contract"
TZ = timezone(timedelta(hours=8))
MAX_BYTES = 64 * 1024 * 1024

SOURCE_TYPES = ("web_url", "local_audio", "local_text", "platform_text_export", "exam_material")
STATES = ("queued", "inspected", "ready", "blocked", "failed", "needs_user_action", "retry")
PERMISSION_STATUSES = (
    "not_applicable", "public_metadata_only", "requires_login",
    "no_permission", "expired_link", "unsupported_site", "unknown", "authorized",
)
PRIVACY_LEVELS = ("public", "internal", "sensitive", "restricted")
ORIGIN_KINDS = ("synthetic_fixture", "declared_url", "user_import")
CONTENT_AVAILABILITY = ("not_obtained", "url_only", "metadata_only", "text_available")
OBTAINED_KINDS = ("metadata", "audio", "transcript", "text", "page_image", "structured_question_bank")
URL_DECLARED_STATES = (
    "public_metadata_readable", "requires_login", "no_permission",
    "expired_link", "unsupported_site", "unknown",
)

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"

EXT_MAP = {
    ".wav": ("audio/wav", "wav"),
    ".mp3": ("audio/mpeg", "mp3"),
    ".m4a": ("audio/mp4", "mp4"),
    ".pdf": ("application/pdf", "pdf"),
    ".png": ("image/png", "png"),
    ".jpg": ("image/jpeg", "jpeg"),
    ".jpeg": ("image/jpeg", "jpeg"),
    ".docx": (DOCX, "ooxml"),
    ".xlsx": (XLSX, "ooxml"),
    ".pptx": (PPTX, "ooxml"),
    ".doc": ("application/msword", "ole"),
    ".xls": ("application/vnd.ms-excel", "ole"),
    ".ppt": ("application/vnd.ms-powerpoint", "ole"),
    ".7z": ("application/x-7z-compressed", "7z"),
    ".zip": ("application/zip", "ooxml"),
    ".txt": ("text/plain", "text"),
    ".md": ("text/plain", "text"),
    ".json": ("application/json", "json"),
}
BINARY_FAMILIES = {"wav", "mp3", "mp4", "pdf", "png", "jpeg", "ooxml", "ole", "7z"}

# declared URL state -> (processingState, permissionStatus, errorCode or None)
URL_STATE_MAP = {
    "public_metadata_readable": ("inspected", "public_metadata_only", None),
    "requires_login": ("needs_user_action", "requires_login", "requires_login"),
    "no_permission": ("blocked", "no_permission", "no_permission"),
    "expired_link": ("needs_user_action", "expired_link", "expired_link"),
    "unsupported_site": ("blocked", "unsupported_site", "unsupported_site"),
    "unknown": ("needs_user_action", "unknown", None),
}
URL_REASONS = {
    "public_metadata_readable": "链接格式有效；未发起请求，仅记录公开元数据状态。",
    "requires_login": "需要登录才能访问；本阶段不做网络尝试。",
    "no_permission": "声明为无权限；本阶段不做网络尝试。",
    "expired_link": "声明为已过期；本阶段不做网络尝试。",
    "unsupported_site": "声明为站点不支持；本阶段不做网络尝试。",
    "unknown": "未声明访问状态；无法联网探测，需用户确认或提供导出文件。",
}

_SECRET_PATTERNS = ("https://", "http://", "Bearer ", "Signature=", "X-Amz-", "token=")
_MATRIX_CACHE = None
_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:\d{2})$")

RUN_SCHEMA = {
    "type": "object",
    "required": ["schemaVersion", "stagePolicy", "generatedAt", "synthetic", "items", "summary"],
    "properties": {
        "schemaVersion": {"const": "1.0"},
        "stagePolicy": {"enum": ["synthetic_only", "user_authorized"]},
        "generatedAt": {"type": "string", "minLength": 20},
        "synthetic": {"type": "boolean"},
        "items": {"type": "array"},
        "summary": {"type": "object"},
    },
    "additionalProperties": False,
}


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_file_bytes(path: Path) -> bytes:
    """整文件读取入口；测试通过替换它来模拟可重试 I/O 错误。"""
    return Path(path).read_bytes()


def read_prefix(path: Path, size: int = 16) -> bytes:
    with open(path, "rb") as handle:
        return handle.read(size)


def u16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


# --------------------------------------------------------------------------- legacy doc (OLE) conversion

CFB_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")
SOFFICE_CANDIDATES = (
    r"C:\Program Files\LibreOffice\program\soffice.com",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.com",
    "/usr/bin/soffice",
    "/usr/local/bin/soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
)
CONVERSION_TIMEOUT_SECONDS = 180.0
_SOFFICE_VERSION_CACHE = {}
_SOFFICE_PROFILE = None


def _soffice_profile() -> Path:
    """进程级临时 LibreOffice 配置目录：避免污染输出目录，也避免并发进程互相锁配置。"""
    global _SOFFICE_PROFILE
    if _SOFFICE_PROFILE is None:
        _SOFFICE_PROFILE = tempfile.mkdtemp(prefix="bcd-lo-profile-")
    return Path(_SOFFICE_PROFILE)


def find_soffice():
    """查找本机已安装的离线转换器；只检测存在性，不安装、不联网。"""
    override = os.environ.get("BCD_SOFFICE")
    candidates = [override] if override else []
    candidates.extend(SOFFICE_CANDIDATES)
    for name in ("soffice.com", "soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(Path(candidate))
    return None


def soffice_version(soffice_path):
    """读取转换器版本；失败返回 None，不影响转换是否执行的判断。"""
    cached = _SOFFICE_VERSION_CACHE.get(soffice_path, "__missing__")
    if cached != "__missing__":
        return cached
    version = None
    try:
        completed = subprocess.run([soffice_path, "--version"], capture_output=True,
                                   text=True, timeout=20)
        text = (completed.stdout or "") + (completed.stderr or "")
        match = re.search(r"LibreOffice\s+([0-9][0-9A-Za-z.\-]*)", text)
        if match:
            version = match.group(1)
    except (OSError, subprocess.SubprocessError):
        version = None
    if version:  # 只缓存成功结果，避免一次超时把版本永久记为 None
        _SOFFICE_VERSION_CACHE[soffice_path] = version
    return version


def ole_header_ok(prefix: bytes) -> bool:
    """校验 OLE 复合文档头（不只依赖扩展名或 8 字节魔数）。"""
    if len(prefix) < 512 or prefix[:8] != CFB_MAGIC:
        return False
    byte_order = int.from_bytes(prefix[28:30], "little")
    sector_shift = int.from_bytes(prefix[30:32], "little")
    mini_sector_shift = int.from_bytes(prefix[32:34], "little")
    return byte_order == 0xFFFE and sector_shift in (9, 12) and mini_sector_shift == 6


def convert_word_doc(source_copy, work_dir, soffice_path, timeout=None):
    """在隔离目录内用本机 LibreOffice 把 .doc 转成 UTF-8 文本。

    只写 work_dir，不触碰原件；返回结构化结果（不含正文）。
    """
    work = Path(work_dir)
    limit = float(os.environ.get("BCD_CONVERSION_TIMEOUT", timeout or CONVERSION_TIMEOUT_SECONDS))
    command = [
        soffice_path, "--headless", "--norestore", "--invisible", "--nodefault",
        "--nolockcheck", "--nofirststartwizard",
        "-env:UserInstallation=" + _soffice_profile().resolve().as_uri(),
        "--convert-to", "txt:Text (encoded):UTF8",
        "--outdir", str(work), str(source_copy),
    ]
    result = {
        "status": "failed", "exitCode": None, "durationMs": 0, "outputBytes": 0,
        "outputSha256": None, "outputPath": None, "stdoutTail": "", "stderrTail": "",
        "converterName": "LibreOffice", "converterVersion": soffice_version(soffice_path),
        "command": command,
    }
    started = time.monotonic()
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=limit)
    except subprocess.TimeoutExpired:
        result["status"] = "timeout"
        result["durationMs"] = int((time.monotonic() - started) * 1000)
        return result
    except OSError as exc:
        result["stderrTail"] = type(exc).__name__
        result["durationMs"] = int((time.monotonic() - started) * 1000)
        return result

    result["exitCode"] = completed.returncode
    result["durationMs"] = int((time.monotonic() - started) * 1000)
    result["stdoutTail"] = (completed.stdout or "")[-800:]
    result["stderrTail"] = (completed.stderr or "")[-800:]
    expected = work / (Path(source_copy).stem + ".txt")
    if completed.returncode != 0:
        return result
    if not expected.is_file():
        return result
    size = expected.stat().st_size
    result["outputBytes"] = size
    if size == 0:
        result["status"] = "empty_output"
        return result
    result["status"] = "ok"
    result["outputPath"] = str(expected)
    result["outputSha256"] = sha256_file(expected)
    return result


# --------------------------------------------------------------------------- schema

def _same(left, right) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    return left == right


def _type_ok(value, name: str) -> bool:
    checkers = {
        "object": lambda x: isinstance(x, dict),
        "array": lambda x: isinstance(x, list),
        "string": lambda x: isinstance(x, str),
        "integer": lambda x: type(x) is int,
        "number": lambda x: type(x) in (int, float),
        "boolean": lambda x: type(x) is bool,
        "null": lambda x: x is None,
    }
    return name in checkers and checkers[name](value)


def schema_errors(value, schema, path: str = "$") -> list:
    errors = []
    allowed = schema.get("type")
    if allowed is not None:
        allowed = allowed if isinstance(allowed, list) else [allowed]
        if not any(_type_ok(value, name) for name in allowed):
            return ["schema_type:" + path]
        if value is None and "null" in allowed:
            return []
    if "const" in schema and not _same(value, schema["const"]):
        errors.append("schema_const:" + path)
    if "enum" in schema and not any(_same(value, item) for item in schema["enum"]):
        errors.append("schema_enum:" + path)
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append("schema_pattern:" + path)
        if "minLength" in schema and (len(value) < schema["minLength"] or not value.strip()):
            errors.append("schema_minLength:" + path)
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append("schema_maxLength:" + path)
        if _DATETIME_RE.match(value):
            try:
                datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                errors.append("schema_invalid_datetime:" + path)
    if type(value) in (int, float):
        for keyword, invalid in (("minimum", lambda a, b: a < b), ("maximum", lambda a, b: a > b)):
            if keyword in schema and invalid(value, schema[keyword]):
                errors.append("schema_" + keyword + ":" + path)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        errors += ["schema_required:" + path + "." + key for key in schema.get("required", []) if key not in value]
        for key, item in value.items():
            if key in props:
                errors += schema_errors(item, props[key], path + "." + key)
            elif schema.get("additionalProperties") is False:
                errors.append("schema_additional_properties:" + path + "." + key)
    if isinstance(value, list):
        for keyword, invalid in (("minItems", lambda a, b: a < b), ("maxItems", lambda a, b: a > b)):
            if keyword in schema and invalid(len(value), schema[keyword]):
                errors.append("schema_" + keyword + ":" + path)
        for index, item in enumerate(value):
            if "items" in schema:
                errors += schema_errors(item, schema["items"], path + "[" + str(index) + "]")
    return errors


def load_schema() -> dict:
    return json.loads((CONTRACT_DIR / "input-item.schema.json").read_text(encoding="utf-8"))


def load_capability_matrix() -> dict:
    global _MATRIX_CACHE
    if _MATRIX_CACHE is None:
        _MATRIX_CACHE = json.loads((CONTRACT_DIR / "capability-matrix.json").read_text(encoding="utf-8"))
    return _MATRIX_CACHE


def resolve_capability(source_type: str, media_type: str) -> dict:
    rows = load_capability_matrix()["rows"]

    def find(st, mt):
        for row in rows:
            if row["sourceType"] == st and row["mediaType"] == mt:
                return row
        return None

    row = (find(source_type, media_type) or find(source_type, "*")
           or find("*", media_type) or find("*", "*"))
    keys = ("designSupport", "syntheticVerified", "realSourceVerified", "scope", "limitations")
    return {key: row[key] for key in keys}


# --------------------------------------------------------------------------- detection

def ext_info(suffix: str):
    return EXT_MAP.get(suffix.lower(), ("unknown", "unknown"))


def sniff_family(data: bytes) -> str:
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data[:3] == b"ID3":
        return "mp3"
    if len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0:
        return "mp3"
    if len(data) >= 8 and data[4:8] == b"ftyp":
        return "mp4"
    if data[:4] == b"%PDF":
        return "pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:4] == b"PK\x03\x04":
        return "ooxml"
    if data[:8] == bytes.fromhex("d0cf11e0a1b11ae1"):
        return "ole"
    if data[:6] == b"7z\xbc\xaf\x27\x1c":
        return "7z"
    return "unknown"


def parse_wav_metadata(data: bytes):
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    pos, fmt, data_size = 12, None, None
    while pos + 8 <= len(data):
        chunk_id = data[pos:pos + 4]
        size = int.from_bytes(data[pos + 4:pos + 8], "little")
        body = pos + 8
        if chunk_id == b"fmt " and body + 16 <= len(data):
            fmt = {
                "audioFormat": int.from_bytes(data[body:body + 2], "little"),
                "channels": int.from_bytes(data[body + 2:body + 4], "little"),
                "sampleRate": int.from_bytes(data[body + 4:body + 8], "little"),
                "byteRate": int.from_bytes(data[body + 8:body + 12], "little"),
                "blockAlign": int.from_bytes(data[body + 12:body + 14], "little"),
                "bitsPerSample": int.from_bytes(data[body + 14:body + 16], "little"),
            }
        elif chunk_id == b"data":
            data_size = size
            break
        pos = body + size + (size % 2)
    if fmt is None or data_size is None or not fmt["byteRate"]:
        return None
    fmt["dataBytes"] = data_size
    fmt["durationSeconds"] = round(data_size / fmt["byteRate"], 6)
    return fmt


def detect_text(data: bytes):
    for bom, encoding in (
        (b"\xef\xbb\xbf", "utf-8-sig"),
        (b"\xff\xfe\x00\x00", "utf-32-le"),
        (b"\x00\x00\xfe\xff", "utf-32-be"),
        (b"\xff\xfe", "utf-16-le"),
        (b"\xfe\xff", "utf-16-be"),
    ):
        if data.startswith(bom):
            try:
                return encoding, data.decode(encoding)
            except UnicodeDecodeError:
                return None, None
    for encoding in ("utf-8", "gb18030"):
        try:
            return encoding, data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None, None


def sanitize_url(parts) -> tuple:
    redaction = "none"
    if parts.username is not None or parts.password is not None:
        redaction = "credentials_removed"
    elif parts.query or parts.fragment:
        redaction = "query_and_fragment_removed"
    host = parts.hostname or ""
    port = ":" + str(parts.port) if parts.port else ""
    return host + port + (parts.path or ""), redaction


def resolve_within_root(root, relative):
    root_path = Path(root).resolve()
    if not isinstance(relative, str) or not relative.strip():
        return None, "missing"
    norm = relative.replace("\\", "/")
    if norm.startswith("/") or norm.startswith("//") or re.match(r"^[A-Za-z]:", norm):
        return None, "path_traversal"
    parts = [part for part in norm.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        return None, "path_traversal"
    candidate = (root_path / Path(*parts)).resolve()
    try:
        candidate.relative_to(root_path)
    except ValueError:
        return None, "path_traversal"
    return candidate, None


# --------------------------------------------------------------------------- fixtures

UTF8_TEXT = "合成样例非医学事实\n第一行 虚构条目甲\n第二行 虚构条目乙\n"
PLATFORM_TEXT = "合成平台导出非真实 00:00 虚构句一\n00:05 虚构句二\n"
EXAM_TEXT = "合成考试资料非真实试题\n1 虚构题目甲\n2 虚构题目乙\n"
QUESTION_BANK = {
    "synthetic": True,
    "notice": "合成结构化题库，非真实考题。",
    "questions": [{"id": "q1", "stem": "虚构题干甲", "options": ["A", "B"], "answer": "A"}],
}


def _wav_bytes(seconds: float = 0.5, rate: int = 8000, channels: int = 1, bits: int = 16) -> bytes:
    frames = int(rate * seconds)
    block_align = channels * (bits // 8)
    byte_rate = rate * block_align
    data = b"\x00" * (frames * block_align)
    return (
        b"RIFF" + (36 + len(data)).to_bytes(4, "little") + b"WAVE"
        + b"fmt " + (16).to_bytes(4, "little")
        + (1).to_bytes(2, "little") + channels.to_bytes(2, "little")
        + rate.to_bytes(4, "little") + byte_rate.to_bytes(4, "little")
        + block_align.to_bytes(2, "little") + bits.to_bytes(2, "little")
        + b"data" + len(data).to_bytes(4, "little") + data
    )


def _ooxml_bytes(marker: str) -> bytes:
    import io
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
        archive.writestr("synthetic-marker.txt", marker)
    return buffer.getvalue()


def _static_doc_bytes() -> bytes:
    static = BASE / "fixtures" / "static" / "synthetic-legacy.doc"
    if not static.is_file():
        raise FileNotFoundError("missing synthetic legacy doc fixture: " + str(static))
    return static.read_bytes()


def build_fixtures(target) -> dict:
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    files = {
        "synthetic-tone.wav": _wav_bytes(),
        "synthetic-audio.mp3": b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x00" * 64,
        "synthetic-notes-utf8.txt": UTF8_TEXT.encode("utf-8"),
        "synthetic-notes-copy.txt": UTF8_TEXT.encode("utf-8"),
        "synthetic-notes-gbk.txt": UTF8_TEXT.encode("gb18030"),
        "synthetic-notes-v1.txt": "合成版本一 虚构内容甲\n".encode("utf-8"),
        "synthetic-notes-v2.txt": "合成版本二 虚构内容乙\n".encode("utf-8"),
        "synthetic-platform-export.txt": PLATFORM_TEXT.encode("utf-8"),
        "synthetic-exam.txt": EXAM_TEXT.encode("utf-8"),
        "synthetic-question-bank.json": json.dumps(QUESTION_BANK, ensure_ascii=False, indent=2).encode("utf-8"),
        "synthetic-exam.pdf": b"%PDF-1.4\n% synthetic fixture only, not a real document\n%%EOF\n",
        "synthetic-exam.png": b"\x89PNG\r\n\x1a\n" + b"\x00" * 16,
        "synthetic-exam.docx": _ooxml_bytes("synthetic-docx"),
        "synthetic-exam.xlsx": _ooxml_bytes("synthetic-xlsx"),
        "synthetic-exam.pptx": _ooxml_bytes("synthetic-pptx"),
        # 真实可转换的 Word 97 合成文档，由本机 LibreOffice 从合成文本生成后静态保存。
        "synthetic-legacy.doc": _static_doc_bytes(),
        "synthetic-archive.7z": b"7z\xbc\xaf\x27\x1c" + b"\x00" * 32,
        "synthetic-mismatch.wav": b"%PDF-1.4\n% deliberately mislabeled fixture\n%%EOF\n",
    }
    manifest = {
        "schemaVersion": "1.0",
        "synthetic": True,
        "notice": "全部为人工合成 fixture，不含真实录音、逐字稿、试题或个人信息。",
        "files": {},
    }
    for name, data in files.items():
        (target / name).write_bytes(data)
        media_type, family = ext_info(Path(name).suffix)
        manifest["files"][name] = {
            "bytes": len(data),
            "sha256": sha256_bytes(data),
            "synthetic": True,
            "mediaType": media_type,
            "family": family,
        }
    write_json(target / "MANIFEST.json", manifest)
    return manifest


# --------------------------------------------------------------------------- item helpers

def _error(item, code, error_class, message, at, attempt=1):
    item["errors"].append({
        "code": code, "errorClass": error_class, "message": message,
        "at": at, "attempt": attempt,
    })


def transition(item, to, action, reason, at):
    item["stateHistory"].append({
        "from": item["processingState"], "to": to, "action": action,
        "at": at, "reason": reason,
    })
    item["processingState"] = to


def _ev(item, key, value=True):
    item["provenance"]["accessEvidence"][key] = value


def _fail(item, code, error_class, message, at):
    _error(item, code, error_class, message, at)
    if error_class == "transient":
        transition(item, "retry", "schedule_retry", message, at)
    else:
        transition(item, "failed", "fail", message, at)
    return item


def _block(item, code, error_class, message, at):
    _error(item, code, error_class, message, at)
    transition(item, "blocked", "block", message, at)
    return item


def _needs_user(item, code, error_class, message, at):
    if code:
        _error(item, code, error_class, message, at)
    transition(item, "needs_user_action", "request_user_action", message, at)
    return item


def _blank_item(request, at, allow_real):
    def get(key, default=None):
        return request.get(key, default) if isinstance(request, dict) else default

    item_id = get("itemId")
    if not isinstance(item_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{3,80}", item_id):
        item_id = "invalid-item"
    source_type = get("sourceType")
    if source_type not in SOURCE_TYPES:
        source_type = "local_text"
    privacy = get("privacyLevel")
    if privacy not in PRIVACY_LEVELS:
        privacy = "public"
    origin = get("originKind")
    if origin not in ORIGIN_KINDS:
        origin = "user_import"
    version = get("version")
    if type(version) is not int or version < 1:
        version = 1
    return {
        "itemId": item_id,
        "sourceType": source_type,
        "sourceLocator": "withheld:pending",
        "sourceLocatorRedaction": "fully_redacted",
        "permissionStatus": "not_applicable",
        "privacyLevel": privacy,
        "synthetic": origin == "synthetic_fixture",
        "mediaType": "unknown",
        "fileName": "pending",
        "fileNameRedacted": True,
        "version": version,
        "sha256": None,
        "bytes": None,
        "createdAt": get("createdAt") if isinstance(get("createdAt"), str) and get("createdAt") else at,
        "processingState": "queued",
        "retryable": False,
        "errors": [],
        "derivedArtifacts": [],
        "provenance": {
            "originKind": origin,
            "recordedFrom": "pending",
            "requestFingerprint": sha256_bytes(canonical(request).encode("utf-8")),
            "stagePolicy": "user_authorized" if allow_real else "synthetic_only",
            "accessEvidence": {
                "statPerformed": False, "hashBytesRead": False, "textDecoded": False,
                "headerParsed": False, "localConversionPerformed": False,
                "audioPlayedOrDecoded": False,
                "networkAttempted": False, "uploadPerformed": False, "ocrPerformed": False,
            },
            "notes": [],
        },
        "contentAvailability": "not_obtained",
        "obtainedKinds": [],
        "stateHistory": [],
        "capability": resolve_capability(source_type, "unknown"),
        "urlClassification": None,
        "dedupe": None,
    }


def _finalize(item, request):
    privacy = request.get("privacyLevel") if isinstance(request, dict) else None
    if privacy in ("sensitive", "restricted") and item.get("sha256"):
        sha = item["sha256"]
        suffix = Path(item.get("fileName") or "").suffix
        item["fileName"] = "redacted-" + sha[:8] + suffix
        item["fileNameRedacted"] = True
        item["sourceLocator"] = "redacted:" + sha[:8] + suffix
        item["sourceLocatorRedaction"] = "fully_redacted"
    item["retryable"] = item["processingState"] == "retry"
    return item


# --------------------------------------------------------------------------- processing

ARTIFACT_SUFFIX = {
    "media_metadata": "media-metadata",
    "text_line_index": "text-line-index",
    "structure_summary": "structure-summary",
    "converted_text": "converted-text",
    "conversion_record": "conversion-record",
}


def _artifact(out_dir, item, kind, payload, token=None):
    folder = Path(out_dir) / "artifacts"
    folder.mkdir(parents=True, exist_ok=True)
    part = "{}.v{}.{}.".format(item["itemId"], item["version"], item["sha256"][:8])
    if token:
        part += token + "."
    name = part + ARTIFACT_SUFFIX[kind] + ".json"
    data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    (folder / name).write_bytes(data)
    artifact_id = "{}-{}{}-v{}".format(
        item["itemId"], ARTIFACT_SUFFIX[kind], "-" + token if token else "", item["version"])
    return {
        "artifactId": artifact_id,
        "kind": kind,
        "relativePath": "artifacts/" + name,
        "sha256": sha256_bytes(data),
        "bytes": len(data),
        "producedBy": "input_contract.py@1.0",
    }


def _artifact_file(out_dir, item, kind, path, token=None):
    """把隔离目录内已存在的文件登记为派生工件（不复制、不改写）。"""
    root = Path(out_dir).resolve()
    target = Path(path).resolve()
    relative = target.relative_to(root).as_posix()
    artifact_id = "{}-{}{}-v{}".format(
        item["itemId"], ARTIFACT_SUFFIX[kind], "-" + token if token else "", item["version"])
    return {
        "artifactId": artifact_id,
        "kind": kind,
        "relativePath": relative,
        "sha256": sha256_file(target),
        "bytes": target.stat().st_size,
        "producedBy": "input_contract.py@1.0",
    }


def _conversion_dir(out_dir, item):
    """为每次转换分配唯一隔离目录，避免同名冲突与覆盖既有产物。"""
    base = Path(out_dir) / "conversions"
    base.mkdir(parents=True, exist_ok=True)
    prefix = re.sub(r"[^A-Za-z0-9._-]", "_", "{}v{}.".format(item["itemId"], item["version"]))
    return Path(tempfile.mkdtemp(prefix=prefix, dir=base))


def _line_index(text, encoding):
    lines, start = [], 0
    for number, line in enumerate(text.splitlines(keepends=True), 1):
        length = u16_len(line)
        lines.append({"lineNo": number, "startUtf16": start, "endUtf16": start + length})
        start += length
    return {
        "encoding": encoding,
        "charCountUtf16": u16_len(text),
        "lineCount": len(lines),
        "lines": lines,
        "notice": "仅记录行级偏移，不写入正文。",
    }


def _structure_summary(obj):
    keys = sorted(obj.keys()) if isinstance(obj, dict) else []
    questions = obj.get("questions") if isinstance(obj, dict) else None
    return {
        "topLevelType": "object" if isinstance(obj, dict) else type(obj).__name__,
        "topLevelKeys": keys,
        "questionCount": len(questions) if isinstance(questions, list) else 0,
        "syntheticDeclared": isinstance(obj, dict) and obj.get("synthetic") is True,
        "notice": "仅结构摘要，不含题干/选项正文。",
    }


def _process_word_doc(item, source_path, out_dir, at):
    """旧版 OLE `.doc`：签名校验 → 隔离副本 → 本机离线转换 → 文本抽取/行索引。"""
    soffice = find_soffice()
    if not soffice:
        item["provenance"]["notes"].append("未找到本机离线转换器 LibreOffice（soffice）。")
        return _needs_user(
            item, "converter_unavailable", "permanent",
            "本机缺少离线 .doc 转换器；未做转换，也未生成文本", at)

    work_dir = _conversion_dir(out_dir, item)
    token = work_dir.name
    copy = work_dir / "source.doc"
    try:
        shutil.copyfile(source_path, copy)
    except OSError:
        return _fail(item, "read_error", "transient", "无法在隔离目录建立只读副本", at)
    if sha256_file(copy) != item["sha256"]:
        return _fail(item, "hash_mismatch", "permanent", "隔离副本与原件哈希不一致", at)

    _ev(item, "localConversionPerformed", True)
    result = convert_word_doc(copy, work_dir, soffice)
    record = {
        "sourceItemId": item["itemId"],
        "sourceVersion": item["version"],
        "sourceSha256": item["sha256"],
        "sourceBytes": item["bytes"],
        "converterName": result.get("converterName"),
        "converterVersion": result.get("converterVersion"),
        "command": result.get("command"),
        "exitCode": result.get("exitCode"),
        "status": result.get("status"),
        "durationMs": result.get("durationMs"),
        "outputBytes": result.get("outputBytes"),
        "outputSha256": result.get("outputSha256"),
        "stdoutTail": result.get("stdoutTail"),
        "stderrTail": result.get("stderrTail"),
        "notice": "仅记录转换器、命令、退出码与哈希；不写入正文。",
    }
    item["derivedArtifacts"].append(_artifact(out_dir, item, "conversion_record", record, token=token))

    status = result.get("status")
    if status == "timeout":
        return _fail(item, "conversion_timeout", "permanent", "本机转换超时；未生成可用文本", at)
    if status == "empty_output":
        return _fail(item, "converted_output_empty", "permanent", "转换输出为空；拒绝生成空内容", at)
    if status != "ok":
        return _fail(item, "conversion_failed", "permanent", "本机转换失败；未生成可用文本", at)

    output = Path(result.get("outputPath") or (work_dir / "source.txt"))
    try:
        output = output.resolve()
        output.relative_to(work_dir.resolve())
    except (OSError, ValueError):
        return _fail(item, "path_traversal", "permanent", "转换输出越出隔离目录，拒绝使用", at)
    if output.suffix.lower() != ".txt" or not output.is_file():
        return _fail(item, "conversion_failed", "permanent", "转换输出缺失或格式不符", at)

    raw = output.read_bytes()
    if not raw:
        return _fail(item, "converted_output_empty", "permanent", "转换输出为空；拒绝生成空内容", at)
    actual_sha = sha256_bytes(raw)
    if result.get("outputSha256") and result["outputSha256"] != actual_sha:
        return _fail(item, "hash_mismatch", "permanent", "转换输出哈希与转换记录不一致", at)

    encoding, text = detect_text(raw)
    if text is None:
        return _fail(item, "unsupported_encoding", "permanent", "转换文本编码无法识别", at)
    if not text.strip():
        return _fail(item, "converted_output_empty", "permanent", "转换文本仅含空白；拒绝生成空内容", at)
    replacement = text.count("\ufffd")
    if replacement and replacement / max(len(text), 1) > 0.02:
        return _fail(item, "garbled_text", "permanent", "转换文本含大量无法解码字符", at)

    _ev(item, "textDecoded", True)
    item["derivedArtifacts"].append(_artifact_file(out_dir, item, "converted_text", output, token=token))
    item["derivedArtifacts"].append(_artifact(
        out_dir, item, "text_line_index", _line_index(text, encoding), token=token))
    item["contentAvailability"] = "text_available"
    item["obtainedKinds"] = ["text"]
    item["provenance"]["notes"].append("encoding:" + encoding)
    item["provenance"]["notes"].append("经本机 LibreOffice 离线转换；未联网、未上传、未调用 AI。")
    item["provenance"]["notes"].append("仅完成文本抽取；题目结构解析未实现。")
    transition(item, "ready", "mark_ready", "旧版 doc 已完成本地转换与文本行索引", at)
    return item


def _process_file(item, request, root, out_dir, at, source_type):
    relative = request.get("relativePath")
    if not isinstance(relative, str) or not relative.strip():
        item["sourceLocator"] = "withheld:missing_path"
        return _fail(item, "missing_field", "permanent", "缺少 relativePath", at)
    path, error = resolve_within_root(root, relative)
    if error == "path_traversal":
        item["sourceLocator"] = "withheld:path_traversal"
        items_file = "withheld"
        item["fileName"] = items_file
        return _fail(item, "path_traversal", "permanent", "路径越界，拒绝访问", at)
    if path is None or not path.is_file():
        item["sourceLocator"] = relative.replace("\\", "/")
        item["fileName"] = Path(relative).name or "missing"
        return _fail(item, "file_not_found", "permanent", "文件不存在", at)

    stat = path.stat()
    _ev(item, "statPerformed", True)
    item["bytes"] = stat.st_size
    item["sourceLocator"] = relative.replace("\\", "/")
    item["sourceLocatorRedaction"] = "path_relativized"
    item["fileName"] = path.name
    item["fileNameRedacted"] = False
    item["provenance"]["recordedFrom"] = "local file"

    if stat.st_size > MAX_BYTES:
        return _fail(item, "size_limit_exceeded", "permanent", "文件超过本阶段处理上限", at)

    media_type, family = ext_info(path.suffix)
    item["mediaType"] = media_type
    item["capability"] = resolve_capability(source_type, media_type)
    if item["capability"]["designSupport"] == "unsupported":
        return _block(item, "unsupported_format", "permanent", "该来源/格式在本阶段不支持", at)

    if family in BINARY_FAMILIES:
        prefix = read_prefix(path, 512 if family == "ole" else 16)
        sniffed = sniff_family(prefix)
        _ev(item, "headerParsed", True)
        if sniffed != family:
            return _fail(item, "format_mismatch", "permanent", "扩展名与实际文件签名不一致", at)
        if family == "ole" and not ole_header_ok(prefix):
            return _fail(item, "truncated_file", "permanent", "OLE 复合文档头不完整或扇区参数非法", at)

    try:
        data = read_file_bytes(path)
    except OSError:
        return _fail(item, "read_error", "transient", "读取文件时发生可重试错误", at)
    _ev(item, "hashBytesRead", True)
    item["sha256"] = sha256_bytes(data)
    if not data:
        return _fail(item, "empty_file", "permanent", "文件为空", at)

    if item["capability"]["designSupport"] == "needs_manual_conversion":
        return _needs_user(item, "needs_manual_conversion", "permanent", "需人工转换为受支持格式后再导入", at)

    if family in ("text", "json"):
        encoding, text = detect_text(data)
        if text is None:
            return _fail(item, "unsupported_encoding", "permanent", "无法识别文本编码", at)
        _ev(item, "textDecoded", True)
        parsed = None
        if family == "json" and source_type == "exam_material":
            try:
                parsed = json.loads(text)
            except ValueError:
                return _fail(item, "unsupported_format", "permanent", "JSON 无法解析", at)
        item["derivedArtifacts"].append(_artifact(out_dir, item, "text_line_index", _line_index(text, encoding)))
        if parsed is not None:
            item["derivedArtifacts"].append(_artifact(out_dir, item, "structure_summary", _structure_summary(parsed)))
            item["obtainedKinds"] = ["text", "structured_question_bank"]
        else:
            item["obtainedKinds"] = ["text"]
        item["contentAvailability"] = "text_available"
        item["provenance"]["notes"].append("encoding:" + encoding)
        item["provenance"]["notes"].append("文本在本地解码用于行索引；正文不写入任何产物。")
        transition(item, "ready", "mark_ready", "本地文本索引与哈希完成", at)
        return item

    if family == "ole" and media_type == "application/msword":
        return _process_word_doc(item, path, out_dir, at)

    duration, duration_source, header = None, "unavailable_without_decoder", None
    if family == "wav":
        header = parse_wav_metadata(data)
        if header is None:
            return _fail(item, "truncated_file", "permanent", "WAV 头无法解析或文件被截断", at)
        duration, duration_source = header["durationSeconds"], "wav_header"
    item["derivedArtifacts"].append(_artifact(out_dir, item, "media_metadata", {
        "formatFamily": family,
        "bytes": len(data),
        "sha256": item["sha256"],
        "durationSeconds": duration,
        "durationSource": duration_source,
        "headerFields": header,
    }))
    item["contentAvailability"] = "metadata_only"
    item["obtainedKinds"] = ["audio"]
    item["provenance"]["notes"].append("仅做格式识别、stat、SHA-256 与安全头解析；未播放、未解码、未转写。")
    return item


def _process_url(item, request, at):
    item["mediaType"] = "unknown"
    item["capability"] = resolve_capability("web_url", "unknown")
    item["provenance"]["recordedFrom"] = "declared url"
    item["provenance"]["notes"].append("未发起网络请求；未获取页面、媒体、转写或字节哈希。")
    raw = request.get("url")

    def malformed():
        item["sourceLocator"] = "url:unparseable"
        item["sourceLocatorRedaction"] = "fully_redacted"
        item["fileName"] = "unparseable-url"
        item["fileNameRedacted"] = True
        item["permissionStatus"] = "unknown"
        return _fail(item, "malformed_url", "permanent", "链接格式不可解析", at)

    if not isinstance(raw, str) or not raw.strip() or re.search(r"\s", raw.strip()):
        return malformed()
    try:
        parts = urlsplit(raw.strip())
        host = parts.hostname
        _ = parts.port
    except ValueError:
        return malformed()
    if parts.scheme not in ("http", "https") or not host:
        return malformed()

    sanitized, redaction = sanitize_url(parts)
    item["sourceLocator"] = "url:" + sanitized
    item["sourceLocatorRedaction"] = redaction
    item["fileName"] = Path(parts.path or "").name or "web-page"
    item["fileNameRedacted"] = False

    declared = request.get("declaredUrlState") or "unknown"
    if declared not in URL_DECLARED_STATES:
        declared = "unknown"
    item["urlClassification"] = {
        "scheme": parts.scheme, "host": host, "path": parts.path or "",
        "queryPresent": bool(parts.query), "fragmentPresent": bool(parts.fragment),
        "declaredState": declared, "fetched": False,
    }
    state, permission, code = URL_STATE_MAP[declared]
    item["permissionStatus"] = permission
    item["contentAvailability"] = "url_only" if declared == "public_metadata_readable" else "not_obtained"
    item["obtainedKinds"] = []
    item["provenance"]["notes"].append("结果仅为 URL 状态分类：不是音频，也不是逐字稿。")
    if state == "blocked":
        return _block(item, code, "permanent", URL_REASONS[declared], at)
    if state == "needs_user_action":
        return _needs_user(item, code, "permanent", URL_REASONS[declared], at)
    return item


def process_request(request, root_dir, out_dir, now=None, allow_real=False):
    at = now or now_iso()
    item = _blank_item(request, at, allow_real)
    transition(item, "queued", "enqueue", "导入请求已登记", at)
    if not isinstance(request, dict):
        return _finalize(_fail(item, "missing_field", "permanent", "请求不是对象", at), request)

    requested_id = request.get("itemId")
    if not isinstance(requested_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{3,80}", requested_id):
        item["itemId"] = "invalid-" + item["provenance"]["requestFingerprint"][:8]
        return _finalize(_fail(item, "missing_field", "permanent", "itemId 缺失或不符合命名规则", at), request)

    source_type = request.get("sourceType")
    if source_type not in SOURCE_TYPES:
        return _finalize(_fail(item, "invalid_enum", "permanent", "未知 sourceType", at), request)
    if request.get("originKind") not in ORIGIN_KINDS:
        return _finalize(_fail(item, "invalid_enum", "permanent", "未知 originKind", at), request)
    if request.get("privacyLevel") not in PRIVACY_LEVELS:
        return _finalize(_fail(item, "invalid_enum", "permanent", "未知 privacyLevel", at), request)
    version = request.get("version")
    if type(version) is not int or version < 1:
        return _finalize(_fail(item, "missing_field", "permanent", "version 必须为 >=1 的整数", at), request)

    item["synthetic"] = request["originKind"] == "synthetic_fixture"
    if source_type != "web_url" and request["originKind"] != "synthetic_fixture" and not allow_real:
        item["provenance"]["recordedFrom"] = "withheld"
        return _finalize(_block(
            item, "real_input_not_permitted_in_this_stage", "permanent",
            "本阶段只处理人工合成样例；真实资料需未来人工授权试跑", at), request)

    transition(item, "inspected", "inspect", "开始本地检查", at)
    if source_type == "web_url":
        item = _process_url(item, request, at)
    else:
        item = _process_file(item, request, Path(root_dir), Path(out_dir), at, source_type)
    return _finalize(item, request)


# --------------------------------------------------------------------------- registry

def _empty_registry():
    return {"schemaVersion": "1.0", "byItem": {}, "bySha": {}, "updatedAt": None}


def load_registry(out_dir) -> dict:
    path = Path(out_dir) / "registry.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return _empty_registry()


def _drop_artifacts(item, out_dir):
    for artifact in item.get("derivedArtifacts", []):
        try:
            (Path(out_dir) / artifact["relativePath"]).unlink()
        except OSError:
            pass
    item["derivedArtifacts"] = []


def _registry_key(item):
    sha = item.get("sha256")
    if sha:
        return "sha:" + sha
    locator = item.get("sourceLocator")
    if isinstance(locator, str) and locator and not locator.startswith(
            ("withheld:", "redacted:", "pending")):
        return "loc:" + sha256_bytes(locator.encode("utf-8"))
    return None


def apply_registry(item, registry, out_dir, at):
    sha = item.get("sha256")
    key = _registry_key(item)
    if not key:
        return item
    current = {
        "version": item["version"], "sha256": sha,
        "locatorHash": None if sha else key,
        "importedAt": at, "sourceType": item["sourceType"],
    }
    same = registry["byItem"].get(item["itemId"])
    if same:
        versions = same["versions"]
        entry = next((row for row in versions if row["version"] == item["version"]), None)
        if entry:
            if entry.get("sha256") == sha and entry.get("locatorHash") == current["locatorHash"]:
                item["dedupe"] = {
                    "action": "noop", "existingItemIds": [item["itemId"]],
                    "previousSha256": None,
                    "relation": ("same_item_same_content_same_version" if sha
                                 else "same_item_same_locator_same_version"),
                }
                return item
            _drop_artifacts(item, out_dir)
            _error(item, "duplicate_conflict", "permanent", "同 itemId 同版本但内容不同，拒绝覆盖", at)
            transition(item, "blocked", "block", "去重冲突", at)
            item["dedupe"] = {
                "action": "conflict", "existingItemIds": [item["itemId"]],
                "previousSha256": entry.get("sha256"),
                "relation": "same_item_same_version_different_content",
            }
            return item
        if item["version"] == same["currentVersion"] + 1:
            previous = versions[-1].get("sha256")
            versions.append(current)
            same["currentVersion"] = item["version"]
            item["dedupe"] = {
                "action": "new_version", "existingItemIds": [item["itemId"]],
                "previousSha256": previous, "relation": "explicit_version_bump",
            }
        else:
            _drop_artifacts(item, out_dir)
            _error(item, "duplicate_conflict", "permanent", "版本号必须为当前版本 +1", at)
            transition(item, "blocked", "block", "版本冲突", at)
            item["dedupe"] = {
                "action": "conflict", "existingItemIds": [item["itemId"]],
                "previousSha256": versions[-1].get("sha256"),
                "relation": "invalid_version_transition",
            }
            return item
    else:
        registry["byItem"][item["itemId"]] = {
            "currentVersion": item["version"],
            "versions": [current],
        }

    if sha:
        bucket = registry["bySha"].setdefault(sha, [])
        others = sorted({row["itemId"] for row in bucket if row["itemId"] != item["itemId"]})
        bucket.append({
            "itemId": item["itemId"], "version": item["version"],
            "sourceType": item["sourceType"], "sourceLocator": item["sourceLocator"],
        })
        if others and item["dedupe"] is None:
            item["dedupe"] = {
                "action": "linked", "existingItemIds": others,
                "previousSha256": None, "relation": "same_content_different_source",
            }
    else:
        bucket = registry.setdefault("byLocator", {}).setdefault(key, [])
        others = sorted({row["itemId"] for row in bucket if row["itemId"] != item["itemId"]})
        bucket.append({
            "itemId": item["itemId"], "version": item["version"],
            "sourceType": item["sourceType"],
        })
        if others and item["dedupe"] is None:
            item["dedupe"] = {
                "action": "linked", "existingItemIds": others,
                "previousSha256": None, "relation": "same_source_locator",
            }
    return item


def run_import(request_doc, root_dir, out_dir, now=None, allow_real=False) -> dict:
    at = now or now_iso()
    out_dir = Path(out_dir)
    root_path = Path(root_dir).resolve()
    out_path = out_dir.resolve()
    if out_path == root_path or root_path in out_path.parents or out_path in root_path.parents:
        raise ValueError("output_dir_overlaps_input_root")
    out_dir.mkdir(parents=True, exist_ok=True)
    registry = load_registry(out_dir)
    requests = request_doc.get("requests") if isinstance(request_doc, dict) else None
    if not isinstance(requests, list):
        requests = []
    items, log_lines = [], []
    attempts = registry.setdefault("attempts", {})
    for request in requests:
        item_id = request.get("itemId") if isinstance(request, dict) else None
        attempt = 1
        if isinstance(item_id, str) and item_id:
            attempt = attempts.get(item_id, 0) + 1
            attempts[item_id] = attempt
        item = process_request(request, root_dir, out_dir, now=at, allow_real=allow_real)
        for err in item.get("errors", []):
            err["attempt"] = attempt
        item = apply_registry(item, registry, out_dir, at)
        item["retryable"] = item["processingState"] == "retry"
        items.append(item)
        code = item["errors"][0]["code"] if item["errors"] else "-"
        log_lines.append("{}\t{}\t{}".format(item["itemId"], item["processingState"], code))

    registry["updatedAt"] = at
    by_state = {}
    for item in items:
        by_state[item["processingState"]] = by_state.get(item["processingState"], 0) + 1
    run = {
        "schemaVersion": "1.0",
        "stagePolicy": "user_authorized" if allow_real else "synthetic_only",
        "generatedAt": at,
        "synthetic": all(item["synthetic"] for item in items),
        "items": items,
        "summary": {
            "total": len(items),
            "byState": by_state,
            "networkAttempts": 0,
            "uploads": 0,
            "localConversions": sum(
                1 for it in items
                if it["provenance"]["accessEvidence"].get("localConversionPerformed")),
            "audioPlayedOrDecoded": False,
            "ocrPerformed": False,
        },
    }
    write_json(out_dir / "import-run.json", run)
    write_json(out_dir / "registry.json", registry)
    (out_dir / "run.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    return run


def retry_item(item, now=None):
    if item.get("processingState") != "retry":
        raise ValueError("not_retryable")
    at = now or now_iso()
    import copy
    new_item = copy.deepcopy(item)
    transition(new_item, "queued", "retry", "重试动作：回到队列", at)
    new_item["retryable"] = False
    return new_item


# --------------------------------------------------------------------------- validation

def validate_item(item, root_dir=None, schema=None):
    schema = schema or load_schema()
    errors = schema_errors(item, schema)
    sha = item.get("sha256") if isinstance(item, dict) else None
    evidence = ((item.get("provenance") or {}).get("accessEvidence")
                if isinstance(item, dict) else None)
    if sha and isinstance(evidence, dict) and evidence.get("hashBytesRead") and root_dir is not None:
        locator = item.get("sourceLocator", "")
        if not (locator.startswith("redacted:") or locator.startswith("url:")
                or locator.startswith("withheld:")):
            path, error = resolve_within_root(root_dir, locator)
            if path is not None and path.is_file() and sha256_file(path) != sha:
                errors.append("hash_mismatch:" + item.get("itemId"))
    if isinstance(item, dict):
        item_id = str(item.get("itemId"))
        state = item.get("processingState")
        history = item.get("stateHistory")
        kinds = item.get("obtainedKinds") if isinstance(item.get("obtainedKinds"), list) else []
        if state == "ready" and (item.get("errors") or item.get("retryable")):
            errors.append("cross_field:ready_with_errors:" + item_id)
        if item.get("retryable") is True and state != "retry":
            errors.append("cross_field:retryable_without_retry:" + item_id)
        if isinstance(history, list) and history and isinstance(history[-1], dict) \
                and history[-1].get("to") != state:
            errors.append("cross_field:history_tail_mismatch:" + item_id)
        if item.get("contentAvailability") == "text_available" and "text" not in kinds:
            errors.append("cross_field:text_available_without_text:" + item_id)
        if sha and isinstance(evidence, dict) and not evidence.get("hashBytesRead"):
            errors.append("cross_field:hash_without_hash_read:" + item_id)
    return errors


def validate_run(run, root_dir, out_dir, schema=None):
    errors = schema_errors(run, RUN_SCHEMA)
    if not isinstance(run, dict) or not isinstance(run.get("items"), list):
        return errors + ["invalid_run"]
    seen = set()
    for item in run["items"]:
        errors += validate_item(item, root_dir, schema)
        item_id = item.get("itemId")
        if item_id in seen:
            errors.append("duplicate_item_id:" + str(item_id))
        seen.add(item_id)
        for artifact in item.get("derivedArtifacts", []):
            relative = artifact.get("relativePath", "")
            path, error = resolve_within_root(out_dir, relative)
            if error:
                errors.append("artifact_path_outside_output")
                continue
            if not path.is_file():
                errors.append("artifact_missing:" + relative)
                continue
            if sha256_file(path) != artifact.get("sha256"):
                errors.append("artifact_hash_mismatch:" + relative)
    return errors


def privacy_findings(out_dir):
    findings = []
    for path in sorted(Path(out_dir).rglob("*")):
        if not path.is_file() or path.suffix not in {".json", ".log"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            findings.append({"file": str(path), "pattern": "unreadable"})
            continue
        for pattern in _SECRET_PATTERNS:
            if pattern in text:
                findings.append({"file": path.name, "pattern": pattern.strip()})
    return findings


# --------------------------------------------------------------------------- CLI

def load_requests(path: Path):
    text = Path(path).read_text(encoding="utf-8")
    stripped = text.strip()
    if stripped.startswith("[") or stripped.startswith("{"):
        try:
            doc = json.loads(stripped)
        except json.JSONDecodeError:
            doc = None
        if isinstance(doc, dict) and isinstance(doc.get("requests"), list):
            return doc
        if isinstance(doc, list):
            return {"schemaVersion": "1.0", "stagePolicy": "synthetic_only", "requests": doc}
    return {
        "schemaVersion": "1.0",
        "stagePolicy": "synthetic_only",
        "requests": [json.loads(line) for line in text.splitlines() if line.strip()],
    }


def acceptance() -> int:
    fixtures = BASE / "fixtures"
    out_dir = BASE / "out"
    logs = BASE / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    manifest = build_fixtures(fixtures)
    request_doc = load_requests(BASE / "samples" / "import-requests.synthetic.jsonl")
    run = run_import(request_doc, fixtures, out_dir, now=now_iso())
    validation_errors = validate_run(run, fixtures, out_dir)

    import subprocess
    command = [sys.executable, "-B", "-m", "unittest", "discover",
               "-s", str(BASE / "tests"), "-p", "test_*.py", "-v"]
    completed = subprocess.run(command, cwd=str(BASE), text=True, capture_output=True)
    test_output = (completed.stdout or "") + (completed.stderr or "")
    (logs / "acceptance-tests.log").write_text(test_output, encoding="utf-8")
    match = re.search(r"Ran (\d+) tests?", test_output)
    test_count = int(match.group(1)) if match else 0
    tests_passed = completed.returncode == 0

    cases, evidence_totals = [], {key: 0 for key in (
        "statPerformed", "hashBytesRead", "textDecoded", "headerParsed",
        "audioPlayedOrDecoded", "networkAttempted", "uploadPerformed", "ocrPerformed")}
    for request, item in zip(request_doc["requests"], run["items"]):
        codes = [error["code"] for error in item["errors"]]
        expected_state = request.get("expectedState")
        expected_code = request.get("expectedCode")
        state_ok = expected_state is None or item["processingState"] == expected_state
        code_ok = not expected_code or codes[:1] == [expected_code]
        cases.append({
            "itemId": item["itemId"],
            "sourceType": item["sourceType"],
            "mediaType": item["mediaType"],
            "expectedState": expected_state,
            "actualState": item["processingState"],
            "expectedCode": expected_code,
            "actualCodes": codes,
            "passed": bool(state_ok and code_ok),
        })
        for key in evidence_totals:
            if item["provenance"]["accessEvidence"].get(key):
                evidence_totals[key] += 1

    inputs = []
    for relative in (
        "contract/input-item.schema.json",
        "contract/capability-matrix.json",
        "scripts/input_contract.py",
        "tests/test_input_contract.py",
        "samples/import-requests.synthetic.jsonl",
        "fixtures/MANIFEST.json",
        "fixtures/static/synthetic-legacy.doc",
    ):
        path = BASE / relative
        inputs.append({"path": relative, "sha256": sha256_file(path)})

    report = {
        "schemaVersion": "1.0",
        "phase": "E",
        "title": "输入契约与本地元数据处理验收",
        "generatedAt": now_iso(),
        "syntheticOnly": True,
        "tests": {
            "command": " ".join(command),
            "count": test_count,
            "passed": tests_passed,
            "exitCode": completed.returncode,
            "log": "logs/acceptance-tests.log",
        },
        "validation": {"passed": not validation_errors, "errors": validation_errors},
        "capabilityMatrix": [
            {key: row[key] for key in ("rowId", "sourceType", "mediaType",
                                       "designSupport", "syntheticVerified", "realSourceVerified")}
            for row in load_capability_matrix()["rows"]
        ],
        "cases": cases,
        "casesSummary": {
            "total": len(cases),
            "passed": sum(1 for case in cases if case["passed"]),
            "failed": sum(1 for case in cases if not case["passed"]),
        },
        "accessEvidence": evidence_totals,
        "privacy": {"findings": privacy_findings(out_dir)},
        "localConverter": {
            "path": find_soffice(),
            "version": soffice_version(find_soffice()) if find_soffice() else None,
            "scope": "仅用于旧版 OLE .doc 的本地文本转换；不联网、不上传。",
        },
        "inputs": inputs,
        "uncovered": [
            "真实 URL 的可达性、登录、权限与过期状态（本阶段无网络请求）。",
            "真实录音、平台导出文本与考试资料的读取和处理（本阶段只处理合成 fixture）。",
            "音频播放、解码、转写、ASR。",
            "PDF 文本抽取、OCR、Office 解包与单元格/幻灯片读取。",
            "DOCX/XLSX/PPTX 正文抽取仍未实现；旧版 .doc 仅通过本机 LibreOffice 转文本。",
            "题目结构、题型与答案解析未实现；文本可用不等于题目可用。",
            "真实来源验证：能力矩阵 realSourceVerified 全部为 false。",
            "audio/mp4 与 image/jpeg 未生成合成 fixture，仅保留设计位。",
            "医学内容正确性、学习效果与 AI 接入。",
        ],
        "limits": [
            "仅使用 Python 标准库与人工合成 fixture；无网络、无外部模型、无依赖安装。",
            "旧版 .doc 转换依赖本机已安装的 LibreOffice；缺失时该项为 needs_user_action / converter_unavailable。",
            "ready 表示本地元数据/文本索引就绪，不代表内容已被理解、转写或医学审校。",
            "哈希校验只证明字节一致性，不证明内容真实、完整或有权使用。",
            "URL 状态完全依赖导入声明；本实现刻意不联网探测。",
            "状态机与契约是本地试点实现，不是产品级存储或并发安全的作业系统。",
        ],
    }
    write_json(BASE / "E-input-acceptance-report.json", report)
    print(json.dumps({
        "tests": report["tests"],
        "cases": report["casesSummary"],
        "validation": report["validation"],
        "privacy": report["privacy"],
        "report": str(BASE / "E-input-acceptance-report.json"),
    }, ensure_ascii=False, indent=2))
    return 0 if (tests_passed and not validation_errors
                 and not report["privacy"]["findings"]
                 and report["casesSummary"]["failed"] == 0) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="E 阶段输入契约与本地元数据处理")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("build-fixtures")
    import_cmd = sub.add_parser("import")
    import_cmd.add_argument("--request-file", default=str(BASE / "samples" / "import-requests.synthetic.jsonl"))
    import_cmd.add_argument("--root-dir", default=str(BASE / "fixtures"))
    import_cmd.add_argument("--out-dir", default=str(BASE / "out"))
    import_cmd.add_argument(
        "--allow-real", action="store_true",
        help="显式授权处理真实输入（仅本地；不联网、不上传、不调用 AI）。")
    sub.add_parser("validate")
    sub.add_parser("acceptance")
    args = parser.parse_args()

    if args.command == "build-fixtures":
        manifest = build_fixtures(BASE / "fixtures")
        print(json.dumps({"files": len(manifest["files"]), "dir": str(BASE / "fixtures")}, ensure_ascii=False))
        return 0
    if args.command == "import":
        doc = load_requests(Path(args.request_file))
        run = run_import(doc, Path(args.root_dir), Path(args.out_dir),
                         now=now_iso(), allow_real=args.allow_real)
        print(json.dumps(run["summary"], ensure_ascii=False, indent=2))
        return 0 if not validate_run(run, Path(args.root_dir), Path(args.out_dir)) else 1
    if args.command == "validate":
        run = json.loads((BASE / "out" / "import-run.json").read_text(encoding="utf-8"))
        errors = validate_run(run, BASE / "fixtures", BASE / "out")
        print(json.dumps({"passed": not errors, "errors": errors}, ensure_ascii=False, indent=2))
        return 0 if not errors else 1
    if args.command == "acceptance":
        return acceptance()
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
