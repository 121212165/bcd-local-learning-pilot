#!/usr/bin/env node
import { spawnSync } from "node:child_process";
import { chmodSync, mkdirSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { createInterface } from "node:readline";

const DEFAULT_SITE_URL = "https://37l3kc09v678f6hb5gz.traesite.cn";

function fail(message) {
  process.stderr.write(`${message}\n`);
  process.exit(1);
}

function argValue(flag) {
  const index = process.argv.indexOf(flag);
  if (index !== -1) {
    const value = process.argv[index + 1];
    if (value && !value.startsWith("--")) return value;
  }
  const prefix = `${flag}=`;
  const inline = process.argv.find((item) => item.startsWith(prefix));
  return inline ? inline.slice(prefix.length) : "";
}

function credentialPath() {
  if (process.env.LEARNING_PILOT_TOKEN_PATH) return process.env.LEARNING_PILOT_TOKEN_PATH;
  if (process.platform === "win32") {
    const base = process.env.APPDATA || join(homedir(), "AppData", "Roaming");
    return join(base, "learning-pilot", "plugin-token.json");
  }
  return join(homedir(), ".config", "learning-pilot", "plugin-token.json");
}

function resolveAuthUrl(gatewayUrl) {
  if (process.env.WORKBENCH_AUTH_URL) return process.env.WORKBENCH_AUTH_URL;
  const trimmed = gatewayUrl.replace(/\/+$/, "");
  if (trimmed.endsWith("/mcp-gateway")) {
    return `${trimmed.slice(0, -"/mcp-gateway".length)}/plugin-auth`;
  }
  return `${trimmed}/plugin-auth`;
}

function openBrowser(url) {
  try {
    if (process.platform === "win32") {
      spawnSync("cmd", ["/c", "start", "", url], { stdio: "ignore" });
    } else if (process.platform === "darwin") {
      spawnSync("open", [url], { stdio: "ignore" });
    } else {
      spawnSync("xdg-open", [url], { stdio: "ignore" });
    }
  } catch {
    // 打不开浏览器时仍允许用户手动打开链接并粘贴票据。
  }
}

function readOneLine() {
  return new Promise((resolve) => {
    const rl = createInterface({ input: process.stdin, crlfDelay: Infinity });
    rl.once("line", (line) => {
      rl.close();
      resolve(line);
    });
    rl.once("close", () => resolve(""));
  });
}

function tightenPermissions(path) {
  try {
    chmodSync(path, 0o600);
  } catch {
    // Windows 上 chmod 语义有限，继续用 icacls 收紧。
  }
  if (process.platform !== "win32") return;
  const user = process.env.USERNAME || process.env.USER;
  if (!user) return;
  spawnSync("icacls", [path, "/inheritance:r", "/grant:r", `${user}:F`], { stdio: "ignore" });
}

function maskedToken(token) {
  return `${token.slice(0, 4)}••••`;
}

const gatewayUrl = argValue("--gateway-url").trim();
if (!gatewayUrl) fail("缺少 --gateway-url 参数，例如 https://<project>.supabase.co/functions/v1/mcp-gateway");

const siteUrl = (process.env.WORKBENCH_SITE_URL || DEFAULT_SITE_URL).replace(/\/+$/, "");
let ticket = argValue("--ticket").trim();
if (!ticket) {
  const loginUrl = `${siteUrl}/settings.html#plugin-tokens`;
  openBrowser(loginUrl);
  process.stdout.write(`请在浏览器完成登录，然后粘贴一次性票据（${loginUrl}）：\n`);
  ticket = (await readOneLine()).trim();
}
if (!ticket) fail("未提供一次性票据");

const authUrl = resolveAuthUrl(gatewayUrl);
let response;
try {
  response = await fetch(`${authUrl}?action=exchange`, {
    method: "POST",
    headers: { Authorization: `Bearer ${ticket}` },
  });
} catch {
  fail("无法连接登录服务，请检查网络后重试");
}

let data = null;
try {
  data = await response.json();
} catch {
  data = null;
}
if (!response.ok || !data || typeof data.token !== "string" || !data.token) {
  const code = data && typeof data.error === "string" ? data.error : `HTTP_${response.status}`;
  fail(`登录失败：${code}`);
}

const target = credentialPath();
const payload = {
  token: data.token,
  token_id: data.token_id ?? null,
  owner_email: data.owner_email ?? null,
  gateway_url: gatewayUrl,
  created_at: new Date().toISOString(),
};
try {
  mkdirSync(dirname(target), { recursive: true, mode: 0o700 });
  writeFileSync(target, `${JSON.stringify(payload, null, 2)}\n`, { mode: 0o600 });
  tightenPermissions(target);
} catch {
  fail("无法写入凭据文件，请检查目录权限");
}

process.stdout.write(`已保存插件令牌 ${maskedToken(payload.token)}\n`);
process.stdout.write(`凭据文件：${target}\n`);
