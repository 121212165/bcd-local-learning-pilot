import copy
import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("c_pipeline", ROOT / "scripts" / "c_pipeline.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


def cases(draft, sample):
    result = []
    def change(name, path, value=None, delete=False, input_case=False, expected="rejected"):
        d, s = copy.deepcopy(draft), copy.deepcopy(sample)
        obj = s if input_case else d
        for key in path[:-1]:
            obj = obj[key]
        if delete:
            del obj[path[-1]]
        else:
            obj[path[-1]] = value
        result.append((name, d, s, expected))
    for field in ("schemaVersion", "schemaRef", "syntheticNotice", "createdAt", "sourceDocs", "request"):
        change("input_missing_" + field, [field], delete=True, input_case=True)
    for path, value in [(["unexpected"], "hidden"), (["sourceDocs"], []), (["sourceDocs", 0], None),
                        (["sourceDocs", 0, "allowedRefRange", "start"], False),
                        (["sourceDocs", 0, "text"], " "), (["request", "maxClaims"], True),
                        (["request", "maxClaims"], -1), (["request", "maxClaims"], 2),
                        (["request", "requiredDraftFields"], [None]),
                        (["request", "requiredDraftFields"], ["hiddenRequired"])]:
        change("input_" + repr(path) + repr(value), path, value, input_case=True)
    for field in c.REQUIRED_DRAFT_FIELDS:
        change("draft_missing_" + field, [field], delete=True)
        change("draft_null_" + field, [field], None)
    for section in ("explanation", "commonMistake"):
        for value in (None, [], {}, "bad"):
            change(section + repr(value), [section], value)
        change(section + "_blank", [section, "text"], " ")
        for value in (None, [], [None], [{}]):
            change(section + "_refs_" + repr(value), [section, "sourceRefs"], value)
    for path, value in [(["hiddenContent"], {"text":"uncited"}),
                        (["knowledgePoint", "claims"], []),
                        (["knowledgePoint", "claims"], [None]),
                        (["knowledgePoint", "claims", 0, "text"], " "),
                        (["knowledgePoint", "claims", 0, "sourceRef", "start"], True),
                        (["knowledgePoint", "claims", 0, "sourceRef", "sourceId"], "S404"),
                        (["knowledgePoint", "claims", 0, "sourceRef", "end"], 99999),
                        (["knowledgePoint", "claims", 0, "sourceRef", "quote"], "wrong"),
                        (["mcq", "explanation", "sourceRefs"], []),
                        (["mcq", "explanation", "sourceRefs"], None),
                        (["mcq", "options", 0, "text"], " "),
                        (["mcq", "options", 0], None),
                        (["mcq", "answer"], "Z"), (["mcq", "stem"], " "),
                        (["mcq", "explanation", "hidden"], "uncited"),
                        (["unsupportedFields", 0, "text"], "hidden claim"),
                        (["review", "required"], False),
                        (["review", "reviewedAt"], "yesterday")]:
        change(repr(path) + repr(value), path, value)
    change("mcq_missing_refs", ["mcq", "explanation", "sourceRefs"], delete=True)
    for malformed in (None, [], "bad", 1):
        result.append(("malformed_" + repr(malformed), malformed, copy.deepcopy(sample), "rejected"))
    for registered in (False, True):
        d = copy.deepcopy(draft)
        d["knowledgePoint"]["claims"][0]["support"] = "unsupported"
        d["knowledgePoint"]["claims"][0]["sourceRef"] = None
        if registered:
            d["unsupportedFields"].append({"claimId":"synth-c1", "field":"claim", "support":"unsupported", "reason":"no support"})
        result.append(("unsupported_registered_" + str(registered), copy.deepcopy(d), copy.deepcopy(sample), "blocked_pending_review"))
        d["draftStatus"] = "published"
        d["review"] = {"required":True, "reviewer":"human", "reviewedAt":"2026-11-26T12:00:00+08:00", "medicalReviewStatus":"passed"}
        result.append(("unsupported_publish_" + str(registered), d, copy.deepcopy(sample), "rejected"))
    for value in ("yesterday", "2026-02-30T12:00:00+08:00", "2026-11-26", "2026-11-26T12:00:00", None):
        d = copy.deepcopy(draft)
        d["draftStatus"] = "published"
        d["review"] = {"required":True, "reviewer":"human", "reviewedAt":value, "medicalReviewStatus":"passed"}
        result.append(("bad_publish_date_" + repr(value), d, copy.deepcopy(sample), "rejected"))
    reviewed = copy.deepcopy(draft)
    reviewed["draftStatus"] = "published"
    reviewed["review"] = {"required":True, "reviewer":"human", "reviewedAt":"2026-11-26T12:00:00+08:00",
                          "medicalReviewStatus":"passed", "contentSha256": c.content_sha256(reviewed)}
    hash_mutations = [
        ("review_hash_wrong", lambda d: d["review"].__setitem__("contentSha256", "0" * 64)),
        ("review_hash_missing", lambda d: d["review"].__setitem__("contentSha256", None)),
        ("review_hash_bad_format", lambda d: d["review"].__setitem__("contentSha256", "ABC")),
        ("review_hash_upper_hex", lambda d: d["review"].__setitem__("contentSha256", c.content_sha256(d).upper())),
        ("review_hash_drift_knowledge_point", lambda d: d["knowledgePoint"].__setitem__("title", "改后标题")),
        ("review_hash_drift_mcq", lambda d: d["mcq"].__setitem__("stem", "改后题干")),
        ("review_hash_drift_mcq_option", lambda d: d["mcq"]["options"][0].__setitem__("text", "改后选项")),
    ]
    for name, mutate in hash_mutations:
        d = copy.deepcopy(reviewed)
        mutate(d)
        result.append((name, d, copy.deepcopy(sample), "rejected"))
    forged = copy.deepcopy(draft)
    forged["review"]["contentSha256"] = "f" * 64
    result.append(("unpublished_forged_hash", forged, copy.deepcopy(sample), "rejected"))
    return result


class CPipelineRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = json.loads((ROOT / "C-sample-input.json").read_text(encoding="utf-8"))
        cls.draft = json.loads((ROOT / "C-content-draft.json").read_text(encoding="utf-8"))

    def test_negative_matrix(self):
        for name, draft, sample, expected in cases(self.draft, self.sample):
            with self.subTest(case=name):
                try:
                    actual = c.evaluate(draft, sample)["result"]
                except Exception as exc:
                    self.fail("validator crashed: " + repr(exc))
                self.assertEqual(expected, actual)

    def test_disk_schema_controls_validation(self):
        schema = copy.deepcopy(c.SCHEMA)
        schema["properties"]["sampleId"] = {"const":"changed-on-disk"}
        with patch.object(Path, "read_text", return_value=json.dumps(schema)):
            self.assertTrue(c.check_sample(self.sample))

    def test_positive_template_and_reviewed(self):
        self.assertEqual("pass", c.evaluate(self.draft, self.sample)["result"])
        draft = copy.deepcopy(self.draft)
        draft["draftStatus"] = "published"
        draft["review"] = {"required":True, "reviewer":"human", "reviewedAt":"2026-11-26T12:00:00+08:00",
                           "medicalReviewStatus":"passed"}
        draft["review"]["contentSha256"] = c.content_sha256(draft)
        self.assertEqual("pass", c.evaluate(draft, self.sample)["result"])

    def test_content_hash_is_canonical_and_public(self):
        digest = c.content_sha256(self.draft)
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        reordered = dict(reversed(list(self.draft.items())))
        self.assertEqual(digest, c.content_sha256(reordered))
        self.assertEqual(digest, c.content_sha256({**self.draft, "draftStatus": "published",
                                                   "review": {"required": True}}))
        self.assertNotEqual(digest, c.content_sha256({**self.draft, "templateVersion": "c-sample-template-v2"}))
        review_schema = c.DRAFT_SCHEMA["properties"]["review"]
        self.assertEqual({"type": ["string", "null"]}, review_schema["properties"]["contentSha256"])
        self.assertNotIn("contentSha256", review_schema["required"])
        self.assertIs(False, review_schema["additionalProperties"])

    def test_review_hash_invalidated_by_content_edit(self):
        draft = copy.deepcopy(self.draft)
        draft["draftStatus"] = "published"
        draft["review"] = {"required":True, "reviewer":"human", "reviewedAt":"2026-11-26T12:00:00+08:00",
                           "medicalReviewStatus":"passed", "contentSha256": c.content_sha256(draft)}
        self.assertEqual("pass", c.evaluate(draft, self.sample)["result"])
        for label, mutate in [("knowledgePoint.title", lambda d: d["knowledgePoint"].__setitem__("title", "改后标题")),
                              ("knowledgePoint.claims", lambda d: d["knowledgePoint"]["claims"][0].__setitem__("text", "改后断言。")),
                              ("mcq.stem", lambda d: d["mcq"].__setitem__("stem", "改后题干")),
                              ("mcq.answer", lambda d: d["mcq"].__setitem__("answer", "A")),
                              ("mcq.option", lambda d: d["mcq"]["options"][1].__setitem__("text", "改后选项"))]:
            with self.subTest(field=label):
                tampered = copy.deepcopy(draft)
                mutate(tampered)
                outcome = c.evaluate(tampered, self.sample)
                self.assertEqual("rejected", outcome["result"])
                self.assertIn("review_content_hash_mismatch", outcome["errors"])

    def test_publish_requires_content_hash(self):
        base = {"required":True, "reviewer":"human", "reviewedAt":"2026-11-26T12:00:00+08:00",
                "medicalReviewStatus":"passed"}
        draft = copy.deepcopy(self.draft)
        draft["draftStatus"] = "published"
        draft["review"] = dict(base)
        outcome = c.evaluate(draft, self.sample)
        self.assertEqual("rejected", outcome["result"])
        self.assertIn("review_content_hash_required", outcome["errors"])
        self.assertNotIn("review_content_hash_mismatch", outcome["errors"])

        correct = c.content_sha256(draft)
        for value in ("0" * 64, "f" * 64, correct.upper(), correct[:-1] + ("0" if correct[-1] != "0" else "1"),
                      "ABC", "", "g" * 64):
            with self.subTest(value=value):
                forged = copy.deepcopy(draft)
                forged["review"] = dict(base, contentSha256=value)
                outcome = c.evaluate(forged, self.sample)
                self.assertEqual("rejected", outcome["result"])
                self.assertIn("review_content_hash_mismatch", outcome["errors"])

    def test_unpublished_draft_with_forged_hash_rejected(self):
        self.assertEqual("needs_human_review", self.draft["draftStatus"])
        for value in ("0" * 64, "f" * 64, "ABC"):
            with self.subTest(value=value):
                forged = copy.deepcopy(self.draft)
                forged["review"]["contentSha256"] = value
                outcome = c.evaluate(forged, self.sample)
                self.assertEqual("rejected", outcome["result"])
                self.assertIn("review_content_hash_mismatch", outcome["errors"])

    def test_draft_for_sample_does_not_fake_binding(self):
        generated = c.draft_for_sample(self.sample)
        self.assertIn("contentSha256", generated["review"])
        self.assertIsNone(generated["review"]["contentSha256"])
        self.assertEqual("pass", c.evaluate(generated, self.sample)["result"])

if __name__ == "__main__":
    unittest.main()
