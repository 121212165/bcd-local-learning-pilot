#!/usr/bin/env node
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";

const PROTOCOL_VERSION = "2024-11-05";
const SERVER_INFO = { name: "learning-workbench", version: "0.1.0" };

const EMPTY_SCHEMA = { type: "object", properties: {}, additionalProperties: false };

const TOOLS = [
  {
    name: "list_courses",
    description: "列出首版内置的学习课程。",
    inputSchema: EMPTY_SCHEMA,
  },
  {
    name: "ask_model",
    description: "调用用户默认或指定模型完成一次问答。",
    inputSchema: {
      type: "object",
      properties: {
        messages: {
          type: "array",
          description: "OpenAI 风格的消息列表。",
          items: {
            type: "object",
            properties: {
              role: { type: "string", enum: ["system", "user", "assistant"] },
              content: { type: "string" },
            },
            required: ["role", "content"],
          },
        },
        model_id: { type: "string", description: "留空时使用用户手动设置的默认模型。" },
        max_tokens: { type: "integer", minimum: 1 },
      },
      required: ["messages"],
    },
  },
  {
    name: "make_cards",
    description: "把一段学习材料拆成问答卡片。",
    inputSchema: {
      type: "object",
      properties: {
        source_text: { type: "string", description: "要拆卡片的原始学习材料。" },
        count: { type: "integer", minimum: 1 },
      },
      required: ["source_text"],
    },
  },
  {
    name: "review_queue",
    description: "获取当前待复习队列。",
    inputSchema: EMPTY_SCHEMA,
  },
  {
    name: "open_workbench",
    description: "返回学习工作台设置页地址。",
    inputSchema: EMPTY_SCHEMA,
  },
];

function credentialPath() {
  if (process.env.LEARNING_PILOT_TOKEN_PATH) return process.env.LEARNING_PILOT_TOKEN_PATH;
  if (process.platform === "win32") {
    const base = process.env.APPDATA || join(homedir(), "AppData", "Roaming");
    return join(base, "learning-pilot", "plugin-token.json");
  }
  return join(homedir(), ".config", "learning-pilot", "plugin-token.json");
}

function loadCredential() {
  try {
    const parsed = JSON.parse(readFileSync(credentialPath(), "utf8"));
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

function errorResponse(id, code, message) {
  return { jsonrpc: "2.0", id: id ?? null, error: { code, message } };
}

async function callTool(request, id) {
  const credential = loadCredential();
  const token = credential && typeof credential.token === "string" ? credential.token : "";
  const gatewayUrl =
    process.env.WORKBENCH_GATEWAY_URL ||
    (credential && typeof credential.gateway_url === "string" ? credential.gateway_url : "");
  if (!token || !gatewayUrl) return errorResponse(id, -32001, "UNAUTHORIZED");

  let response;
  try {
    response = await fetch(gatewayUrl, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "content-type": "application/json",
      },
      body: JSON.stringify(request),
    });
  } catch {
    return errorResponse(id, -32603, "GATEWAY_UNAVAILABLE");
  }

  let payload;
  try {
    payload = JSON.parse(await response.text());
  } catch {
    payload = null;
  }
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    return errorResponse(id, -32603, "GATEWAY_RESPONSE_INVALID");
  }
  if (!payload.jsonrpc) payload.jsonrpc = "2.0";
  if (payload.id === undefined || payload.id === null) payload.id = id;
  return payload;
}

async function handle(request) {
  const id = request && request.id !== undefined ? request.id : null;
  if (!request || request.jsonrpc !== "2.0" || typeof request.method !== "string") {
    return errorResponse(id, -32600, "INVALID_REQUEST");
  }
  if (request.method === "initialize") {
    return {
      jsonrpc: "2.0",
      id,
      result: {
        protocolVersion: PROTOCOL_VERSION,
        capabilities: { tools: {} },
        serverInfo: SERVER_INFO,
      },
    };
  }
  if (request.method === "tools/list") {
    return { jsonrpc: "2.0", id, result: { tools: TOOLS } };
  }
  if (request.method === "tools/call") {
    return await callTool(request, id);
  }
  return errorResponse(id, -32601, "METHOD_NOT_FOUND");
}

const rl = createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of rl) {
  const trimmed = line.trim();
  if (!trimmed) continue;
  let response;
  try {
    response = await handle(JSON.parse(trimmed));
  } catch {
    response = errorResponse(null, -32700, "PARSE_ERROR");
  }
  process.stdout.write(JSON.stringify(response) + "\n");
}
