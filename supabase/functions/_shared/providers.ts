export type Provider = "deepseek" | "qwen" | "doubao" | "kimi" | "zhipu" | "custom";

export const PROVIDERS: Record<Exclude<Provider, "custom">, { url: string; model: string }> = {
  deepseek: { url: "https://api.deepseek.com/chat/completions", model: "deepseek-chat" },
  qwen: { url: "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions", model: "qwen-plus" },
  doubao: { url: "https://ark.cn-beijing.volces.com/api/v3/chat/completions", model: "doubao-pro-32k" },
  kimi: { url: "https://api.moonshot.cn/v1/chat/completions", model: "moonshot-v1-8k" },
  zhipu: { url: "https://open.bigmodel.cn/api/paas/v4/chat/completions", model: "glm-4-flash" },
};

export function isKnownProvider(value: unknown): value is Provider {
  return typeof value === "string" && (value === "custom" || Object.hasOwn(PROVIDERS, value));
}

export function customChatEndpoint(baseUrl: string): string {
  const base = baseUrl.trim().replace(/\/+$/, "");
  return /\/chat\/completions$/i.test(base) ? base : `${base}/chat/completions`;
}

function isPrivateIpv4(parts: number[]): boolean {
  const [a, b, c] = parts;
  if (a === 0 || a === 10 || a === 127 || a >= 224) return true;
  if (a === 100 && b >= 64 && b <= 127) return true;
  if (a === 169 && b === 254) return true;
  if (a === 172 && b >= 16 && b <= 31) return true;
  if (a === 192 && b === 168) return true;
  if (a === 192 && b === 0 && (c === 0 || c === 2)) return true;
  if (a === 198 && (b === 18 || b === 19)) return true;
  if (a === 198 && b === 51 && c === 100) return true;
  if (a === 203 && b === 0 && c === 113) return true;
  return false;
}

function parseIpv6(host: string): number[] | null {
  let text = host;
  const zone = text.indexOf("%");
  if (zone >= 0) text = text.slice(0, zone);
  if (text.startsWith("[") && text.endsWith("]")) text = text.slice(1, -1);
  if (!text.includes(":")) return null;
  const halves = text.split("::");
  if (halves.length > 2) return null;
  const head = halves[0] ? halves[0].split(":") : [];
  const tail = halves.length === 2 && halves[1] ? halves[1].split(":") : [];
  const expand = (parts: string[]): number[] | null => {
    const out: number[] = [];
    for (let i = 0; i < parts.length; i++) {
      if (parts[i].includes(".")) {
        const v4 = parts[i].split(".").map(Number);
        if (v4.length !== 4 || v4.some((n) => !Number.isInteger(n) || n < 0 || n > 255)) return null;
        out.push((v4[0] << 8) | v4[1], (v4[2] << 8) | v4[3]);
      } else {
        if (!/^[0-9a-f]{1,4}$/i.test(parts[i])) return null;
        out.push(parseInt(parts[i], 16));
      }
    }
    return out;
  };
  const headGroups = expand(head);
  const tailGroups = expand(tail);
  if (!headGroups || !tailGroups) return null;
  const missing = 8 - headGroups.length - tailGroups.length;
  if (halves.length === 1 && missing !== 0) return null;
  if (halves.length === 2 && missing < 1) return null;
  return [...headGroups, ...new Array(missing).fill(0), ...tailGroups];
}

export function isPublicIp(ip: string): boolean {
  const value = String(ip || "").trim();
  const v4 = value.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
  if (v4) {
    const parts = v4.slice(1).map(Number);
    if (parts.some((n) => n > 255)) return false;
    return !isPrivateIpv4(parts);
  }
  const groups = parseIpv6(value);
  if (!groups) return false;
  if (groups.every((g) => g === 0)) return false;
  if (groups.slice(0, 7).every((g) => g === 0) && groups[7] === 1) return false;
  const first = groups[0];
  if ((first & 0xfe00) === 0xfc00) return false;
  if ((first & 0xffc0) === 0xfe80) return false;
  if ((first & 0xff00) === 0xff00) return false;
  const mapped = groups.slice(0, 5).every((g) => g === 0) && (groups[5] === 0xffff || groups[5] === 0);
  if (mapped) {
    if (isPrivateIpv4([groups[6] >> 8, groups[6] & 0xff, groups[7] >> 8, groups[7] & 0xff])) return false;
  }
  if (groups[0] === 0x64 && groups[1] === 0xff9b) {
    if (isPrivateIpv4([groups[6] >> 8, groups[6] & 0xff, groups[7] >> 8, groups[7] & 0xff])) return false;
  }
  return true;
}

function isIpLiteral(host: string): boolean {
  return host.includes(":");
}

export function validCustomUrl(value: unknown): value is string {
  if (typeof value !== "string") return false;
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password || url.port) return false;
    const host = url.hostname.toLowerCase().replace(/\.$/, "");
    const bare = host.startsWith("[") && host.endsWith("]") ? host.slice(1, -1) : host;
    if (!bare.includes(".") && !bare.includes(":")) return false;
    if (/^(?:0x[0-9a-f]+|0[0-7]+|[0-9]+)$/i.test(bare)) return false;
    if (bare === "localhost" || bare.endsWith(".localhost") || bare === "localhost.localdomain" || bare.endsWith(".local") || bare.endsWith(".internal")) return false;
    if (isIpLiteral(bare)) return isPublicIp(bare);
    const ipv4 = bare.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
    if (ipv4) return isPublicIp(bare);
    return true;
  } catch {
    return false;
  }
}

type Resolver = (host: string, type: "A" | "AAAA") => Promise<string[]>;

async function defaultResolver(host: string, type: "A" | "AAAA"): Promise<string[]> {
  try {
    return await Deno.resolveDns(host, type);
  } catch {
    return [];
  }
}

/** 解析后二次校验：所有 A/AAAA 记录都必须是公网地址，否则拒绝。 */
export async function resolvesToPublicHost(host: string, resolver: Resolver = defaultResolver): Promise<boolean> {
  const bare = host.startsWith("[") && host.endsWith("]") ? host.slice(1, -1) : host;
  if (isIpLiteral(bare)) return isPublicIp(bare);
  const [a, aaaa] = await Promise.all([resolver(bare, "A"), resolver(bare, "AAAA")]);
  const records = [...a, ...aaaa];
  if (!records.length) return false;
  return records.every((ip) => isPublicIp(ip));
}
