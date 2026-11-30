const allowedOrigins = new Set([
  "https://37l3kc09v678f6hb5gz.traesite.cn",
  "https://bcd-local-pilot-opt.pages.dev",
  "http://127.0.0.1:8777",
  "http://localhost:8777",
  "http://127.0.0.1:8000",
  "http://localhost:8000",
  "http://127.0.0.1:55321",
  "http://localhost:55321",
]);

function isAllowed(origin: string | null): boolean {
  if (!origin) return false;
  if (allowedOrigins.has(origin)) return true;
  try {
    const url = new URL(origin);
    return url.protocol === "https:" && /^[a-z0-9-]+\.traesite\.cn$/i.test(url.hostname);
  } catch {
    return false;
  }
}

export function corsHeaders(origin: string | null): HeadersInit {
  const headers: Record<string, string> = {
    "Vary": "Origin",
    "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
    "Access-Control-Max-Age": "86400",
  };
  if (isAllowed(origin)) headers["Access-Control-Allow-Origin"] = origin as string;
  return headers;
}

export function originAllowed(origin: string | null): boolean {
  return isAllowed(origin);
}
