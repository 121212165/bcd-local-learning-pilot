import copy
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'scripts'))
import ai_adapter
from learning_workflow import LearningWorkflow
from provider_catalog import list_providers, set_status

PILOT = pathlib.Path(__file__).resolve().parents[2]
SAMPLE_PATH = PILOT / 'C-sample-input.json'
DRAFT_PATH = PILOT / 'C-content-draft.json'

REMOTE_ENV = {
    'LWB_AI_PROVIDER': 'openai_compatible',
    'LWB_AI_MODEL': 'deepseek-flash',
    'LWB_AI_BASE_URL': 'https://ai.example.invalid/v1',
    'LWB_AI_API_KEY': 'TEST-ONLY-DUMMY-CREDENTIAL',
    'LWB_AI_PROTOCOL': 'chat_completions',
    'LWB_AI_TIMEOUT_SECONDS': '5',
    'LWB_AI_MAX_RETRIES': '0',
}


def sample():
    return {'synthetic': True, 'sourceDocs': [{'synthetic': True, 'sourceId': 'demo', 'text': '合成学习材料。', 'allowedRefRange': {'start': 0, 'end': 7}}]}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.flow = LearningWorkflow(pathlib.Path(self.tmp.name) / 'learning.db')
        self.addCleanup(self.flow.close)

    def test_frozen_preview_confirm_edit_review_rollback(self):
        original = sample()
        preview = self.flow.preview(original, '生成学习内容')
        frozen = copy.deepcopy(preview['request'])
        original['sourceDocs'][0]['text'] = '已改动'
        preview['request']['model'] = 'tampered'
        node = self.flow.confirm(preview['session'], preview['approval'])
        self.assertEqual(node['status'], 'pending_review')
        self.assertEqual(node['content']['request'], frozen)
        with self.assertRaises(ValueError):
            self.flow.confirm(preview['session'], preview['approval'])
        changed = copy.deepcopy(node['content'])
        changed['suggestion'] = '请复核来源。'
        edit = self.flow.edit(preview['session'], changed)
        self.assertEqual(edit['kind'], 'edit')
        review = self.flow.review(preview['session'], 'approved')
        self.assertEqual(review['status'], 'approved')
        rollback = self.flow.rollback(preview['session'], node['id'])
        self.assertEqual(rollback['kind'], 'rollback')
        self.assertEqual(rollback['content'], node['content'])
        self.assertEqual(len(self.flow.history(preview['session'])['nodes']), 5)

    def test_cancel_revokes_store_approval(self):
        p = self.flow.preview(sample(), '整理学习知识点')
        self.assertTrue(self.flow.cancel(p['session'], p['approval']))
        with self.assertRaises(ValueError):
            self.flow.confirm(p['session'], p['approval'])
        from learning_store import LearningStore
        with LearningStore(self.flow.database_path) as store:
            self.assertFalse(store.consume_approval(p['session'], p['approval'], p['request']))

    def test_validation_and_session_isolation(self):
        p = self.flow.preview(sample(), '生成复习材料')
        with self.assertRaises(ValueError):
            self.flow.confirm('other', p['approval'])
        node = self.flow.confirm(p['session'], p['approval'])
        unsafe = copy.deepcopy(node['content'])
        unsafe['html'] = '<script>alert(1)</script>'
        with self.assertRaises(ValueError):
            self.flow.edit(p['session'], unsafe)
        with self.assertRaises(ValueError):
            self.flow.rollback('other', node['id'])
        with self.assertRaises(ValueError):
            self.flow.preview(sample(), '任意任务')
        with self.assertRaises(ValueError):
            self.flow.review(p['session'], 'arbitrary')
        self.assertEqual(len(self.flow.history(p['session'])['nodes']), 2)

    def test_provider_and_malformed_source_rejected(self):
        with self.assertRaises(ValueError):
            self.flow.preview(sample(), '生成学习内容', provider='remote')
        bad = sample()
        bad['sourceDocs'][0]['allowedRefRange']['end'] = 1000
        with self.assertRaises(ValueError):
            self.flow.preview(bad, '生成学习内容')

    def test_preview_rejects_unverified_provider(self):
        with self.assertRaises(ValueError) as ctx:
            self.flow.preview(sample(), '整理学习知识点', provider='zhipu')
        self.assertEqual('provider_not_allowed', str(ctx.exception))

    def test_preview_allows_api_verified_provider_from_catalog(self):
        self.addCleanup(set_status, 'deepseek', 'api_verified')
        out = self.flow.preview(sample(), '整理学习知识点', provider='deepseek')
        self.assertEqual('deepseek', out['provider'])

    def test_preview_allows_synthetic_provider(self):
        out = self.flow.preview(sample(), '整理学习知识点', provider='synthetic')
        self.assertEqual('synthetic', out['provider'])


