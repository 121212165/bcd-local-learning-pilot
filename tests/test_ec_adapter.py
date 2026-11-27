# -*- coding: utf-8 -*-
"""E→C 适配器测试：全部使用 tempfile，不在项目目录内写产物。"""
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


c = load("c_pipeline", "scripts/c_pipeline.py")
ec = load("ec_adapter", "scripts/ec_adapter.py")

TEXT3 = "合成资料把步骤甲写成第一步。步骤乙不改变总量！步骤丙与时间无关；"


def make_item(item_id, locator=None, state="ready", synthetic=True,
              origin="synthetic_fixture", source_type="local_text", artifacts=None):
    return {
        "itemId": item_id,
        "sourceType": source_type,
        "processingState": state,
        "synthetic": synthetic,
        "sourceLocator": locator or "",
        "derivedArtifacts": list(artifacts or []),
        "provenance": {"originKind": origin},
    }


def make_run(items, generated_at="2026-11-27T09:30:00+08:00"):
    return {"generatedAt": generated_at, "items": items}


class EcAdapterTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = self.base / "root"
        self.out = self.base / "out"
        self.root.mkdir()
        self.out.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_local_text_ready_item(self):
        (self.root / "notes.txt").write_text(TEXT3, encoding="utf-8")
        run = make_run([make_item("item-001", "notes.txt")])
        sample, report = ec.build_sample(run, self.out, root_dir=self.root)
        self.assertIsNotNone(sample)
        self.assertEqual([], c.check_sample(sample))
        self.assertEqual(1, report["accepted"])
        self.assertEqual([], report["skipped"])
        doc = sample["sourceDocs"][0]
        self.assertEqual("e-item-001", doc["sourceId"])
        self.assertEqual("synthetic_segment", doc["docType"])
        self.assertTrue(doc["synthetic"])
        self.assertEqual(TEXT3, doc["text"])
        self.assertEqual(hashlib.sha256(TEXT3.encode("utf-8")).hexdigest(), doc["sha256"])
        self.assertEqual({"start": 0, "end": c.u16_len(TEXT3)}, doc["allowedRefRange"])
        self.assertEqual(c.SCHEMA["properties"]["sourceDocs"]["items"]["properties"]
                         ["offsetEncoding"]["const"], doc["offsetEncoding"])
        self.assertEqual("2026-11-27T09:30:00+08:00", sample["createdAt"])

    def test_02_converted_text_artifact(self):
        artifact_path = self.out / "artifacts" / "converted.txt"
        artifact_path.parent.mkdir()
        artifact_path.write_bytes((TEXT3 + "第四句来自转换工件。\n").encode("utf-8"))
        item = make_item("item-002", "withheld:pending", source_type="local_text",
                         artifacts=[{"kind": "converted_text",
                                     "relativePath": "artifacts/converted.txt"}])
        sample, report = ec.build_sample(make_run([item]), self.out)
        self.assertEqual(1, report["accepted"])
        self.assertEqual(TEXT3 + "第四句来自转换工件。\n", sample["sourceDocs"][0]["text"])
        self.assertEqual([], c.check_sample(sample))

    def test_03_real_item_is_skipped(self):
        (self.root / "notes.txt").write_text(TEXT3, encoding="utf-8")
        (self.root / "real.txt").write_text("真实资料不得进入 C。\n", encoding="utf-8")
        run = make_run([
            make_item("item-003", "notes.txt"),
            make_item("real-003", "real.txt", state="blocked", synthetic=False, origin="user_import"),
        ])
        sample, report = ec.build_sample(run, self.out, root_dir=self.root)
        self.assertIsNotNone(sample)
        self.assertEqual(["e-item-003"], [doc["sourceId"] for doc in sample["sourceDocs"]])
        self.assertNotIn("e-real-003", [doc["sourceId"] for doc in sample["sourceDocs"]])
        self.assertEqual([{"itemId": "real-003", "reason": "real_input_not_permitted"}],
                         report["skipped"])

    def test_unready_and_incomplete_provenance_items_never_enter_c(self):
        (self.root / "notes.txt").write_text(TEXT3, encoding="utf-8")
        items = [
            make_item("not-ready", "notes.txt", state="processing"),
            make_item("not-synthetic", "notes.txt", synthetic=False),
            make_item("wrong-origin", "notes.txt", origin="user_import"),
            {key: value for key, value in make_item("missing-origin", "notes.txt").items() if key != "provenance"},
        ]
        sample, report = ec.build_sample(make_run(items), self.out, root_dir=self.root)
        self.assertIsNone(sample)
        self.assertEqual(0, report["accepted"])
        self.assertEqual(4, len(report["skipped"]))

    def test_04_artifact_path_escape_is_fatal(self):
        (self.base / "escape.txt").write_text(TEXT3, encoding="utf-8")
        item = make_item("item-004", "withheld:pending",
                         artifacts=[{"kind": "converted_text", "relativePath": "../escape.txt"}])
        with self.assertRaises(ec.AdapterError) as caught:
            ec.build_sample(make_run([item]), self.out)
        self.assertEqual("artifact_path_escape", caught.exception.reason)

    def test_05_same_input_same_bytes(self):
        (self.root / "notes.txt").write_text(TEXT3, encoding="utf-8")
        run = make_run([make_item("item-005", "notes.txt")], generated_at="2026-11-27T09:30:00+08:00")
        first, _ = ec.build_sample(run, self.out, root_dir=self.root)
        second, _ = ec.build_sample(run, self.out, root_dir=self.root)
        dump = lambda value: json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
        self.assertEqual(dump(first), dump(second))

    def test_06_closed_loop_reaches_pass(self):
        (self.root / "notes.txt").write_text(TEXT3, encoding="utf-8")
        sample, report = ec.build_sample(make_run([make_item("item-006", "notes.txt")]),
                                         self.out, root_dir=self.root)
        self.assertEqual(1, report["accepted"])
        self.assertEqual(3, len(c.sample_sentences(sample)))
        draft = c.draft_for_sample(sample)
        self.assertEqual("needs_human_review", draft["draftStatus"])
        self.assertEqual([], draft["unsupportedFields"])
        self.assertEqual(3, len(draft["knowledgePoint"]["claims"]))
        self.assertEqual({"required": True, "reviewer": None, "reviewedAt": None,
                          "medicalReviewStatus": "not_performed", "contentSha256": None}, draft["review"])
        self.assertEqual("pass", c.evaluate(draft, sample)["result"])

    def test_07_blank_or_empty_text_is_rejected(self):
        for name, payload in (("blank.txt", b"  \n\t\r\n"), ("empty.txt", b"")):
            with self.subTest(file=name):
                (self.root / name).write_bytes(payload)
                sample, report = ec.build_sample(
                    make_run([make_item("item-007", name)]), self.out, root_dir=self.root)
                self.assertIsNone(sample)
                self.assertEqual(0, report["accepted"])
                self.assertEqual([{"itemId": "item-007", "reason": "missing_source"}],
                                 report["skipped"])

        (self.root / "blank.txt").write_bytes(b"  \n\t\r\n")
        run = make_run([make_item("item-007", "blank.txt")])
        (self.out / "import-run.json").write_text(json.dumps(run, ensure_ascii=False),
                                                  encoding="utf-8")
        generated = self.out / "generated.json"
        completed = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts" / "ec_adapter.py"), "build",
             "--import-run", str(self.out / "import-run.json"), "--out", str(generated),
             "--root-dir", str(self.root)],
            cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(2, completed.returncode)
        self.assertFalse(generated.exists())

    def test_cli_rejects_output_outside_import_run_root(self):
        (self.root / "notes.txt").write_text(TEXT3, encoding="utf-8")
        run = make_run([make_item("item-escape", "notes.txt")])
        (self.out / "import-run.json").write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")
        escaped = self.base / "outside.json"
        completed = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts" / "ec_adapter.py"), "build",
             "--import-run", str(self.out / "import-run.json"), "--out", str(escaped),
             "--root-dir", str(self.root)],
            cwd=str(ROOT), capture_output=True, text=True)
        self.assertNotEqual(0, completed.returncode)
        self.assertFalse(escaped.exists())

    def test_08_cli_build_writes_sample(self):
        (self.root / "notes.txt").write_text(TEXT3, encoding="utf-8")
        run = make_run([make_item("item-008", "notes.txt")])
        (self.out / "import-run.json").write_text(json.dumps(run, ensure_ascii=False),
                                                  encoding="utf-8")
        generated = self.out / "C-sample-input.generated.json"
        completed = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts" / "ec_adapter.py"), "build",
             "--import-run", str(self.out / "import-run.json"), "--out", str(generated),
             "--root-dir", str(self.root)],
            cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(0, completed.returncode, completed.stderr)
        sample = json.loads(generated.read_text(encoding="utf-8"))
        self.assertEqual([], c.check_sample(sample))
        self.assertEqual(1, json.loads(completed.stdout)["accepted"])


