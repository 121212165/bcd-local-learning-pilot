# -*- coding: utf-8 -*-
"""Supabase 版本仓库：通过 PostgREST 读写 versions 表。

密钥只从环境变量读取，不写入任何文件；测试注入假 http，不发起真实请求。
未配置 Supabase 时由调用方回落到本地 SQLite。
"""
import json
import urllib.error
import urllib.request

TABLE = "versions"
SELECT = "version,title,body,created_at"
TIMEOUT = 15


class SupabaseConfigError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class SupabaseError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _urllib_http(method, url, headers, body):
    data = body.encode("utf-8") if isinstance(body, str) else body
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


class SupabaseVersions:
    def __init__(self, base_url, service_key, http=_urllib_http):
        self.base_url = base_url.rstrip("/")
        self._key = service_key
        self._http = http

    @classmethod
    def from_env(cls, env, http=_urllib_http):
        base = (env.get("SUPABASE_URL") or "").strip()
        if not base:
            raise SupabaseConfigError("config_missing:SUPABASE_URL")
        key = (env.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
        if not key:
            raise SupabaseConfigError("config_missing:SUPABASE_SERVICE_ROLE_KEY")
        return cls(base, key, http=http)

    def _headers(self, prefer=None):
        headers = {
            "apikey": self._key,
            "Authorization": "Bearer " + self._key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        return headers

    def add_version(self, version, title, body):
        payload = json.dumps({"version": version, "title": title, "body": body}, ensure_ascii=False)
        status, raw = self._http("POST", self.base_url + "/rest/v1/" + TABLE,
                                 self._headers("return=representation"), payload)
        if status >= 300:
            raise SupabaseError("supabase_http_%d" % status)
        if not raw:
            return None
        items = json.loads(raw.decode("utf-8"))
        return items[0] if items else None

    def list_versions(self):
        url = "%s/rest/v1/%s?select=%s&order=id.desc" % (self.base_url, TABLE, SELECT)
        status, raw = self._http("GET", url, self._headers(), None)
        if status >= 300:
            raise SupabaseError("supabase_http_%d" % status)
        items = json.loads(raw.decode("utf-8")) if raw else []
        return [
            {
                "version": item.get("version", ""),
                "title": item.get("title", ""),
                "body": item.get("body", ""),
                "created_at": item.get("created_at", ""),
            }
            for item in items
        ]


def choose_version_repo(env, sqlite_factory, http=_urllib_http):
    """环境变量齐全时用 Supabase，否则回落到本地 SQLite。"""
    if (env.get("SUPABASE_URL") or "").strip() and (env.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip():
        return SupabaseVersions.from_env(env, http=http)
    return sqlite_factory()
