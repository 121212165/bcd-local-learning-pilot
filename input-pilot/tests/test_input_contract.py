# -*- coding: utf-8 -*-
"""E 阶段：输入契约与本地元数据处理的合成验收测试。

原则：
- 只使用脚本生成的合成 fixture；不读取任何真实录音、逐字稿或考试资料。
- 不发起网络请求；不解码/播放音频；不做 OCR；不调用外部模型。
- 通过 importlib 直接加载 input-pilot/scripts/input_contract.py。
"""
from __future__ import annotations

import copy
import importlib.util
import json
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
SCRIPT = BASE / "scripts" / "input_contract.py"
spec = importlib.util.spec_from_file_location("input_contract", SCRIPT)
ic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ic)

NOW = "2026-11-26T18:00:00+08:00"


def u16(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def req(item_id: str, source_type: str, **kw) -> dict:
    base = {
        "itemId": item_id,
        "sourceType": source_type,
        "originKind": "synthetic_fixture",
        "privacyLevel": "public",
        "version": 1,
        "createdAt": NOW,
    }
    base.update(kw)
    return base


def by_kind(item: dict, kind: str):
    for art in item["derivedArtifacts"]:
        if art["kind"] == kind:
            return art
    return None


class BaseCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.fixtures = self.root / "fixtures"
        self.out = self.root / "out"
        self.manifest = ic.build_fixtures(self.fixtures)

    def tearDown(self):
        self._tmp.cleanup()

    def process(self, request: dict, **kw):
        return ic.process_request(request, self.fixtures, self.out, now=NOW, **kw)


class FixtureTests(BaseCase):
    def test_fixtures_are_synthetic_and_hashed(self):
        self.assertTrue(self.manifest["synthetic"])
        self.assertGreaterEqual(len(self.manifest["files"]), 12)
        for name, meta in self.manifest["files"].items():
            path = self.fixtures / name
            self.assertTrue(path.is_file(), name)
            self.assertTrue(meta["synthetic"], name)
            self.assertEqual(ic.sha256_file(path), meta["sha256"], name)

    def test_supported_formats_get_explicit_states(self):
        cases = [
            ("audio-wav", "local_audio", "synthetic-tone.wav", "inspected"),
            ("audio-mp3", "local_audio", "synthetic-audio.mp3", "inspected"),
            ("text-utf8", "local_text", "synthetic-notes-utf8.txt", "ready"),
            ("text-gbk", "local_text", "synthetic-notes-gbk.txt", "ready"),
            ("export-txt", "platform_text_export", "synthetic-platform-export.txt", "ready"),
            ("exam-txt", "exam_material", "synthetic-exam.txt", "ready"),
            ("exam-json", "exam_material", "synthetic-question-bank.json", "ready"),
        ]
        for item_id, source_type, name, expected in cases:
            item = self.process(req(item_id, source_type, relativePath=name))
            self.assertEqual(item["processingState"], expected, (item_id, item["errors"]))
            self.assertEqual(item["capability"]["designSupport"], "supported", item_id)
            self.assertFalse(item["retryable"], item_id)
            self.assertIsNone(item["urlClassification"], item_id)
            self.assertTrue(item["provenance"]["accessEvidence"]["statPerformed"], item_id)
            self.assertTrue(item["provenance"]["accessEvidence"]["hashBytesRead"], item_id)

    def test_binary_exam_material_needs_manual_conversion(self):
        for item_id, name in [
            ("exam-pdf", "synthetic-exam.pdf"),
            ("exam-png", "synthetic-exam.png"),
            ("exam-docx", "synthetic-exam.docx"),
            ("exam-xlsx", "synthetic-exam.xlsx"),
            ("exam-pptx", "synthetic-exam.pptx"),
        ]:
            item = self.process(req(item_id, "exam_material", relativePath=name))
            self.assertEqual(item["processingState"], "needs_user_action", (item_id, item["errors"]))
            self.assertEqual(item["capability"]["designSupport"], "needs_manual_conversion", item_id)
            self.assertEqual([e["code"] for e in item["errors"]], ["needs_manual_conversion"], item_id)
            self.assertFalse(item["retryable"], item_id)
            self.assertFalse(item["provenance"]["accessEvidence"]["textDecoded"], item_id)
            self.assertFalse(item["provenance"]["accessEvidence"]["ocrPerformed"], item_id)
            self.assertEqual(item["derivedArtifacts"], [], item_id)

    def test_unsupported_formats_are_blocked(self):
        for item_id, name in [("exam-7z", "synthetic-archive.7z")]:
            item = self.process(req(item_id, "exam_material", relativePath=name))
            self.assertEqual(item["processingState"], "blocked", (item_id, item["errors"]))
            self.assertEqual(item["capability"]["designSupport"], "unsupported", item_id)
            self.assertEqual([e["code"] for e in item["errors"]], ["unsupported_format"], item_id)

    def test_format_extension_mismatch_is_rejected(self):
        item = self.process(req("mismatch", "local_audio", relativePath="synthetic-mismatch.wav"))
        self.assertEqual(item["processingState"], "failed")
        self.assertEqual([e["code"] for e in item["errors"]], ["format_mismatch"])
        self.assertFalse(item["retryable"])
        self.assertIsNone(item["sha256"])


class TextTests(BaseCase):
    def test_encoding_detection_and_line_index(self):
        item = self.process(req("text-gbk", "local_text", relativePath="synthetic-notes-gbk.txt"))
        self.assertEqual(item["processingState"], "ready")
        self.assertIn(item["provenance"]["notes"][0].split(":")[0], {"encoding"})
        art = by_kind(item, "text_line_index")
        self.assertIsNotNone(art)
        payload = json.loads((self.out / art["relativePath"]).read_text(encoding="utf-8"))
        self.assertEqual(payload["lineCount"], 3)
        self.assertEqual(payload["lines"][0]["startUtf16"], 0)
        self.assertEqual(payload["lines"][-1]["endUtf16"], payload["charCountUtf16"])
        self.assertGreater(payload["lines"][0]["endUtf16"], 0)
        self.assertEqual(ic.sha256_file(self.out / art["relativePath"]), art["sha256"])
        # 文本读取被显式记录，且没有任何音频/网络动作
        self.assertTrue(item["provenance"]["accessEvidence"]["textDecoded"])
        self.assertFalse(item["provenance"]["accessEvidence"]["audioPlayedOrDecoded"])
        self.assertFalse(item["provenance"]["accessEvidence"]["networkAttempted"])

    def test_structured_question_bank_summary_has_no_content(self):
        item = self.process(req("exam-json", "exam_material", relativePath="synthetic-question-bank.json"))
        art = by_kind(item, "structure_summary")
        self.assertIsNotNone(art)
        payload = json.loads((self.out / art["relativePath"]).read_text(encoding="utf-8"))
        self.assertEqual(payload["questionCount"], 1)
        self.assertIn("questions", payload["topLevelKeys"])
        blob = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn("虚构题干", blob)  # 只做结构摘要，不复制正文


class AudioTests(BaseCase):
    def test_wav_duration_from_header_and_mp3_without_decoder(self):
        wav = self.process(req("audio-wav", "local_audio", relativePath="synthetic-tone.wav"))
        art = by_kind(wav, "media_metadata")
        payload = json.loads((self.out / art["relativePath"]).read_text(encoding="utf-8"))
        self.assertAlmostEqual(payload["durationSeconds"], 0.5, places=6)
        self.assertEqual(payload["formatFamily"], "wav")
        self.assertTrue(wav["provenance"]["accessEvidence"]["headerParsed"])
        self.assertFalse(wav["provenance"]["accessEvidence"]["audioPlayedOrDecoded"])
        self.assertEqual(wav["contentAvailability"], "metadata_only")

        mp3 = self.process(req("audio-mp3", "local_audio", relativePath="synthetic-audio.mp3"))
        payload = json.loads((self.out / by_kind(mp3, "media_metadata")["relativePath"]).read_text(encoding="utf-8"))
        self.assertIsNone(payload["durationSeconds"])
        self.assertEqual(payload["durationSource"], "unavailable_without_decoder")
        self.assertFalse(mp3["provenance"]["accessEvidence"]["audioPlayedOrDecoded"])


class LegacyDocTests(BaseCase):
    """旧版 OLE `.doc` 本地转换 / 文本抽取链路的合成测试（离线，不联网）。"""

    DOC = "synthetic-legacy.doc"

    def test_valid_doc_is_signature_checked_then_converted(self):
        item = self.process(req("doc-local", "exam_material", relativePath=self.DOC))
        self.assertEqual(item["processingState"], "ready", item["errors"])
        self.assertEqual(item["capability"]["designSupport"], "supported")
        evidence = item["provenance"]["accessEvidence"]
        self.assertTrue(evidence["headerParsed"])
        self.assertTrue(evidence["localConversionPerformed"])
        self.assertTrue(evidence["textDecoded"])
        self.assertFalse(evidence["networkAttempted"])
        self.assertFalse(evidence["uploadPerformed"])
        self.assertFalse(evidence["ocrPerformed"])

        kinds = {art["kind"] for art in item["derivedArtifacts"]}
        self.assertEqual(kinds, {"converted_text", "text_line_index", "conversion_record"})
        self.assertEqual(item["contentAvailability"], "text_available")
        self.assertIn("text", item["obtainedKinds"])

        converted = by_kind(item, "converted_text")
        self.assertEqual(ic.sha256_file(self.out / converted["relativePath"]), converted["sha256"])
        record = json.loads((self.out / by_kind(item, "conversion_record")["relativePath"]).read_text("utf-8"))
        self.assertEqual(record["sourceSha256"], item["sha256"])
        self.assertEqual(record["outputSha256"], converted["sha256"])
        self.assertEqual(record["exitCode"], 0)
        self.assertEqual(record["converterName"], "LibreOffice")
        self.assertTrue(record["converterVersion"])
        self.assertNotIn("虚构题目甲", json.dumps(record, ensure_ascii=False))
        # 转换文本非空且编码可合理解码（合成正文，仅测试内校验）
        text = (self.out / converted["relativePath"]).read_text(encoding="utf-8-sig")
        self.assertIn("虚构题目甲", text)
        self.assertGreater(len(text.strip()), 0)

    def test_extension_without_ole_signature_is_rejected(self):
        (self.fixtures / "forged.doc").write_bytes("这不是 OLE 文档\n".encode("utf-8"))
        item = self.process(req("doc-forged", "exam_material", relativePath="forged.doc"))
        self.assertEqual(item["processingState"], "failed")
        self.assertEqual([e["code"] for e in item["errors"]], ["format_mismatch"])
        self.assertIsNone(item["sha256"])
        self.assertTrue(item["provenance"]["accessEvidence"]["headerParsed"])
        self.assertFalse(item["provenance"]["accessEvidence"]["localConversionPerformed"])
        self.assertEqual(item["derivedArtifacts"], [])

    def test_ole_header_without_valid_sector_layout_is_rejected(self):
        (self.fixtures / "fake-ole.doc").write_bytes(bytes.fromhex("d0cf11e0a1b11ae1") + b"\x00" * 504)
        item = self.process(req("doc-fake-ole", "exam_material", relativePath="fake-ole.doc"))
        self.assertEqual(item["processingState"], "failed")
        self.assertEqual([e["code"] for e in item["errors"]], ["truncated_file"])
        self.assertFalse(item["provenance"]["accessEvidence"]["localConversionPerformed"])
        self.assertEqual(item["derivedArtifacts"], [])

    def test_corrupt_ole_doc_blocks_without_empty_text(self):
        original = (self.fixtures / self.DOC).read_bytes()
        (self.fixtures / "broken.doc").write_bytes(original[:1024])
        item = self.process(req("doc-broken", "exam_material", relativePath="broken.doc"))
        self.assertIn(item["processingState"], {"failed", "blocked", "needs_user_action"})
        codes = [e["code"] for e in item["errors"]]
        self.assertTrue(codes)
        self.assertIn(codes[0], {"conversion_failed", "converted_output_empty", "truncated_file"})
        self.assertNotEqual(item["contentAvailability"], "text_available")
        self.assertFalse(any(art["kind"] == "converted_text" for art in item["derivedArtifacts"]))
        self.assertIsNotNone(item["sha256"])  # 已读字节，哈希如实记录

    def test_missing_converter_requires_user_action(self):
        with patch.object(ic, "find_soffice", return_value=None):
            item = self.process(req("doc-noconv", "exam_material", relativePath=self.DOC))
        self.assertEqual(item["processingState"], "needs_user_action")
        self.assertEqual([e["code"] for e in item["errors"]], ["converter_unavailable"])
        self.assertFalse(item["provenance"]["accessEvidence"]["localConversionPerformed"])
        self.assertEqual(item["derivedArtifacts"], [])

    def test_conversion_timeout_is_reported(self):
        with patch.object(ic.subprocess, "run", side_effect=subprocess.TimeoutExpired("soffice", 1)):
            item = self.process(req("doc-timeout", "exam_material", relativePath=self.DOC))
        self.assertEqual(item["processingState"], "failed")
        self.assertEqual([e["code"] for e in item["errors"]], ["conversion_timeout"])
        self.assertFalse(item["retryable"])
        self.assertNotEqual(item["contentAvailability"], "text_available")

    def test_converter_nonzero_exit_is_reported(self):
        result = {"status": "failed", "exitCode": 7, "durationMs": 1, "outputBytes": 0,
                  "outputSha256": None, "outputPath": None, "stdoutTail": "", "stderrTail": "",
                  "converterName": "LibreOffice", "converterVersion": "synthetic", "command": ["soffice"]}
        with patch.object(ic, "convert_word_doc", return_value=result):
            item = self.process(req("doc-exit", "exam_material", relativePath=self.DOC))
        self.assertEqual(item["processingState"], "failed")
        self.assertEqual([e["code"] for e in item["errors"]], ["conversion_failed"])
        self.assertEqual(item["derivedArtifacts"][0]["kind"], "conversion_record")

    def test_empty_conversion_output_is_blocked(self):
        result = {"status": "empty_output", "exitCode": 0, "durationMs": 1, "outputBytes": 0,
                  "outputSha256": None, "outputPath": None, "stdoutTail": "", "stderrTail": "",
                  "converterName": "LibreOffice", "converterVersion": "synthetic", "command": ["soffice"]}
        with patch.object(ic, "convert_word_doc", return_value=result):
            item = self.process(req("doc-empty", "exam_material", relativePath=self.DOC))
        self.assertEqual(item["processingState"], "failed")
        self.assertEqual([e["code"] for e in item["errors"]], ["converted_output_empty"])
        self.assertNotEqual(item["contentAvailability"], "text_available")
        self.assertFalse(any(art["kind"] == "converted_text" for art in item["derivedArtifacts"]))

    def test_converted_path_outside_isolation_is_rejected(self):
        outside = self.root / "outside.txt"
        outside.write_text("合成越界输出\n", encoding="utf-8")
        result = {"status": "ok", "exitCode": 0, "durationMs": 1, "outputBytes": outside.stat().st_size,
                  "outputSha256": ic.sha256_file(outside), "outputPath": str(outside),
                  "stdoutTail": "", "stderrTail": "", "converterName": "LibreOffice",
                  "converterVersion": "synthetic", "command": ["soffice"]}
        with patch.object(ic, "convert_word_doc", return_value=result):
            item = self.process(req("doc-escape", "exam_material", relativePath=self.DOC))
        self.assertEqual(item["processingState"], "failed")
        self.assertEqual([e["code"] for e in item["errors"]], ["path_traversal"])
        self.assertFalse(any(art["kind"] == "converted_text" for art in item["derivedArtifacts"]))

    def test_source_hash_chain_and_no_overwrite(self):
        before = {p.name: (p.stat().st_mtime_ns, p.read_bytes())
                  for p in self.fixtures.glob("*") if p.is_file()}
        doc = {"schemaVersion": "1.0", "stagePolicy": "synthetic_only",
               "requests": [req("doc-chain", "exam_material", relativePath=self.DOC)]}
        first = ic.run_import(doc, self.fixtures, self.out, now=NOW)
        second = ic.run_import(doc, self.fixtures, self.out, now=NOW)
        after = {p.name: (p.stat().st_mtime_ns, p.read_bytes())
                 for p in self.fixtures.glob("*") if p.is_file()}
        self.assertEqual(before, after)  # 原件未被修改

        first_item = first["items"][0]
        second_item = second["items"][0]
        self.assertEqual(first_item["sha256"], second_item["sha256"])
        first_paths = {a["relativePath"] for a in first_item["derivedArtifacts"]}
        second_paths = {a["relativePath"] for a in second_item["derivedArtifacts"]}
        self.assertFalse(first_paths & second_paths)  # 输出隔离，不覆盖既有产物
        for relative in first_paths | second_paths:
            self.assertFalse(relative.startswith(".."))
            self.assertTrue((self.out / relative).is_file(), relative)
        self.assertEqual(ic.validate_run(second, self.fixtures, self.out), [])

    def test_run_logs_contain_no_body_or_secrets(self):
        doc = {"schemaVersion": "1.0", "stagePolicy": "synthetic_only",
               "requests": [req("doc-log", "exam_material", relativePath=self.DOC)]}
        ic.run_import(doc, self.fixtures, self.out, now=NOW)
        blobs = [p.read_text(encoding="utf-8") for p in self.out.rglob("*")
                 if p.is_file() and p.suffix in {".json", ".log"}]
        joined = "\n".join(blobs)
        self.assertNotIn("虚构题目甲", joined)
        for forbidden in ("http://", "https://", "Bearer ", "token="):
            self.assertNotIn(forbidden, joined)
        self.assertEqual(ic.privacy_findings(self.out), [])


class UrlTests(BaseCase):
    def test_url_only_is_not_audio_or_transcript(self):
        item = self.process(req(
            "url-public", "web_url",
            url="https://example.invalid/course/lesson-001?sid=SYNTH",
            declaredUrlState="public_metadata_readable",
        ))
        self.assertEqual(item["processingState"], "inspected")
        self.assertEqual(item["permissionStatus"], "public_metadata_only")
        self.assertEqual(item["contentAvailability"], "url_only")
        self.assertEqual(item["obtainedKinds"], [])
        self.assertEqual(item["derivedArtifacts"], [])
        self.assertIsNone(item["sha256"])
        self.assertIsNone(item["bytes"])
        self.assertEqual(item["mediaType"], "unknown")
        self.assertFalse(item["urlClassification"]["fetched"])
        self.assertTrue(item["urlClassification"]["queryPresent"])
        self.assertNotIn("https://", item["sourceLocator"])
        self.assertNotIn("sid=", item["sourceLocator"])
        self.assertEqual(item["sourceLocatorRedaction"], "query_and_fragment_removed")

    def test_url_permission_states_are_stable_without_network(self):
        cases = [
            ("url-login", "requires_login", "needs_user_action", "requires_login", "requires_login"),
            ("url-expired", "expired_link", "needs_user_action", "expired_link", "expired_link"),
            ("url-denied", "no_permission", "blocked", "no_permission", "no_permission"),
            ("url-unsupported", "unsupported_site", "blocked", "unsupported_site", "unsupported_site"),
        ]
        for item_id, declared, state, permission, code in cases:
            item = self.process(req(item_id, "web_url", url="https://example.invalid/a/b", declaredUrlState=declared))
            self.assertEqual(item["processingState"], state, item_id)
            self.assertEqual(item["permissionStatus"], permission, item_id)
            self.assertEqual([e["code"] for e in item["errors"]], [code], item_id)
            self.assertFalse(item["retryable"], item_id)
            self.assertFalse(item["provenance"]["accessEvidence"]["networkAttempted"], item_id)

    def test_malformed_url_fails_permanently(self):
        for item_id, url in [("url-bad-1", "not a url"), ("url-bad-2", "ftp://example.invalid/x"), ("url-bad-3", "https://")]:
            item = self.process(req(item_id, "web_url", url=url))
            self.assertEqual(item["processingState"], "failed", item_id)
            self.assertEqual([e["code"] for e in item["errors"]], ["malformed_url"], item_id)
            self.assertEqual(item["errors"][0]["errorClass"], "permanent")
            self.assertFalse(item["retryable"], item_id)

    def test_unknown_url_state_requires_user_action_without_probe(self):
        item = self.process(req("url-unknown", "web_url", url="https://example.invalid/x"))
        self.assertEqual(item["processingState"], "needs_user_action")
        self.assertEqual(item["permissionStatus"], "unknown")
        self.assertFalse(item["retryable"])
        self.assertEqual(item["obtainedKinds"], [])

    def test_no_network_calls_anywhere(self):
        doc = {
            "schemaVersion": "1.0",
            "stagePolicy": "synthetic_only",
            "requests": [req(
                "url-public", "web_url",
                url="https://example.invalid/course/1",
                declaredUrlState="public_metadata_readable",
            )],
        }
        with patch.object(socket, "socket", side_effect=AssertionError("no network")):
            with patch.object(socket, "create_connection", side_effect=AssertionError("no network")):
                run = ic.run_import(doc, self.fixtures, self.out, now=NOW)
        self.assertEqual(run["items"][0]["processingState"], "inspected")
        self.assertEqual(run["summary"]["networkAttempts"], 0)


class SafetyTests(BaseCase):
    def test_path_traversal_rejected(self):
        item = self.process(req("trav", "local_text", relativePath="../../evil.txt"))
        self.assertEqual(item["processingState"], "failed")
        self.assertEqual([e["code"] for e in item["errors"]], ["path_traversal"])
        self.assertIsNone(item["sha256"])
        self.assertEqual(item["derivedArtifacts"], [])
        self.assertFalse(item["provenance"]["accessEvidence"]["statPerformed"])

    def test_real_input_blocked_by_default(self):
        request = req("real-1", "local_audio", relativePath="synthetic-tone.wav", originKind="user_import")
        with patch.object(ic, "read_file_bytes", side_effect=AssertionError("must not read real input")):
            item = self.process(request)
        self.assertEqual(item["processingState"], "blocked")
        self.assertEqual([e["code"] for e in item["errors"]], ["real_input_not_permitted_in_this_stage"])
        self.assertIsNone(item["sha256"])
        self.assertFalse(item["provenance"]["accessEvidence"]["statPerformed"])
        self.assertFalse(item["provenance"]["accessEvidence"]["hashBytesRead"])

    def test_sensitive_name_and_locator_are_redacted(self):
        request = req("sens-1", "local_text", relativePath="synthetic-notes-utf8.txt", privacyLevel="sensitive")
        item = self.process(request)
        self.assertTrue(item["fileNameRedacted"])
        self.assertEqual(item["sourceLocatorRedaction"], "fully_redacted")
        self.assertNotIn("synthetic-notes-utf8", item["sourceLocator"])
        self.assertNotIn("synthetic-notes-utf8", item["fileName"])
        # 哈希仍可用于追溯
        self.assertEqual(len(item["sha256"]), 64)

    def test_logs_and_outputs_have_no_secret_forms(self):
        doc = {
            "schemaVersion": "1.0",
            "stagePolicy": "synthetic_only",
            "requests": [
                req("url-secret", "web_url",
                    url="https://user:pass@example.invalid/course/9?token=SYNTHSECRET#frag",
                    declaredUrlState="requires_login"),
                req("text-utf8", "local_text", relativePath="synthetic-notes-utf8.txt"),
            ],
        }
        ic.run_import(doc, self.fixtures, self.out, now=NOW)
        blobs = []
        for path in self.out.rglob("*"):
            if path.is_file() and path.suffix in {".json", ".log"}:
                blobs.append(path.read_text(encoding="utf-8"))
        joined = "\n".join(blobs)
        for forbidden in ("https://", "http://", "token=", "user:pass", "SYNTHSECRET", "#frag"):
            self.assertNotIn(forbidden, joined)
        self.assertEqual(ic.privacy_findings(self.out), [])

    def test_output_dir_must_not_overlap_input(self):
        before = (self.fixtures / "synthetic-notes-utf8.txt").read_bytes()
        doc = {"schemaVersion": "1.0", "stagePolicy": "synthetic_only",
               "requests": [req("overlap-1", "local_text", relativePath="synthetic-notes-utf8.txt")]}
        with self.assertRaises(ValueError):
            ic.run_import(doc, self.fixtures, self.fixtures, now=NOW)
        self.assertEqual((self.fixtures / "synthetic-notes-utf8.txt").read_bytes(), before)
        self.assertFalse((self.fixtures / "registry.json").exists())


class DedupeVersionTests(BaseCase):
    def _run(self, requests):
        doc = {"schemaVersion": "1.0", "stagePolicy": "synthetic_only", "requests": requests}
        return ic.run_import(doc, self.fixtures, self.out, now=NOW)

    def test_same_content_different_source_is_linked_not_overwritten(self):
        run = self._run([
            req("dup-a", "local_text", relativePath="synthetic-notes-utf8.txt"),
            req("dup-b", "local_text", relativePath="synthetic-notes-copy.txt"),
        ])
        items = {it["itemId"]: it for it in run["items"]}
        self.assertEqual(len(items), 2)
        self.assertEqual(items["dup-a"]["sha256"], items["dup-b"]["sha256"])
        self.assertEqual(items["dup-b"]["dedupe"]["action"], "linked")
        self.assertIn("dup-a", items["dup-b"]["dedupe"]["existingItemIds"])
        registry = json.loads((self.out / "registry.json").read_text(encoding="utf-8"))
        self.assertEqual(len(registry["bySha"][items["dup-a"]["sha256"]]), 2)

    def test_same_name_different_content_conflicts_then_version_bump(self):
        v1 = self.fixtures / "synthetic-notes-v1.txt"
        before = v1.read_bytes()
        run = self._run([
            req("conflict-1", "local_text", relativePath="synthetic-notes-v1.txt"),
            req("conflict-1", "local_text", relativePath="synthetic-notes-v2.txt"),
        ])
        items = run["items"]
        self.assertEqual(items[0]["processingState"], "ready")
        self.assertEqual(items[1]["processingState"], "blocked")
        self.assertEqual([e["code"] for e in items[1]["errors"]], ["duplicate_conflict"])
        registry = json.loads((self.out / "registry.json").read_text(encoding="utf-8"))
        self.assertEqual(registry["byItem"]["conflict-1"]["currentVersion"], 1)
        self.assertEqual(registry["byItem"]["conflict-1"]["versions"][0]["sha256"], items[0]["sha256"])
        self.assertEqual(v1.read_bytes(), before)  # 原件未被覆盖

        run2 = self._run([req("conflict-1", "local_text", relativePath="synthetic-notes-v2.txt", version=2)])
        self.assertEqual(run2["items"][0]["processingState"], "ready")
        self.assertEqual(run2["items"][0]["dedupe"]["action"], "new_version")
        registry = json.loads((self.out / "registry.json").read_text(encoding="utf-8"))
        self.assertEqual(registry["byItem"]["conflict-1"]["currentVersion"], 2)
        self.assertEqual(len(registry["byItem"]["conflict-1"]["versions"]), 2)

    def test_source_files_are_never_modified(self):
        before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.fixtures.glob("*") if p.is_file()}
        self._run([req("text-utf8", "local_text", relativePath="synthetic-notes-utf8.txt")])
        after = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.fixtures.glob("*") if p.is_file()}
        self.assertEqual(before, after)


