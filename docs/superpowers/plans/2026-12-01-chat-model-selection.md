# Chat Model Selection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove per-course model configuration and provide one global default model plus a temporary model selector on the assistant chat page.

**Architecture:** Keep encrypted credentials, saved model records, and the manually selected default in the personal settings and `byok-vault`. Remove course-specific selection state from the UI and database contract. The assistant loads the model catalog, uses a chat-page selection for the current session when present, and otherwise uses the user’s explicit default; all calls continue through `model-proxy` using `model_id`.

**Tech Stack:** Supabase Postgres migrations, Deno Edge Functions, vanilla HTML/CSS/JavaScript, Python unittest contract tests, browser verification.

---

## Files and responsibilities

- `supabase/migrations/20261130010000_multi_model_key_vault.sql` — remove creation/use of per-course model selection storage from this migration; preserve credential, model, and default model records. Add a forward-only migration if this migration may already have been applied in a shared environment; never rewrite an applied migration.
- `supabase/functions/byok-vault/index.ts` — model catalog returns only model list and default model ID; remove course selection CRUD while retaining credential/model/default operations.
- `ai-pilot/ui/assets/model.js` — remove course selection client methods; add a delete/clear-default method if not already implemented so the explicit “no default” setting works.
- `ai-pilot/ui/settings.html` and `ai-pilot/ui/assets/settings.js` — remove all per-course selectors and persistence; retain credential/model management and make the default selector’s empty choice clear the saved default.
- `ai-pilot/ui/assistant-demo.html` and `ai-pilot/ui/assets/assistant.js` — add an assistant-page model selector populated from saved model metadata; use its current selection for calls and fall back to the explicit default only when no chat selection is made; show a clear missing-model message.
- `ai-pilot/tests/test_settings_contract.py`, `ai-pilot/tests/test_ui_contract.py`, `ai-pilot/tests/test_model_proxy_contract.py`, and `ai-pilot/tests/test_rls_contract.py` — assert the no-course contract, default clearing, chat-level selection, model-ID proxy calls, and no silent fallback.

## Task 1: Replace course-selection API/schema contract

**Files:**
- Modify: `ai-pilot/tests/test_settings_contract.py`
- Modify: `ai-pilot/tests/test_rls_contract.py`
- Modify: `supabase/functions/byok-vault/index.ts`
- Modify: `supabase/migrations/20261130010000_multi_model_key_vault.sql` only if unapplied; otherwise add a new timestamped migration.

- [ ] **Step 1: Add failing contract assertions**

Assert model catalog returns `models` and `default_model_id` without `course_selections`; assert no `course_model_selections` table/policies are required by the new schema; assert the byok-vault source has no course selection POST/DELETE handling.

- [ ] **Step 2: Run focused tests and confirm failure**

Run: `python -B -m unittest ai-pilot.tests.test_settings_contract ai-pilot.tests.test_rls_contract -v`
Expected: FAIL on existing course selection contract.

- [ ] **Step 3: Remove course selection path**

In `byok-vault/index.ts`, change the models GET query to fetch only `user_models` and `user_model_defaults`, return `{ models, default_model_id }`, and remove `courses` from accepted resource names and the POST/DELETE course handling. Remove course-selection table creation and policies only in an unapplied migration; if the migration is already applied anywhere, keep it immutable and create a new migration that drops that table and its policies after confirming no production dependency.

- [ ] **Step 4: Run focused tests**

Run: `python -B -m unittest ai-pilot.tests.test_settings_contract ai-pilot.tests.test_rls_contract -v`
Expected: PASS with no course-selection API/schema contract.

## Task 2: Simplify settings and default model controls

**Files:**
- Modify: `ai-pilot/ui/settings.html`
- Modify: `ai-pilot/ui/assets/settings.js`
- Modify: `ai-pilot/ui/assets/model.js`
- Modify: `ai-pilot/tests/test_settings_contract.py`

- [ ] **Step 1: Add failing UI/API client tests**

Assert settings markup contains no `courseModelSettings`, `course-pharm`, `course-diag`, or `course-shanghan`; assert `model.js` exposes no course selection methods; assert choosing the empty default option calls the clear-default API.

- [ ] **Step 2: Run focused tests and confirm failure**

Run: `python -B -m unittest ai-pilot.tests.test_settings_contract -v`
Expected: FAIL while course controls and inert empty default remain.

- [ ] **Step 3: Remove course controls and handlers**

