const allowedOrigins = new Set([
  "https://bcd-local-pilot-opt.pages.dev",
  "http://127.0.0.1:8777",
  "http://localhost:8777",
  "http://127.0.0.1:8000",
  "http://localhost:8000",
  "http://127.0.0.1:55321",
  "http://localhost:55321",
]);

export function corsHeaders(origin: string | null): HeadersInit {
  const headers: Record<string, string> = {
    "Vary": "Origin",
    "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
    "Access-Control-Max-Age": "86400",
  };
  if (origin && allowedOrigins.has(origin)) headers["Access-Control-Allow-Origin"] = origin;
  return headers;
}

export function originAllowed(origin: string | null): boolean {
  return !!origin && allowedOrigins.has(origin);
}
