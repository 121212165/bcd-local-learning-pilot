import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui"
REPO = ROOT.parent


class CloudSyncContractTests(unittest.TestCase):
    def test_cloud_client_uses_auth_session_timeout_and_merge_preference(self):
        cloud = (UI / "assets" / "cloud.js").read_text(encoding="utf-8")
        for value in ("WB_SUPABASE_CONFIG", "Bearer ", "Prefer", "merge-duplicates", "10000", "refreshIfNeeded"):
            with self.subTest(value=value):
                self.assertIn(value, cloud)

    def test_sync_supports_required_operations_and_bounded_queue(self):
        sync = (UI / "assets" / "sync.js").read_text(encoding="utf-8")
        for value in ("pull", "pushAnswer", "pushMaster", "pushReview", "pushVersion", "removeMaster", "answered_at", "reviewed_at", "lwb:sync-queue:v1", "200"):
            with self.subTest(value=value):
                self.assertIn(value, sync)

    def test_learning_migration_uses_owner_isolation_and_state_tables(self):
        migration = REPO / "supabase" / "migrations" / "20261129010000_v62_learning_state.sql"
        sql = migration.read_text(encoding="utf-8").lower()
        for value in ("learning_answers", "learning_masters", "learning_reviews", "learning_versions", "enable row level security", "auth.uid() = owner", "answered_at", "reviewed_at"):
            with self.subTest(value=value):
                self.assertIn(value, sql)

    def test_pages_load_sync_before_consumer_scripts(self):
        for page, consumer in (("workbench-demo.html", "workbench.js"), ("wrongbook.html", "wrongbook.js"), ("review.html", "review.js"), ("versions-demo.html", "versions.js")):
            html = (UI / page).read_text(encoding="utf-8")
            self.assertLess(html.index("assets/cloud.js"), html.index("assets/sync.js"))
            self.assertLess(html.index("assets/sync.js"), html.index("assets/" + consumer))

    def test_server_serves_new_sync_assets(self):
        server = (ROOT / "scripts" / "learning_server.py").read_text(encoding="utf-8")
        for asset in ("/assets/cloud.js", "/assets/sync.js", "/assets/render.js", "/assets/prompts.js", "/sandbox.html"):
            with self.subTest(asset=asset):
                self.assertIn(asset, server)

    def test_sync_removes_cleared_masters_without_touching_answers(self):
        sync = (UI / "assets" / "sync.js").read_text(encoding="utf-8")
        self.assertIn("removeMaster: function", sync)
        self.assertIn("window.WB_CLOUD.remove('learning_masters'", sync)
        store = (UI / "assets" / "store.js").read_text(encoding="utf-8")
        self.assertIn("window.WB_SYNC.removeMaster(qid)", store)

    def test_membership_uses_stable_catalog_id(self):
        sync = (UI / "assets" / "sync.js").read_text(encoding="utf-8")
        versions = (UI / "assets" / "versions.js").read_text(encoding="utf-8")
        with self.subTest(contract="push_uses_stable_id"):
            self.assertIn("version_id:record.stableId || record.version", sync)
        with self.subTest(contract="pull_normalizes_stable_id"):
            self.assertIn("item.stableId = String(item.version)", sync)
            self.assertIn("if (item && item.stableId === stable) existing = item;", sync)
        with self.subTest(contract="local_reference_only"):
            self.assertIn("stableId:version.stableId||version.id", versions)
            self.assertNotIn("body:version.body", versions)

    def test_add_attempts_cloud_push_and_marks_pending(self):
        versions = (UI / "assets" / "versions.js").read_text(encoding="utf-8")
        with self.subTest(contract="push_after_local_save"):
            self.assertIn("await window.WB_SYNC.pushVersion(record)", versions)
        with self.subTest(contract="pending_state"):
            self.assertIn("return synced?'cloud':'pending'", versions)
            self.assertIn("target.synced=synced", versions)
            self.assertIn("待云端同步", versions)

    def test_versions_page_prefers_server_candidates(self):
        versions = (UI / "assets" / "versions.js").read_text(encoding="utf-8")
        with self.subTest(contract="local_api_source"):
            self.assertIn("fetchLocalVersions", versions)
            self.assertIn("'/api/versions'", versions)
        with self.subTest(contract="api_first_single_source"):
            self.assertIn("const rows=local.length?local:cloud", versions)
        with self.subTest(contract="server_badge"):
            self.assertIn("服务端记录", versions)

    def test_cloud_upsert_tolerates_empty_response(self):
        cloud = (UI / "assets" / "cloud.js").read_text(encoding="utf-8")
        with self.subTest(contract="minimal_return"):
            self.assertIn("content-length", cloud)
            self.assertIn("response.status === 204", cloud)

    def test_workbench_pull_is_guarded_and_refreshes(self):
        workbench = (UI / "assets" / "workbench.js").read_text(encoding="utf-8")
        with self.subTest(contract="no_unconditional_reload"):
            self.assertNotIn("location.reload", workbench)
        with self.subTest(contract="refresh_after_pull"):
            self.assertIn("window.WB_WORKBENCH_REFRESH", workbench)
            self.assertIn("window.WB_SYNC.pull()", workbench)
        with self.subTest(contract="resolve_body_and_source"):
            self.assertIn("/api/versions", workbench)
            self.assertIn("/api/version-provenance", workbench)


if __name__ == "__main__":
    unittest.main()
