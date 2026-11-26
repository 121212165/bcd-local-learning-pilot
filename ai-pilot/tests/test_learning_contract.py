import importlib.util
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("learning_contract", ROOT / "scripts" / "learning_contract.py")
contract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contract)

SAMPLE = {"synthetic": True, "sourceDocs": [{"sourceId": "S1", "synthetic": True, "text": "A😀BC", "allowedRefRange": {"start": 0, "end": 6}, "path": "secret"}], "history": ["private"]}

class ContractTests(unittest.TestCase):
    def test_task_whitelist_and_mixed_reject(self):
        for task in ("整理学习知识点", "生成学习内容", "修改学习内容", "生成复习材料"):
            self.assertEqual(contract.classify_task(task), task)
        with self.assertRaises(contract.ContractError): contract.classify_task("生成学习内容并整理学习知识点")
        with self.assertRaises(contract.ContractError): contract.classify_task("写代码")

    def test_canonical_and_digest(self):
        self.assertEqual(contract.canonical({"b": 1, "a": 2}), '{"a":2,"b":1}')
        self.assertEqual(contract.digest({"a": 2}), contract.hashlib.sha256(b'{"a":2}').hexdigest())

    def test_request_is_minimal_and_versioned(self):
        for version in ("learning-html-v1", "learning-html-v2"):
            req = contract.build_request(SAMPLE, "生成学习内容", version)
            self.assertEqual(set(req), {"provider", "model", "purpose", "taskType", "promptVersion", "messages", "temperature", "contract"})
            self.assertEqual(req["provider"], "synthetic")
            self.assertEqual(req["messages"][0]["content"], contract.TEMPLATES[version])
            self.assertNotIn("secret", json.dumps(req))
            self.assertNotIn("private", json.dumps(req))
        bad = {**SAMPLE, "sourceDocs": [{**SAMPLE["sourceDocs"][0], "synthetic": False}]}
        with self.assertRaises(contract.ContractError): contract.build_request(bad, "生成学习内容")

    def test_candidate_validates_refs_utf16_and_html(self):
        c = {"html": "<!doctype html><html><head><title>题</title></head><body><main><p>A😀</p></main></body></html>", "suggestion": "建议", "sourceRefs": [{"sourceId": "S1", "start": 1, "end": 3, "quote": "😀"}]}
        self.assertEqual(contract.validate_candidate(c, SAMPLE), c)
        for html in ("<script>alert(1)</script>", "<p onclick='x'>x</p>", "<img src='https://x'>", "<p title='&#x6f;nclick'>x</p>", "<html><head></head><body><p>x", "<html><head></head><body><p><b>x</p></b></body></html>", "<!doctype html><html><head></head><body><!--x--></body></html>", "<html><head></head><body><a href='x'>x</a></body></html>"):
            with self.subTest(html=html), self.assertRaises(contract.ContractError): contract.validate_candidate({**c, "html": html}, SAMPLE)
        with self.assertRaises(contract.ContractError): contract.validate_candidate({**c, "extra": 1}, SAMPLE)

    def test_suggestion_length_and_ref_boundaries(self):
        for length, valid in ((499, True), (500, True), (501, False)):
            candidate = {"html": "<!doctype html><html><head></head><body></body></html>", "suggestion": "x" * length, "sourceRefs": [{"sourceId": "S1", "start": 1, "end": 3, "quote": "😀"}]}
            if valid: contract.validate_candidate(candidate, SAMPLE)
            else:
                with self.assertRaises(contract.ContractError): contract.validate_candidate(candidate, SAMPLE)
        for ref in ({"sourceId": "S1", "start": 2, "end": 3, "quote": ""}, {"sourceId": "S1", "start": 1, "end": 7, "quote": "😀"}, {"sourceId": "S1", "start": 1, "end": 3, "quote": "XX"}):
            with self.subTest(ref=ref), self.assertRaises(contract.ContractError): contract.validate_candidate({"html": "<!doctype html><html><head></head><body></body></html>", "suggestion": "", "sourceRefs": [ref]}, SAMPLE)

if __name__ == "__main__": unittest.main()
