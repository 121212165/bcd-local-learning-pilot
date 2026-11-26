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
        draft["review"] = {"required":True, "reviewer":"human", "reviewedAt":"2026-11-26T12:00:00+08:00", "medicalReviewStatus":"passed"}
        self.assertEqual("pass", c.evaluate(draft, self.sample)["result"])

if __name__ == "__main__":
    unittest.main()
