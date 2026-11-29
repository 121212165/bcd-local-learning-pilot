# -*- coding: utf-8 -*-
"""Supabase 版本仓库：通过 PostgREST 读写 versions 表。

密钥只从环境变量读取，不写入任何文件；测试注入假 http，不发起真实请求。
未配置 Supabase 时由调用方回落到本地 SQLite。
"""
import json
import re
import urllib.error
import urllib.request

TABLE = "versions"
PROVENANCE_TABLE = "version_provenance"
SELECT = "id,version,title,body,created_at"
PROVENANCE_SELECT = "version_id,origin_kind,source_version_id,template_id,prompt_id,model,provider,status,created_at"
TIMEOUT = 15
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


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
    def __init__(self, base_url, service_key, owner=None, http=_urllib_http):
        self.base_url = base_url.rstrip("/")
        self._key = service_key
        self.owner = owner
        self._http = http

    @classmethod
    def from_env(cls, env, http=_urllib_http):
        base = (env.get("SUPABASE_URL") or "").strip()
        if not base:
            raise SupabaseConfigError("config_missing:SUPABASE_URL")
        key = (env.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
        if not key:
            raise SupabaseConfigError("config_missing:SUPABASE_SERVICE_ROLE_KEY")
        owner = (env.get("LWB_SUPABASE_OWNER_ID") or env.get("SUPABASE_OWNER_ID") or "").strip()
        if not owner:
            raise SupabaseConfigError("config_missing:LWB_SUPABASE_OWNER_ID")
        if not _UUID.match(owner):
            raise SupabaseConfigError("config_invalid:LWB_SUPABASE_OWNER_ID")
        return cls(base, key, owner=owner, http=http)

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
        payload = {"version": version, "title": title, "body": body}
        if self.owner:
            payload["owner"] = self.owner
        status, raw = self._http("POST", self.base_url + "/rest/v1/" + TABLE,
                                 self._headers("return=representation"),
                                 json.dumps(payload, ensure_ascii=False))
        if status >= 300:
            raise SupabaseError("supabase_http_%d" % status)
        if not raw:
            return None
        items = json.loads(raw.decode("utf-8"))
        return items[0] if items else None

    def list_versions(self):
        url = "%s/rest/v1/%s?select=%s&order=id.desc" % (self.base_url, TABLE, SELECT)
        if self.owner:
            from urllib.parse import quote
            url += "&owner=eq." + quote(self.owner, safe="")
        status, raw = self._http("GET", url, self._headers(), None)
        if status >= 300:
            raise SupabaseError("supabase_http_%d" % status)
        items = json.loads(raw.decode("utf-8")) if raw else []
        return [
            {
                "id": item.get("id"),
                "version": item.get("version", ""),
                "title": item.get("title", ""),
                "body": item.get("body", ""),
                "created_at": item.get("created_at", ""),
            }
            for item in items
        ]

    def add_version_provenance(self, version_id, origin_kind, *, source_version_id=None, template_id=None,
                               prompt_id=None, model=None, provider=None, status="draft"):
        payload = {
            "version_id": version_id,
            "origin_kind": origin_kind,
            "source_version_id": source_version_id,
            "template_id": template_id,
            "prompt_id": prompt_id,
            "model": model,
            "provider": provider,
            "status": status,
        }
        body = json.dumps(payload, ensure_ascii=False)
        url = self.base_url + "/rest/v1/" + PROVENANCE_TABLE
        result_status, raw = self._http("POST", url, self._headers("return=representation"), body)
        if result_status >= 300:
            raise SupabaseError("supabase_http_%d" % result_status)
        records = json.loads(raw.decode("utf-8")) if raw else []
        return records[0] if records else None

    def list_version_provenance(self, version_id):
        from urllib.parse import quote
        query = "?select=%s&version_id=eq.%s&order=created_at.desc" % (
            PROVENANCE_SELECT, quote(str(version_id), safe=""))
        url = "%s/rest/v1/%s%s" % (self.base_url, PROVENANCE_TABLE, query)
        status, raw = self._http("GET", url, self._headers(), None)
        if status >= 300:
            raise SupabaseError("supabase_http_%d" % status)
        return json.loads(raw.decode("utf-8")) if raw else []


def choose_version_repo(env, sqlite_factory, http=_urllib_http):
    """环境变量齐全（URL + service key + 显式 owner）时用 Supabase，否则回落到本地 SQLite。"""
    if ((env.get("SUPABASE_URL") or "").strip()
            and (env.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
            and (env.get("LWB_SUPABASE_OWNER_ID") or env.get("SUPABASE_OWNER_ID") or "").strip()):
        return SupabaseVersions.from_env(env, http=http)
    return sqlite_factory()
