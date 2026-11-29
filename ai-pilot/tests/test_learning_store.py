import concurrent.futures
import importlib.util
import json
import concurrent.futures
import pathlib
import sqlite3
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from learning_contract import digest

STORE_PATH = ROOT / "scripts" / "learning_store.py"
spec = importlib.util.spec_from_file_location("learning_store", STORE_PATH)
store_module = importlib.util.module_from_spec(spec) if STORE_PATH.exists() else None
if store_module is not None:
    spec.loader.exec_module(store_module)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(store_module, "learning_store implementation is missing")
        self.temp = tempfile.TemporaryDirectory()
        self.path = pathlib.Path(self.temp.name) / "independent" / "learning.sqlite3"
        self.store = store_module.LearningStore(self.path)
        self.addCleanup(self._close_store)

    def _close_store(self):
        self.store.close()
        self.temp.cleanup()

    def test_initialization_templates_and_reopen(self):
        self.assertTrue(self.path.exists())
        self.store.add_template("v1", {"prompt": "first"})
        self.store.add_template("v2", {"prompt": "second"})
        with self.assertRaises(ValueError):
            self.store.add_template("v1", {"prompt": "replace"})
        with store_module.LearningStore(self.path) as other:
            self.assertEqual(other.get_template("v1")["content"], {"prompt": "first"})
            self.assertEqual(other.get_template("v2")["content_hash"], digest({"prompt": "second"}))

    def test_chain_edit_rollback_is_append_only(self):
        original = {"html": "original"}
        first = self.store.append_node("s1", "input", original)
        original["html"] = "mutated outside"
        candidate = self.store.append_node("s1", "candidate", {"html": "candidate"})
        edited = self.store.append_node("s1", "edit", {"html": "human"}, status="accepted")
        restored = self.store.rollback("s1", first["id"])
        nodes = self.store.list_nodes("s1")
        self.assertEqual([n["kind"] for n in nodes], ["input", "candidate", "edit", "rollback"])
        self.assertIsNone(first["parent_id"])
        self.assertEqual(candidate["parent_id"], first["id"])
        self.assertEqual(edited["parent_id"], candidate["id"])
        self.assertEqual(edited["status"], "accepted")
        self.assertEqual(restored["parent_id"], edited["id"])
        self.assertEqual(restored["rollback_target"], first["id"])
        self.assertEqual(restored["content"], {"html": "original"})
        self.assertEqual(restored["content_hash"], first["content_hash"])
        self.assertEqual(self.store.head("s1")["id"], restored["id"])
        self.assertTrue(all(n["created_at"] and n["session"] == "s1" for n in nodes))
        db = sqlite3.connect(self.path)
        try:
            for sql in ("UPDATE content_nodes SET status='changed'", "DELETE FROM content_nodes"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)
        finally:
            db.close()
        with self.assertRaises(ValueError):
            self.store.append_node("s1", "rollback", {})

    def test_session_isolation(self):
        first = self.store.append_node("s1", "input", {"private": "s1"})
        second = self.store.append_node("s2", "input", {"private": "s2"})
        self.assertEqual(self.store.list_nodes("s2"), [second])
        self.assertIsNone(self.store.get_node("s2", first["id"]))
        self.assertIsNone(self.store.head("empty"))
        with self.assertRaises(ValueError):
            self.store.rollback("s2", first["id"])
        self.assertEqual(self.store.head("s2"), second)

    def test_approval_binds_full_snapshot_and_consumes_once(self):
        preview = {"request": {"messages": ["private body"]}, "model": "m1", "options": {"x": 1}}
        token = self.store.create_approval("s1", preview)
        self.assertFalse(self.store.consume_approval("s2", token, preview))
        for changed in ({**preview, "model": "m2"}, {**preview, "options": {"x": 2}}, {**preview, "extra": True}):
            self.assertFalse(self.store.consume_approval("s1", token, changed))
        preview["request"]["messages"].append("changed")
        self.assertFalse(self.store.consume_approval("s1", token, preview))
        preview["request"]["messages"].pop()
        db = sqlite3.connect(self.path)
        try:
            row = db.execute("SELECT token_hash, preview_hash FROM approvals").fetchone()
            dump = "\n".join(db.iterdump())
        finally:
            db.close()
        self.assertEqual(row, (digest(token), digest(preview)))
        self.assertNotIn(token, dump)
        self.assertNotIn("private body", dump)
        self.assertTrue(self.store.consume_approval("s1", token, preview))
        self.assertFalse(self.store.consume_approval("s1", token, preview))

    def test_concurrent_approval_consumption_has_one_winner(self):
        preview = {"frozen": [1, 2, 3]}
        token = self.store.create_approval("s1", preview)
        def consume(_):
            with store_module.LearningStore(self.path) as other:
                return other.consume_approval("s1", token, preview)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(consume, range(8))), 1)

    def test_version_provenance_references_stable_version_id_and_excludes_secrets(self):
        version = self.store.add_version("v1", "标题", "正文")
        record = self.store.add_version_provenance(
            version["id"], "generated", source_version_id=version["id"], template_id="card-v1",
            prompt_id="recall", model="m1", provider="deepseek", status="draft")
        self.assertEqual(version["id"], record["version_id"])
        self.assertEqual([record], self.store.list_version_provenance(version["id"]))
        self.assertNotIn("api_key", json.dumps(record))
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.add_version_provenance(999, "generated")

    def test_audit_only_hashes_and_typed_metadata(self):
        secret = "BODY-AND-API-KEY-DO-NOT-LOG"
        self.store.append_node("s1", "input", {"text": secret})
        event = self.store.record_event("s1", "generation", content_hash=digest(secret),
                                        template_version="v1", provider="synthetic", model="synthetic-v1",
                                        status="failed", error_code="provider_error", attempt=2,
                                        usage={"input_tokens": 12, "output_tokens": 3})
        self.assertEqual(self.store.list_events("s1"), [event])
        self.assertEqual(self.store.list_events("s2"), [])
        for field in ("content", "messages", "api_key", "token", "error"):
            with self.assertRaises(TypeError):
                self.store.record_event("s1", "generation", **{field: secret})
        with self.assertRaises(ValueError):
            self.store.record_event("s1", "generation", usage={"text": secret})
        with self.assertRaises(ValueError):
            self.store.record_event("s1", "generation", error_code=secret + " raw error body")
        db = sqlite3.connect(self.path)
        try:
            raw = db.execute("SELECT * FROM events").fetchall()
        finally:
            db.close()
        self.assertNotIn(secret, json.dumps(raw))
        self.assertNotIn(secret, json.dumps(event))
        self.assertEqual(event["usage"], {"input_tokens": 12, "output_tokens": 3})


if __name__ == "__main__":
    unittest.main()
