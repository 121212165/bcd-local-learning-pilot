# Model and Key Management Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Unify saved provider credentials and model choices so users can keep multiple encrypted Keys, bind multiple models to each Key, choose a default and per-course model, invoke it without re-entering secrets, and preview sanitized generated HTML.

**Architecture:** Keep credential encryption and provider calls in Supabase Edge Functions. Add stable credential/model records with owner enforcement and migrate the current one-key-per-provider vault without dropping the encrypted values. The static UI consumes only masked credential metadata and model IDs; the assistant sends a selected model ID, while the proxy resolves the authenticated user's associated credential server-side.

**Tech Stack:** Supabase Postgres migrations, Deno Edge Functions, vanilla HTML/CSS/JavaScript, Python unittest contract tests, browser-based live verification.

---

## Files and responsibilities

- `supabase/migrations/20261130010000_multi_model_key_vault.sql` — create credential/model tables or alter existing schema, migrate old rows, establish constraints/indexes and service-role-only access.
- `supabase/functions/byok-vault/index.ts` — authenticated CRUD for masked Keys and model records; never return plaintext or ciphertext.
- `supabase/functions/model-proxy/index.ts` — validate a model ID and resolve the owning user's associated credential before decrypting and proxying.
- `ai-pilot/ui/assets/model.js` — browser client methods for credentials/models and proxy payloads.
- `ai-pilot/ui/settings.html`, `ai-pilot/ui/assets/settings.js`, `ai-pilot/ui/assets/shell.css` — multiple Key list/add/rename/replace/delete, multi-model association, connectivity test, and explicit default control.
- `ai-pilot/ui/assistant-demo.html`, `ai-pilot/ui/assets/assistant.js` — remove provider selector and request JSON preview; select saved model per course; show sanitized HTML result and clear error states.
- `ai-pilot/tests/test_settings_contract.py`, `ai-pilot/tests/test_model_proxy_contract.py`, `ai-pilot/tests/test_ui_contract.py`, `ai-pilot/tests/test_rls_contract.py` — extend tests for migration, CRUD, ownership, model binding/defaults, UI behavior, and safe response contracts.

## Task 1: Specify and test the new database contract

**Files:**
- Create: `supabase/migrations/20261130010000_multi_model_key_vault.sql`
- Test: `ai-pilot/tests/test_rls_contract.py`

- [ ] **Step 1: Add failing schema contract tests**

Add tests asserting the migration has a credential primary key, a model table referencing credential ID and owner, no `(owner, provider)` uniqueness on the new credential table, a safe migration from `user_api_keys`, and RLS/service-role-only access. Assert migration retains old ciphertext/IV/last4/base_url and maps each old provider row to one new credential.

- [ ] **Step 2: Run focused tests and confirm failure**

Run: `python -B -m unittest ai-pilot.tests.test_rls_contract -v`
Expected: new migration contract tests fail because the migration does not exist.

- [ ] **Step 3: Write migration with preservation-first conversion**

Create a `user_model_credentials` table with UUID ID, owner FK, label, provider, ciphertext, IV, key version, last4, optional base_url, timestamps, and unique `(owner,id)`. Create `user_saved_models` with UUID ID, owner, credential ID, model ID, display name, timestamps, and unique `(owner,id)` plus unique `(owner,credential_id,model_id)`. Add default model and per-course selection records keyed by owner/course. Enforce credential owner relationship using a composite FK; enable RLS and revoke client roles, grant service_role only. Migrate each old `user_api_keys` row to one credential with deterministic safe label (provider plus last4) while retaining ciphertext and IV exactly. Do not drop the legacy table in this migration.

- [ ] **Step 4: Run focused tests and confirm pass**

Run: `python -B -m unittest ai-pilot.tests.test_rls_contract -v`
Expected: PASS; tests assert legacy data preservation and owner scoping.

- [ ] **Step 5: Validate migration against a disposable Supabase/Postgres database**

Run the repository's migration validation command (inspect the configured Supabase CLI workflow first); apply all migrations to a clean disposable database and verify each old-format row produces exactly one credential and no plaintext is present in the new schema.
Expected: clean migration succeeds and row counts/metadata match.

## Task 2: Implement multi-Key and model catalog API

**Files:**
- Modify: `supabase/functions/byok-vault/index.ts`
- Test: `ai-pilot/tests/test_settings_contract.py`
- Test: add Deno tests beside `supabase/functions/byok-vault/` if the current Deno test pattern supports handler injection.

- [ ] **Step 1: Add failing contract tests for credential CRUD**

