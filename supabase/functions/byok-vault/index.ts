import { createClient } from "https://esm.sh/@supabase/supabase-js@2";
import { corsHeaders, originAllowed } from "../_shared/cors.ts";
import { encryptSecret } from "../_shared/crypto.ts";
import { isKnownProvider, validCustomUrl } from "../_shared/providers.ts";

const json = (body: unknown, status: number, headers: HeadersInit) => new Response(JSON.stringify(body), { status, headers: { ...Object.fromEntries(new Headers(headers)), "Content-Type": "application/json" } });
const fail = (code: string, status: number, headers: HeadersInit) => json({ error: code }, status, headers);
const MODEL_ID_REQUIRED = "MODEL_ID_REQUIRED";
const MODEL_ID_TOO_LONG = "MODEL_ID_TOO_LONG";
const normalizeModelId = (model: unknown) => typeof model === "string" ? model.trim() : "";
const modelValid = (model: unknown) => normalizeModelId(model).length > 0 && normalizeModelId(model).length <= 200;
const credentialMeta = (row: any) => ({ id: row.id, legacy_provider: row.legacy_provider, label: row.label, provider: row.provider, last4: row.last4, base_url: row.base_url, key_version: row.key_version, created_at: row.created_at, updated_at: row.updated_at });

Deno.serve(async (request) => {
  const origin = request.headers.get("origin");
  const cors = corsHeaders(origin);
  if (request.method === "OPTIONS") return new Response(null, { status: originAllowed(origin) ? 204 : 403, headers: cors });
  if (!originAllowed(origin)) return fail("ORIGIN_FORBIDDEN", 403, cors);
  if (!["GET", "POST", "PATCH", "DELETE"].includes(request.method)) return fail("METHOD_NOT_ALLOWED", 405, cors);
  const url = Deno.env.get("SUPABASE_URL");
  const anon = Deno.env.get("SUPABASE_ANON_KEY");
  const service = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  const token = request.headers.get("authorization")?.replace(/^Bearer\s+/i, "");
  if (!url || !anon || !service) return fail("SERVER_CONFIG_ERROR", 500, cors);
  if (!token) return fail("AUTH_REQUIRED", 401, cors);
  const authClient = createClient(url, anon, { global: { headers: { Authorization: `Bearer ${token}` } } });
  const { data: authData, error: authError } = await authClient.auth.getUser();
  if (authError || !authData.user) return fail("AUTH_INVALID", 401, cors);
  const owner = authData.user.id;
  const db = createClient(url, service);
  try {
    const parsed = new URL(request.url);
    const resource = parsed.searchParams.get("resource") ?? "credentials";
    if (!["credentials", "models", "defaults"].includes(resource)) return fail("INVALID_RESOURCE", 400, cors);
    if (request.method === "GET") {
      if (resource === "models") {
        const [models, defaults] = await Promise.all([
          db.from("user_models").select("id,credential_id,provider,model,created_at,updated_at").eq("owner", owner),
          db.from("user_model_defaults").select("model_id").eq("owner", owner).maybeSingle(),
        ]);
        if (models.error || defaults.error) return fail("DATABASE_ERROR", 500, cors);
        return json({ models: models.data ?? [], default_model_id: defaults.data?.model_id ?? null }, 200, cors);
      }
      const { data, error } = await db.from("user_api_credentials").select("id,legacy_provider,label,provider,last4,base_url,key_version,created_at,updated_at").eq("owner", owner);
      if (error) return fail("DATABASE_ERROR", 500, cors);
      return json((data ?? []).map(credentialMeta), 200, cors);
    }
    const raw = await request.text();
    if (new TextEncoder().encode(raw).length > 8192) return fail("BODY_TOO_LARGE", 413, cors);
    let body: Record<string, any>;
    try {
      const parsedBody = raw ? JSON.parse(raw) : {};
      if (typeof parsedBody !== "object" || parsedBody === null || Array.isArray(parsedBody)) return fail("INVALID_BODY", 400, cors);
      body = parsedBody;
    } catch {
      return fail("INVALID_JSON", 400, cors);
    }
    if (request.method === "POST" && resource === "credentials") {
      const provider = body?.provider;
      const apiKey = body?.api_key;
      if (!isKnownProvider(provider)) return fail("INVALID_PROVIDER", 400, cors);
      if (typeof apiKey !== "string" || apiKey.length < 8 || apiKey.length > 4096) return fail("INVALID_KEY", 400, cors);
      if (provider === "custom" && !validCustomUrl(body.base_url)) return fail("INVALID_ENDPOINT", 400, cors);
      const encrypted = await encryptSecret(apiKey);
      const { data, error } = await db.from("user_api_credentials").insert({ owner, provider, legacy_provider: null, label: typeof body.label === "string" && body.label.trim() ? body.label.trim().slice(0, 100) : provider, ciphertext: encrypted.ciphertext, iv: encrypted.iv, key_version: 1, last4: apiKey.slice(-4), base_url: provider === "custom" ? body.base_url : null }).select("id,legacy_provider,label,provider,last4,base_url,key_version,created_at,updated_at").single();
      if (error) return fail("DATABASE_ERROR", 500, cors);
      return json(credentialMeta(data), 201, cors);
    }
    if (request.method === "PATCH" && resource === "credentials") {
      const id = parsed.searchParams.get("id");
      if (!id) return fail("CREDENTIAL_ID_REQUIRED", 400, cors);
      if (Object.keys(body).some((key) => !["label", "base_url", "api_key"].includes(key))) return fail("INVALID_PATCH", 400, cors);
      if (Object.keys(body).length === 0) return fail("EMPTY_PATCH", 400, cors);
      const changes: Record<string, unknown> = {};
      if (typeof body.label === "string") {
        const label = body.label.trim();
        if (!label) return fail("INVALID_LABEL", 400, cors);
        changes.label = label.slice(0, 100);
      }
      if (body.base_url !== undefined) {
        const { data: credential, error: credentialError } = await db.from("user_api_credentials").select("provider").eq("owner", owner).eq("id", id).maybeSingle();
        if (credentialError) return fail("DATABASE_ERROR", 500, cors);
        if (!credential) return fail("CREDENTIAL_NOT_FOUND", 404, cors);
        if (credential.provider !== "custom") return fail("INVALID_ENDPOINT", 400, cors);
        if (body.base_url !== null && !validCustomUrl(body.base_url)) return fail("INVALID_ENDPOINT", 400, cors);
        changes.base_url = body.base_url;
      }
      if (body.api_key !== undefined) {
        if (typeof body.api_key !== "string" || body.api_key.length < 8 || body.api_key.length > 4096) return fail("INVALID_KEY", 400, cors);
        const encrypted = await encryptSecret(body.api_key);
        Object.assign(changes, { ciphertext: encrypted.ciphertext, iv: encrypted.iv, key_version: 1, last4: body.api_key.slice(-4) });
      }
      if (Object.keys(changes).length === 0) return fail("EMPTY_PATCH", 400, cors);
      changes.updated_at = new Date().toISOString();
      const { data, error } = await db.from("user_api_credentials").update(changes).eq("owner", owner).eq("id", id).select("id,legacy_provider,label,provider,last4,base_url,key_version,created_at,updated_at").maybeSingle();
      if (error) return fail("DATABASE_ERROR", 500, cors);
      if (!data) return fail("CREDENTIAL_NOT_FOUND", 404, cors);
      return json(credentialMeta(data), 200, cors);
    }
    if (request.method === "POST" && resource === "models") {
      if (!modelValid(body.model)) return fail(typeof body.model === "string" && normalizeModelId(body.model) ? MODEL_ID_TOO_LONG : MODEL_ID_REQUIRED, 400, cors);
      const normalizedModelId = normalizeModelId(body.model);
      const provider = body.provider;
      const credentialId = body.credential_id;
      if (typeof credentialId !== "string" || !isKnownProvider(provider)) return fail("INVALID_MODEL", 400, cors);
      const { data: credential, error: credentialError } = await db.from("user_api_credentials").select("id,provider").eq("owner", owner).eq("id", credentialId).maybeSingle();
      if (credentialError) return fail("DATABASE_ERROR", 500, cors);
      if (!credential) return fail("CREDENTIAL_NOT_FOUND", 404, cors);
      if (provider !== credential.provider) return fail("INVALID_MODEL", 400, cors);
      const { data, error } = await db.from("user_models").insert({ owner, credential_id: credentialId, provider, model: normalizedModelId }).select("id,credential_id,provider,model,created_at,updated_at").single();
      if (error) return fail("DATABASE_ERROR", 500, cors);
      return json(data, 201, cors);
    }
    if (request.method === "PATCH" && resource === "models") {
      const id = parsed.searchParams.get("id");
      if (!id) return fail("MODEL_ID_REQUIRED", 400, cors);
      if (Object.keys(body).some((key) => !["model"].includes(key))) return fail("INVALID_PATCH", 400, cors);
      if (Object.keys(body).length === 0) return fail("EMPTY_PATCH", 400, cors);
      const changes: Record<string, unknown> = {};
      if (body.model !== undefined) {
        if (!modelValid(body.model)) return fail(typeof body.model === "string" && normalizeModelId(body.model) ? MODEL_ID_TOO_LONG : MODEL_ID_REQUIRED, 400, cors);
        changes.model = normalizeModelId(body.model);
      }
      if (Object.keys(changes).length === 0) return fail("EMPTY_PATCH", 400, cors);
      changes.updated_at = new Date().toISOString();
      const { data, error } = await db.from("user_models").update(changes).eq("owner", owner).eq("id", id).select("id,credential_id,provider,model,created_at,updated_at").maybeSingle();
      if (error) return fail("DATABASE_ERROR", 500, cors);
      if (!data) return fail("MODEL_NOT_FOUND", 404, cors);
      return json(data, 200, cors);
    }
    if (request.method === "POST" && resource === "defaults") {
      const modelId = body.model_id;
      if (typeof modelId !== "string" || !modelId.trim()) return fail("MODEL_ID_REQUIRED", 400, cors);
      const normalizedId = modelId.trim();
      const { data: model, error: modelError } = await db.from("user_models").select("id").eq("owner", owner).eq("id", normalizedId).maybeSingle();
      if (modelError) return fail("DATABASE_ERROR", 500, cors);
      if (!model) return fail("MODEL_NOT_FOUND", 404, cors);
      const { error } = await db.from("user_model_defaults").upsert({ owner, model_id: normalizedId, updated_at: new Date().toISOString() }, { onConflict: "owner" });
      if (error) return fail("DATABASE_ERROR", 500, cors);
      return json({ model_id: normalizedId }, 200, cors);
    }
    if (request.method === "DELETE" && resource === "defaults") {
      const { error } = await db.from("user_model_defaults").delete().eq("owner", owner);
      if (error) return fail("DATABASE_ERROR", 500, cors);
      return json({ deleted: true }, 200, cors);
    }
    if (request.method === "DELETE") {
      const id = parsed.searchParams.get("id");
      if (resource === "models") {
        if (!id) return fail("MODEL_ID_REQUIRED", 400, cors);
        const { data, error } = await db.from("user_models").delete().eq("owner", owner).eq("id", id).select("id").maybeSingle();
        if (error) return fail("DATABASE_ERROR", 500, cors);
        if (!data) return fail("MODEL_NOT_FOUND", 404, cors);
        return json({ id: data.id, deleted: true }, 200, cors);
      }
      if (!id) return fail("CREDENTIAL_ID_REQUIRED", 400, cors);
      const { data, error } = await db.from("user_api_credentials").delete().eq("owner", owner).eq("id", id).select("id").maybeSingle();
      if (error) return fail("DATABASE_ERROR", 500, cors);
      if (!data) return fail("CREDENTIAL_NOT_FOUND", 404, cors);
      return json({ id: data.id, deleted: true }, 200, cors);
    }
    return fail("INVALID_OPERATION", 400, cors);
  } catch {
    return fail("REQUEST_FAILED", 400, cors);
  }
});
