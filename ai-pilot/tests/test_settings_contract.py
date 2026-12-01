import re
import unittest
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui"


class SettingsContractTests(unittest.TestCase):
    def test_settings_page_has_four_sections_and_key_vault_is_deferred(self):
        html = (UI / "settings.html").read_text(encoding="utf-8")
        for section_id in ("account", "key", "model", "data"):
            with self.subTest(section_id=section_id):
                self.assertIn(f'id="{section_id}"', html)
        self.assertIn("助手仅在你确认调用后通过安全代理使用", html)
        self.assertNotIn('id="sessionKeyInput"', html)
        self.assertIn('id="vaultKey"', html)
        self.assertIn("云端加密保存", html)
        self.assertIn('id="persistentKeyButton"', html)
        self.assertNotRegex(html, r'id="persistentKeyButton"[^>]*disabled')
        self.assertIn("列表仅展示标签、供应商、Key 末四位", html)

    def test_key_is_session_only_and_persistent_vault_is_not_faked(self):
        script = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        for name in ("savePersistentKey", "listKeyMeta"):
            with self.subTest(interface=name):
                self.assertIn(name, script)
        self.assertNotIn("sessionStorage", script)
        self.assertNotIn("document.cookie", script)
        self.assertNotIn("postMessage", script)
        self.assertNotIn("BroadcastChannel", script)
        self.assertNotIn("console.", script)
        self.assertNotIn("sessionKey", script)
        self.assertNotIn("localStorage.setItem('lwb-byok-key'", script)
        self.assertNotIn("window.WB_SETTINGS", script)
        self.assertNotIn("lwb-byok-key", script)
        self.assertNotIn("BYOK_STORAGE", script)
        self.assertNotIn("保存成功", script)

    def test_settings_never_sends_connectivity_or_model_requests(self):
        script = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        self.assertNotIn("fetch(", script)
        self.assertNotIn("XMLHttpRequest", script)

    def test_assistant_does_not_collect_or_transfer_api_keys(self):
        html = (UI / "assistant-demo.html").read_text(encoding="utf-8")
        script = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        self.assertNotIn('id="byokKey"', html)
        self.assertNotIn("currentByokKey", script)
        self.assertNotIn("lwb-byok-key", script)
        self.assertNotIn("sessionStorage", script)
        self.assertNotIn("document.cookie", script)
        self.assertNotIn("postMessage", script)
        self.assertNotIn("BroadcastChannel", script)
        self.assertNotIn("WB_SETTINGS", script)
        self.assertNotIn("console.", script)
        self.assertNotIn("localStorage.setItem(BYOK_STORAGE", script)

    def test_legacy_key_page_redirects_to_settings_anchor(self):
        html = (UI / "set-key.html").read_text(encoding="utf-8")
        self.assertIn("settings.html#key", html)

    def test_settings_is_served_and_navigation_includes_it(self):
        server = (ROOT / "scripts" / "learning_server.py").read_text(encoding="utf-8")
        nav = (UI / "assets" / "nav.js").read_text(encoding="utf-8")
        self.assertIn("settings.html", server)
        self.assertIn("settings.html", nav)

    def test_model_client_uses_authenticated_supabase_functions_without_key_persistence(self):
        model = (UI / "assets" / "model.js").read_text(encoding="utf-8")
        for method in ("saveKey", "listKeys", "deleteCredential", "chat"):
            self.assertIn(method, model)
        self.assertIn("byok-vault", model)
        self.assertIn("model-proxy", model)
        settings = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        self.assertIn("row.last4", settings)
        self.assertIn("row.updated_at", settings)
        self.assertNotIn("row.api_key", settings)
        self.assertIn("access_token", model)
        self.assertIn("apikey", model)
        self.assertNotIn("api_key", model.split("listKeys:", 1)[1])
        self.assertNotIn("localStorage", model)

    def test_settings_uses_vault_and_server_metadata_only(self):
        html = (UI / "settings.html").read_text(encoding="utf-8")
        script = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        self.assertIn('id="vaultProvider"', html)
        self.assertIn('id="vaultKey"', html)
        self.assertIn('src="assets/model.js"', html)
        self.assertIn("WB_MODEL.saveKey", script)
        self.assertIn("WB_MODEL.listKeys", script)
        self.assertIn("WB_MODEL.deleteCredential", script)

    def test_assistant_never_calls_provider_directly_or_echoes_key(self):
        script = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        self.assertIn("WB_MODEL.chat", script)
        self.assertNotIn("Authorization: 'Bearer ' + key", script)
        self.assertNotIn("fetch(pending.url", script)
        self.assertNotIn("直连失败：HTTP ' + response.status + ' · ' + detail", script)

    def test_custom_base_url_travels_with_vault_key(self):
        settings = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        model = (UI / "assets" / "model.js").read_text(encoding="utf-8")
        self.assertIn("window.WB_MODEL.saveKey(provider, value, baseUrl, label)", settings)
        self.assertIn("payload.base_url", model)

    def test_byok_retry_reuses_paid_candidate(self):
        assistant = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        self.assertIn("pending.paid && !pending.candidate", assistant)
        self.assertIn("不会重复调用模型", assistant)
        self.assertIn("pending.savedId", assistant)

    def test_assistant_previews_html_and_only_sends_model_proxy_fields(self):
        html = (UI / "assistant-demo.html").read_text(encoding="utf-8")
        assistant = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        model = (UI / "assets" / "model.js").read_text(encoding="utf-8")
        self.assertIn('id="modelPreview"', html)
        self.assertNotIn('id="requestJson"', html)
        self.assertIn("model_id:", assistant)
        self.assertNotIn("showRequest({ method:", assistant)
        self.assertIn("allowed", model)

    def test_functions_csp_and_asset_registry(self):
        server = (ROOT / "scripts" / "learning_server.py").read_text(encoding="utf-8")
        self.assertIn("def build_csp(", server)
        self.assertIn("LWB_SUPABASE_URL", server)
        self.assertIn("script-src 'self'", server)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", server)
        self.assertNotIn("jgqvyupnjaktfydwrbwt", server)
        self.assertEqual(server.count("'/assets/model.js'"), 1)
        self.assertEqual(server.count("/assets/model.js"), 1)
        headers = (UI / "_headers").read_text(encoding="utf-8")
        self.assertIn("Content-Security-Policy", headers)
        self.assertIn("script-src 'self'", headers)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", headers)
        self.assertIn("frame-ancestors 'none'", headers)

    def test_assistant_loads_auth_config_and_model_before_client(self):
        html = (UI / "assistant-demo.html").read_text(encoding="utf-8")
        scripts = re.findall(r'<script defer src="([^"]+)"', html)
        self.assertLess(scripts.index("assets/supabase-config.js"), scripts.index("assets/model.js"))
        self.assertLess(scripts.index("assets/auth.js"), scripts.index("assets/model.js"))
        self.assertLess(scripts.index("assets/model.js"), scripts.index("assets/assistant.js"))

    def test_assistant_confirmation_routes_through_proxy_and_cancel_clears_pending(self):
        script = (UI / "assets" / "assistant.js").read_text(encoding="utf-8")
        self.assertIn("window.WB_MODEL.chat", script)
        self.assertNotIn("fetch(pending.url", script)
        cancel = script.split("$('cancelBtn').addEventListener('click'", 1)[1].split("});", 1)[0]
        self.assertIn("api.pending = null", cancel)
        self.assertNotIn("WB_MODEL.chat", cancel)

    def test_vault_supports_multi_credentials_and_model_catalog_without_secret_leaks(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        for token in ('["GET", "POST", "PATCH", "DELETE"]', '"user_api_credentials"', '"user_models"', '"user_model_defaults"', 'legacy_provider:', 'ciphertext:', 'iv:', 'credential_id:', 'model_id:'):
            with self.subTest(token=token):
                self.assertIn(token, vault)
        self.assertIn('.insert(', vault)
        self.assertIn('from("user_api_credentials").insert(', vault)
        self.assertNotIn('from("user_api_credentials").upsert(', vault)
        self.assertIn('const owner = authData.user.id', vault)
        self.assertGreaterEqual(vault.count('.eq("owner", owner)'), 8)
        self.assertIn('MODEL_ID_TOO_LONG', vault)
        self.assertIn('MODEL_ID_REQUIRED', vault)
        self.assertIn('credentialMeta', vault)

    def test_vault_enforces_model_credential_provider_and_owner_preference(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        self.assertIn('select("id,provider").eq("owner", owner).eq("id", credentialId)', vault)
        self.assertIn('provider !== credential.provider', vault)
        self.assertIn('return fail("MODEL_NOT_FOUND", 404, cors)', vault)
        self.assertEqual(vault.count('.select("id").eq("owner", owner).eq("id", normalizedId)'), 1)
        model_patch = vault.split('if (request.method === "PATCH" && resource === "models")', 1)[1].split('if (request.method === "POST" && resource === "defaults")', 1)[0]
        self.assertIn('!["model"].includes(key)', model_patch)
        self.assertNotIn('body.credential_id', model_patch)
        self.assertNotIn('body.provider', model_patch)
        self.assertIn('if (credential.provider !== "custom")', vault)
        self.assertIn('from("user_models").delete().eq("owner", owner).eq("id", id)', vault)

    def test_vault_credentials_crud_is_owner_scoped_and_response_is_allowlisted(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        credential_lines = [line for line in vault.splitlines() if 'from("user_api_credentials")' in line]
        self.assertGreaterEqual(len(credential_lines), 5)
        for line in credential_lines:
            if '.insert(' in line:
                self.assertIn('insert({ owner,', line)
            elif '.select(' in line:
                self.assertIn('.eq("owner", owner)', line)
            elif '.update(' in line or '.delete(' in line:
                self.assertIn('.eq("owner", owner)', line)
        self.assertIn('.insert({ owner, provider, legacy_provider: null', vault)
        self.assertIn('.update(changes).eq("owner", owner).eq("id", id)', vault)
        self.assertIn('.delete().eq("owner", owner).eq("id", id)', vault)
        self.assertIn('.select("id,legacy_provider,label,provider,last4,base_url,key_version,created_at,updated_at")', vault)
        self.assertNotIn('api_key:', vault)
        self.assertNotIn('ciphertext:', vault.split('const credentialMeta', 1)[1].split(";", 1)[0])
        self.assertNotIn('iv:', vault.split('const credentialMeta', 1)[1].split(";", 1)[0])

    def test_vault_custom_base_url_is_validated_on_create_and_update(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        create = vault.split('if (request.method === "POST" && resource === "credentials")', 1)[1].split('if (request.method === "PATCH" && resource === "credentials")', 1)[0]
        update = vault.split('if (request.method === "PATCH" && resource === "credentials")', 1)[1].split('if (request.method === "POST" && resource === "models")', 1)[0]
        self.assertIn('provider === "custom" && !validCustomUrl(body.base_url)', create)
        self.assertIn('provider === "custom" ? body.base_url : null', create)
        self.assertIn('if (credential.provider !== "custom")', update)
        self.assertIn('!validCustomUrl(body.base_url)', update)

    def test_vault_model_provider_preferences_and_delete_cascade_contract(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        migration = (ROOT.parent / "supabase" / "migrations" / "20261130010000_multi_model_key_vault.sql").read_text(encoding="utf-8")
        self.assertIn('provider !== credential.provider', vault)
        model_patch = vault.split('if (request.method === "PATCH" && resource === "models")', 1)[1].split('if (request.method === "POST" && resource === "defaults")', 1)[0]
        self.assertIn('!["model"].includes(key)', model_patch)
        self.assertNotIn('body.credential_id', model_patch)
        self.assertNotIn('body.provider', model_patch)
        self.assertGreaterEqual(vault.count('return fail("MODEL_NOT_FOUND", 404, cors)'), 2)
        self.assertEqual(vault.count('.select("id").eq("owner", owner).eq("id", normalizedId)'), 1)
        self.assertGreaterEqual(vault.count('.eq("owner", owner)'), 8)
        self.assertIn('foreign key (credential_id, owner) references public.user_api_credentials(id, owner) on delete cascade', migration)
        self.assertIn('foreign key (model_id, owner) references public.user_models(id, owner) on delete cascade', migration)
        self.assertIn('.delete().eq("owner", owner).eq("id", id)', vault)

    def test_vault_rejects_unknown_resources_and_non_object_json_with_clear_400(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        self.assertIn('if (!["credentials", "models", "defaults"].includes(resource))', vault)
        models_get = vault.split('if (resource === "models")', 1)[1].split('\n      }', 1)[0]
        self.assertIn('default_model_id:', models_get)
        self.assertNotIn('course_selections', models_get)
        self.assertNotIn('course_model_selections', vault)
        self.assertNotIn('resource === "courses"', vault)
        self.assertIn('JSON.parse(raw)', vault)
        self.assertIn('INVALID_JSON', vault)
        self.assertIn('typeof parsedBody !== "object" || parsedBody === null || Array.isArray(parsedBody)', vault)

    def test_vault_credential_patch_rejects_empty_and_blank_label_and_missing_is_404(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        patch = vault.split('if (request.method === "PATCH" && resource === "credentials")', 1)[1].split('if (request.method === "POST" && resource === "models")', 1)[0]
        self.assertIn('Object.keys(body).length === 0', patch)
        self.assertIn('if (!label)', patch)
        self.assertIn('return fail("CREDENTIAL_NOT_FOUND", 404, cors)', patch)
        self.assertIn('.maybeSingle()', patch)

    def test_vault_credential_patch_allowlists_fields_before_timestamp_and_update(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        patch = vault.split('if (request.method === "PATCH" && resource === "credentials")', 1)[1].split('if (request.method === "POST" && resource === "models")', 1)[0]
        self.assertIn('Object.keys(body).some((key) => !["label", "base_url", "api_key"].includes(key))', patch)
        self.assertLess(patch.index('Object.keys(body).some((key) =>'), patch.index('changes.updated_at ='))
        self.assertIn('if (Object.keys(changes).length === 0) return fail("EMPTY_PATCH", 400, cors)', patch)
        self.assertLess(patch.index('if (Object.keys(changes).length === 0)'), patch.index('.update(changes)'))

    def test_vault_model_patch_allowlists_fields_before_timestamp_and_update(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        patch = vault.split('if (request.method === "PATCH" && resource === "models")', 1)[1].split('if (request.method === "POST" && resource === "defaults")', 1)[0]
        self.assertIn('Object.keys(body).some((key) => !["model"].includes(key))', patch)
        self.assertLess(patch.index('Object.keys(body).some((key) =>'), patch.index('changes.updated_at = new Date().toISOString()'))
        self.assertIn('if (Object.keys(changes).length === 0) return fail("EMPTY_PATCH", 400, cors)', patch)
        self.assertLess(patch.index('if (Object.keys(changes).length === 0)'), patch.index('.update(changes)'))

    def test_vault_model_create_distinguishes_credential_lookup_error_from_missing(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        create = vault.split('if (request.method === "POST" && resource === "models")', 1)[1].split('if (request.method === "PATCH" && resource === "models")', 1)[0]
        self.assertIn('if (credentialError) return fail("DATABASE_ERROR", 500, cors)', create)
        self.assertIn('if (!credential) return fail("CREDENTIAL_NOT_FOUND", 404, cors)', create)

    def test_vault_model_patch_missing_owned_row_is_404(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        patch = vault.split('if (request.method === "PATCH" && resource === "models")', 1)[1].split('if (request.method === "POST" && resource === "defaults")', 1)[0]
        self.assertIn('.update(changes).eq("owner", owner).eq("id", id)', patch)
        self.assertIn('if (!data) return fail("MODEL_NOT_FOUND", 404, cors)', patch)

    def test_vault_distinguishes_preference_db_errors_and_missing_rows(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        self.assertEqual(vault.count('if (modelError) return fail("DATABASE_ERROR", 500, cors)'), 1)
        self.assertEqual(vault.count('if (!model) return fail("MODEL_NOT_FOUND", 404, cors)'), 1)

    def test_vault_delete_reports_missing_owner_scoped_resources_as_404(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        for table, not_found_code in (("user_models", "MODEL_NOT_FOUND"), ("user_api_credentials", "CREDENTIAL_NOT_FOUND")):
            operation = vault.split(f'from("{table}").delete()', 1)[1].split("\n      }", 1)[0]
            self.assertIn('.select("id")', operation)
            self.assertIn('.maybeSingle()', operation)
            self.assertIn(f'if (!data) return fail("{not_found_code}", 404, cors)', operation)
        self.assertNotIn('course_model_selections', vault)

    def test_vault_model_id_is_trimmed_before_length_check_for_create_and_update(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        self.assertIn('const normalizeModelId = (model: unknown) => typeof model === "string" ? model.trim() : ""', vault)
        self.assertIn('normalizeModelId(model).length <= 200', vault)
        self.assertIn('const normalizedModelId = normalizeModelId(body.model)', vault)

    def test_settings_has_no_course_model_controls_or_api_calls(self):
        html = (UI / "settings.html").read_text(encoding="utf-8")
        settings = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        model = (UI / "assets" / "model.js").read_text(encoding="utf-8")
        self.assertNotIn("courseModelSettings", html)
        self.assertNotIn("data-course-id", html)
        for text in ("course", "Course", "setCourseModel", "listCourseModels", "clearCourseModel", "renderCourseSelections"):
            with self.subTest(text=text):
                self.assertNotIn(text, settings)
                self.assertNotIn(text, model)
        self.assertIn("saveKey(provider, value, baseUrl, label)", settings)
        self.assertIn("modelList", settings)

    def test_empty_default_selection_clears_default_model(self):
        settings = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        model = (UI / "assets" / "model.js").read_text(encoding="utf-8")
        self.assertIn("window.WB_MODEL.clearDefaultModel()", settings)
        self.assertIn("clearDefaultModel:", model)
        self.assertIn("vault('defaults', 'DELETE')", model)

    def test_default_model_change_restores_previous_selection_on_failure(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is required for the settings interaction harness")
        script = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        harness = r'''const fs = require('fs');
const vm = require('vm');
const source = fs.readFileSync(process.argv[1], 'utf8');
async function run(method) {
  const listeners = {};
  const initialValue = 'old';
  const elements = {};
  function makeElement(id) {
    return elements[id] = {
      id, _value: id === 'defaultModelSelect' ? 'old' : '', dataset: id === 'defaultModelSelect' ? {previousValue:'old'} : {}, options: [], children: [], textContent: '', hidden: false,
      get value() { return this._value; },
      set value(value) { this._value = this.options.some(option => option.value === value) || value === 'old' ? value : ''; },
      addEventListener(name, fn) { listeners[id + ':' + name] = fn; },
      appendChild(child) { this.children.push(child); this.options.push(child); },
      getContext() { return this; }
    };
  }
  const ids = ['persistentKeyMeta','credentialList','modelList','modelCredential','addModelButton','defaultModelSelect','persistentKeyButton','vaultKey','loginLink','accountState','accountEmail','logoutButton','exportData','clearData'];
  ids.forEach(makeElement);
  const elementsApi = { createElement: (tag) => ({tag, textContent:'', value:'', dataset:{}, options:[], children:[], appendChild(child){this.children.push(child);this.options.push(child);}, addEventListener(){}}), getElementById: (id) => elements[id] || makeElement(id) };
  const failure = new Error(method + ' failed');
  let saved, cleared;
  const context = { document: elementsApi, localStorage: {length:0}, location:{reload(){}}, Blob:function(){}, URL:{createObjectURL(){return '';},revokeObjectURL(){}}, window:{confirm(){return false;}, WB_AUTH:{session(){return null;}}, WB_MODEL:{listKeys(){return Promise.resolve([]);},listModels(){return Promise.resolve({models:[{id:'old',model:'old-model'},{id:'new',model:'new-model'}],default_model_id:'old'});},setDefaultModel(){saved=true;return Promise.reject(failure);},clearDefaultModel(){cleared=true;return Promise.reject(failure);}}}, Promise, console };
  vm.runInNewContext(source, context);
  await new Promise(resolve => setImmediate(resolve));
  elements.defaultModelSelect.value = 'old';
  elements.defaultModelSelect.dataset.previousValue = 'old';
  const select = elements.defaultModelSelect;
  select.value = method === 'set' ? 'new' : '';
  listeners['defaultModelSelect:change'].call(select);
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
  return {value:select.value, status:elements.persistentKeyMeta.textContent, saved, cleared};
}
(async()=>{
 for (const method of ['set','clear']) {
  const result=await run(method);
  if(result.value!=='old'||!result.status.includes('设置默认失败：')) throw new Error(method+' failure did not restore old selection and show error: '+JSON.stringify(result));
 }
})().catch(error=>{console.error(error.message);process.exitCode=1;});'''
        result = subprocess.run([node, "-e", harness, str(UI / "assets" / "settings.js")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_default_write_refresh_failure_keeps_new_selection_and_reports_saved_state(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is required for the settings interaction harness")
        harness = r'''const fs=require('fs'),vm=require('vm'),source=fs.readFileSync(process.argv[1],'utf8');
const listeners={},elements={};
function el(id){return elements[id]={id,value:'',dataset:{},options:[],textContent:'',hidden:false,addEventListener(name,fn){listeners[id+':'+name]=fn;},appendChild(child){this.options.push(child);}};}
['persistentKeyMeta','credentialList','modelList','modelCredential','addModelButton','defaultModelSelect','persistentKeyButton','vaultKey','loginLink','accountState','accountEmail','logoutButton','exportData','clearData'].forEach(el);
const doc={getElementById:id=>elements[id]||el(id),createElement:tag=>({tag,textContent:'',value:'',options:[],appendChild(){},addEventListener(){}})};
let writes=0,reads=0;const context={document:doc,localStorage:{length:0},location:{reload(){}},Blob:function(){},URL:{createObjectURL(){return '';},revokeObjectURL(){}},window:{confirm(){return false;},WB_AUTH:{session(){return {id:'user'};}},WB_MODEL:{listKeys(){return Promise.resolve([]);},listModels(){reads++;if(reads>1)return Promise.reject(new Error('refresh offline'));return Promise.resolve({models:[{id:'old',model:'old-model'},{id:'new',model:'new-model'}],default_model_id:'old'});},setDefaultModel(){writes++;return Promise.resolve();},clearDefaultModel(){writes++;return Promise.resolve();}}},Promise,console};
vm.runInNewContext(source,context);
(async()=>{await new Promise(resolve=>setImmediate(resolve));await new Promise(resolve=>setImmediate(resolve));const select=elements.defaultModelSelect;select.value='new';listeners['defaultModelSelect:change'].call(select);await new Promise(resolve=>setImmediate(resolve));await new Promise(resolve=>setImmediate(resolve));if(writes!==1||select.value!=='new'||!elements.persistentKeyMeta.textContent.includes('默认已保存但同步失败'))throw new Error(JSON.stringify({writes,value:select.value,status:elements.persistentKeyMeta.textContent}));if(select.options[0].value!=='')throw new Error('empty default option must have explicit empty value');})().catch(e=>{console.error(e.message);process.exitCode=1;});'''
        result = subprocess.run([node, "-e", harness, str(UI / "assets" / "settings.js")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_stale_refresh_does_not_replace_last_successful_default_for_rollback(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is required for the settings interaction harness")
        harness = r'''const fs=require('fs'),vm=require('vm'),source=fs.readFileSync(process.argv[1],'utf8');
const listeners={},elements={};
function el(id){return elements[id]={id,value:'',dataset:{},options:[],textContent:'',hidden:false,addEventListener(name,fn){listeners[id+':'+name]=fn;},appendChild(child){this.options.push(child);}};}
['persistentKeyMeta','credentialList','modelList','modelCredential','addModelButton','defaultModelSelect','persistentKeyButton','vaultKey','loginLink','accountState','accountEmail','logoutButton','exportData','clearData'].forEach(el);
const doc={getElementById:id=>elements[id]||el(id),createElement:()=>({textContent:'',value:'',options:[],appendChild(){},addEventListener(){}})};
let reads=0,writes=0;const context={document:doc,localStorage:{length:0},location:{reload(){}},Blob:function(){},URL:{createObjectURL(){return '';},revokeObjectURL(){}},window:{confirm(){return false;},WB_AUTH:{session(){return null;}},WB_MODEL:{listKeys(){return Promise.resolve([]);},listModels(){reads++;return Promise.resolve({models:[{id:'old',model:'old-model'},{id:'new',model:'new-model'}],default_model_id:'old'});},setDefaultModel(id){writes++;return writes===1?Promise.resolve():Promise.reject(new Error('write failed'));},clearDefaultModel(){return Promise.reject(new Error('write failed'));}}},Promise,console};
vm.runInNewContext(source,context);
(async()=>{await new Promise(resolve=>setImmediate(resolve));const select=elements.defaultModelSelect;select.value='new';listeners['defaultModelSelect:change'].call(select);await new Promise(resolve=>setImmediate(resolve));await new Promise(resolve=>setImmediate(resolve));if(select.value!=='new')throw new Error('refresh overwrote selected value');await context.window.listKeyMeta();await new Promise(resolve=>setImmediate(resolve));await new Promise(resolve=>setImmediate(resolve));select.value='old';listeners['defaultModelSelect:change'].call(select);await new Promise(resolve=>setImmediate(resolve));await new Promise(resolve=>setImmediate(resolve));if(writes!==2||select.value!=='new')throw new Error(JSON.stringify({writes,value:select.value,status:elements.persistentKeyMeta.textContent}));})().catch(e=>{console.error(e.message);process.exitCode=1;});'''
        result = subprocess.run([node, "-e", harness, str(UI / "assets" / "settings.js")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_vault_refresh_failure_after_write_shows_sync_error(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is required for the settings interaction harness")
        harness = r'''const fs=require('fs'),vm=require('vm'),source=fs.readFileSync(process.argv[1],'utf8');
const listeners={},elements={};
function el(id){return elements[id]={id,value:'',dataset:{},options:[],textContent:'',hidden:false,addEventListener(name,fn){listeners[id+':'+name]=fn;},appendChild(child){this.options.push(child);}};}
['persistentKeyMeta','credentialList','modelList','modelCredential','addModelButton','defaultModelSelect','persistentKeyButton','vaultKey','loginLink','accountState','accountEmail','logoutButton','exportData','clearData','vaultProvider','vaultBaseUrl','credentialLabel'].forEach(el);
const doc={getElementById:id=>elements[id]||el(id),createElement:()=>({textContent:'',options:[],appendChild(){},addEventListener(){}})};
let writes=0,failReads=false,authenticated=false;const context={document:doc,localStorage:{length:0},location:{reload(){}},Blob:function(){},URL:{createObjectURL(){return '';},revokeObjectURL(){}},window:{confirm(){return false;},WB_AUTH:{session(){return authenticated?{id:'user'}:null;}},WB_MODEL:{saveKey(){writes++;return Promise.resolve();},listKeys(){return failReads?Promise.reject(new Error('refresh offline')):Promise.resolve([]);},listModels(){return Promise.resolve({models:[],default_model_id:null});}}},Promise,console};
vm.runInNewContext(source,context);elements.vaultKey.value='secret';elements.vaultProvider.value='deepseek';elements.credentialLabel.value='primary';
(async()=>{await new Promise(resolve=>setImmediate(resolve));await new Promise(resolve=>setImmediate(resolve));authenticated=true;failReads=true;await context.window.savePersistentKey();if(writes!==1||!elements.persistentKeyMeta.textContent.includes('同步失败'))throw new Error(JSON.stringify({writes,status:elements.persistentKeyMeta.textContent}));})().catch(e=>{console.error(e.message);process.exitCode=1;});'''
        result = subprocess.run([node, "-e", harness, str(UI / "assets" / "settings.js")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_vault_delete_defaults_is_owner_scoped(self):
        vault = (ROOT.parent / "supabase" / "functions" / "byok-vault" / "index.ts").read_text(encoding="utf-8")
        self.assertIn('if (request.method === "DELETE" && resource === "defaults")', vault)
        self.assertIn('from("user_model_defaults").delete().eq("owner", owner)', vault)
        self.assertIn('return json({ deleted: true }, 200, cors)', vault)

    def test_multi_key_model_settings_uses_vault_resource_crud_and_model_id_proxy(self):
        html = (UI / "settings.html").read_text(encoding="utf-8")
        settings = (UI / "assets" / "settings.js").read_text(encoding="utf-8")
        model = (UI / "assets" / "model.js").read_text(encoding="utf-8")
        for element in ('id="credentialList"', 'id="credentialLabel"', 'id="modelList"', 'id="modelCredential"', 'id="modelId"'):
            self.assertIn(element, html)
        for method in ("updateCredential", "deleteCredential", "listModels", "createModel", "updateModel", "deleteModel", "setDefaultModel", "testModel"):
            self.assertIn(method + ":", model)
        self.assertIn("saveKey: function", model)
        self.assertIn("vault('models'", model)
        self.assertIn("default_model_id", settings)
        self.assertIn("model_id", settings)
        self.assertIn("row.last4", settings)
        self.assertIn("row.updated_at", settings)
        self.assertNotIn("row.api_key", settings)
        self.assertNotIn("localStorage.setItem('lwb-byok-key'", settings)
        self.assertNotIn("lwb-byok-key", settings)

    def test_model_error_codes_map_server_uppercase_codes(self):
        model = (UI / "assets" / "model.js").read_text(encoding="utf-8")
        for code in ("AUTH_REQUIRED", "AUTH_INVALID", "INVALID_PROVIDER", "KEY_NOT_FOUND", "RATE_LIMITED", "PROVIDER_ERROR", "PROXY_FAILED"):
            self.assertIn(code, model)
        self.assertNotIn("service_role", model)


if __name__ == "__main__":
    unittest.main()
