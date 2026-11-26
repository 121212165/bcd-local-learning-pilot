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


if __name__ == "__main__":
    unittest.main()
