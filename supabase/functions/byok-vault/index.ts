import { createClient } from "https://esm.sh/@supabase/supabase-js@2";
import { corsHeaders, originAllowed } from "../_shared/cors.ts";
import { encryptSecret } from "../_shared/crypto.ts";
import { isKnownProvider, validCustomUrl } from "../_shared/providers.ts";

const json = (body: unknown, status: number, headers: HeadersInit) => new Response(JSON.stringify(body), { status, headers: { ...Object.fromEntries(new Headers(headers)), "Content-Type": "application/json" } });
const fail = (code: string, status: number, headers: HeadersInit) => json({ error: code }, status, headers);

Deno.serve(async (request) => {
  const origin = request.headers.get("origin");
  const cors = corsHeaders(origin);
  if (request.method === "OPTIONS") return new Response(null, { status: originAllowed(origin) ? 204 : 403, headers: cors });
  if (!originAllowed(origin)) return fail("ORIGIN_FORBIDDEN", 403, cors);
  if (!["GET", "POST", "DELETE"].includes(request.method)) return fail("METHOD_NOT_ALLOWED", 405, cors);
  const url = Deno.env.get("SUPABASE_URL");
  const anon = Deno.env.get("SUPABASE_ANON_KEY");
  const service = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  const token = request.headers.get("authorization")?.replace(/^Bearer\s+/i, "");
  if (!url || !anon || !service) return fail("SERVER_CONFIG_ERROR", 500, cors);
  if (!token) return fail("AUTH_REQUIRED", 401, cors);
  const authClient = createClient(url, anon, { global: { headers: { Authorization: `Bearer ${token}` } } });
  const { data: authData, error: authError } = await authClient.auth.getUser();
  if (authError || !authData.user) return fail("AUTH_INVALID", 401, cors);
  const db = createClient(url, service);
  try {
    if (request.method === "GET") {
      const { data, error } = await db.from("user_api_keys").select("provider,last4,updated_at,key_version,base_url").eq("owner", authData.user.id);
      if (error) return fail("DATABASE_ERROR", 500, cors);
      return json(data ?? [], 200, cors);
    }
    if (request.method === "DELETE") {
      const provider = new URL(request.url).searchParams.get("provider");
      if (!isKnownProvider(provider)) return fail("INVALID_PROVIDER", 400, cors);
      const { error } = await db.from("user_api_keys").delete().eq("owner", authData.user.id).eq("provider", provider);
      if (error) return fail("DATABASE_ERROR", 500, cors);
      return json({ provider, deleted: true }, 200, cors);
    }
    const raw = await request.text();
    if (new TextEncoder().encode(raw).length > 8192) return fail("BODY_TOO_LARGE", 413, cors);
    const body = JSON.parse(raw);
    const provider = body?.provider;
    const apiKey = body?.api_key;
    if (!isKnownProvider(provider)) return fail("INVALID_PROVIDER", 400, cors);
    if (typeof apiKey !== "string" || apiKey.length < 8 || apiKey.length > 4096) return fail("INVALID_KEY", 400, cors);
    if (provider === "custom" && !validCustomUrl(body.base_url)) return fail("INVALID_ENDPOINT", 400, cors);
    const baseUrl = provider === "custom" ? body.base_url : null;
    const encrypted = await encryptSecret(apiKey);
    const now = new Date().toISOString();
    const { error } = await db.from("user_api_keys").upsert({ owner: authData.user.id, provider, ciphertext: encrypted.ciphertext, iv: encrypted.iv, key_version: 1, last4: apiKey.slice(-4), base_url: baseUrl, updated_at: now }, { onConflict: "owner,provider" });
    if (error) return fail("DATABASE_ERROR", 500, cors);
    return json({ provider, last4: apiKey.slice(-4), base_url: baseUrl, updated_at: now }, 200, cors);
  } catch {
    return fail("REQUEST_FAILED", 400, cors);
  }
});
