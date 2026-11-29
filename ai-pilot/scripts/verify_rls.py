"""本地 Supabase RLS 双账号验证。

覆盖 4 张学习状态表、版本表，以及仅 service_role 可访问的 3 张服务表。
数据访问断言仅使用 anon key + 用户登录令牌；`--service-key` 只用于在开启邮箱确认时
确认测试账号邮箱（不参与任何数据读写断言）。

用法：
    python -B ai-pilot/scripts/verify_rls.py --anon-key <anon>
    LWB_SUPABASE_ANON_KEY=<anon> python -B ai-pilot/scripts/verify_rls.py
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 15
LEARNING_ROWS = [
    ('learning_answers', 'qid', {'qid': 'rls-{stamp}', 'chosen': 1, 'correct': True, 'subject': '药理学'}),
    ('learning_masters', 'qid', {'qid': 'rls-{stamp}'}),
    ('learning_reviews', 'version_id', {'version_id': 'rls-v-{stamp}'}),
    ('learning_versions', 'version_id', {'version_id': 'rls-v-{stamp}', 'title': 'RLS 验证'}),
]
SERVICE_ONLY = ('user_api_keys', 'model_calls', 'version_provenance')


def call(method, url, body=None, headers=None):
    data = None
    hdrs = dict(headers or {})
    if body is not None:
        data = json.dumps(body).encode()
        hdrs['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode() or '[]'
            return resp.status, json.loads(raw) if raw.strip() else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode() or '[]'
        try:
            parsed = json.loads(raw) if raw.strip() else None
        except json.JSONDecodeError:
            parsed = raw
        return exc.code, parsed


class Checker:
    def __init__(self):
        self.failures = 0

    def check(self, name, ok, detail=''):
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ''))
        if not ok:
            self.failures += 1


def signup(base, anon, email, password, service_key=''):
    def confirm(body):
        user = body.get('user') if isinstance(body, dict) and isinstance(body.get('user'), dict) else body
        uid = user.get('id') if isinstance(user, dict) else None
        if uid and service_key:
            call('PUT', base + '/auth/v1/admin/users/' + uid, {'email_confirm': True},
                 {'apikey': service_key, 'Authorization': 'Bearer ' + service_key})

    status, body = call('POST', base + '/auth/v1/signup', {'email': email, 'password': password},
                        {'apikey': anon})
    if isinstance(body, dict) and body.get('access_token'):
        return body
    confirm(body)
    status, body = call('POST', base + '/auth/v1/token?grant_type=password',
                        {'email': email, 'password': password}, {'apikey': anon})
    if isinstance(body, dict) and body.get('access_token'):
        return body
    raise SystemExit(f'注册/登录失败 {email}: status={status} body={body}（若开启邮箱确认，请设置 LWB_SUPABASE_SERVICE_ROLE_KEY）')


def rows_of(value):
    return value if isinstance(value, list) else []


def main():
    parser = argparse.ArgumentParser(description='验证 Supabase RLS 双账号隔离')
    parser.add_argument('--url', default='http://127.0.0.1:55321')
    parser.add_argument('--anon-key', default=os.environ.get('LWB_SUPABASE_ANON_KEY', ''))
    parser.add_argument('--service-key', default=os.environ.get('LWB_SUPABASE_SERVICE_ROLE_KEY', ''))
    args = parser.parse_args()
    if not args.anon_key:
        raise SystemExit('缺少 anon key：传入 --anon-key 或设置 LWB_SUPABASE_ANON_KEY')

    base = args.url.rstrip('/')
    anon = args.anon_key
    stamp = str(int(time.time()))
    password = 'Lwb-Test-2026!'

    user_a = signup(base, anon, f'lwb-rls-a-{stamp}@example.test', password, args.service_key)
    user_b = signup(base, anon, f'lwb-rls-b-{stamp}@example.test', password, args.service_key)
    token_a = {'apikey': anon, 'Authorization': 'Bearer ' + user_a['access_token'],
               'Prefer': 'return=representation'}
    token_b = {'apikey': anon, 'Authorization': 'Bearer ' + user_b['access_token'],
               'Prefer': 'return=representation'}
    anon_h = {'apikey': anon}
    rest = base + '/rest/v1/'

    c = Checker()
    cleanup = []

    ver_a = f'rls-ver-a-{stamp}'
    ver_b = f'rls-ver-b-{stamp}'
    versions = rest + 'versions'
    q_a = '?select=version,title,id&version=eq.' + urllib.parse.quote(ver_a)
    q_b = '?select=version&version=eq.' + urllib.parse.quote(ver_b)
    try:
        st, _ = call('POST', versions, {'version': 'rls-anon-' + stamp, 'title': 'anon', 'body': 'anon'}, anon_h)
        c.check('匿名不能写入版本', st in (401, 403), f'status={st}')
        st, _ = call('POST', versions, {'version': ver_a, 'title': 'A', 'body': 'A'}, token_a)
        c.check('A 写入自己的版本', st in (200, 201), f'status={st}')
        st, _ = call('POST', versions, {'version': ver_b, 'title': 'B', 'body': 'B'}, token_b)
        c.check('B 写入自己的版本', st in (200, 201), f'status={st}')
        cleanup.append((versions + q_a, token_a))
        cleanup.append((versions + q_b, token_b))

        st, rows = call('GET', versions + q_a, None, anon_h)
        c.check('匿名看不到登录用户版本', st == 200 and len(rows_of(rows)) == 0, f'status={st}')
        st, rows = call('GET', versions + q_a, None, token_a)
        c.check('A 能看到自己的版本', st == 200 and len(rows_of(rows)) == 1, f'status={st}')
        version_a_id = rows_of(rows)[0].get('id') if rows_of(rows) else None
        st, rows = call('GET', versions + q_a, None, token_b)
        c.check('B 看不到 A 的版本', st == 200 and len(rows_of(rows)) == 0, f'status={st}')
        st, rows = call('PATCH', versions + q_a, {'title': 'hacked'}, token_b)
        c.check('B 改不了 A 的版本', st in (200, 204, 403) and not rows_of(rows), f'status={st}')
        st, rows = call('GET', versions + q_a, None, token_a)
        c.check('A 的版本未被篡改', st == 200 and rows_of(rows) and rows_of(rows)[0].get('title') == 'A',
                f'status={st}')

        for table, key, template in LEARNING_ROWS:
            row = {name: value.format(stamp=stamp) if isinstance(value, str) else value
                   for name, value in template.items()}
            scope = f'?select={key}&{key}=eq.' + urllib.parse.quote(row[key])
            endpoint = rest + table + scope
            try:
                st, _ = call('POST', rest + table, row, token_a)
                c.check(f'A 写入 {table}', st in (200, 201), f'status={st}')
                cleanup.append((endpoint, token_a))
                st, rows = call('GET', endpoint, None, token_b)
                c.check(f'B 看不到 {table}', st == 200 and len(rows_of(rows)) == 0, f'status={st}')
                st, rows = call('PATCH', endpoint, {key: row[key]}, token_b)
                c.check(f'B 改不了 {table}', st in (200, 204, 403) and not rows_of(rows), f'status={st}')
                st, rows = call('GET', endpoint, None, token_a)
                c.check(f'A 仍能看到 {table}', st == 200 and len(rows_of(rows)) == 1, f'status={st}')
            except SystemExit:
                raise

        for table in SERVICE_ONLY:
            st, body = call('GET', rest + table + '?select=*&limit=1', None, token_a)
            c.check(f'登录用户读不到 {table}', st in (401, 403), f'status={st}')
            st, body = call('GET', rest + table + '?select=*&limit=1', None, anon_h)
            c.check(f'匿名读不到 {table}', st in (401, 403), f'status={st}')
            payload = {'version_id': version_a_id, 'origin_kind': 'model'} if table == 'version_provenance' \
                else {'owner': '00000000-0000-0000-0000-000000000000'}
            st, body = call('POST', rest + table, payload, token_a)
            c.check(f'登录用户写不了 {table}', st in (401, 403), f'status={st}')
    finally:
        for endpoint, headers in cleanup:
            call('DELETE', endpoint, None, headers)

    st, rows = call('GET', versions + q_a, None, token_a)
    c.check('清理后测试版本已删除', st == 200 and len(rows_of(rows)) == 0, f'status={st}')

    if c.failures:
        print(f'\n失败 {c.failures} 项')
        return 1
    print('\n全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