Assert GET returns only `id`, `label`, `provider`, `last4`, `base_url`, timestamps, and associated model metadata; POST creates a new credential without overwriting another credential for the same provider; PATCH replacement/rename addresses credential ID; DELETE addresses ID and deletes its model references/default/course selection safely. Assert response bodies never include `api_key`, `ciphertext`, or `iv`.

- [ ] **Step 2: Run focused tests and confirm failure**

Run: `python -B -m unittest ai-pilot.tests.test_settings_contract -v`
Expected: new multi-Key contract assertions fail against provider-only API.

- [ ] **Step 3: Add authenticated credential endpoints**

Change the existing function to use ID-addressed GET/POST/PATCH/DELETE operations. On every DB operation constrain by `owner = authData.user.id`. POST validates provider, key length, label, and custom HTTPS URL, encrypts once, and inserts (never upserts by provider). PATCH permits label/Base URL updates and only replaces the secret when a new `api_key` is supplied; omit secret from response. GET returns only masked metadata and associated model summaries. DELETE removes only the authenticated user's credential and cascades model bindings.

- [ ] **Step 4: Add model and preference operations**

Add owner-scoped operations to add/remove a model binding for a credential, set one default model, and upsert/delete per-course model choice. Validate model IDs (non-empty, bounded length) and ensure every referenced model belongs to the authenticated owner. Default and course selections are IDs, never keys or tokens.

- [ ] **Step 5: Run focused tests**

Run: `python -B -m unittest ai-pilot.tests.test_settings_contract -v`
Expected: PASS for expected response fields and no-secret contracts.

- [ ] **Step 6: Run Deno lint/type check**

Run: `deno check supabase/functions/byok-vault/index.ts`
Expected: PASS with no type errors.

## Task 3: Route proxy by selected saved model

**Files:**
- Modify: `supabase/functions/model-proxy/index.ts`
- Modify: `ai-pilot/tests/test_model_proxy_contract.py`

- [ ] **Step 1: Add failing tests for model binding and ownership**

Assert request requires `model_id`, rejects unknown or another user's model, resolves the exact associated credential using owner and model ID, and never accepts client `provider` as authority for selecting a Key. Assert audit records the resolved provider and model string, not secret data.

- [ ] **Step 2: Run focused tests and confirm failure**

Run: `python -B -m unittest ai-pilot.tests.test_model_proxy_contract -v`
Expected: new assertions fail because the proxy currently selects Key using provider.

- [ ] **Step 3: Resolve model binding before decryption**

After authenticating the session, look up `user_saved_models` by `id` and `owner`, join its credential by both credential ID and owner, and reject missing rows as `MODEL_NOT_FOUND`. Derive provider, model ID, encrypted secret, IV, and custom Base URL only from these DB rows. Keep existing input limits, public-host resolution, redirect rejection, quota reservation, timeout, audit, and sanitized upstream error handling.

- [ ] **Step 4: Update request and audit contract**

Accept `model_id`, messages, and existing generation parameters. Ignore/reject any client provider/model text that conflicts with resolved model metadata. Use resolved model ID upstream. Ensure errors do not reveal whether another user's model ID exists.

- [ ] **Step 5: Run tests and Deno check**

Run: `python -B -m unittest ai-pilot.tests.test_model_proxy_contract -v`
Run: `deno check supabase/functions/model-proxy/index.ts`
Expected: both pass; no credential data is returned to browser.

## Task 4: Replace settings UI with saved credential/model management

**Files:**
- Modify: `ai-pilot/ui/settings.html`
- Modify: `ai-pilot/ui/assets/settings.js`
- Modify: `ai-pilot/ui/assets/model.js`
- Modify: `ai-pilot/ui/assets/shell.css`
- Test: `ai-pilot/tests/test_settings_contract.py`

- [ ] **Step 1: Add failing settings contract tests**

Assert settings provides a saved Key list, explicit add flow, label field, provider and custom Base URL, model association controls, model list with set-default action, connectivity test bound to selected Key+model, and no text claiming Key plaintext can be read back. Assert model.js exposes no API that fetches secret material.

- [ ] **Step 2: Run focused tests and confirm failure**

Run: `python -B -m unittest ai-pilot.tests.test_settings_contract -v`
Expected: fail because settings currently has one Key form and one provider/model preference pair.

- [ ] **Step 3: Implement API client methods**

Add `WB_MODEL` calls for listing/creating/updating/deleting credentials, managing models, default selection, course selection, and connectivity chat through `model_id`. Keep access token handling and error mapping; never persist Key input in localStorage.

- [ ] **Step 4: Implement list and forms**

Render saved credentials using DOM `textContent` only: label, provider, masked last4, Base URL where applicable, linked models, and update time. Add model items to each credential. Offer rename, replace Key, test, and delete. Provide small explicit “设为默认” control for model items. After add/update/delete, reload server state and preserve clear success/error feedback. Show Key input blank after save.

