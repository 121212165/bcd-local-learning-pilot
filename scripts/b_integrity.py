# -*- coding: utf-8 -*-
"""B 阶段只读完整性与定位复核。

约束：
- 只读既有输入；不打开或解码音频、不访问网络、不读取凭据内容、不执行既有处理脚本。
- 仅在试点目录内写 B-integrity-report.json。
- 报告只记录路径、指纹、计数与短摘录要素，不记录令牌、签名 URL 或整段私人文本。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

DOCS = Path(r"C:\Users\lenovo\Documents")
PILOT = Path(__file__).resolve().parents[1]
PHASE_A = DOCS / "Trae-CN" / "temp_20261125_01" / "source-mapping-phase-a"
TZ = timezone(timedelta(hours=8))

SLICE_NOTE_ID = "1921579575948776232"
SLICE_TEXT = Path("dedao-review/raw/course_text/药理学") / f"{SLICE_NOTE_ID}_原话.txt"
LOCATOR_REPORT = "B-locator-report.json"

# (相对 Documents 的路径, 类型, 用途)
BASELINE_INPUTS = [
    # 阶段 A 产物：B/C 的固定输入基线
    ("Trae-CN/temp_20261125_01/source-mapping-phase-a/source-map.json", "json", "阶段 A 映射（16 条知识点与逐字稿偏移）"),
    ("Trae-CN/temp_20261125_01/source-mapping-phase-a/source-map.csv", "csv", "阶段 A 映射的表格副本"),
    ("Trae-CN/temp_20261125_01/source-mapping-phase-a/selection-manifest.json", "json", "阶段 A 输入清单与隐私动作记录"),
    ("Trae-CN/temp_20261125_01/source-mapping-phase-a/validation-results.json", "json", "阶段 A 校验结论"),
    ("Trae-CN/temp_20261125_01/source-mapping-phase-a/input-fingerprints.tmp", "json", "阶段 A 输入指纹（用于前后一致性对比）"),
    # 本阶段使用的本地文本
    (str(SLICE_TEXT).replace("\\", "/"), "text", "切片对应的平台逐字稿纯文本（只读，不复制全文）"),
    # 录音/转写盘点对象
    ("dedao-review/raw/audio/manifest.json", "json", "音频下载清单 schema 与哈希字段"),
    ("dedao-review/raw/transcripts/1926516842717938408.json", "json", "逐字稿快照 schema 样本（未参与内容生成）"),
    # 录音与转写链路的实际实现脚本
    ("dedao-review/scripts/fetch_audio.py", "code", "音频下载 + 平台转写拉取实现"),
    ("dedao-review/scripts/sync_course_text.py", "code", "逐字稿按标题归科落盘实现"),
    ("dedao-review/scripts/course_text.py", "code", "按学科拉取总结与逐字稿实现"),
    ("dedao-review/scripts/fetch.py", "code", "笔记列表抓取与鉴权错误处理"),
    ("dedao-review/scripts/login.py", "code", "会话登录、凭据落盘与接口契约说明"),
    # 下游内容生成与结构审校
    ("Qoder/2026-10-31/bb57558e/_scratch/qwen4-eval/week_class.py", "code", "周复习生成任务构造（逐字稿全文进入提示）"),
    ("Qoder/2026-10-31/bb57558e/_scratch/qwen4-eval/qwen4_eval.py", "code", "外部模型调用与续跑语义"),
    ("Qoder/2026-10-31/bb57558e/topic-kit/make.py", "code", "专题章节/案例/题目任务构造"),
    ("Qoder/2026-10-31/bb57558e/topic-kit/assemble.py", "code", "解析组装与结构校验"),
]

ASR_KEYWORDS = ["whisper", "vosk", "speech_recognition", "sherpa", "funasr", "paraformer", "ffmpeg", "ffprobe"]
SECRET_PATTERNS = ["Bearer ", "Signature=", "X-Amz-", "token=", "MDATAPLUS_API_KEY", "http://", "https://"]


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def u16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def u16_slice(s: str, start: int, end: int) -> str:
    return s.encode("utf-16-le")[start * 2:end * 2].decode("utf-16-le")


def describe(rel: str, kind: str, purpose: str) -> dict:
    p = DOCS / rel
    st = p.stat()
    return {
        "path": rel.replace("/", "\\"),
        "absolutePath": str(p),
        "inputType": kind,
        "purpose": purpose,
        "bytes": st.st_size,
        "lastWriteTimeUtc": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds"),
        "sha256": sha256_file(p),
        "readMode": "只读",
    }


def check_offsets(text_path=None, map_path=None) -> dict:
    """按阶段 A 规则回读：摘录必须完整落在声明的 UTF-16 偏移窗口内。

    不传参数时仍使用 DOCS / SLICE_TEXT 与 PHASE_A / "source-map.json"；
    传入路径时只读传入文件，便于隔离运行、测试与审计。
    """
    text_path = Path(text_path) if text_path is not None else DOCS / SLICE_TEXT
    map_path = Path(map_path) if map_path is not None else PHASE_A / "source-map.json"
    text = text_path.read_text(encoding="utf-8")
    sm = json.loads(map_path.read_text(encoding="utf-8"))
    total_len = u16_len(text)
    rows, verified, unverified = [], 0, 0
    for item in sm["items"]:
        tr = item["transcript"]
        mid = item["mappingId"]
        start, end = tr.get("start"), tr.get("end")
        excerpt = tr.get("excerpt") or ""
        row = {
            "mappingId": mid,
            "knowledgeId": item["knowledgeId"],
            "phaseAStatus": tr.get("status"),
            "window": {"start": start, "end": end},
            "excerptChars": len(excerpt),
        }
        if start is None or end is None or not excerpt:
            row["result"] = "no_locator"
            row["note"] = "阶段 A 未给出精确偏移，保持待核。"
            unverified += 1
            rows.append(row)
            continue
        row["windowChars"] = end - start
        row["windowInTextRange"] = 0 <= start < end <= total_len
        try:
            inside = excerpt in u16_slice(text, start, end) if row["windowInTextRange"] else False
        except UnicodeDecodeError:
            inside = False
            row["windowInTextRange"] = False
        found_at = text.find(excerpt)
        row["excerptFoundAtCharIndex"] = found_at if found_at >= 0 else None
        if inside:
            row["result"] = "verified"
            verified += 1
        else:
            row["result"] = "unverified"
            row["note"] = (
                "声明窗口内未完整包含摘录；"
                + ("摘录在同一绑定文本的其他位置出现，仅作证据记录，不据此改写偏移。" if found_at >= 0 else "同一绑定文本中未找到摘录。")
            )
            unverified += 1
        rows.append(row)
    return {
        "method": "在绑定 SHA-256 的文本上按 UTF-16 code unit 读取 [start,end)，要求摘录完整落在窗口内；不回写或猜测新偏移。",
        "offsetEncoding": "UTF-16 code units（与阶段 A 一致，零起点，start 含、end 不含）",
        "inputs": {
            "textPath": str(text_path),
            "textSha256": sha256_file(text_path),
            "mapPath": str(map_path),
            "mapSha256": sha256_file(map_path),
            "textChars": total_len,
        },
        "textChars": total_len,
        "total": len(rows),
        "verified": verified,
        "unverified": unverified,
        "unverifiedIds": [r["mappingId"] for r in rows if r["result"] != "verified"],
        "items": rows,
    }


def check_manifest() -> dict:
    manifest = json.loads((DOCS / "dedao-review/raw/audio/manifest.json").read_text(encoding="utf-8"))
    audio_dir = DOCS / "dedao-review/raw/audio"
    mp3 = [p for p in audio_dir.iterdir() if p.suffix.lower() == ".mp3"]
    transcripts = list((DOCS / "dedao-review/raw/transcripts").glob("*.json"))
    ids = {str(m.get("note_id")) for m in manifest}
    return {
        "manifestEntries": len(manifest),
        "audioPresentEntries": sum(1 for m in manifest if m.get("audio") is not None),
        "sha256NullEntries": sum(1 for m in manifest if m.get("audio") is not None and m["audio"].get("sha256") is None),
        "sha256PresentEntries": sum(1 for m in manifest if m.get("audio") is not None and bool(m["audio"].get("sha256"))),
        "sha256EmptyEntries": sum(1 for m in manifest if m.get("audio") is not None and m["audio"].get("sha256") == ""),
        "countScope": "sha256 counts cover audio-present manifest entries only; mp3 and snapshots cover direct child files only",
        "audioOpenedOrDecoded": False,
        "audioBytesReadForHash": False,
        "networkCalls": 0,
        "audioMissingEntries": sum(1 for m in manifest if m.get("audio") is None),
        "mp3Files": len(mp3),
        "mp3Bytes": sum(p.stat().st_size for p in mp3),
        "transcriptSnapshots": len(transcripts),
        "sliceNoteInManifest": SLICE_NOTE_ID in ids,
        "sliceNoteTranscriptSnapshotExists": (DOCS / "dedao-review/raw/transcripts" / f"{SLICE_NOTE_ID}.json").exists(),
        "sliceTextSource": str(SLICE_TEXT).replace("\\", "/"),
        "note": "音频只做 stat（文件数/字节数），未打开、未解码、未重新计算音频哈希。",
    }


def scan_local_asr() -> dict:
    roots = [
        DOCS / "dedao-review/scripts",
        DOCS / "Qoder/2026-10-31/bb57558e/topic-kit",
        DOCS / "Qoder/2026-10-31/bb57558e/_scratch/qwen4-eval",
    ]
    hits = []
    for root in roots:
        for p in root.rglob("*"):
            if p.suffix.lower() not in {".py", ".js", ".mjs", ".ps1"} or not p.is_file():
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore").lower()
            except OSError:
                continue
            for kw in ASR_KEYWORDS:
                if kw in txt:
                    hits.append({"path": str(p.relative_to(DOCS)).replace("\\", "/"), "keyword": kw})
    return {
        "searchedRoots": [str(r.relative_to(DOCS)).replace("\\", "/") for r in roots],
        "keywords": ASR_KEYWORDS,
        "hits": hits,
        "localASRFound": any(h["keyword"] not in {"ffmpeg", "ffprobe"} for h in hits),
        "note": "本次为只读文本检索，只覆盖上述脚本目录；不证明整机或其它项目不存在本地 ASR。",
    }


def check_phase_a_fingerprints() -> dict:
    fp = json.loads((PHASE_A / "input-fingerprints.tmp").read_text(encoding="utf-8"))
    rows = []
    for item in fp["files"]:
        p = DOCS / item["path"]
        current = sha256_file(p)
        st = p.stat()
        rows.append({
            "path": item["path"].replace("\\", "\\"),
            "expectedBytes": item["bytes"],
            "actualBytes": st.st_size,
            "expectedSha256": item["sha256"],
            "actualSha256": current,
            "matched": current == item["sha256"] and st.st_size == item["bytes"],
        })
    return {
        "source": str((PHASE_A / "input-fingerprints.tmp")).replace("\\", "\\"),
        "compared": len(rows),
        "matched": sum(1 for r in rows if r["matched"]),
        "allMatched": all(r["matched"] for r in rows),
        "items": rows,
    }


def privacy_scan() -> dict:
    findings, scanned, errors = [], [], []
    rules = {p.strip() for p in SECRET_PATTERNS}

    def strings(value, path=()):
        if isinstance(value, dict):
            for key, child in value.items():
                yield from strings(child, path + (key,))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                yield from strings(child, path + (index,))
        elif isinstance(value, str):
            # Exact rule labels in report metadata are exempt; longer values are not.
            if value not in rules:
                yield value

    for p in sorted(PILOT.rglob("*.json")):
        if p.is_symlink() or not p.is_file():
            continue
        rel = p.relative_to(PILOT).as_posix()
        scanned.append(rel)
        try:
            txt = p.read_text(encoding="utf-8")
            try:
                values = list(strings(json.loads(txt)))
            except json.JSONDecodeError:
                values = [txt]
                errors.append({"file": rel, "error": "invalid_json"})
            for pat in SECRET_PATTERNS:
                if any(pat in value for value in values):
                    findings.append({"file": rel, "pattern": pat.strip()})
        except (OSError, UnicodeError):
            errors.append({"file": rel, "error": "unreadable"})
    return {
        "filesScanned": len(scanned),
        "scannedFiles": scanned,
        "scope": "recursive JSON files; exact privacyScan rule labels only exempted",
        "patterns": [p.strip() for p in SECRET_PATTERNS],
        "findings": findings,
        "errors": errors,
        "clean": not findings and not errors,
    }


def synthetic_acceptance() -> int:
    test_file = PILOT / "tests" / "test_b_integrity.py"
    run = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "-v", "test_b_integrity"],
        cwd=test_file.parent,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    stamp = datetime.now(TZ).strftime("%Y%m%d-%H%M%S")
    out = PILOT / f"B-synthetic-acceptance-{stamp}.json"
    report = {
        "phase": "B-synthetic-acceptance",
        "generatedAt": now_iso(),
        "mode": "stdlib synthetic fixtures only; default B inputs not accessed",
        "inputFingerprint": {"script": sha256_file(Path(__file__).resolve()), "tests": sha256_file(test_file)},
        "testCount": run.stdout.count(" ... ok") + run.stdout.count(" ... FAIL") + run.stdout.count(" ... ERROR"),
        "passed": run.returncode == 0,
        "exitCode": run.returncode,
        "uncovered": ["default B report generation against real source-mapping and transcript inputs"],
        "audioOpenedOrDecoded": False,
        "networkCalls": 0,
        "credentialsRead": False,
        "testOutput": run.stdout,
    }
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "testCount": report["testCount"], "output": str(out)}, ensure_ascii=False))
    return run.returncode


def locator_report() -> int:
    """只运行定位复核并写 B-locator-report.json；不触碰其它真实输入检查。"""
    try:
        result = check_offsets()
    except Exception as exc:  # CLI 边界：读取/解析失败统一转为退出码 1
        print(f"locator check failed: {exc}", file=sys.stderr)
        return 1
    report = {
        "phase": "B-locator",
        "generatedAt": now_iso(),
        "mode": "只读定位复核；仅读取绑定文本与阶段 A 映射，不执行其它真实输入检查",
        "inputs": result["inputs"],
        "summary": {
            "total": result["total"],
            "verified": result["verified"],
            "unverified": result["unverified"],
            "unverifiedIds": result["unverifiedIds"],
        },
        "items": result["items"],
    }
    out = PILOT / LOCATOR_REPORT
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "verified": report["summary"]["verified"],
        "total": report["summary"]["total"],
        "unverifiedIds": report["summary"]["unverifiedIds"],
        "output": str(out),
    }, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--locators", action="store_true", help="只运行 check_offsets() 并写 B-locator-report.json")
    args = parser.parse_args()
    if args.synthetic:
        return synthetic_acceptance()
    if args.locators:
        return locator_report()
    base = [
        describe(rel, kind, purpose)
        for rel, kind, purpose in BASELINE_INPUTS
    ]
    phase_a_validation = json.loads((PHASE_A / "validation-results.json").read_text(encoding="utf-8"))
    report = {
        "schemaVersion": "1.0",
        "phase": "B",
        "generatedAt": now_iso(),
        "mode": "只读本地盘点；不执行既有脚本、不调用模型、不访问网络",
        "scope": {
            "outputDir": str(PILOT),
            "slice": {
                "topicId": "pharm-chuanchu",
                "chapterId": "c01",
                "noteId": SLICE_NOTE_ID,
            },
            "processingRange": "阶段 A 的 16 条知识点映射、单条平台逐字稿纯文本、录音清单 schema、链路脚本与结构审校代码；不处理其它讲次与其它学科。",
            "audioOpenedOrDecoded": False,
            "audioBytesReadForHash": False,
            "networkCalls": 0,
            "credentialsRead": False,
            "existingScriptsExecuted": False,
        },
        "inputBaseline": {
            "capturedAt": now_iso(),
            "baseDir": str(DOCS),
            "files": base,
        },
        "phaseABaseline": {
            "jsonItems": phase_a_validation["jsonItems"],
            "verifiedLocators": phase_a_validation["verifiedLocators"],
            "unverifiedLocators": phase_a_validation["unverifiedLocators"],
            "textbooksVerified": phase_a_validation["textbooksVerified"],
            "medicalReviewsPassed": phase_a_validation["medicalReviewsPassed"],
            "allInputsUnchangedAtPhaseA": phase_a_validation["allInputsUnchanged"],
        },
        "inputFingerprintComparison": check_phase_a_fingerprints(),
        "offsetRecheck": check_offsets(),
        "manifestIntegrity": check_manifest(),
        "localAsrScan": scan_local_asr(),
    }
    report["status"] = (
        "passed_with_explicit_gaps"
        if report["inputFingerprintComparison"]["allMatched"]
        else "blocked_fingerprint_changed"
    )
    out = PILOT / "B-integrity-report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # 产物自检：报告内不得出现令牌/签名 URL 形态
    report["privacyScan"] = privacy_scan()
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "status": report["status"],
        "fingerprints": f'{report["inputFingerprintComparison"]["matched"]}/{report["inputFingerprintComparison"]["compared"]}',
        "offsets": f'{report["offsetRecheck"]["verified"]}/{report["offsetRecheck"]["total"]}',
        "unverified": report["offsetRecheck"]["unverifiedIds"],
        "manifestEntries": report["manifestIntegrity"]["manifestEntries"],
        "sha256Null": report["manifestIntegrity"]["sha256NullEntries"],
        "sliceNoteInManifest": report["manifestIntegrity"]["sliceNoteInManifest"],
        "privacyClean": report["privacyScan"]["clean"],
        "output": str(out),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
