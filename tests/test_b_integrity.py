import importlib.util
import io
import socket
import subprocess
from contextlib import ExitStack
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "b_integrity.py"
spec = importlib.util.spec_from_file_location("b_integrity", SCRIPT)
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)


class SyntheticIntegrityTests(unittest.TestCase):
    def test_nested_json_scan_and_manifest_metadata_are_not_self_hits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "nested").mkdir()
            (root / "nested" / "history.json").write_text(json.dumps({
                "privacyScan": {"patterns": [p.strip() for p in b.SECRET_PATTERNS]},
                "ordinary": "safe value",
            }), encoding="utf-8")
            (root / "actual.json").write_text(json.dumps({"nested": {"value": "token=synthetic-secret"}}), encoding="utf-8")
            with patch.object(b, "PILOT", root):
                result = b.privacy_scan()
            self.assertEqual(result["filesScanned"], 2)
            self.assertEqual(result["scannedFiles"], ["actual.json", "nested/history.json"])
            self.assertEqual(result["findings"], [{"file": "actual.json", "pattern": "token="}])
            self.assertFalse(result["clean"])

    def test_history_report_rules_are_not_exempt_outside_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "history.json").write_text(json.dumps({"finding": {"pattern": "token=synthetic-secret"}}), encoding="utf-8")
            with patch.object(b, "PILOT", root):
                result = b.privacy_scan()
            self.assertEqual(result["findings"], [{"file": "history.json", "pattern": "token="}])

    def test_report_patterns_alone_are_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "B-report.json").write_text(json.dumps({"privacyScan": {
                "patterns": [p.strip() for p in b.SECRET_PATTERNS],
                "findings": [{"file": "old.json", "pattern": "token="}],
            }}), encoding="utf-8")
            with patch.object(b, "PILOT", root):
                self.assertTrue(b.privacy_scan()["clean"])

    def test_manifest_counts_match_synthetic_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "dedao-review/raw/audio"
            transcripts = root / "dedao-review/raw/transcripts"
            audio.mkdir(parents=True); transcripts.mkdir(parents=True)
            (audio / "manifest.json").write_text(json.dumps([
                {"note_id": b.SLICE_NOTE_ID, "audio": {"sha256": None}},
                {"note_id": "x", "audio": {"sha256": "abc"}},
                {"note_id": "y", "audio": None},
            ]), encoding="utf-8")
            (audio / "synthetic.mp3").write_bytes(b"fixture")
            (transcripts / "x.json").write_text("{}", encoding="utf-8")
            original_open = io.open
            def guarded_open(file, *args, **kwargs):
                if str(file).lower().endswith(".mp3"):
                    raise AssertionError("audio must only be stat'ed")
                return original_open(file, *args, **kwargs)
            with ExitStack() as stack:
                stack.enter_context(patch.object(b, "DOCS", root))
                stack.enter_context(patch("io.open", side_effect=guarded_open))
                stack.enter_context(patch.object(b, "sha256_file", side_effect=AssertionError("no audio hash")))
                stack.enter_context(patch.object(socket, "socket", side_effect=AssertionError("no network")))
                stack.enter_context(patch.object(subprocess, "Popen", side_effect=AssertionError("no decoder/process")))
                result = b.check_manifest()
            self.assertEqual((result["manifestEntries"], result["sha256NullEntries"], result["sha256PresentEntries"], result["audioMissingEntries"]), (3, 1, 1, 1))
            self.assertEqual((result["mp3Files"], result["mp3Bytes"], result["transcriptSnapshots"]), (1, 7, 1))
            self.assertFalse(result["audioOpenedOrDecoded"])
            self.assertEqual(result["networkCalls"], 0)

    def test_text_read_hash_and_stat_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "fixture.txt"
            p.write_text("synthetic", encoding="utf-8")
            self.assertEqual(p.stat().st_size, 9)
            self.assertEqual(len(b.sha256_file(p)), 64)
            self.assertEqual(p.read_text(encoding="utf-8"), "synthetic")


def u16_len(value):
    return len(value.encode("utf-16-le")) // 2


def u16_index(text, needle):
    return u16_len(text[: text.index(needle)])


def mapping(mapping_id, excerpt, start, end, status="locator_declared"):
    return {
        "mappingId": mapping_id,
        "knowledgeId": "kp-" + mapping_id,
        "transcript": {"start": start, "end": end, "excerpt": excerpt, "status": status},
    }


def write_inputs(root, text, items):
    text_path = root / "bound-text.txt"
    map_path = root / "source-map.json"
    text_path.write_text(text, encoding="utf-8")
    map_path.write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
    return text_path, map_path


