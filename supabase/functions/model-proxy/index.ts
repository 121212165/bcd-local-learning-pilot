import { createClient } from "https://esm.sh/@supabase/supabase-js@2";
import { corsHeaders, originAllowed } from "../_shared/cors.ts";
import { decryptSecret } from "../_shared/crypto.ts";
import { verifyPluginToken } from "../_shared/plugin_tokens.ts";
import { checkQuota } from "../_shared/quota.ts";
import { PROVIDERS, customChatEndpoint, isKnownProvider, resolvesToPublicHost, validCustomUrl, type Provider } from "../_shared/providers.ts";

const response = (body: unknown, status: number, headers: HeadersInit) => new Response(JSON.stringify(body), { status, headers: { ...Object.fromEntries(new Headers(headers)), "Content-Type": "application/json" } });
const errorResponse = (code: string, status: number, headers: HeadersInit) => response({ error: code }, status, headers);

function clientIp(request: Request): string {
  const forwarded = request.headers.get("x-forwarded-for") || "";
  const candidate = (request.headers.get("cf-connecting-ip") || forwarded.split(",")[0] || "").trim();
  return /^[0-9a-fA-F:.]{2,45}$/.test(candidate) ? candidate : "unknown";
}

Deno.serve(async (request) => {
  const origin = request.headers.get("origin");
  const cors = corsHeaders(origin);
  if (request.method === "OPTIONS") return new Response(null, { status: originAllowed(origin) ? 204 : 403, headers: cors });
  if (origin !== null && !originAllowed(origin)) return errorResponse("ORIGIN_FORBIDDEN", 403, cors);
  if (request.method !== "POST") return errorResponse("METHOD_NOT_ALLOWED", 405, cors);
  const url = Deno.env.get("SUPABASE_URL");
  const anon = Deno.env.get("SUPABASE_ANON_KEY");
  const service = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  const token = request.headers.get("authorization")?.replace(/^Bearer\s+/i, "");
  if (!url || !anon || !service) return errorResponse("SERVER_CONFIG_ERROR", 500, cors);
  if (!token) return errorResponse("AUTH_REQUIRED", 401, cors);
  const db = createClient(url, service);
  let owner: string;
  if (token.startsWith("lwb_")) {
    const pluginAuth = await verifyPluginToken(request, db);
    if (!pluginAuth) return errorResponse("AUTH_INVALID", 401, cors);
    owner = pluginAuth.owner;
  } else {
    const authClient = createClient(url, anon, { global: { headers: { Authorization: `Bearer ${token}` } } });
    const { data: authData, error: authError } = await authClient.auth.getUser();
    if (authError || !authData.user) return errorResponse("AUTH_INVALID", 401, cors);
    owner = authData.user.id;
  }
  const ip = clientIp(request);
  const quota = await checkQuota(owner, db);
  if (!quota.allowed) {
    if (quota.unavailable) return errorResponse("QUOTA_UNAVAILABLE", 503, cors);
    return response({ error: "QUOTA_EXCEEDED", plan: quota.plan, quota: quota.quota }, 429, cors);
  }
  let provider = "unknown";
  let model: string | null = null;
  let promptChars = 0;
  const started = Date.now();
  let logged = false;
  let audit: (ok: boolean, status: number, responseChars: number | null) => Promise<void> = async () => {};
  try {
    const raw = await request.text();
    if (new TextEncoder().encode(raw).length > 64 * 1024) return errorResponse("BODY_TOO_LARGE", 413, cors);
    const body = JSON.parse(raw);
    if (typeof body?.model_id !== "string" || !body.model_id.trim()) return errorResponse("MODEL_NOT_FOUND", 404, cors);
    if (!Array.isArray(body.messages) || !body.messages.length || body.messages.some((m: any) => !m || !["system", "user", "assistant"].includes(m.role) || typeof m.content !== "string")) return errorResponse("INVALID_MESSAGES", 400, cors);
    if (body.max_tokens !== undefined && (!Number.isInteger(body.max_tokens) || body.max_tokens < 1 || body.max_tokens > 2048)) return errorResponse("INVALID_MAX_TOKENS", 400, cors);
    if (body.temperature !== undefined && (typeof body.temperature !== "number" || body.temperature < 0 || body.temperature > 2)) return errorResponse("INVALID_TEMPERATURE", 400, cors);
    if (body.response_format !== undefined && (!body.response_format || typeof body.response_format !== "object")) return errorResponse("INVALID_RESPONSE_FORMAT", 400, cors);
    promptChars = body.messages.reduce((n: number, m: { content: string }) => n + m.content.length, 0);
    const { data: reservationId, error: reserveError } = await db.rpc("reserve_model_call", { p_owner: owner, p_client_ip: ip, p_provider: "unknown", p_model: null, p_prompt_chars: promptChars });
    if (reserveError) return errorResponse("RATE_LIMIT_UNAVAILABLE", 503, cors);
    if (reservationId === null || reservationId === undefined) return errorResponse("RATE_LIMITED", 429, cors);
    audit = async (ok: boolean, status: number, responseChars: number | null) => {
      if (logged) return;
      logged = true;
      await db.from("model_calls").update({ ok, status_code: status, latency_ms: Date.now() - started, response_chars: responseChars }).eq("id", reservationId);
    };
    const { data: modelRow, error: modelError } = await db.from("user_models").select("id,owner,credential_id,provider,model").eq("id", body.model_id.trim()).eq("owner", owner).maybeSingle();
    if (modelError || !modelRow) {
      await audit(false, 404, null);
      return errorResponse("MODEL_NOT_FOUND", 404, cors);
    }
    provider = modelRow.provider;
    model = modelRow.model;
    if (!isKnownProvider(provider)) {
      await audit(false, 404, null);
      return errorResponse("MODEL_NOT_FOUND", 404, cors);
    }
    const { data: keyRow, error: keyError } = await db.from("user_api_credentials").select("ciphertext,iv,base_url,provider,owner").eq("id", modelRow.credential_id).eq("owner", owner).maybeSingle();
    if (keyError || !keyRow || keyRow.provider !== provider || keyRow.owner !== owner) {
      await audit(false, 404, null);
      return errorResponse("MODEL_NOT_FOUND", 404, cors);
    }
    let endpoint: string;
    if (provider === "custom") {
      if (!validCustomUrl(keyRow.base_url)) {
        await audit(false, 400, null);
        return errorResponse("INVALID_ENDPOINT", 400, cors);
      }
      let publicHost = false;
      try {
        publicHost = await resolvesToPublicHost(new URL(keyRow.base_url).hostname);
      } catch {
        publicHost = false;
      }
      if (!publicHost) {
        await audit(false, 400, null);
        return errorResponse("INVALID_ENDPOINT", 400, cors);
      }
      endpoint = customChatEndpoint(keyRow.base_url);
    } else {
      endpoint = PROVIDERS[provider as Exclude<Provider, "custom">].url;
    }
    const apiKey = await decryptSecret(keyRow.ciphertext, keyRow.iv);
    const upstream = await fetch(endpoint, {
      method: "POST",
      redirect: "manual",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({ model, messages: body.messages, ...(body.max_tokens ? { max_tokens: body.max_tokens } : {}), ...(body.temperature !== undefined ? { temperature: body.temperature } : {}), ...(body.response_format ? { response_format: body.response_format } : {}) }),
      signal: AbortSignal.timeout(30000),
    });
    if (upstream.status >= 300 && upstream.status < 400) {
      await audit(false, 502, null);
      return errorResponse("PROVIDER_ERROR", 502, cors);
    }
    if (!upstream.ok) {
      await audit(false, upstream.status, null);
      return response({ error: "PROVIDER_ERROR", upstream_status: upstream.status }, 502, cors);
    }
    const result = await upstream.json();
    const content = typeof result?.choices?.[0]?.message?.content === "string" ? result.choices[0].message.content : "";
    await audit(true, 200, content.length);
    return response({ content, usage: result.usage ?? null, provider, model, request_id: result.id ?? null }, 200, cors);
  } catch (error) {
    await audit(false, 502, null);
    if (error instanceof DOMException && error.name === "TimeoutError") {
      return response({ error: "PROVIDER_TIMEOUT", detail: "供应商响应超时（30 秒）" }, 504, cors);
    }
    return errorResponse("PROXY_FAILED", 502, cors);
  }
});
