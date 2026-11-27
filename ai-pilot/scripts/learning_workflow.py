import copy
import html
import pathlib
import uuid

import ai_adapter
from learning_contract import ContractError, build_request, digest, validate_candidate
from learning_store import LearningStore
from provider_catalog import list_providers


def _provider_state(provider):
    if provider == 'synthetic':
        return 'synthetic'
    for item in list_providers()['providers']:
        if item['id'] == provider:
            return item['status']
    return 'unknown'


class LearningWorkflow:
    def __init__(self, database_path, transport=None):
        self.database_path = str(database_path)
        self.store = LearningStore(database_path)
        self.sessions = {}
        self._requests = {}
        self._tokens = {}
        self.transport = ai_adapter.HttpTransport() if transport is None else transport

    def close(self):
        self.store.close()

    def cancel(self, session, approval):
        self._session(session)
        return self.store.revoke_approval(session, approval)

    def confirm(self, session, approval):
        sample = self._session(session)
        preview = self._requests.get(session)
        if preview is None:
            raise ValueError('approval_invalid')
        if preview['provider'] != 'synthetic':
            return self._confirm_remote(session, approval, preview)
        if not self.store.consume_approval(session, approval, preview):
            raise ValueError('approval_invalid')
        doc = sample['sourceDocs'][0]
        bounds = doc['allowedRefRange']
        a, b = bounds['start'], bounds['end']
        quote = doc['text'].encode('utf-16-le')[a * 2:b * 2].decode('utf-16-le')
        candidate = {'html': '<!doctype html><html lang="zh-CN"><head><title>学习内容</title></head><body><main><h1>学习内容</h1><p>' + html.escape(quote) + '</p></main></body></html>', 'suggestion': '请结合原始材料复核学习内容。', 'sourceRefs': [{'sourceId': doc['sourceId'], 'start': a, 'end': b, 'quote': quote}]}
        validate_candidate(candidate, sample)
        content = {'request': preview['request'], **candidate}
        node = self.store.append_node(session, 'candidate', content, 'pending_review')
        self.store.record_event(session, 'confirm', content_hash=node['content_hash'], status='pending_review', provider='synthetic', model='synthetic-learning-v1')
        return node

    def _confirm_remote(self, session, approval, preview):
        """已放行供应商：令牌一致才发起一次调用；结果固定为 needs_human_review。"""
        if approval != self._tokens.get(session):
            raise ValueError('confirmation_required')
        if not self.store.consume_approval(session, approval, preview):
            raise ValueError('approval_invalid')
        config = ai_adapter.load_config()
        sample = preview['sample']
        token = ai_adapter.build_preview(sample, config)['confirmationToken']
        root = pathlib.Path(self.database_path).parent / 'ai-runs'
        report = ai_adapter.execute_run(sample, config, self.transport, confirm_token=token, root=root)
        content = {'request': preview['request'], 'aiRun': report}
        node = self.store.append_node(session, 'candidate', content, 'needs_human_review')
        self.store.record_event(session, 'confirm', content_hash=node['content_hash'],
                                status='needs_human_review', provider=preview['provider'],
                                model=config.model)
        return node

    def edit(self, session, candidate):
        sample = self._session(session)
        frozen = self._requests.get(session, {})
        candidate = {key: value for key, value in candidate.items() if key in {'html', 'suggestion', 'sourceRefs'}}
        validate_candidate(candidate, sample)
        content = {'request': frozen.get('request'), **candidate}
        return self.store.append_node(session, 'edit', content, 'pending_review')

    def review(self, session, status):
        self._session(session)
        if status not in {'approved', 'rejected'}:
            raise ValueError('review_status_invalid')
        head = self.store.head(session)
        if not head or head['kind'] not in {'candidate', 'edit', 'rollback'}:
            raise ValueError('candidate_not_found')
        return self.store.append_node(session, 'edit', head['content'], status)

    def rollback(self, session, target_id):
        self._session(session)
        return self.store.rollback(session, target_id)

    def history(self, session):
        self._session(session)
        return {'nodes': self.store.list_nodes(session), 'events': self.store.list_events(session)}

    def _session(self, session):
        sample = self.sessions.get(session)
        if sample is None:
            raise ValueError('session_not_found')
        return sample

    def preview(self, sample, instruction, provider='synthetic', template_version='learning-html-v1'):
        if provider != 'synthetic' and _provider_state(provider) != 'api_verified':
            raise ValueError('provider_not_allowed')
        request = build_request(sample, instruction, template_version)
        for doc in sample['sourceDocs']:
            bounds = doc['allowedRefRange']
            length = len(doc['text'].encode('utf-16-le')) // 2
            if type(bounds['start']) is not int or type(bounds['end']) is not int or bounds['start'] < 0 or bounds['end'] > length or bounds['start'] >= bounds['end']:
                raise ValueError('invalid_source')
        session = uuid.uuid4().hex
        self.sessions[session] = copy.deepcopy(sample)
        snapshot = {'request': copy.deepcopy(request), 'sample': copy.deepcopy(sample), 'provider': provider}
        self._requests[session] = snapshot
        token = self.store.create_approval(session, snapshot)
        self._tokens[session] = token
        self.store.append_node(session, 'input', {'sampleHash': digest(sample)}, 'approved_synthetic_input')
        self.store.record_event(session, 'preview', content_hash=digest(snapshot), template_version=request['promptVersion'], provider=provider, model=request['model'], status='awaiting_confirmation')
        return {'session': session, 'request': request, 'requestHash': digest(request), 'approval': token, 'provider': provider}
