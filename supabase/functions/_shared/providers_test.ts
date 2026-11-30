import { assertEquals, assertFalse, assert } from "jsr:@std/assert@1";
import { customChatEndpoint, isPublicIp, resolvesToPublicHost, validCustomUrl } from "./providers.ts";

Deno.test("validCustomUrl only accepts public https endpoints", () => {
  assert(validCustomUrl("https://api.example.com/v1/chat"));
  assert(validCustomUrl("https://8.8.8.8/v1"));
  assertFalse(validCustomUrl("http://api.example.com/v1"));
  assertFalse(validCustomUrl("https://localhost/v1"));
  assertFalse(validCustomUrl("https://127.0.0.1/v1"));
  assertFalse(validCustomUrl("https://10.0.0.5/v1"));
  assertFalse(validCustomUrl("https://api.example.com:8443/v1"));
  assertFalse(validCustomUrl("https://user:pass@api.example.com/v1"));
  assertFalse(validCustomUrl("https://[::1]/v1"));
  assertFalse(validCustomUrl("https://[::ffff:127.0.0.1]/v1"));
  assertFalse(validCustomUrl("https://169.254.169.254/latest/meta-data/"));
  assertFalse(validCustomUrl("https://127.0.0.1#@example.com/"));
  assertFalse(validCustomUrl("https://example.com%2f@127.0.0.1/"));
});

Deno.test("customChatEndpoint appends the OpenAI-compatible path once", () => {
  assertEquals(customChatEndpoint("https://apikey.casa/v1"), "https://apikey.casa/v1/chat/completions");
  assertEquals(customChatEndpoint("https://apikey.casa/v1/"), "https://apikey.casa/v1/chat/completions");
  assertEquals(customChatEndpoint("https://apikey.casa/v1/chat/completions"), "https://apikey.casa/v1/chat/completions");
  assertEquals(customChatEndpoint("https://apikey.casa/v1/chat/completions/"), "https://apikey.casa/v1/chat/completions");
});

Deno.test("isPublicIp rejects internal and multicast ranges", () => {
  for (const ip of ["127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "0.0.0.0", "224.0.0.1",
    "100.64.0.1", "169.254.1.1", "198.18.0.1", "::1", "::", "fe80::1", "fc00::1", "ff02::1",
    "::ffff:127.0.0.1", "::ffff:10.0.0.1"]) {
    assertFalse(isPublicIp(ip), ip);
  }
  for (const ip of ["8.8.8.8", "1.1.1.1", "93.184.216.34", "2606:4700:4700::1111"]) {
    assert(isPublicIp(ip), ip);
  }
});

Deno.test("resolvesToPublicHost fails closed when any record is private", async () => {
  const publicOnly = async (_host: string, type: "A" | "AAAA") => type === "A" ? ["93.184.216.34"] : [];
  assertEquals(await resolvesToPublicHost("example.com", publicOnly), true);
  const mixed = async (_host: string, type: "A" | "AAAA") => type === "A" ? ["93.184.216.34", "10.0.0.5"] : [];
  assertEquals(await resolvesToPublicHost("example.com", mixed), false);
  const empty = async () => [];
  assertEquals(await resolvesToPublicHost("example.com", empty), false);
});
