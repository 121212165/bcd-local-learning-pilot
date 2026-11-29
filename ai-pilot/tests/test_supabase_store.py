# -*- coding: utf-8 -*-
"""Supabase 版本仓库单元测试：全部离线，用注入的假 HTTP 调用，不读真实密钥。"""
import importlib.util
import json
import sys
import unittest
from pathlib import Path

PILOT = Path(__file__).resolve().parents[1]
MODULE = PILOT / "scripts" / "supabase_store.py"

spec = importlib.util.spec_from_file_location("supabase_store", MODULE)
sb = importlib.util.module_from_spec(spec)
sys.modules["supabase_store"] = sb
spec.loader.exec_module(sb)

ENV = {
    "SUPABASE_URL": "http://127.0.0.1:54321",
    "SUPABASE_SERVICE_ROLE_KEY": "TEST-ONLY-DUMMY-KEY",
    "LWB_SUPABASE_OWNER_ID": "11111111-1111-4111-8111-111111111111",
}


class FakeHttp:
    """记录请求并返回预置响应。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append({"method": method, "url": url, "headers": headers, "body": body})
        item = self.responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def response(status=200, payload=b""):
    return status, payload


class SupabaseConfigTests(unittest.TestCase):
    def test_missing_config_raises_without_http(self):
        http = FakeHttp([])
        with self.assertRaises(sb.SupabaseConfigError) as ctx:
            sb.SupabaseVersions.from_env({}, http=http)
        self.assertEqual("config_missing:SUPABASE_URL", ctx.exception.code)
        self.assertEqual([], http.calls)

    def test_partial_config_is_rejected(self):
        with self.assertRaises(sb.SupabaseConfigError) as ctx:
            sb.SupabaseVersions.from_env({"SUPABASE_URL": "http://127.0.0.1:54321"}, http=FakeHttp([]))
        self.assertEqual("config_missing:SUPABASE_SERVICE_ROLE_KEY", ctx.exception.code)


class SupabaseVersionsTests(unittest.TestCase):
    def repo(self, responses):
        self.http = FakeHttp(responses)
        return sb.SupabaseVersions.from_env(dict(ENV), http=self.http)

    def test_add_version_posts_minimal_fields(self):
        repo = self.repo([response(201, b"")])
        repo.add_version("v5", "药物代谢", "正文")
        call = self.http.calls[0]
        self.assertEqual("POST", call["method"])
        self.assertEqual("http://127.0.0.1:54321/rest/v1/versions", call["url"])
        self.assertEqual({"version", "title", "body", "owner"}, set(json.loads(call["body"])))
        self.assertEqual(ENV["LWB_SUPABASE_OWNER_ID"], json.loads(call["body"])["owner"])
        self.assertEqual("TEST-ONLY-DUMMY-KEY", call["headers"]["apikey"])
        self.assertIn("Bearer TEST-ONLY-DUMMY-KEY", call["headers"]["Authorization"])
        self.assertEqual("return=representation", call["headers"]["Prefer"])

    def test_list_versions_returns_items_in_order(self):
        payload = json.dumps([
            {"id": 2, "version": "v2", "title": "二", "body": "b2", "created_at": "2026-11-27T10:00:00Z"},
            {"id": 1, "version": "v1", "title": "一", "body": "b1", "created_at": "2026-11-27T09:00:00Z"},
        ]).encode("utf-8")
        repo = self.repo([response(200, payload)])
        items = repo.list_versions()
        self.assertEqual(["v2", "v1"], [item["version"] for item in items])
        self.assertEqual(2, items[0]["id"])
        self.assertEqual(sorted(["id", "version", "title", "body", "created_at"]), sorted(items[0]))
        self.assertIn("?select=id,version,title,body,created_at&order=id.desc", self.http.calls[0]["url"])
        self.assertIn("order=id.desc", self.http.calls[0]["url"])
        self.assertIn("owner=eq." + ENV["LWB_SUPABASE_OWNER_ID"], self.http.calls[0]["url"])

    def test_provenance_roundtrip_uses_stable_version_id_and_metadata_only(self):
        created = {"version_id": 7, "origin_kind": "generated", "template_id": "card-v1",
                   "prompt_id": "recall", "model": "m1", "provider": "deepseek", "status": "draft"}
        repo = self.repo([response(201, json.dumps([created]).encode()),
                          response(200, json.dumps([created]).encode())])
        repo.add_version_provenance(7, "generated", template_id="card-v1", prompt_id="recall",
                                    model="m1", provider="deepseek")
        items = repo.list_version_provenance(7)
        self.assertEqual(created, items[0])
        self.assertEqual("http://127.0.0.1:54321/rest/v1/version_provenance", self.http.calls[0]["url"].split("?")[0])
        self.assertEqual({"version_id", "origin_kind", "source_version_id", "template_id", "prompt_id",
                          "model", "provider", "status"}, set(json.loads(self.http.calls[0]["body"])))
        self.assertIn("version_id=eq.7", self.http.calls[1]["url"])
        self.assertNotIn("apikey", json.dumps(items))

    def test_non_2xx_raises_without_leaking_key(self):
        repo = self.repo([response(401, b'{"message":"bad jwt"}')])
        with self.assertRaises(sb.SupabaseError) as ctx:
            repo.list_versions()
        self.assertEqual("supabase_http_401", ctx.exception.code)
        self.assertNotIn("TEST-ONLY-DUMMY-KEY", str(ctx.exception))


class BackendSelectionTests(unittest.TestCase):
    def test_choose_repo_prefers_supabase_when_configured(self):
        repo = sb.choose_version_repo(dict(ENV), sqlite_factory=lambda: "sqlite", http=FakeHttp([]))
        self.assertIsInstance(repo, sb.SupabaseVersions)

    def test_choose_repo_falls_back_to_sqlite(self):
        repo = sb.choose_version_repo({}, sqlite_factory=lambda: "sqlite", http=FakeHttp([]))
        self.assertEqual("sqlite", repo)

    def test_choose_repo_requires_explicit_owner(self):
        env = {key: value for key, value in ENV.items() if key != "LWB_SUPABASE_OWNER_ID"}
        repo = sb.choose_version_repo(env, sqlite_factory=lambda: "sqlite", http=FakeHttp([]))
        self.assertEqual("sqlite", repo)

    def test_from_env_rejects_missing_or_invalid_owner(self):
        env = {key: value for key, value in ENV.items() if key != "LWB_SUPABASE_OWNER_ID"}
        with self.assertRaises(sb.SupabaseConfigError) as ctx:
            sb.SupabaseVersions.from_env(env, http=FakeHttp([]))
        self.assertEqual("config_missing:LWB_SUPABASE_OWNER_ID", ctx.exception.code)
        bad = dict(ENV, LWB_SUPABASE_OWNER_ID="not-a-uuid")
        with self.assertRaises(sb.SupabaseConfigError) as ctx:
            sb.SupabaseVersions.from_env(bad, http=FakeHttp([]))
        self.assertEqual("config_invalid:LWB_SUPABASE_OWNER_ID", ctx.exception.code)


if __name__ == "__main__":
    unittest.main()
