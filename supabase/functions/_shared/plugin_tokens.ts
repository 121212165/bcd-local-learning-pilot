const encoder = new TextEncoder();

export const TOKEN_PREFIX = "lwb_";
export const TICKET_PREFIX = "plt_";
const TICKET_TTL_SECONDS = 300;

function base64url(bytes: Uint8Array): string {
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function createOpaqueToken(prefix: string): string {
  return prefix + base64url(crypto.getRandomValues(new Uint8Array(32)));
}

export async function hashToken(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", encoder.encode(value));
  return Array.from(new Uint8Array(digest)).map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function bearerToken(request: Request): string | null {
  const header = request.headers.get("authorization");
  if (!header) return null;
  const match = /^Bearer\s+(.+)$/i.exec(header.trim());
  const value = match?.[1]?.trim();
  return value ? value : null;
}

export async function createTicket(db: any, owner: string): Promise<{ ticket: string; expires_at: string }> {
  const ticket = createOpaqueToken(TICKET_PREFIX);
  const expiresAt = new Date(Date.now() + TICKET_TTL_SECONDS * 1000).toISOString();
  const { error } = await db.from("plugin_login_tickets").insert({ owner, ticket_hash: await hashToken(ticket), expires_at: expiresAt });
  if (error) throw new Error("TICKET_CREATE_FAILED");
  return { ticket, expires_at: expiresAt };
}

export async function verifyPluginToken(request: Request, db: any): Promise<{ id: string; owner: string; name: string; scopes: string[] } | null> {
  const token = bearerToken(request);
  if (!token) return null;
  const { data, error } = await db.from("plugin_tokens").select("id,owner,name,scopes").eq("token_hash", await hashToken(token)).is("revoked_at", null).maybeSingle();
  if (error || !data) return null;
  await db.from("plugin_tokens").update({ last_used_at: new Date().toISOString() }).eq("id", data.id);
  return { id: data.id, owner: data.owner, name: data.name, scopes: Array.isArray(data.scopes) ? data.scopes : [] };
}
