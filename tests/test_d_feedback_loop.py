import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('d_loop', Path(__file__).resolve().parents[1] / 'scripts/d_feedback_loop.py')
d = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(d)


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old = d.ROOT, d.PILOT
        self.addCleanup(lambda: (setattr(d, 'ROOT', old[0]), setattr(d, 'PILOT', old[1])))
        d.ROOT = Path(self.tmp.name)
        d.PILOT = d.ROOT / 'bcd-local-pilot'
        d.PILOT.mkdir()
        self.map = {'schemaVersion': '1.0', 'items': [{'mappingId': 'm1', 'knowledgeId': 'k1', 'review': {'transcriptLocator': d.VERIFIED_LOCATOR}, 'transcript': {'start': 0, 'end': 1}}]}
        self.c = {'draftId': 'c1', 'templateVersion': 'v1', 'synthetic': True}
        mp = d.ROOT / d.PHASE_A_REL
        mp.parent.mkdir()
        mp.write_text(json.dumps(self.map), encoding='utf-8')
        cp = d.PILOT / 'C-content-draft.json'
        cp.write_text(json.dumps(self.c), encoding='utf-8')
        self.doc = {'schemaVersion': '1.0', 'phase': 'D', 'synthetic': True, 'syntheticNotice': 'synthetic only', 'frozenAt': '2026-01-01T00:00:00+08:00', 'contentBindings': {'phaseAMap': {'path': d.PHASE_A_REL, 'schemaVersion': '1.0', 'sha256': d.sha256_file(mp)}, 'cDraft': {'path': d.C_DRAFT_REL, 'draftId': 'c1', 'templateVersion': 'v1', 'sha256': d.sha256_file(cp)}}, 'questions': [{'questionId': 'q1', 'synthetic': True, 'contentMode': 'pointer_only', 'stemPlaceholder': 'synthetic', 'deliveryStatus': 'placeholder_not_for_delivery', 'linkedMappingId': 'm1', 'knowledgeId': 'k1', 'mappingLocatorStatus': d.VERIFIED_LOCATOR, 'contentVersion': 'v1', 'sourceRefs': [{'artifact': d.PHASE_A_REL, 'pointer': 'items[m1]', 'sha256': d.sha256_file(mp), 'support': 'pointer_only'}]}], 'events': [self.event('e1', 'incorrect', 1), self.event('e2', 'correct', 2), self.event('e3', 'correct', 3)]}

    def event(self, eid, result, second):
        return {'eventId': eid, 'synthetic': True, 'questionId': 'q1', 'sessionId': 's1', 'result': result, 'errorCode': 'synthetic_concept_confusion' if result == 'incorrect' else None, 'occurredAt': f'2026-01-01T00:00:{second:02d}+08:00'}

    def reject(self, doc):
        out = d.evaluate(doc, self.map)
        self.assertTrue(out['errors'])
        for key in ('feedback', 'questionAggregates', 'knowledgeAggregates'):
            self.assertEqual(out[key], [], key)
        self.assertEqual(out['summary']['feedbackEntries'], 0)
        self.assertFalse(out['summary']['allTraceable'])

    def test_schema_mutations_rejected(self):
        cases = [None, [], 'bad', {}, {**self.doc, 'questions': None}, {**self.doc, 'events': {}}, {**self.doc, 'questions': [None]}, {**self.doc, 'events': [None]}]
        for field, value in [('schemaVersion', '2'), ('phase', 'C'), ('synthetic', 1), ('syntheticNotice', ''), ('frozenAt', 'bad'), ('contentBindings', None), ('questions', []), ('events', [])]:
            case = copy.deepcopy(self.doc); case[field] = value; cases.append(case)
        for case in cases:
            with self.subTest(case=str(case)[:70]): self.reject(case)

    def test_question_fields_rejected(self):
        mutations = [('questionId', []), ('synthetic', False), ('contentMode', 'text'), ('deliveryStatus', 'ready'), ('stemPlaceholder', ''), ('linkedMappingId', []), ('knowledgeId', 'wrong'), ('mappingLocatorStatus', 'forged'), ('contentVersion', 'old'), ('sourceRefs', []), ('sourceRefs', [{'pointer': 'items[other]'}])]
        for field, value in mutations:
            with self.subTest(field=field):
                case = copy.deepcopy(self.doc); case['questions'][0][field] = value; self.reject(case)
        case = copy.deepcopy(self.doc); case['questions'] *= 2; self.reject(case)
        for field in self.doc['questions'][0]:
            with self.subTest(missing=field):
                case = copy.deepcopy(self.doc); del case['questions'][0][field]; self.reject(case)

    def test_event_fields_rejected(self):
        for field, value in [('eventId', []), ('eventId', ''), ('questionId', 'unknown'), ('sessionId', None), ('result', 'almost'), ('occurredAt', '2026-99-01'), ('occurredAt', '2026-01-01T00:00:00'), ('errorCode', None), ('note', {})]:
            with self.subTest(field=field, value=value):
                case = copy.deepcopy(self.doc); case['events'][0][field] = value; self.reject(case)
        for field in self.doc['events'][0]:
            with self.subTest(missing=field):
                case = copy.deepcopy(self.doc); del case['events'][0][field]; self.reject(case)
        case = copy.deepcopy(self.doc); case['events'][1]['errorCode'] = 'synthetic_concept_confusion'; self.reject(case)

    def test_all_fields_are_duplicate_payload(self):
        for field, value in [('note', 'different'), ('extension', True), ('result', 'correct')]:
            with self.subTest(field=field):
                case = copy.deepcopy(self.doc); duplicate = copy.deepcopy(case['events'][0]); duplicate[field] = value; case['events'].append(duplicate); self.reject(case)

    def test_exact_duplicates_only(self):
        case = copy.deepcopy(self.doc); case['events'] += [copy.deepcopy(case['events'][0])] * 2
        out = d.evaluate(case, self.map)
        self.assertEqual(out['errors'], [])
        self.assertEqual(out['dedupe']['droppedEntries'], 2)
        self.assertEqual(out['summary']['uniqueEvents'], 3)

    def test_chronological_and_stable_ties(self):
        self.doc['events'] = [self.event('e3', 'correct', 3), self.event('e1', 'incorrect', 1), self.event('e2', 'correct', 2)]
        out = d.evaluate(self.doc, self.map)
        self.assertEqual([f['eventId'] for f in out['feedback']], ['e1', 'e2', 'e3'])
        self.assertEqual([f['masteryAfterEvent'] for f in out['feedback']], [False, False, True])
        self.doc['events'] = [self.event('e3', 'correct', 1), self.event('e2', 'incorrect', 1), self.event('e1', 'correct', 1)]
        out = d.evaluate(self.doc, self.map)
        self.assertEqual([f['eventId'] for f in out['feedback']], ['e3', 'e2', 'e1'])
        self.assertEqual(out['questionAggregates'][0]['consecutiveCorrect'], 1)

    def test_current_action_and_reset(self):
        out = d.evaluate(self.doc, self.map)
        self.assertEqual(out['questionAggregates'][0]['feedbackStatus'], 'no_action_required')
        self.assertEqual([f['masteryAfterEvent'] for f in out['feedback']], [False, False, True])
        self.assertEqual(out['feedback'][1]['retestConditions']['minNewAttempts'], 1)
        self.assertEqual(out['feedback'][2]['retestConditions']['minNewAttempts'], 0)
        self.assertIn('尚未掌握', out['feedback'][1]['suggestion'])
        self.doc['events'].append(self.event('e4', 'incorrect', 4))
        out = d.evaluate(self.doc, self.map)
        self.assertFalse(out['feedback'][-1]['masteryAfterEvent'])
        self.assertEqual(out['feedback'][-1]['feedbackStatus'], 'actionable')
        self.assertEqual(out['questionAggregates'][0]['consecutiveCorrect'], 0)

    def test_bindings_and_refs(self):
        for name, fields in [('phaseAMap', ['path', 'schemaVersion', 'sha256']), ('cDraft', ['path', 'draftId', 'templateVersion', 'sha256'])]:
            for field in fields:
                with self.subTest(binding=name, field=field):
                    case = copy.deepcopy(self.doc); case['contentBindings'][name][field] = 'wrong'; self.reject(case)
        for field in ('artifact', 'pointer', 'sha256', 'support'):
            case = copy.deepcopy(self.doc); case['questions'][0]['sourceRefs'][0][field] = 'wrong'; self.reject(case)
        for rel in (d.PHASE_A_REL, d.C_DRAFT_REL):
            path = d.ROOT / rel; original = path.read_bytes()
            path.write_bytes(original + b' '); self.reject(self.doc)
            path.unlink(); self.reject(self.doc)
            path.write_bytes(b'{'); self.reject(self.doc)
            path.write_bytes(original)

    def test_unmapped_and_unverified_no_advice(self):
        for unmapped in (True, False):
            case = copy.deepcopy(self.doc)
            if unmapped:
                case['questions'][0].update(linkedMappingId=None, knowledgeId=None, sourceRefs=[], unmappedReason='synthetic gap')
            else:
                self.map['items'][0]['review']['transcriptLocator'] = 'unverified_locator'
                p = d.ROOT / d.PHASE_A_REL; p.write_text(json.dumps(self.map), encoding='utf-8')
                case['contentBindings']['phaseAMap']['sha256'] = d.sha256_file(p)
                case['questions'][0]['sourceRefs'][0]['sha256'] = d.sha256_file(p)
                case['questions'][0]['mappingLocatorStatus'] = 'unverified_locator'
            out = d.evaluate(case, self.map)
            self.assertEqual(out['errors'], [])
            for f in out['feedback']:
                self.assertTrue(f['feedbackStatus'].startswith('blocked'))
                self.assertIsNone(f['suggestion']); self.assertEqual(f['reviewContent'], [])
                self.assertIsNone(f['retestConditions']['minNewAttempts'])


if __name__ == '__main__':
    unittest.main()
