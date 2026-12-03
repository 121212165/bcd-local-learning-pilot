import { createClient } from "https://esm.sh/@supabase/supabase-js@2";
import { corsHeaders, originAllowed } from "../_shared/cors.ts";
import { bearerToken, verifyPluginToken } from "../_shared/plugin_tokens.ts";

const MAX_BODY_BYTES = 64 * 1024;
const DEFAULT_WORKBENCH_URL = "https://37l3kc09v678f6hb5gz.traesite.cn";
const COURSES = [
  { id: "pharm", title: "药理学" },
  { id: "diag", title: "诊断学" },
  { id: "shanghan", title: "伤寒论" },
];

const TOOLS = [
  {
    name: "list_courses",
    description: "列出学习工作台内置的课程。",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
  },
  {
    name: "ask_model",
    description: "调用用户配置的模型进行问答。",
    inputSchema: {
      type: "object",
      properties: {
        messages: {
          type: "array",
          minItems: 1,
          items: {
            type: "object",
            properties: {
              role: { type: "string", enum: ["system", "user", "assistant"] },
              content: { type: "string" },
            },
            required: ["role", "content"],
            additionalProperties: false,
          },
        },
        model_id: { type: "string" },
        max_tokens: { type: "integer", minimum: 1, maximum: 2048 },
      },
      required: ["messages"],
      additionalProperties: false,
    },
  },
  {
    name: "make_cards",
    description: "把学习材料拆成问答卡片。",
    inputSchema: {
      type: "object",
      properties: {
        source_text: { type: "string" },
        count: { type: "integer", minimum: 1, maximum: 20 },
      },
      required: ["source_text"],
      additionalProperties: false,
    },
  },
  {
    name: "review_queue",
    description: "查看待复习队列。",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
  },
  {
    name: "open_workbench",
    description: "返回学习工作台的访问地址。",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
  },
];

type RpcId = string | number | null;

interface GatewayContext {
  db: any;
  owner: string;
  token: string;
  supabaseUrl: string;
  anonKey: string;
}

class RpcError extends Error {
  code: number;
  status: number;

  constructor(code: number, message: string, status = 200) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

function jsonResponse(body: unknown, status: number, headers: HeadersInit): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...Object.fromEntries(new Headers(headers)), "Content-Type": "application/json" },
  });
}

function rpcError(id: RpcId, code: number, message: string, status: number, headers: HeadersInit): Response {
  return jsonResponse({ jsonrpc: "2.0", id, error: { code, message } }, status, headers);
}

function toolResult(payload: unknown) {
  return { content: [{ type: "text", text: JSON.stringify(payload) }], isError: false };
}

function validateMessages(value: unknown): { role: string; content: string }[] {
  const roles = ["system", "user", "assistant"];
  if (!Array.isArray(value) || !value.length) throw new RpcError(-32602, "INVALID_PARAMS");
  for (const message of value as any[]) {
    if (!message || !roles.includes(message.role) || typeof message.content !== "string") {
      throw new RpcError(-32602, "INVALID_PARAMS");
    }
  }
  return value as { role: string; content: string }[];
}

function validateMaxTokens(value: unknown): number | undefined {
  if (value === undefined) return undefined;
  if (!Number.isInteger(value) || (value as number) < 1 || (value as number) > 2048) {
    throw new RpcError(-32602, "INVALID_PARAMS");
  }
  return value as number;
}

async function resolveModelId(explicit: unknown, ctx: GatewayContext): Promise<string> {
  if (typeof explicit === "string" && explicit.trim()) return explicit.trim();
  const { data } = await ctx.db.from("user_model_defaults").select("model_id").eq("owner", ctx.owner).maybeSingle();
  if (data && typeof data.model_id === "string" && data.model_id) return data.model_id;
  throw new RpcError(-32003, "MODEL_REQUIRED");
}

async function callModelProxy(
  payload: { model_id: string; messages: { role: string; content: string }[]; max_tokens?: number },
  ctx: GatewayContext,
): Promise<any> {
  let upstream: Response;
  try {
    upstream = await fetch(`${ctx.supabaseUrl}/functions/v1/model-proxy`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "apikey": ctx.anonKey, Authorization: `Bearer ${ctx.token}` },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(30000),
    });
  } catch {
    throw new RpcError(-32005, "UPSTREAM_ERROR", 200);
  }
  if (upstream.status === 429) throw new RpcError(-32004, "QUOTA_EXCEEDED", 200);
  if (!upstream.ok) throw new RpcError(-32005, "UPSTREAM_ERROR", 200);
  try {
    return await upstream.json();
  } catch {
    throw new RpcError(-32005, "UPSTREAM_ERROR", 200);
  }
}

function stripCodeFence(value: string): string {
  const trimmed = value.trim();
  const fenced = /^```(?:json)?\s*([\s\S]*?)\s*```$/i.exec(trimmed);
  return fenced ? fenced[1].trim() : trimmed;
}

async function handleAskModel(args: Record<string, unknown>, ctx: GatewayContext) {
  const messages = validateMessages(args.messages);
  const maxTokens = validateMaxTokens(args.max_tokens);
  const modelId = await resolveModelId(args.model_id, ctx);
  const data = await callModelProxy(
    { model_id: modelId, messages, ...(maxTokens !== undefined ? { max_tokens: maxTokens } : {}) },
    ctx,
  );
  return {
    content: typeof data?.content === "string" ? data.content : "",
    usage: data?.usage ?? null,
    model: data?.model ?? null,
  };
}