class CatalogStatusTests(unittest.TestCase):
    def test_catalog_has_only_deepseek_callable_by_default(self):
        data = list_providers()
        self.assertEqual(['deepseek'], [p['id'] for p in data['providers'] if p['callable']])

    def test_catalog_status_machine(self):
        set_status('deepseek', 'unverified')
        with self.assertRaises(ValueError):
            set_status('deepseek', 'bogus')
        with self.assertRaises(ValueError):
            set_status('no-such-provider', 'api_verified')
        self.addCleanup(set_status, 'deepseek', 'api_verified')
        updated = set_status('deepseek', 'api_verified')
        self.assertEqual('api_verified', updated['status'])
        self.assertTrue(updated['callable'])
        item = next(p for p in list_providers()['providers'] if p['id'] == 'deepseek')
        self.assertEqual('api_verified', item['status'])
        self.assertTrue(item['callable'])
        set_status('deepseek', 'cli_only')
        item = next(p for p in list_providers()['providers'] if p['id'] == 'deepseek')
        self.assertFalse(item['callable'])


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def send(self, request):
        self.calls.append(request)
        item = self.responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def _draft_candidate():
    draft = json.loads(DRAFT_PATH.read_text(encoding='utf-8'))
    return {
        'knowledgePoint': {
            'title': draft['knowledgePoint']['title'],
            'claims': [{'text': claim['text'], 'support': claim['support'],
                        'sourceRef': copy.deepcopy(claim['sourceRef'])}
                       for claim in draft['knowledgePoint']['claims']],
        },
        'explanation': copy.deepcopy(draft['explanation']),
        'commonMistake': copy.deepcopy(draft['commonMistake']),
        'mcq': copy.deepcopy(draft['mcq']),
        'unsupportedFields': [{'field': item['field'], 'reason': item['reason']}
                              for item in draft['unsupportedFields']],
    }


def _chat_response(candidate):
    body = json.dumps({'model': 'deepseek-flash',
                       'choices': [{'index': 0,
                                    'message': {'role': 'assistant',
                                                'content': json.dumps(candidate, ensure_ascii=False)}}],
                       'usage': {'prompt_tokens': 5, 'completion_tokens': 7, 'total_tokens': 12}},
                      ensure_ascii=False).encode('utf-8')
    return ai_adapter.ProviderResponse(status=200, headers={}, body=body)


class RemoteConfirmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = json.loads(SAMPLE_PATH.read_text(encoding='utf-8'))
        cls.candidate = _draft_candidate()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, REMOTE_ENV)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.transport = FakeTransport([_chat_response(self.candidate)])
        self.flow = LearningWorkflow(pathlib.Path(self.tmp.name) / 'learning.db',
                                     transport=self.transport)
        self.addCleanup(self.flow.close)

    def test_confirm_rejects_wrong_token_without_calling(self):
        preview = self.flow.preview(self.sample, '整理学习知识点', provider='deepseek')
        with self.assertRaises(ValueError) as ctx:
            self.flow.confirm(preview['session'], 'wrong-token')
        self.assertEqual('confirmation_required', str(ctx.exception))
        self.assertEqual([], self.transport.calls)

    def test_confirm_calls_provider_once_with_token(self):
        preview = self.flow.preview(self.sample, '整理学习知识点', provider='deepseek')
        node = self.flow.confirm(preview['session'], preview['approval'])
        self.assertEqual('needs_human_review', node['status'])
        self.assertEqual(1, len(self.transport.calls))
        self.assertTrue(self.transport.calls[0].url.endswith('/v1/chat/completions'))
        self.assertEqual('ok', node['content']['aiRun']['status'])
        self.assertEqual([], self.flow.store.list_versions())


if __name__ == '__main__':
    unittest.main()
