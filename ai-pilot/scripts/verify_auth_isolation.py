"""验证 Supabase 版本表的行级隔离。

数据访问断言仅使用 anon key + 用户登录令牌；`--service-key` 只用于在开启邮箱确认时
确认测试账号邮箱（不参与任何数据读写断言）。
用法：
    python -B ai-pilot/scripts/verify_auth_isolation.py --anon-key <anon>
    LWB_SUPABASE_ANON_KEY=<anon> python -B ai-pilot/scripts/verify_auth_isolation.py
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


def main():
    parser = argparse.ArgumentParser(description='验证 Supabase 版本行级隔离')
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
    ver_a = f'iso-a-{stamp}'
    ver_b = f'iso-b-{stamp}'

    user_a = signup(base, anon, f'lwb-iso-a-{stamp}@example.test', password, args.service_key)
    user_b = signup(base, anon, f'lwb-iso-b-{stamp}@example.test', password, args.service_key)
    token_a = user_a['access_token']
    token_b = user_b['access_token']

    rest = base + '/rest/v1/versions'
    auth_a = {'apikey': anon, 'Authorization': 'Bearer ' + token_a, 'Prefer': 'return=representation'}
    auth_b = {'apikey': anon, 'Authorization': 'Bearer ' + token_b, 'Prefer': 'return=representation'}
    anon_h = {'apikey': anon}

    c = Checker()

    st, _ = call('POST', rest, {'version': 'iso-anon-' + stamp, 'title': 'anon', 'body': 'anon'}, anon_h)
    c.check('匿名不能写入版本', st in (401, 403), f'status={st}')

    st, _ = call('POST', rest, {'version': ver_a, 'title': 'A', 'body': 'A'}, auth_a)
    c.check('A 插入自己的版本', st in (200, 201), f'status={st}')
    st, _ = call('POST', rest, {'version': ver_b, 'title': 'B', 'body': 'B'}, auth_b)
    c.check('B 插入自己的版本', st in (200, 201), f'status={st}')

    q_a = '?select=version&version=eq.' + urllib.parse.quote(ver_a)
    q_b = '?select=version&version=eq.' + urllib.parse.quote(ver_b)

    st, rows = call('GET', rest + q_a, None, anon_h)
    c.check('匿名看不到 A 的私有版本', st == 200 and isinstance(rows, list) and len(rows) == 0,
            f'status={st} rows={len(rows) if isinstance(rows, list) else rows}')

    st, rows = call('GET', rest + q_a, None, auth_a)
    c.check('A 能看到自己的版本', st == 200 and isinstance(rows, list) and len(rows) == 1,
            f'status={st} rows={len(rows) if isinstance(rows, list) else rows}')

    st, rows = call('GET', rest + q_a, None, auth_b)
    c.check('B 看不到 A 的版本', st == 200 and isinstance(rows, list) and len(rows) == 0,
            f'status={st} rows={len(rows) if isinstance(rows, list) else rows}')

    st, rows = call('PATCH', rest + q_a, {'title': 'hacked'}, auth_b)
    empty = (st in (200, 204) and (not rows or rows == [])) or st == 403
    c.check('B 改不了 A 的版本', empty, f'status={st} rows={rows}')

    st, rows = call('DELETE', rest + q_a, None, auth_b)
    c.check('B 删不了 A 的版本', (st in (200, 204) and not rows) or st == 403, f'status={st} rows={rows}')

    st, rows = call('GET', rest + q_a, None, auth_a)
    c.check('A 的版本仍存在', st == 200 and isinstance(rows, list) and len(rows) == 1,
            f'status={st}')

    # 清理测试数据（尽力而为）
    call('DELETE', rest + q_a, None, auth_a)
    call('DELETE', rest + q_b, None, auth_b)
    st, rows = call('GET', rest + q_a, None, auth_a)
    c.check('清理后 A 的测试版本已删除', st == 200 and isinstance(rows, list) and len(rows) == 0,
            f'status={st}')

    if c.failures:
        print(f'\n失败 {c.failures} 项')
        return 1
    print('\n全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
