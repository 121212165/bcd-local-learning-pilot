"""Curated provider catalog based on public CC Switch documentation.

Catalog presence does not imply web-call capability. No provider is callable
until its API contract is implemented and verified in this application.
"""

SOURCE = "https://ccswitch.io/en/docs?item=add&section=providers"
CHANGELOG = "https://ccswitch.io/en/changelog/3.20.3"
VERIFIED_ON = "2026-11-27"

_PROVIDERS = [
    ("deepseek", "DeepSeek", "OpenAI-compatible Chat Completions; Codex preset also documents native Responses", "API key"),
    ("zhipu", "智谱 GLM", "OpenAI-compatible Chat Completions; Codex preset also documents native Responses", "API key"),
    ("qwen", "通义千问 / 千问AI平台", "OpenAI-compatible Chat Completions; Codex preset also documents native Responses", "API key"),
    ("qwencloud", "QwenCloud", "OpenAI-compatible Chat Completions; Codex preset also documents native Responses", "API key"),
    ("minimax", "MiniMax", "OpenAI-compatible Chat Completions; Codex preset also documents native Responses", "API key"),
    ("kimi", "Kimi / 月之暗面", "OpenAI-compatible Chat Completions; Codex preset also documents native Responses", "API key"),
    ("kimi-coding", "Kimi For Coding", "OpenAI-compatible Chat Completions; Codex preset also documents native Responses", "API key"),
    ("xiaomi-mimo", "小米 MiMo", "OpenAI-compatible Chat Completions; Codex preset also documents native Responses", "API key"),
    ("longcat", "LongCat", "OpenAI-compatible Chat Completions; Codex preset also documents native Responses", "API key"),
    ("doubao", "火山方舟 / 豆包", "OpenAI-compatible Chat Completions; Codex preset also documents native Responses", "API key"),
    ("hunyuan", "腾讯混元", "OpenAI-compatible Chat Completions; Codex preset also documents native Responses", "API key"),
    ("stepfun", "阶跃星辰 StepFun", "OpenAI-compatible API; verify current request contract before enabling", "API key"),
    ("siliconflow", "硅基流动 SiliconFlow", "Third-party platform; protocol varies by endpoint", "API key"),
    ("modelscope", "魔搭社区 ModelScope", "Third-party platform; protocol varies by endpoint", "API key"),
    ("baidu-qianfan", "百度千帆", "Chat Completions only per CC Switch changelog; not Responses-compatible", "API key"),
    ("tencent-token-plan", "腾讯 Token Plan", "Chat Completions only per CC Switch changelog; not Responses-compatible", "API key"),
    ("volcengine-coding-plan", "火山方舟 Coding Plan", "Vendor plan preset; API contract/model availability needs per-product verification", "API key"),
    ("volcengine-agent-plan", "火山方舟 Agent Plan", "Vendor plan preset; API contract/model availability needs per-product verification", "API key"),
    ("openrouter", "OpenRouter", "OpenAI-compatible service; not a domestic model vendor", "API key"),
]


VALID_STATUSES = {"api_verified", "cli_only", "oauth_only", "unverified", "unsupported"}

# 默认状态是源码里的持久化数据：重启/reload 后依然生效，不依赖任何运行时 set_status 调用。
_DEFAULT_STATUS = {provider_id: "unverified" for provider_id, *_ in _PROVIDERS}
_DEFAULT_STATUS["deepseek"] = "api_verified"

# 只有已完成协议验证的供应商才有验证注记；其余条目不得出现。
_VERIFICATION = {
    "deepseek": {
        "verifiedNote": "验证依据：官方文档 https://api-docs.deepseek.com/zh-cn/ ；模型 deepseek-flash；验证日期 2026-11-27。",
        "sourceUrl": "https://api-docs.deepseek.com/zh-cn/",
        "model": "deepseek-flash",
        "verifiedOn": "2026-11-27",
    },
}

_STATUS = dict(_DEFAULT_STATUS)


def set_status(provider_id, status):
    """Set a provider's status. Only api_verified makes a provider callable."""
    if status not in VALID_STATUSES:
        raise ValueError("status_not_allowed")
    if provider_id not in _STATUS:
        raise ValueError("provider_not_found")
    _STATUS[provider_id] = status
    return {"id": provider_id, "status": status, "callable": status == "api_verified"}


def list_providers():
    providers = []
    for provider_id, name, protocol, auth in _PROVIDERS:
        item = {
            "id": provider_id,
            "name": name,
            "protocol": protocol,
            "authentication": auth,
            "status": _STATUS[provider_id],
            "callable": _STATUS[provider_id] == "api_verified",
            "sourceUrl": CHANGELOG if "Responses" in protocol or "Chat Completions only" in protocol else SOURCE,
            "verifiedOn": VERIFIED_ON,
            "notes": "目录项不代表本网页已完成该供应商的协议适配；真实调用关闭。",
        }
        if provider_id in _VERIFICATION:
            item.update(_VERIFICATION[provider_id])
        providers.append(item)
    return {
        "source": SOURCE,
        "relatedSource": CHANGELOG,
        "verifiedOn": VERIFIED_ON,
        "providers": providers,
    }