class LocatorCheckTests(unittest.TestCase):
    def run_check(self, text, items):
        with tempfile.TemporaryDirectory() as tmp:
            text_path, map_path = write_inputs(Path(tmp), text, items)
            return b.check_offsets(text_path, map_path)

    def test_window_fully_containing_excerpt_is_verified(self):
        text = "开场白。甲片段内容。结尾。"
        excerpt = "甲片段内容"
        start = u16_index(text, "。" + excerpt + "。")
        end = start + u16_len("。" + excerpt + "。")
        result = self.run_check(text, [mapping("m-ok", excerpt, start, end)])
        item = result["items"][0]
        self.assertEqual(item["result"], "verified")
        self.assertTrue(item["windowInTextRange"])
        self.assertEqual((result["verified"], result["unverified"], result["total"]), (1, 0, 1))

    def test_excerpt_elsewhere_is_unverified_with_found_index(self):
        text = "甲片段内容；中段文字；甲片段内容。"
        excerpt = "甲片段内容"
        start = u16_index(text, "中段文字")
        end = start + u16_len("中段文字")
        result = self.run_check(text, [mapping("m-miss", excerpt, start, end)])
        item = result["items"][0]
        self.assertEqual(item["result"], "unverified")
        self.assertEqual(item["excerptFoundAtCharIndex"], 0)
        self.assertEqual((result["verified"], result["unverified"]), (0, 1))

    def test_missing_locator_fields_are_no_locator(self):
        text = "abcdef"
        items = [
            {"mappingId": "m-no-start", "knowledgeId": "k1",
             "transcript": {"start": None, "end": 3, "excerpt": "abc", "status": "text_only"}},
            {"mappingId": "m-no-end", "knowledgeId": "k2",
             "transcript": {"start": 0, "end": None, "excerpt": "abc", "status": "text_only"}},
            {"mappingId": "m-no-excerpt", "knowledgeId": "k3",
             "transcript": {"start": 0, "end": 3, "excerpt": "", "status": "text_only"}},
        ]
        result = self.run_check(text, items)
        self.assertEqual([item["result"] for item in result["items"]], ["no_locator"] * 3)
        self.assertEqual((result["verified"], result["unverified"], result["total"]), (0, 3, 3))

    def test_excerpt_crossing_window_boundary_is_unverified(self):
        text = "abcdefghij"
        result = self.run_check(text, [mapping("m-edge", "defg", 3, 5)])
        item = result["items"][0]
        self.assertEqual(item["result"], "unverified")
        self.assertTrue(item["windowInTextRange"])
        self.assertEqual(item["excerptFoundAtCharIndex"], 3)

    def test_utf16_offsets_with_chinese_and_emoji(self):
        text = "开头😀药物靶点😀结尾"
        excerpt = "药物靶点😀"
        start = u16_index(text, excerpt)
        end = start + u16_len(excerpt)
        self.assertNotEqual(u16_len(text), len(text))
        self.assertEqual(start, 4)  # 开头=2 units，😀=2 units
        self.assertEqual(len(text[: text.index(excerpt)]), 3)  # Python 字符数少 1
        result = self.run_check(text, [mapping("m-emoji", excerpt, start, end)])
        item = result["items"][0]
        self.assertEqual(item["result"], "verified")
        self.assertEqual(item["phaseAStatus"], "locator_declared")

    def test_emoji_surrogate_half_boundaries_are_unverified_not_crashes(self):
        text = "前😀后"
        result = self.run_check(text, [mapping("m-start-half", "😀", 2, 4), mapping("m-end-half", "😀", 1, 2)])
        self.assertEqual([item["result"] for item in result["items"]], ["unverified", "unverified"])
        self.assertEqual((result["verified"], result["unverified"]), (0, 2))

    def test_summary_fields_and_no_excerpt_body_in_items(self):
        text = "甲乙丙丁；戊己庚辛。"
        items = [
            mapping("m-ok", "甲乙丙丁", 0, 4),
            mapping("m-miss", "戊己庚辛", 0, 4),
            {"mappingId": "m-none", "knowledgeId": "k3",
             "transcript": {"start": None, "end": None, "excerpt": "", "status": "text_only"}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            text_path, map_path = write_inputs(Path(tmp), text, items)
            result = b.check_offsets(text_path, map_path)
            self.assertEqual(result["inputs"]["textSha256"], b.sha256_file(text_path))
            self.assertEqual(result["inputs"]["textPath"], str(text_path))
            self.assertEqual(result["inputs"]["mapPath"], str(map_path))
        self.assertEqual(result["total"], 3)
        self.assertEqual(result["verified"] + result["unverified"], result["total"])
        self.assertEqual(result["unverifiedIds"], ["m-miss", "m-none"])
        for key in ["method", "offsetEncoding", "textChars", "total", "verified", "unverified", "unverifiedIds", "items", "inputs"]:
            self.assertIn(key, result)
        expected_item_keys = {"mappingId", "knowledgeId", "phaseAStatus", "window", "excerptChars", "windowChars",
                              "windowInTextRange", "excerptFoundAtCharIndex", "result", "note"}
        for item in result["items"]:
            self.assertTrue({"mappingId", "knowledgeId", "phaseAStatus", "window", "excerptChars", "result"} <= set(item))
            self.assertNotIn("excerpt", item)
            self.assertTrue(set(item) <= expected_item_keys)
            dumped = json.dumps(item, ensure_ascii=False)
            self.assertNotIn("甲乙丙丁", dumped)
            self.assertNotIn("戊己庚辛", dumped)
        self.assertEqual(result["inputs"]["textChars"], u16_len(text))


    def test_default_paths_come_from_module_globals(self):
        text = "全局默认绑定文本"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            text_path, _ = write_inputs(root, text, [mapping("m-default", "绑定文本", 4, 8)])
            with patch.object(b, "DOCS", root), patch.object(b, "SLICE_TEXT", Path("bound-text.txt")), \
                    patch.object(b, "PHASE_A", root):
                result = b.check_offsets()
        self.assertEqual(result["items"][0]["result"], "verified")
        self.assertEqual(result["inputs"]["textPath"], str(text_path))


if __name__ == "__main__":
    unittest.main()