class DraftFromSampleTests(unittest.TestCase):
    def test_build_from_sample_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            sample = {
                "schemaVersion": "1.0", "schemaRef": "C-input-schema.json",
                "sampleId": "ec-test", "synthetic": True,
                "syntheticNotice": "合成结构演示，非医学事实。", "createdAt": "2026-11-27T09:30:00+08:00",
                "sourceDocs": [{"sourceId": "S1", "docType": "synthetic_segment", "synthetic": True,
                                "text": TEXT3, "sha256": hashlib.sha256(TEXT3.encode()).hexdigest(),
                                "offsetEncoding": c.SCHEMA["properties"]["sourceDocs"]["items"]
                                ["properties"]["offsetEncoding"]["const"],
                                "allowedRefRange": {"start": 0, "end": c.u16_len(TEXT3)}}],
                "request": {"targetType": "knowledge_explanation+common_mistake+single_choice",
                            "requiredDraftFields": ["knowledgePoint", "explanation",
                                                    "commonMistake", "mcq", "review"],
                            "maxClaims": 6, "outputLanguage": "zh-CN"},
                "citationPolicy": "仅合成结构演示。",
            }
            sample_path = base / "sample.json"
            sample_path.write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
            out_dir = base / "c-out"
            completed = subprocess.run(
                [sys.executable, "-B", str(ROOT / "scripts" / "c_pipeline.py"),
                 "build-from-sample", "--sample", str(sample_path), "--out-dir", str(out_dir)],
                cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(0, completed.returncode, completed.stderr)
            written_sample = json.loads((out_dir / "C-sample-input.json").read_text(encoding="utf-8"))
            written_draft = json.loads((out_dir / "C-content-draft.json").read_text(encoding="utf-8"))
            self.assertEqual("ec-test", written_sample["sampleId"])
            self.assertEqual("pass", c.evaluate(written_draft, written_sample)["result"])

    def test_invalid_sample_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            sample = {"schemaVersion": "1.0"}
            sample_path = base / "bad.json"
            sample_path.write_text(json.dumps(sample), encoding="utf-8")
            out_dir = base / "c-out"
            completed = subprocess.run(
                [sys.executable, "-B", str(ROOT / "scripts" / "c_pipeline.py"),
                 "build-from-sample", "--sample", str(sample_path), "--out-dir", str(out_dir)],
                cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(1, completed.returncode)
            self.assertFalse((out_dir / "C-content-draft.json").exists())


if __name__ == "__main__":
    unittest.main()