async function handleMakeCards(args: Record<string, unknown>, ctx: GatewayContext) {
  const sourceText = args.source_text;
  if (typeof sourceText !== "string" || !sourceText.trim()) throw new RpcError(-32602, "INVALID_PARAMS");
  const count = args.count === undefined ? 5 : args.count;
  if (!Number.isInteger(count) || (count as number) < 1 || (count as number) > 20) {
    throw new RpcError(-32602, "INVALID_PARAMS");
  }
  const modelId = await resolveModelId(args.model_id, ctx);
  const prompt = [
    `请把下面的学习材料拆成 ${count} 张问答卡片。`,
    '只输出严格 JSON，不要输出 Markdown 代码块或任何解释，格式为：{"cards":[{"question":"问题","answer":"答案"}]}。',
    "材料：",
    sourceText,
  ].join("\n");
  const data = await callModelProxy({ model_id: modelId, messages: [{ role: "user", content: prompt }], max_tokens: 1024 }, ctx);
  let parsed: any;
  try {
    parsed = JSON.parse(stripCodeFence(typeof data?.content === "string" ? data.content : ""));
  } catch {
    throw new RpcError(-32005, "UPSTREAM_ERROR", 200);
  }
  if (!parsed || !Array.isArray(parsed.cards)) throw new RpcError(-32005, "UPSTREAM_ERROR", 200);
  const cards = parsed.cards
    .filter((card: any) => card && typeof card.question === "string" && typeof card.answer === "string")
    .map((card: any) => ({ question: card.question, answer: card.answer }));
  return { cards };
}

async function handleToolCall(params: Record<string, unknown>, ctx: GatewayContext) {
  const name = params.name;
  const args = params.arguments && typeof params.arguments === "object" ? (params.arguments as Record<string, unknown>) : {};
  switch (name) {
    case "list_courses":
      return toolResult({ courses: COURSES });
    case "ask_model":
      return toolResult(await handleAskModel(args, ctx));
    case "make_cards":
      return toolResult(await handleMakeCards(args, ctx));
    case "review_queue":
      return toolResult({ items: [] });
    case "open_workbench": {
      const url = Deno.env.get("WORKBENCH_URL") || DEFAULT_WORKBENCH_URL;
      return toolResult({ url });
    }
    default:
      throw new RpcError(-32602, "INVALID_PARAMS");
  }
}

Deno.serve(async (request) => {
  const origin = request.headers.get("origin");
  const cors = corsHeaders(origin);
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });
  if (origin !== null && !originAllowed(origin)) {
    return rpcError(null, -32000, "ORIGIN_FORBIDDEN", 403, cors);
  }
  if (request.method !== "POST") {
    return rpcError(null, -32600, "METHOD_NOT_ALLOWED", 405, cors);
  }

  const supabaseUrl = Deno.env.get("SUPABASE_URL");
  const anonKey = Deno.env.get("SUPABASE_ANON_KEY");
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!supabaseUrl || !anonKey || !serviceKey) {
    return rpcError(null, -32603, "SERVER_CONFIG_ERROR", 500, cors);
  }

  const db = createClient(supabaseUrl, serviceKey);
  const token = bearerToken(request);
  const auth = await verifyPluginToken(request, db);
  if (!auth || !token) {
    return jsonResponse(
      { jsonrpc: "2.0", id: null, error: { code: -32001, message: "UNAUTHORIZED" } },
      401,
      cors,
    );
  }

  let raw: string;
  try {
    raw = await request.text();
  } catch {
    return rpcError(null, -32700, "PARSE_ERROR", 400, cors);
  }
  if (new TextEncoder().encode(raw).length > MAX_BODY_BYTES) {
    return rpcError(null, -32600, "INVALID_REQUEST", 413, cors);
  }

  let body: any;
  try {
    body = JSON.parse(raw);
  } catch {
    return rpcError(null, -32700, "PARSE_ERROR", 400, cors);
  }

  const id: RpcId = typeof body?.id === "string" || typeof body?.id === "number" ? body.id : null;
  const method = body?.method;
  if (typeof method !== "string") {
    return rpcError(id, -32600, "INVALID_REQUEST", 400, cors);
  }
  const params = body.params && typeof body.params === "object" ? body.params : {};
  const ctx: GatewayContext = { db, owner: auth.owner, token, supabaseUrl, anonKey };

  try {
    let result: unknown;
    switch (method) {
      case "initialize":
        result = {
          protocolVersion: "2024-11-05",
          capabilities: { tools: {} },
          serverInfo: { name: "learning-workbench", version: "0.1.0" },
        };
        break;
      case "tools/list":
        result = { tools: TOOLS };
        break;
      case "tools/call":
        result = await handleToolCall(params, ctx);
        break;
      default:
        throw new RpcError(-32601, "METHOD_NOT_FOUND");
    }
    return jsonResponse({ jsonrpc: "2.0", id, result }, 200, cors);
  } catch (error) {
    if (error instanceof RpcError) {
      return rpcError(id, error.code, error.message, error.status, cors);
    }
    return rpcError(id, -32005, "UPSTREAM_ERROR", 200, cors);
  }
});