class RetryTests(BaseCase):
    def test_transient_failure_enters_retry_then_succeeds(self):
        request = req("retry-1", "local_text", relativePath="synthetic-notes-utf8.txt")
        with patch.object(ic, "read_file_bytes", side_effect=OSError("synthetic transient")):
            item = self.process(request)
        self.assertEqual(item["processingState"], "retry")
        self.assertTrue(item["retryable"])
        self.assertEqual(item["errors"][0]["errorClass"], "transient")
        self.assertEqual(item["errors"][0]["code"], "read_error")

        queued = ic.retry_item(item, NOW)
        self.assertEqual(queued["processingState"], "queued")
        self.assertFalse(queued["retryable"])
        self.assertEqual(queued["stateHistory"][-1]["action"], "retry")
        self.assertEqual(queued["stateHistory"][-1]["from"], "retry")

        done = self.process(request)
        self.assertEqual(done["processingState"], "ready")

    def test_permanent_failure_cannot_be_retried(self):
        item = self.process(req("url-bad", "web_url", url="not a url"))
        self.assertEqual(item["processingState"], "failed")
        self.assertFalse(item["retryable"])
        with self.assertRaises(ValueError):
            ic.retry_item(item, NOW)


class ValidationTests(BaseCase):
    def test_valid_item_and_run_pass(self):
        doc = {
            "schemaVersion": "1.0",
            "stagePolicy": "synthetic_only",
            "requests": [req("text-utf8", "local_text", relativePath="synthetic-notes-utf8.txt")],
        }
        run = ic.run_import(doc, self.fixtures, self.out, now=NOW)
        self.assertEqual(ic.validate_run(run, self.fixtures, self.out), [])
        self.assertEqual(ic.schema_errors(run["items"][0], ic.load_schema()), [])

    def test_missing_field_and_illegal_enum_rejected(self):
        item = self.process(req("text-utf8", "local_text", relativePath="synthetic-notes-utf8.txt"))
        broken = copy.deepcopy(item)
        del broken["processingState"]
        self.assertIn("schema_required:$.processingState", ic.schema_errors(broken, ic.load_schema()))
        broken2 = copy.deepcopy(item)
        broken2["processingState"] = "done"
        self.assertIn("schema_enum:$.processingState", ic.schema_errors(broken2, ic.load_schema()))
        broken3 = copy.deepcopy(item)
        broken3["sourceType"] = "email"
        self.assertIn("schema_enum:$.sourceType", ic.schema_errors(broken3, ic.load_schema()))

    def test_forged_hash_is_detected(self):
        item = self.process(req("text-utf8", "local_text", relativePath="synthetic-notes-utf8.txt"))
        forged = copy.deepcopy(item)
        forged["sha256"] = "0" * 64
        self.assertIn("hash_mismatch:text-utf8", ic.validate_item(forged, self.fixtures))

    def test_duplicate_item_ids_and_artifact_escape_detected(self):
        doc = {
            "schemaVersion": "1.0",
            "stagePolicy": "synthetic_only",
            "requests": [req("text-utf8", "local_text", relativePath="synthetic-notes-utf8.txt")],
        }
        run = ic.run_import(doc, self.fixtures, self.out, now=NOW)
        tampered = copy.deepcopy(run)
        tampered["items"].append(copy.deepcopy(tampered["items"][0]))
        self.assertIn("duplicate_item_id:text-utf8", ic.validate_run(tampered, self.fixtures, self.out))

        escape = copy.deepcopy(run)
        escape["items"][0]["derivedArtifacts"][0]["relativePath"] = "../../escape.json"
        self.assertIn("artifact_path_outside_output", ic.validate_run(escape, self.fixtures, self.out))

    def test_capability_matrix_matches_implementation(self):
        rows = ic.load_capability_matrix()["rows"]
        self.assertTrue(rows)
        verified = [row["rowId"] for row in rows if row["realSourceVerified"]]
        self.assertEqual(verified, ["exam-legacy-office"])  # 只有真实 .doc 做过一次本地验收
        for row in rows:
            self.assertIn("stages", row)
            self.assertEqual(row["stages"]["ocr"], "none")
        self.assertEqual(ic.resolve_capability("local_audio", "audio/wav")["designSupport"], "supported")
        self.assertEqual(ic.resolve_capability("exam_material", "application/pdf")["designSupport"], "needs_manual_conversion")
        self.assertEqual(ic.resolve_capability("exam_material", "application/x-7z-compressed")["designSupport"], "unsupported")
        self.assertEqual(ic.resolve_capability("exam_material", "application/msword")["designSupport"], "supported")
        # DOCX 仍无正文抽取能力，不能因为 DOC 支持而被误标为 supported
        self.assertEqual(ic.resolve_capability(
            "exam_material",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document")["designSupport"],
            "needs_manual_conversion")


class RealSourceFixTests(BaseCase):
    """真实来源试跑暴露的 4 个缺陷的回归测试。"""

    def _url(self, item_id, url, **kw):
        return req(item_id, "web_url", url=url, declaredUrlState="public_metadata_readable",
                   originKind="declared_url", **kw)

    def test_url_item_is_registered_and_locator_conflict_detected(self):
        first = ic.run_import({"requests": [self._url("url-reg", "https://example.invalid/note/abc123")]},
                              self.fixtures, self.out, now=NOW)
        self.assertEqual(first["items"][0]["processingState"], "inspected")
        self.assertIsNone(first["items"][0]["sha256"])
        registry = json.loads((self.out / "registry.json").read_text(encoding="utf-8"))
        self.assertIn("url-reg", registry["byItem"])
        self.assertTrue(registry["byItem"]["url-reg"]["versions"][0]["locatorHash"].startswith("loc:"))

        conflict = ic.run_import({"requests": [self._url("url-reg", "https://example.invalid/note/xyz789")]},
                                 self.fixtures, self.out, now=NOW)
        self.assertEqual(conflict["items"][0]["processingState"], "blocked")
        self.assertEqual(conflict["items"][0]["dedupe"]["action"], "conflict")

        linked = ic.run_import({"requests": [self._url("url-reg-2", "https://example.invalid/note/abc123")]},
                               self.fixtures, self.out, now=NOW)
        self.assertEqual(linked["items"][0]["dedupe"]["action"], "linked")
        self.assertEqual(linked["items"][0]["dedupe"]["existingItemIds"], ["url-reg"])

    def test_run_synthetic_flag_reflects_items(self):
        real = ic.run_import({"requests": [self._url("url-real", "https://example.invalid/note/real")]},
                             self.fixtures, self.out, now=NOW, allow_real=True)
        self.assertFalse(real["items"][0]["synthetic"])
        self.assertFalse(real["synthetic"])

        out2 = self.root / "out2"
        synthetic = ic.run_import({"requests": [req("text-utf8", "local_text",
                                                   relativePath="synthetic-notes-utf8.txt")]},
                                  self.fixtures, out2, now=NOW)
        self.assertTrue(synthetic["synthetic"])

    def test_invalid_calendar_timestamp_rejected(self):
        item = self.process(req("text-utf8", "local_text", relativePath="synthetic-notes-utf8.txt"))
        broken = copy.deepcopy(item)
        broken["createdAt"] = "2026-99-99T99:99:99+08:00"
        errors = ic.schema_errors(broken, ic.load_schema())
        self.assertIn("schema_invalid_datetime:$.createdAt", errors)

    def test_cross_field_contradictions_detected(self):
        item = self.process(req("text-utf8", "local_text", relativePath="synthetic-notes-utf8.txt"))
        cases = []
        bad_retry = copy.deepcopy(item)
        bad_retry["retryable"] = True
        cases.append((bad_retry, "cross_field:retryable_without_retry:text-utf8"))
        bad_history = copy.deepcopy(item)
        bad_history["stateHistory"][-1]["to"] = "queued"
        cases.append((bad_history, "cross_field:history_tail_mismatch:text-utf8"))
        bad_text = copy.deepcopy(item)
        bad_text["obtainedKinds"] = []
        cases.append((bad_text, "cross_field:text_available_without_text:text-utf8"))
        bad_hash = copy.deepcopy(item)
        bad_hash["provenance"]["accessEvidence"]["hashBytesRead"] = False
        cases.append((bad_hash, "cross_field:hash_without_hash_read:text-utf8"))
        for broken, expected in cases:
            self.assertIn(expected, ic.validate_item(broken, self.fixtures))

    def test_attempt_increments_across_reimports(self):
        request = req("retry-attempt", "local_text", relativePath="synthetic-notes-utf8.txt")
        doc = {"requests": [request]}
        with patch.object(ic, "read_file_bytes", side_effect=OSError("synthetic transient")):
            first = ic.run_import(doc, self.fixtures, self.out, now=NOW)
        self.assertEqual(first["items"][0]["processingState"], "retry")
        self.assertEqual(first["items"][0]["errors"][0]["attempt"], 1)
        with patch.object(ic, "read_file_bytes", side_effect=OSError("synthetic transient")):
            second = ic.run_import(doc, self.fixtures, self.out, now=NOW)
        self.assertEqual(second["items"][0]["errors"][0]["attempt"], 2)

    def test_invalid_item_id_is_rejected_instead_of_silently_rewritten(self):
        for bad_id in ("ab", "bad id!", "x" * 81):
            item = self.process(req(bad_id, "local_text", relativePath="synthetic-notes-utf8.txt"))
            self.assertEqual(item["processingState"], "failed", bad_id)
            self.assertEqual([e["code"] for e in item["errors"]], ["missing_field"], bad_id)
            self.assertTrue(item["itemId"].startswith("invalid-"), item["itemId"])
            self.assertIsNone(item["sha256"], bad_id)


if __name__ == "__main__":
    unittest.main()
