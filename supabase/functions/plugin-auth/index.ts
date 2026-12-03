import { createClient } from "https://esm.sh/@supabase/supabase-js@2";
import { corsHeaders, originAllowed } from "../_shared/cors.ts";
import { TOKEN_PREFIX, bearerToken, createOpaqueToken, createTicket, hashToken } from "../_shared/plugin_tokens.ts";

const json = (body: unknown, status: number, headers: HeadersInit) => new Response(JSON.stringify(body), { status, headers: { ...Object.fromEntries(new Headers(headers)), "Content-Type": "application/json" } });
const fail = (code: string, status: number, headers: HeadersInit) => json({ error: code }, status, headers);

async function authenticatedOwner(request: Request, url: string, anon: string): Promise<{ owner: string } | { error: string; status: number }> {
  const token = bearerToken(request);
  if (!token) return { error: "AUTH_REQUIRED", status: 401 };
  const authClient = createClient(url, anon, { global: { headers: { Authorization: `Bearer ${token}` } } });
  const { data, error } = await authClient.auth.getUser();
  if (error || !data.user) return { error: "AUTH_INVALID", status: 401 };
  return { owner: data.user.id };
}

Deno.serve(async (request) => {
  const origin = request.headers.get("origin");
  const cors = corsHeaders(origin);
  const allowOrigin = origin === null || originAllowed(origin);
  if (request.method === "OPTIONS") return new Response(null, { status: allowOrigin ? 204 : 403, headers: cors });
  if (!allowOrigin) return fail("ORIGIN_FORBIDDEN", 403, cors);
  const url = Deno.env.get("SUPABASE_URL");
  const anon = Deno.env.get("SUPABASE_ANON_KEY");
  const service = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!url || !anon || !service) return fail("SERVER_CONFIG_ERROR", 500, cors);
  const parsed = new URL(request.url);
  const action = parsed.searchParams.get("action") ?? "";
  const db = createClient(url, service);
  try {
    if (request.method === "POST" && action === "ticket") {
      const auth = await authenticatedOwner(request, url, anon);
      if ("error" in auth) return fail(auth.error, auth.status, cors);
      const ticket = await createTicket(db, auth.owner);
      return json(ticket, 200, cors);
    }
    if (request.method === "POST" && action === "exchange") {
      const ticket = bearerToken(request);
      if (!ticket) return fail("TICKET_INVALID", 401, cors);
      const now = new Date().toISOString();
      const { data: ticketRow, error: ticketError } = await db.from("plugin_login_tickets").update({ used_at: now }).eq("ticket_hash", await hashToken(ticket)).is("used_at", null).gt("expires_at", now).select("owner").maybeSingle();
      if (ticketError) return fail("DATABASE_ERROR", 500, cors);
      if (!ticketRow) return fail("TICKET_INVALID", 401, cors);
      const token = createOpaqueToken(TOKEN_PREFIX);
      const { data: tokenRow, error: tokenError } = await db.from("plugin_tokens").insert({ owner: ticketRow.owner, token_hash: await hashToken(token) }).select("id").single();
      if (tokenError || !tokenRow) return fail("DATABASE_ERROR", 500, cors);
      const { data: userData } = await db.auth.admin.getUserById(ticketRow.owner);
      return json({ token, token_id: tokenRow.id, owner_email: userData?.user?.email ?? null }, 200, cors);
    }
    if (request.method === "GET" && action === "tokens") {
      const auth = await authenticatedOwner(request, url, anon);
      if ("error" in auth) return fail(auth.error, auth.status, cors);
      const { data, error } = await db.from("plugin_tokens").select("id,name,last_used_at,created_at,revoked_at").eq("owner", auth.owner).order("created_at", { ascending: false });
      if (error) return fail("DATABASE_ERROR", 500, cors);
      return json({ tokens: data ?? [] }, 200, cors);
    }
    if (request.method === "DELETE" && action === "tokens") {
      const auth = await authenticatedOwner(request, url, anon);
      if ("error" in auth) return fail(auth.error, auth.status, cors);
      const id = parsed.searchParams.get("id");
      if (!id) return fail("TOKEN_NOT_FOUND", 404, cors);
      const { data, error } = await db.from("plugin_tokens").update({ revoked_at: new Date().toISOString() }).eq("owner", auth.owner).eq("id", id).is("revoked_at", null).select("id").maybeSingle();
      if (error) return fail("DATABASE_ERROR", 500, cors);
      if (!data) return fail("TOKEN_NOT_FOUND", 404, cors);
      return json({ revoked: true, id: data.id }, 200, cors);
    }
    if (["POST", "GET", "DELETE"].includes(request.method)) return fail("INVALID_ACTION", 400, cors);
    return fail("METHOD_NOT_ALLOWED", 405, cors);
  } catch {
    return fail("REQUEST_FAILED", 400, cors);
  }
});
