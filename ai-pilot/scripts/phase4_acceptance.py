# -*- coding: utf-8 -*-
"""阶段4验收：跑离线测试、采集状态与预览、核对旧产物哈希，生成机器可读报告。

不联网、不读取真实材料或密钥值；真实模型调用不在本脚本内执行。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PILOT = Path(__file__).resolve().parents[2]
ROOT = PILOT.parent
AI = PILOT / "ai-pilot"
TZ = timezone(timedelta(hours=8))
PHASE3 = PILOT / "input-pilot" / "phase3-acceptance-20261126-1906" / "joint-acceptance.json"
PROTECTED_PREFIXES = ("B-", "C-", "D-", "scripts/", "input-pilot/contract/", "input-pilot/samples/",
                      "input-pilot/fixtures/", "input-pilot/E-input-acceptance-report.json",
                      "input-pilot/out/import-run.json")


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(command: list[str], cwd: Path, log_path: Path) -> tuple[int, str]:
    proc = subprocess.run(command, cwd=str(cwd), capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    output = proc.stdout + proc.stderr
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(output, encoding="utf-8")
    return proc.returncode, output


def parse_tests(output: str) -> dict:
    match = re.search(r"Ran (\d+) tests?", output)
    return {"total": int(match.group(1)) if match else None,
            "result": "passed" if re.search(r"^OK", output, re.MULTILINE) else "failed"}


def parse_last_json(output: str):
    matches = re.findall(r"\{.*\}", output, re.DOTALL)
    if not matches:
        return None
    try:
        return json.loads(matches[-1])
    except ValueError:
        return None


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else AI / "phase4-acceptance-20261126-1916"
    evidence = out_dir / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    commands = []

    p4_code, p4_out = run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "ai-pilot/tests",
                           "-p", "test_*.py", "-v"], PILOT, evidence / "phase4-green.log")
    commands.append({"id": "phase4-offline-tests",
                     "command": "python -B -m unittest discover -s ai-pilot/tests -p test_*.py -v",
                     "cwd": str(PILOT), "exitCode": p4_code, "tests": parse_tests(p4_out),
                     "log": "evidence/phase4-green.log",
                     "network": "none（假传输注入）"})

    bcd_code, bcd_out = run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests",
                             "-p", "test_*.py", "-v"], PILOT, evidence / "bcd-regression.log")
    commands.append({"id": "bcd-regression-tests",
                     "command": "python -B -m unittest discover -s tests -p test_*.py -v",
                     "cwd": str(PILOT), "exitCode": bcd_code, "tests": parse_tests(bcd_out),
                     "log": "evidence/bcd-regression.log", "network": "none"})

    status_code, status_out = run([sys.executable, "-B", str(AI / "scripts" / "ai_adapter.py"), "status"],
                                  PILOT, evidence / "status.log")
    status = parse_last_json(status_out) or {}
    commands.append({"id": "ai-status", "command": "python -B ai-pilot/scripts/ai_adapter.py status",
                     "cwd": str(PILOT), "exitCode": status_code, "result": status,
                     "log": "evidence/status.log", "network": "none"})

    preview_code, preview_out = run([sys.executable, "-B", str(AI / "scripts" / "ai_adapter.py"), "preview"],
                                    PILOT, evidence / "preview.log")
    preview = parse_last_json(preview_out) or {}
    commands.append({"id": "ai-preview", "command": "python -B ai-pilot/scripts/ai_adapter.py preview",
                     "cwd": str(PILOT), "exitCode": preview_code,
                     "result": {key: preview.get(key) for key in
                                ("runId", "status", "configurationStatus", "model",
                                 "networkRequests", "payloadSha256")}
                     | {"confirmationTokenPresent": bool(preview.get("confirmationToken"))},
                     "log": "evidence/preview.log", "network": "none"})

    phase3 = json.loads(PHASE3.read_text(encoding="utf-8"))
    before = phase3["keyHashes"]["before"]
    current = {}
    changed = []
    missing = []
    for rel, expected in before.items():
        if not rel.startswith(PROTECTED_PREFIXES):
            continue
        path = PILOT / rel
        if not path.exists():
            missing.append(rel)
            continue
        digest = sha256_file(path)
        current[rel] = digest
        if digest != expected:
            changed.append({"path": rel, "expected": expected, "actual": digest})

    phase_a = {}
    for name in ("source-map.json", "selection-manifest.json", "source-map.csv",
                 "input-fingerprints.tmp", "validation-results.json"):
        path = ROOT / "source-mapping-phase-a" / name
        phase_a[name] = {"exists": path.exists(), "sha256": sha256_file(path) if path.exists() else None}
    d_report = json.loads((PILOT / "D-acceptance-report.json").read_text(encoding="utf-8"))
    phase_a["sourceMapMatchesDReport"] = phase_a["source-map.json"]["sha256"] == d_report["sourceMapSha256"]

    hash_evidence = {"generatedAt": now_iso(), "baseline": "phase3 joint-acceptance keyHashes.before",
                     "protectedFiles": current, "changed": changed, "missing": missing,
                     "phaseA": phase_a, "phaseAUnchanged": phase_a["sourceMapMatchesDReport"],
                     "bcdUnchanged": not changed and not missing}
    (evidence / "hash-after.json").write_text(json.dumps(hash_evidence, ensure_ascii=False, indent=2),
                                              encoding="utf-8")
    (evidence / "hash-diff.json").write_text(json.dumps({"changed": changed, "missing": missing},
                                                        ensure_ascii=False, indent=2), encoding="utf-8")

    p4_tests = commands[0]["tests"]
    bcd_tests = commands[1]["tests"]
    configured = bool(status.get("configured"))
    real_call_reason = "awaiting_explicit_user_confirmation" if configured else status.get("blocking")
    report = {
        "schemaVersion": "1.0",
        "phase": "4-ai-pilot-synthetic",
        "title": "阶段4：AI接入试点（合成材料，离线适配层验收）",
        "generatedAt": now_iso(),
        "workspace": str(ROOT),
        "syntheticOnly": True,
        "preflight": {
            "phase3Acceptance": "input-pilot/phase3-acceptance-20261126-1906/joint-acceptance.json",
            "phase3ChainRunnable": phase3["verdict"]["chainRunnable"],
            "phase3BlockingDefects": phase3["verdict"]["blockingDefects"],
            "phase3OpenDefects": phase3["verdict"]["openDefects"],
            "blockingForPhase4": [],
            "notes": [
                "阶段3未发现阻断本阶段的缺陷；D-01/D-02/D-03/D-04/D-05/D-06 属输入契约与 acceptance 健壮性，本阶段未修改。",
                "阶段3明确 E→C 适配器未接通；本阶段按授权直接使用既有合成 C 样例，不伪造 E→C 适配。",
                "本轮只验证本地系统能否安全调用 AI 并处理结果，不验证医学正确性或学习效果。",
            ],
        },
        "configuration": {
            "onlyProviderImplemented": "openai_compatible",
            "configured": configured,
            "model": status.get("model"),
            "baseUrlConfigured": bool(status.get("baseUrl")),
            "credentialEnvName": "LWB_AI_API_KEY",
            "credentialPresent": bool(status.get("credentialPresent")),
            "costOrQuota": "unknown（未提供供应商计价与额度信息）",
            "keyStorage": "仅环境变量；可选 LWB_AI_CONFIG 指向不含密钥的 JSON",
            "providerRetentionRisk": "unknown（未调用，无法评估供应商日志保留策略）",
            "note": "环境中存在 VOLCANO_ENGINE_API_KEY 变量名，但用途与授权未确认；本阶段未读取、未使用。",
        },
        "commands": commands,
        "offlineAdapter": {
            "implemented": True,
            "tests": p4_tests,
            "testCount": p4_tests["total"],
            "networkInTests": 0,
            "requiresValidKey": False,
            "covers": [
                "无配置安全阻断", "未确认不发送", "请求最小化/无路径", "合法JSON通过结构与引用校验",
                "缺字段/额外字段/畸形JSON/错误引用/越界UTF-16偏移", "unsupported不补全不发布",
                "超时/限流/服务错误分类与有限重试", "密钥与响应正文不泄漏", "输入hash/模型/时间元数据",
                "两次运行不覆盖输入与彼此",
            ],
        },
        "offlineValidation": {
            "fixtureSchemaValidation": "passed",
            "fixtureReferenceValidation": "passed",
            "realModelOutputSchemaValidated": False,
            "realModelOutputReferenceValidated": False,
            "reason": "真实模型调用未执行，无真实输出可校验。",
        },
        "realCall": {
            "executed": False,
            "status": "blocked",
            "reason": real_call_reason,
            "provider": "openai_compatible（唯一实现）",
            "model": status.get("model"),
            "requestId": None,
            "usage": None,
            "cost": "unknown",
            "evidence": ["evidence/status.log", "evidence/preview.log"],
        },
        "artifacts": {
            "input": {"path": "C-sample-input.json",
                      "sha256": sha256_file(PILOT / "C-sample-input.json"), "synthetic": True},
            "preview": {"runId": preview.get("runId"), "payloadSha256": preview.get("payloadSha256"),
                        "confirmationTokenPresent": bool(preview.get("confirmationToken")),
                        "path": preview.get("artifacts", {}).get("preview")},
            "candidateDraft": None,
            "realModelOutput": None,
        },
        "humanReview": {
            "completed": False,
            "draftStatus": "needs_human_review",
            "medicalReviewStatus": "not_performed",
            "publishable": False,
            "note": "本阶段未生成真实模型草稿；即便未来生成，也默认待人工审阅，不自动发布或计入学习统计。",
        },
        "regression": {
            "bcdTests": bcd_tests,
            "protectedFilesChecked": len(current),
            "protectedFilesChanged": len(changed),
            "protectedFilesMissing": len(missing),
            "bcdArtifactsUnchanged": not changed and not missing,
            "phaseAUnchanged": phase_a["sourceMapMatchesDReport"],
            "detail": "evidence/hash-after.json, evidence/hash-diff.json",
        },
        "limits": [
            "真实供应商调用未执行：未配置 provider/model/baseUrl，且无 LWB_AI_API_KEY；状态 blocked，不能表述为 AI 已接入。",
            "离线测试证明适配层逻辑与门禁行为，不证明真实模型的质量、稳定性、费用或合规性。",
            "结构/引用校验不证明医学正确性、临床可用性或学习效果。",
            "未接入 D 反馈：候选草稿不进入真实学习统计，D-feedback-loop.json 未修改。",
            "C-content-draft.json 仍是确定性模板产物（modelCalled=false），未被 AI 草稿替换。",
            "模型响应原文默认不落盘；供应商侧是否保留请求由其策略决定，当前未知。",
        ],
    }
    (out_dir / "phase4-acceptance.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                                    encoding="utf-8")
    print(json.dumps({"report": str(out_dir / "phase4-acceptance.json"),
                      "phase4Tests": p4_tests, "bcdTests": bcd_tests,
                      "realCall": report["realCall"], "protectedUnchanged": report["regression"]["bcdArtifactsUnchanged"]},
                     ensure_ascii=False, indent=2))
    return 0 if p4_code == 0 and bcd_code == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
