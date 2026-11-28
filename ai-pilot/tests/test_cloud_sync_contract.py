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
        self.assertIn("/assets/cloud.js", server)
        self.assertIn("/assets/sync.js", server)

    def test_sync_removes_cleared_masters_without_touching_answers(self):
        sync = (UI / "assets" / "sync.js").read_text(encoding="utf-8")
        self.assertIn("removeMaster: function", sync)
        self.assertIn("window.WB_CLOUD.remove('learning_masters'", sync)
        store = (UI / "assets" / "store.js").read_text(encoding="utf-8")
        self.assertIn("window.WB_SYNC.removeMaster(qid)", store)


if __name__ == "__main__":
    unittest.main()
