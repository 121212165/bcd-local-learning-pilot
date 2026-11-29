import json
import subprocess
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

    def test_queue_dedupes_by_operation_key_and_state_parse_is_safe(self):
        sync = (UI / "assets" / "sync.js").read_text(encoding="utf-8")
        self.assertIn("function queueKey", sync)
        self.assertIn("filter(function (item) { return queueKey(item) !==", sync)
        self.assertIn("function readJson", sync)
        self.assertNotIn("JSON.parse(localStorage.getItem('wbl:progress:v1')", sync)
        self.assertNotIn("JSON.parse(localStorage.getItem('lwb:mastered:v1')", sync)
        self.assertNotIn("JSON.parse(localStorage.getItem('lwb:reviewed:v1')", sync)

    def test_version_cloud_reads_versions_table_not_learning_membership(self):
        versions = (UI / "assets" / "versions.js").read_text(encoding="utf-8")
        sync = (UI / "assets" / "sync.js").read_text(encoding="utf-8")
        self.assertIn("WB_SUPABASE_CONFIG", versions)
        self.assertIn("rest/v1/versions", versions)
        self.assertNotIn("WB_SYNC_VERSIONS", versions)
        self.assertNotIn("window.WB_SYNC_VERSIONS", sync)

    def test_versions_reads_own_rows_with_session_token(self):
        versions = (UI / "assets" / "versions.js").read_text(encoding="utf-8")
        for value in ("currentSession", "window.WB_AUTH", "access_token", "refreshIfNeeded", "fetchCloudVersions(true)"):
            with self.subTest(value=value):
                self.assertIn(value, versions)

    def test_queue_dedupe_overwrites_same_question(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
const store = {};
const localStorage = {
  getItem: (k) => Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null,
  setItem: (k, v) => { store[k] = String(v); },
  removeItem: (k) => { delete store[k]; },
  key: (i) => Object.keys(store)[i]
};
const context = {
  window: {
    localStorage,
    WB_AUTH: { session: () => ({ access_token: 't' }) },
    WB_CLOUD: { upsert: () => Promise.reject(new Error('offline')), remove: () => Promise.reject(new Error('offline')), get: () => Promise.resolve([]) }
  },
  localStorage,
  document: { getElementById: () => null, createElement: () => ({ style: {}, setAttribute(){}, remove(){} }), body: { appendChild(){} } },
  setTimeout: () => {}
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const api = context.window.WB_SYNC;
(async () => {
  await api.pushAnswer('s', 'q1', 0, false);
  await api.pushAnswer('s', 'q1', 1, true);
  await api.pushMaster('q1');
  await api.removeMaster('q1');
  const queue = JSON.parse(store['lwb:sync-queue:v1']);
  if (queue.length !== 2) throw new Error('unexpected queue length ' + queue.length);
  const answer = queue.find((item) => item.op === 'answer');
  if (!answer || answer.args.chosen !== 1) throw new Error('answer was not overwritten with latest');
  if (!queue.some((item) => item.op === 'removeMaster')) throw new Error('master removal lost');
  console.log('ok');
})().catch((error) => { console.error(error); process.exit(1); });
"""
        completed = subprocess.run(['node', '-e', script, str(UI / 'assets' / 'sync.js')], capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual('ok', completed.stdout.strip())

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