- [ ] **Step 5: Run settings tests and static syntax checks**

Run: `python -B -m unittest ai-pilot.tests.test_settings_contract -v`
Run: `node --check ai-pilot/ui/assets/model.js`
Run: `node --check ai-pilot/ui/assets/settings.js`
Expected: PASS.

## Task 5: Update assistant to choose saved model and course preference

**Files:**
- Modify: `ai-pilot/ui/assistant-demo.html`
- Modify: `ai-pilot/ui/assets/assistant.js`
- Modify: `ai-pilot/ui/assets/model.js`
- Test: `ai-pilot/tests/test_ui_contract.py`

- [ ] **Step 1: Add failing assistant contract tests**

Assert there is no provider selector and no request JSON output; a model selector loads saved model metadata, displays the associated masked Key label, per-course selection persists, and all real calls send `model_id`. Assert no default/no course selection prompts an explicit choice and no failure silently becomes synthetic output.

- [ ] **Step 2: Run focused tests and confirm failure**

Run: `python -B -m unittest ai-pilot.tests.test_ui_contract -v`
Expected: assertions fail against existing provider selector and request JSON preview.

- [ ] **Step 3: Add course identity and load selection**

Use the existing course/workspace identifier if available; inspect its current source before implementation. If the demo page has no stable course identifier, introduce a stable, documented `courseId` derived from the current workbench context (not title text). Load model catalog, default model, and saved course model after authentication. On user selection, persist it under that course ID and update status text.

- [ ] **Step 4: Replace provider selector and preview flow**

Remove provider/synthetic selection from the assistant UI. Before sending, require an explicit available model selection; generate a human-readable confirmation summary with course, model and task rather than JSON. Preserve confirmation-before-call. The right pane displays only the sanitized rendered HTML output after successful generation. Keep historical HTML version rendering and history comparison behavior intact.

- [ ] **Step 5: Improve status and error states**

Show loading, unauthenticated, no saved Key/model, selected model, testing, success, provider failure, timeout, quota and network states distinctly. Never equate local service connectivity with cloud model reachability. Do not present demo synthetic text as the result of a failed real-model request.

- [ ] **Step 6: Run tests and syntax checks**

Run: `python -B -m unittest ai-pilot.tests.test_ui_contract -v`
Run: `node --check ai-pilot/ui/assets/assistant.js`
Expected: PASS.

## Task 6: Integration verification and deployment readiness

**Files:**
- Modify tests as needed in `ai-pilot/tests/test_settings_contract.py`, `test_model_proxy_contract.py`, `test_ui_contract.py`, `test_rls_contract.py`.

- [ ] **Step 1: Run full existing test suite**

Run: `python -B -m unittest discover -s ai-pilot/tests -q`
Expected: all tests pass; update obsolete tests that asserted the old provider selector only when they directly conflict with this accepted redesign.

- [ ] **Step 2: Run all JavaScript and Deno checks**

Run: `node --check` for changed browser scripts and `deno check` for both Edge Functions.
Expected: no syntax/type errors.

- [ ] **Step 3: Verify migration and two-account isolation**

Apply migration to the configured test Supabase project only after reviewing project ref. Verify existing credential migration, add two same-provider Keys, associate multiple models to one Key, ensure account B cannot read/call/delete account A's records, and confirm no secret appears in network response/UI.
Expected: all checks pass; use disposable test credentials and clean them after tests.

- [ ] **Step 4: Verify end-to-end user flow in browser**

Using the test account, save two keys for the same provider; verify both masked entries survive reload. Bind multiple models to one key, set a default, select another model for one course, reload and verify it persists. Run connectivity test and a real confirmed call; confirm selected credential is used and HTML renders in the right preview pane. Trigger a deliberately invalid test key in disposable account and verify specific failure text with no fallback content.

- [ ] **Step 5: Deploy only after explicit review of migration and results**

Deploy Edge Functions and static frontend in the established release workflow. Do not push, merge, or deploy production-facing changes without explicit user instruction at execution time. Record deployment status and verification evidence; never include actual Key values.

## Self-review coverage

- Multiple Keys and no provider overwrite: Tasks 1–2.
- Masked display and no plaintext readback: Tasks 2 and 4.
- One Key to multiple models, user-selected default: Tasks 1–4.
- Per-course model selection and no re-entry: Tasks 1, 2, 5.
- Proxy selects exactly the bound Key: Task 3.
- HTML-only rendered output, no request JSON: Task 5.
- Explicit status/error reporting and no silent synthetic fallback: Task 5.
- Legacy migration and isolation: Tasks 1 and 6.
- Automated and live verification: Tasks 1–6.
