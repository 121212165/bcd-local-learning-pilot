# 阶段4：AI 接入试点说明

## 1. 当前状态（重要）

- 代码已实现**单一 OpenAI 兼容提供商**适配层，默认离线，测试全部使用假传输。
- 本机当前**没有配置** `LWB_AI_PROVIDER` / `LWB_AI_MODEL` / `LWB_AI_BASE_URL` / `LWB_AI_API_KEY`。
- 因此**真实模型调用未执行**，状态为 `blocked / config_missing:LWB_AI_PROVIDER`。
- 现有 `C-content-draft.json` 仍是本地确定性模板产物（`modelCalled=false`），**没有被替换**，也不代表模型已接入。
- 环境里存在 `VOLCANO_ENGINE_API_KEY` 变量名，但其用途、归属、费用与授权未确认，本试点**未读取、未使用**。

## 2. 目录与边界

| 路径 | 用途 |
|---|---|
| `ai-pilot/scripts/ai_adapter.py` | 独立 AI 适配层、CLI、校验与运行留档 |
| `ai-pilot/tests/test_ai_adapter.py` | 18 项离线单元测试（假传输） |
| `ai-pilot/config/ai-config.example.json` | 配置示例，不含密钥 |
| `ai-pilot/runs/<时间戳>/` | 每次预览/调用的隔离运行目录 |
| `ai-pilot/phase4-acceptance-20261126-1916/` | 验收报告与证据日志 |

只读取 `C-sample-input.json`（`synthetic=true`）。不读取真实录音、逐字稿、考试资料、个人学习记录或凭据目录；不访问平台账号；不联网抓取。输出只写 `ai-pilot/runs/` 下的新目录，不覆盖 B/C/D 或阶段 A 产物。

## 3. 配置

密钥只从环境变量读取，不写入源码、JSON、日志、测试快照或报告。

```powershell
$env:LWB_AI_PROVIDER = "openai_compatible"
$env:LWB_AI_MODEL = "<经确认的模型ID>"
$env:LWB_AI_BASE_URL = "https://<经确认的端点>/v1"
$env:LWB_AI_API_KEY = "<从安全位置注入，勿写入文件>"
$env:LWB_AI_TIMEOUT_SECONDS = "30"   # 1..120，默认 30
$env:LWB_AI_MAX_RETRIES = "2"        # 0..3，默认 2
```

也可使用不含密钥的配置文件：

```powershell
$env:LWB_AI_CONFIG = "C:\仅自己可读\ai-config.json"
```

配置文件字段见 `config/ai-config.example.json`；其中 `apiKeyEnv` 指定密钥所在的环境变量名。若 JSON 内出现 `apiKey`/`api_key`/`secret`/`token` 会被拒绝（`config_inline_secret_forbidden`）。

## 4. 命令

```powershell
python -B ai-pilot\scripts\ai_adapter.py status
python -B ai-pilot\scripts\ai_adapter.py preview [--sample <path>]
python -B ai-pilot\scripts\ai_adapter.py call --confirm <confirmationToken> [--sample <path>]
```

- `status`：只报告配置是否存在、密钥变量是否非空，不打印值。
- `preview`：**不联网、不需要密钥**；写出 `request-preview.json` 与确认令牌。未配置时使用占位模型 `unconfigured-model`，令牌仅对该占位配置有效。
- `call`：必须显式传入与当前 payload + provider + model + baseUrl 匹配的确认令牌，否则返回 `confirmation_required` 且网络请求为 0。

## 5. 发送范围

实际发给供应商的字段（`payload`）：

- `task`（固定 `draft_knowledge_content`）、`synthetic`（固定 `true`）
- `outputLanguage`、`targetType`、`maxClaims`、`requiredDraftFields`、`citationPolicy`
- `sources[]`：仅 `sourceId`、合成文本 `text`、`allowedRefRange{start,end}`

不发送：本地路径、URL、`createdAt`、`schemaRef`、`syntheticNotice`、`sha256`、账号/个人标识、访问令牌、无关元数据。

## 6. 响应校验

模型必须返回单个 JSON 对象，严格匹配：

- `knowledgePoint{title, claims[{text, support, sourceRef}]}`
- `explanation` / `commonMistake{text, sourceRefs[]}`
- `mcq{stem, options[4]{key,text}, answer, explanation{text, sourceRefs[]}}`
- `unsupportedFields[{field, reason}]`

拒绝：额外字段、缺字段、错误类型、空文本、选项键重复、答案不在选项、未知 `sourceId`、越界/空区间、UTF-16 边界切断、引文与偏移处原文不一致。
`start`/`end` 沿用 C 阶段的 **UTF-16 code unit 偏移**约定，不是音频时间戳。

`support=unsupported` 的断言必须 `sourceRef=null`，只登记为未解决缺口，不补造来源；`unsupportedFields` 中登记的是“未生成内容”，不当作已生成断言。

## 7. 错误码与重试

| 错误码 | 含义 | 重试 |
|---|---|---|
| `config_missing:<变量名>` | 配置或密钥缺失 | 否 |
| `provider_unsupported` | 提供商不是 `openai_compatible` | 否 |
| `config_invalid:<变量名>` | 端点/超时/重试次数非法 | 否 |
| `config_inline_secret_forbidden` | 配置文件内出现密钥字段 | 否 |
| `confirmation_required` | 未提供或令牌不匹配 | 否（零请求） |
| `timeout` | 请求超时 | 是 |
| `network_error` | 连接/网络错误 | 是 |
| `rate_limited` | HTTP 429 | 是 |
| `server_error` / `provider_unavailable` | HTTP 5xx | 是 |
| `auth_failed` / `invalid_request` / `endpoint_not_found` | 4xx | 否 |
| `response_not_json` / `response_shape_invalid` / `response_content_not_json` | 响应结构不可用 | 否 |
| `response_validation_failed` | 结构/引用校验失败 | 否 |
| `retry_exhausted:<原因>` | 达到重试上限 | — |

重试上限由 `LWB_AI_MAX_RETRIES` 控制（最大 3），退避 `0.5s, 1s, 2s` 封顶 4s。错误信息只含固定码，不含密钥、请求头或响应正文。

## 8. 留档内容

`ai-pilot/runs/<runId>/`：

- `request-preview.json`：实际发送字段预览（合成内容）、payload hash、确认令牌
- `response-metadata.json`：模型标识、开始时间、HTTP 状态、请求ID（若安全）、耗时、token 用量、输入/输出 SHA-256、尝试次数
- `candidate-draft.json`：通过校验后的候选草稿（`draftStatus=needs_human_review`）
- `validation-report.json`：结构与引用校验结果、未解决缺口
- `run.json`：本次运行汇总
- `run.log`：只含事件、状态、哈希、错误码；不含响应原文

**不保存 HTTP 响应原文。** 原始输入只读，不覆盖；每次运行使用新目录。

## 9. 人工审阅与未验证事项

- 生成结果一律 `needs_human_review`、`medicalReviewStatus=not_performed`、`publishable=false`。
- 不自动发布、不自动标记医学审校通过、不进入真实学习统计。
- 结构/引用校验**不证明**医学正确性、学习效果、模型可靠性或临床可用性。
- 真实调用前必须由用户明确确认供应商、模型、费用/日志保留风险与发送字段。