Delete the course model section from `settings.html`. In `settings.js`, remove course selector population, saved-course lookup, course change handlers, and clear-course handlers. Keep existing credential/model operations unchanged.

- [ ] **Step 4: Implement clear-default client and handler**

Expose `clearDefaultModel()` in `model.js` using `DELETE ?resource=defaults`. In `settings.js`, when the default selector changes to empty, call `clearDefaultModel()`, reload vault state on success, and restore prior selection with an explicit status message on failure. Implement owner-scoped DELETE defaults handling in `byok-vault/index.ts` if not already covered by Task 1.

- [ ] **Step 5: Run tests and syntax checks**

Run: `python -B -m unittest ai-pilot.tests.test_settings_contract -v`
Run: `node --check ai-pilot/ui/assets/model.js`
Run: `node --check ai-pilot/ui/assets/settings.js`
Expected: all pass.

## Task 3: Add chat-page model selection

**Files:**
- Modify: `ai-pilot/ui/assistant-demo.html`
- Modify: `ai-pilot/ui/assets/assistant.js`
- Modify: `ai-pilot/tests/test_ui_contract.py`

- [ ] **Step 1: Add failing chat contract tests**

Assert assistant markup contains a model selector and no course-specific model control; model catalog loads after authentication; calls use selected chat `model_id` when set and `default_model_id` otherwise; neither configured model produces an explicit settings prompt; request payload never relies on provider or course ID.

- [ ] **Step 2: Run focused tests and confirm failure**

Run: `python -B -m unittest ai-pilot.tests.test_ui_contract -v`
Expected: FAIL until chat selector and selection priority are implemented.

- [ ] **Step 3: Add model selector and populate it**

Add an accessible `<select>` to the assistant page. Load `WB_MODEL.listModels()` when the page initializes and after authentication changes; render the saved model ID and associated credential label/provider metadata using `textContent`. Include a blank “使用默认模型” option. Do not expose secrets.

- [ ] **Step 4: Resolve model ID for each call**

In `collectByok`, remove course ID discovery and course-selection lookup. Select the chat selector’s non-empty value first; otherwise use `catalog.default_model_id`. If neither exists, show a direct prompt to configure a model/default in personal settings and stop before confirmation or proxy call. Keep confirmation-before-call, preview rendering, real error reporting, and duplicate-call guard unchanged.

- [ ] **Step 5: Verify focused tests and syntax**

Run: `python -B -m unittest ai-pilot.tests.test_ui_contract -v`
Run: `node --check ai-pilot/ui/assets/assistant.js`
Expected: PASS.

## Task 4: Integration verification

**Files:**
- Modify relevant tests only if they assert removed course-selection behavior.

- [ ] **Step 1: Run all Python tests**

Run: `python -B -m unittest discover -s ai-pilot/tests -v`
Expected: all tests pass; retain unrelated user files including `ai-pilot/settings-test.log`.

- [ ] **Step 2: Run browser-script syntax checks**

Run: `node --check ai-pilot/ui/assets/model.js`; `node --check ai-pilot/ui/assets/settings.js`; `node --check ai-pilot/ui/assets/assistant.js`.
Expected: all pass.

- [ ] **Step 3: Check Edge Function tooling**

Run: `deno check supabase/functions/byok-vault/index.ts`; `deno check supabase/functions/model-proxy/index.ts`.
Expected: both pass, or report Deno unavailable without substituting an unrelated checker.

- [ ] **Step 4: Browser verify selection behavior**

Open the existing assistant page with a test account. Verify model options load, an explicitly selected chat model wins over the default, blank selection uses the default, and no available model produces a clear setup message without invoking demo output. Verify selecting “no default” clears it after reload. Do not deploy or use live production credentials.

## Self-review coverage

- No per-course model UI, client methods, API, or active schema contract: Tasks 1–2.
- Credentials, multi-model binding, and explicit manual default remain: Tasks 1–2.
- Chat-level temporary model overrides the manual default: Task 3.
- Missing model is explicit and does not fall back to demo content: Task 3.
- Default can be cleared rather than leaving a stale server value: Task 2.
- Proxy continues resolving only authenticated saved model IDs: Task 1 and integration checks.
- Full test, syntax, Edge Function, and browser verification: Task 4.

**Execution constraints:** Do not commit, push, deploy, or modify `ai-pilot/settings-test.log` unless the user separately requests it.
