# TRAE 原生学习工作台 — 完整实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development`。按本计划逐任务执行，每个任务一个子代理、一个 Git 分支、一个 worktree，合并前必须通过该任务的聚焦测试。

**Goal:** 把「学习工作台」升级为面向 TRAE 用户的产品：插件令牌登录、TRAE 插件、MCP（本地 + 远程）、技能包、开源可自托管。

**Architecture:** 沿用 Supabase Auth + Postgres/RLS + Deno Edge Functions。新增插件令牌与套餐配额作为账号地基；`plugin-auth` 负责令牌签发/兑换/撤销；`mcp-gateway` 提供远程 MCP；`trae-plugin/` 提供插件与本地 stdio MCP；技能以 Markdown 流程包随插件发布；自托管提供轻量档与完整档。

**Tech Stack:** Supabase Postgres migrations、Deno Edge Functions、Node.js（插件 MCP）、原生 HTML/CSS/JS、Python unittest、Docker Compose。

**Non-goals（本计划不做）:**
- 不接入 TRAE 官方 OAuth（接口未公开），仅预留 OIDC 扩展点。
- 不做计费支付，只做套餐字段与配额拦截。
- 不改现有 BYOK 加密与模型代理主流程。

---

## 固定契约（所有并行任务共同遵守）

### 1. 数据表

```sql
-- 插件令牌：只存哈希，明文仅兑换时返回一次
plugin_tokens (
  id uuid primary key default gen_random_uuid(),
  owner uuid not null references auth.users(id) on delete cascade,
  name text not null default 'TRAE 插件',
  token_hash text not null unique,
  scopes text[] not null default '{mcp}',
  last_used_at timestamptz,
  created_at timestamptz not null default now(),
  revoked_at timestamptz
)

-- 一次性登录票据：5 分钟过期，单次使用
plugin_login_tickets (
  id uuid primary key default gen_random_uuid(),
  owner uuid not null references auth.users(id) on delete cascade,
  ticket_hash text not null unique,
  expires_at timestamptz not null,
  used_at timestamptz,
  created_at timestamptz not null default now()
)

-- 套餐与配额
user_plans (
  owner uuid primary key references auth.users(id) on delete cascade,
  plan text not null default 'free',
  monthly_call_quota integer not null default 1000,
  period_start date not null default date_trunc('month', now())::date,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
)
```

RLS：三张表一律 `owner = auth.uid()` 可读写；`plugin_tokens` 禁止物理删除，撤销写 `revoked_at`；`plugin_login_tickets` 仅允许本人插入、服务端更新。

### 2. HTTP 接口

| 方法与路径 | 鉴权 | 行为 |
|---|---|---|
| `POST /functions/v1/plugin-auth?action=ticket` | Supabase JWT | 生成一次性票据，返回 `{ticket, expires_at}`；票据 5 分钟有效 |
| `POST /functions/v1/plugin-auth?action=exchange` | 票据 | 兑换 `{token, token_id, owner_email}`；票据立即标记已用；明文令牌只返回这一次 |
| `GET /functions/v1/plugin-auth?action=tokens` | JWT | 返回令牌元信息：`id, name, last_used_at, created_at, revoked_at` |
| `DELETE /functions/v1/plugin-auth?action=tokens&id=` | JWT | 撤销令牌（写 `revoked_at`） |
| `POST /functions/v1/mcp-gateway` | 插件令牌 | JSON-RPC 2.0，方法 `initialize`、`tools/list`、`tools/call` |

令牌格式：`lwb_` + 32 字节随机数的 base64url；数据库只存 `sha256(token)`。

### 3. MCP 工具

| 工具 | 入参 | 出参 |
|---|---|---|
| `list_courses` | 无 | `{courses:[{id,title}]}`，首版固定三门课程 |
| `ask_model` | `{messages, model_id?, max_tokens?}` | 透传 `model-proxy` 的 `{content, usage, model}` |
| `make_cards` | `{source_text, count?}` | `{cards:[{question,answer}]}`，内部调 `ask_model` |
| `review_queue` | 无 | `{items:[]}`，首版返回空队列占位 |
| `open_workbench` | 无 | `{url}`（站点地址） |

`model_id` 缺省时使用用户手动默认模型；两者都没有返回 JSON-RPC 错误 `-32003 MODEL_REQUIRED`。

### 4. 配额拦截

`model-proxy` 在调用上游前：

1. 读取 `user_plans`，无记录按 `free / 1000 次/月` 处理。
2. 统计本周期 `model_calls` 条数。
3. 超限返回 `429 {error:"QUOTA_EXCEEDED", plan, quota}`，不调用上游、不记成功。

---

## Git 分支与 worktree 方案

**集成分支：** `feat/trae-native-product`（从 `feat/v62-p7-release` 创建）。

**每个任务独立分支 + worktree（目录与主仓库同级）：**

```powershell
# 在集成分支上执行一次
git branch feat/trae-native-product
git switch feat/trae-native-product

# 每个任务（示例 T1）
git worktree add ..\bcd-local-pilot-opt-p7-wt-t1 -b feat/tnp-t1-schema feat/trae-native-product
```

| 任务 | 分支 | worktree 目录 |
|---|---|---|
| T1 | `feat/tnp-t1-schema` | `..\bcd-local-pilot-opt-p7-wt-t1` |
| T2 | `feat/tnp-t2-plugin-auth` | `..\bcd-local-pilot-opt-p7-wt-t2` |
| T3 | `feat/tnp-t3-mcp-gateway` | `..\bcd-local-pilot-opt-p7-wt-t3` |
| T4 | `feat/tnp-t4-plugin-package` | `..\bcd-local-pilot-opt-p7-wt-t4` |
| T5 | `feat/tnp-t5-skills` | `..\bcd-local-pilot-opt-p7-wt-t5` |
| T6 | `feat/tnp-t6-quota` | `..\bcd-local-pilot-opt-p7-wt-t6` |
| T7 | `feat/tnp-t7-self-host` | `..\bcd-local-pilot-opt-p7-wt-t7` |
| T8 | `feat/tnp-t8-plugin-settings` | `..\bcd-local-pilot-opt-p7-wt-t8` |
| T9 | `feat/tnp-t9-integration` | `..\bcd-local-pilot-opt-p7-wt-t9` |
| T10 | `feat/tnp-t10-review` | 复用 T9 worktree |
| T11 | `feat/tnp-t11-release` | 复用主工作区 |

**合并规则：**

1. 子代理只在各自 worktree 与分支内提交。
2. 合并前：`git rebase feat/trae-native-product`，再跑该任务聚焦测试。
3. 主仓库执行 `git merge --no-ff feat/tnp-tN-*`。
4. 每次合并后跑全量：`python -B -m unittest discover -s ai-pilot/tests -q`。
5. 合并后清理：`git worktree remove ..\bcd-local-pilot-opt-p7-wt-tN`、`git branch -d feat/tnp-tN-*`。
6. 严禁子代理修改其他任务的文件；发现必须改动时，回到编排者串行处理。

**文件所有权（冲突预防）：**

| 任务 | 独占文件 |
|---|---|
| T1 | `supabase/migrations/20261203010000_plugin_tokens_and_plans.sql`、`ai-pilot/tests/test_plugin_schema_contract.py` |
| T2 | `supabase/functions/plugin-auth/index.ts`、`supabase/functions/_shared/plugin_tokens.ts`、`ai-pilot/tests/test_plugin_auth_contract.py` |
| T3 | `supabase/functions/mcp-gateway/index.ts`、`ai-pilot/tests/test_mcp_gateway_contract.py` |
| T4 | `trae-plugin/**`（除 skills/）、`ai-pilot/tests/test_plugin_package_contract.py` |
| T5 | `trae-plugin/skills/**`、`ai-pilot/tests/test_skills_contract.py` |
| T6 | `supabase/functions/_shared/quota.ts`、`supabase/functions/model-proxy/index.ts`、`ai-pilot/tests/test_quota_contract.py` |
| T7 | `docker-compose.yml`、`deploy/**`、`docs/self-hosting.md`、`ai-pilot/tests/test_self_host_contract.py` |
| T8 | `ai-pilot/ui/assets/plugin.js`、`ai-pilot/ui/settings.html`、`ai-pilot/ui/assets/settings.js`、`ai-pilot/tests/test_plugin_settings_contract.py` |
| T9 | `ai-pilot/tests/test_integration_e2e.py` |

---

## 依赖关系与并行波次

```mermaid
flowchart LR
    T1[T1 数据与RLS] --> T2[T2 插件令牌接口]
    T2 --> T3[T3 MCP网关]
    T2 --> T4[T4 插件包与本地MCP]
    T4 --> T5[T5 技能包]
    T1 --> T6[T6 配额拦截]
    T2 --> T8[T8 设置页令牌管理]
    T6 --> T8
    T3 --> T9[T9 集成验证]
    T5 --> T9
    T7[T7 自托管] --> T9
    T8 --> T9
    T9 --> T10[T10 双代理审查]
    T10 --> T11[T11 发布]
```

| 波次 | 并行任务 | 说明 |
|---|---|---|
| W0 | T1 | 串行地基，必须先合并 |
| W1 | T2 | 串行，产出令牌校验共享模块 |
| W2 | T3、T4、T5 | 三路并行；T4 对网关使用 mock，e2e 留给 T9 |
| W3 | T6、T7、T8 | 三路并行；文件互不重叠 |
| W4 | T9 | 串行集成 |
| W5 | T10 | 两个审查子代理并行，只读报告 |
| W6 | T11 | 串行发布 |

**最大并发：3 个开发子代理 + 1 个编排者。** 超过 3 路会显著增加合并与审查成本。

---

## 任务详情

### T1 数据表与 RLS（串行）

**Depends:** 无 ｜ **Branch:** `feat/tnp-t1-schema` ｜ **估算:** 50–60k tokens

**Files:**
- Create: `supabase/migrations/20261203010000_plugin_tokens_and_plans.sql`
- Create: `ai-pilot/tests/test_plugin_schema_contract.py`

**Steps:**
- [ ] 先写契约测试：断言迁移包含三张表、RLS 策略、`revoked_at` 软撤销、令牌哈希唯一约束。
- [ ] 运行测试确认 RED：`python -B -m unittest ai-pilot.tests.test_plugin_schema_contract -v`。
- [ ] 写迁移 SQL（严格按上方契约），启用 RLS 与 owner 策略。
- [ ] 运行测试确认 GREEN；跑全量测试。
- [ ] 提交：`feat(db): add plugin tokens and plan quota schema`。

**DoD:** 契约测试通过；迁移未应用到云端（发布阶段才推送）。

---

### T2 插件令牌接口（串行）

**Depends:** T1 ｜ **Branch:** `feat/tnp-t2-plugin-auth` ｜ **估算:** 60–80k tokens

**Files:**
- Create: `supabase/functions/plugin-auth/index.ts`
- Create: `supabase/functions/_shared/plugin_tokens.ts`
- Create: `ai-pilot/tests/test_plugin_auth_contract.py`

**Steps:**
- [ ] 契约测试：ticket 需 JWT、5 分钟过期；exchange 单次有效；列表不含哈希；DELETE 为软撤销；CORS 与既有函数一致。
- [ ] RED 验证。
- [ ] 实现共享模块：`hashToken`、`verifyPluginToken(token)`（查库、校验未撤销、更新 `last_used_at`）、`createTicket`。
- [ ] 实现 `plugin-auth` 四个动作。
- [ ] GREEN + 全量测试。
- [ ] 提交：`feat(auth): add plugin token issuance and revocation`。

**DoD:** 契约测试通过；`verifyPluginToken` 可被 T3 直接复用。

---

### T3 远程 MCP 网关（并行 W2）

**Depends:** T2 ｜ **Branch:** `feat/tnp-t3-mcp-gateway` ｜ **估算:** 90–120k tokens

**Files:**
- Create: `supabase/functions/mcp-gateway/index.ts`
- Create: `ai-pilot/tests/test_mcp_gateway_contract.py`

**Steps:**
- [ ] 契约测试：仅接受 POST；Bearer 插件令牌；实现 `initialize`、`tools/list`、`tools/call`；未知方法 `-32601`；未知工具 `-32602`；未授权 `-32001`；缺模型 `-32003`。
- [ ] RED 验证。
- [ ] 实现 JSON-RPC 分发与 5 个工具；`ask_model`/`make_cards` 内部调用 `model-proxy` Edge Function。
- [ ] 增加与 `model-proxy` 一致的大小限制与错误收敛（不透传上游正文）。
- [ ] GREEN + 全量测试。
- [ ] 提交：`feat(mcp): add remote mcp gateway`。

**DoD:** 契约测试通过；工具清单与固定契约完全一致。

---

### T4 插件包与本地 MCP（并行 W2）

**Depends:** T2 契约 ｜ **Branch:** `feat/tnp-t4-plugin-package` ｜ **估算:** 90–120k tokens

**Files:**
- Create: `trae-plugin/plugin.json`、`trae-plugin/.mcp.json`、`trae-plugin/server/main.mjs`、`trae-plugin/bin/login.mjs`
- Create: `ai-pilot/tests/test_plugin_package_contract.py`

**Steps:**
- [ ] 契约测试：`plugin.json` 声明 `skills`、`mcp`、`interface`；`.mcp.json` 指向本地入口；MCP 服务实现 `initialize`/`tools/list`/`tools/call`；令牌从系统凭据文件读取，不写入仓库。
- [ ] RED 验证。
- [ ] 实现 stdio MCP 服务：工具代理到 `mcp-gateway`；HTTP 层可注入 base URL 便于测试。
- [ ] 实现 `login.mjs`：打开授权页换取票据 → 兑换令牌 → 写入 `%APPDATA%\learning-pilot\plugin-token.json`（权限收紧）。
- [ ] 用 mock HTTP 跑 GREEN；提交：`feat(plugin): add trae plugin package with local mcp`。

**DoD:** 本地 MCP 可完成 `tools/list` 与一次 mock `ask_model`；不依赖 T3 已合并。

---

### T5 技能包（并行 W2）

**Depends:** 无（契约固定） ｜ **Branch:** `feat/tnp-t5-skills` ｜ **估算:** 40–60k tokens

**Files:**
- Create: `trae-plugin/skills/course-to-cards/SKILL.md`
- Create: `trae-plugin/skills/exam-cram/SKILL.md`
- Create: `trae-plugin/skills/daily-review/SKILL.md`
- Create: `ai-pilot/tests/test_skills_contract.py`

**Steps:**
- [ ] 契约测试：三个技能存在，含触发词、调用工具名、输出格式，且不含任何 API Key。
- [ ] RED 验证。
- [ ] 编写技能：只描述流程，取数与模型调用全部走 MCP 工具。
- [ ] GREEN + 提交：`feat(skills): add learning workflow skills`。

**DoD:** 技能可被 T4 的 `plugin.json` 直接索引。

---

### T6 配额拦截（并行 W3）

**Depends:** T1 ｜ **Branch:** `feat/tnp-t6-quota` ｜ **估算:** 50–70k tokens

**Files:**
- Create: `supabase/functions/_shared/quota.ts`
- Modify: `supabase/functions/model-proxy/index.ts`
- Create: `ai-pilot/tests/test_quota_contract.py`

**Steps:**
- [ ] 契约测试：超限返回 429 且不调用上游；无套餐记录按 free/1000；限额读取 `user_plans`；不改变既有错误结构。
- [ ] RED 验证。
- [ ] 实现 `checkQuota(owner)` 并在预留调用前调用。
- [ ] GREEN + 全量测试；提交：`feat(quota): enforce monthly model call quota`。

**DoD:** 既有 `test_model_proxy_contract.py` 全部通过。

---

### T7 开源自托管（并行 W3）

**Depends:** 无 ｜ **Branch:** `feat/tnp-t7-self-host` ｜ **估算:** 40–60k tokens

**Files:**
- Create: `docker-compose.yml`、`deploy/self-host/.env.example`、`deploy/self-host/README.md`、`docs/self-hosting.md`
- Create: `ai-pilot/tests/test_self_host_contract.py`

**Steps:**
- [ ] 契约测试：Compose 包含 web 与 Supabase 依赖；env 示例含三个必填项且无真实密钥；文档无明文 Key。
- [ ] RED 验证。
- [ ] 编写轻量档（静态站 + 云 Supabase）与完整档（Supabase 自托管栈）文档与 Compose。
- [ ] GREEN + 提交：`docs(self-host): add open source self hosting`。

**DoD:** `docker compose config` 可解析；文档步骤可复制执行。

---

### T8 设置页令牌与用量（并行 W3）

**Depends:** T2、T6 ｜ **Branch:** `feat/tnp-t8-plugin-settings` ｜ **估算:** 60–80k tokens

**Files:**
- Create: `ai-pilot/ui/assets/plugin.js`
- Modify: `ai-pilot/ui/settings.html`、`ai-pilot/ui/assets/settings.js`
- Create: `ai-pilot/tests/test_plugin_settings_contract.py`

**Steps:**
- [ ] 契约测试：设置页有插件令牌列表、创建、撤销；显示最近使用时间；显示套餐与本月用量；不出现明文令牌。
- [ ] RED 验证。
- [ ] 实现 `plugin.js` 与页面区块；创建令牌时展示一次明文并提示保存。
- [ ] GREEN + `node --check`；提交：`feat(settings): manage plugin tokens and usage`。

**DoD:** 页面契约测试与 JS 语法检查通过。

---

### T9 集成验证（串行 W4）

**Depends:** T3、T4、T5、T7、T8 ｜ **Branch:** `feat/tnp-t9-integration` ｜ **估算:** 80–110k tokens

**Files:**
- Create: `ai-pilot/tests/test_integration_e2e.py`

**Steps:**
- [ ] 全量 Python 测试。
- [ ] 三个前端脚本 `node --check`。
- [ ] 用本地 mock 完成：ticket → token → MCP `tools/list` → `tools/call(ask_model)` → 配额拦截。
- [ ] 自托管 Compose 配置校验。
- [ ] 记录 Deno 检查结果（当前环境无 `deno`，记录为未执行）。
- [ ] 提交：`test(integration): cover plugin to mcp flow`。

**DoD:** 全量测试通过；集成测试覆盖完整链路。

---

### T10 双代理审查（W5）

**Depends:** T9 ｜ **估算:** 60–80k tokens（两个只读代理）

- [ ] 代理 A：安全审查（令牌、RLS、配额绕过、密钥泄漏）。
- [ ] 代理 B：正确性与契约一致性审查（接口、字段、错误码）。
- [ ] 编排者合并去重，只修复可证实问题；修复后重跑全量。
- [ ] 提交：`fix: address review findings`（如有）。

---

### T11 发布（W6）

**Depends:** T10 ｜ **Branch:** `feat/tnp-t11-release`（主工作区）｜ **估算:** 30–40k tokens

- [ ] 更新版本说明与自托管文档。
- [ ] `supabase db push` 应用新迁移（先 dry-run 确认仅新增对象）。
- [ ] 部署 `plugin-auth`、`mcp-gateway`、`model-proxy`。
- [ ] 重新生成 `supabase-config.js` 并发布静态站。
- [ ] 合并集成分支到发布分支，推送；不自动合并到 `main`。
- [ ] 部署后用真实账号完成一次插件登录与 `list_courses` 冒烟。

---

## Token 预算

估算口径：单任务子代理的输入 + 输出总量，含读文件、TDD 迭代、测试输出与一次返工。实际以运行记录为准。

| 任务 | 估算（k tokens） | 波次 |
|---|---:|---|
| T1 数据与 RLS | 50–60 | W0 |
| T2 插件令牌接口 | 60–80 | W1 |
| T3 MCP 网关 | 90–120 | W2 |
| T4 插件包与本地 MCP | 90–120 | W2 |
| T5 技能包 | 40–60 | W2 |
| T6 配额拦截 | 50–70 | W3 |
| T7 自托管 | 40–60 | W3 |
| T8 设置页 | 60–80 | W3 |
| T9 集成验证 | 80–110 | W4 |
| T10 双代理审查 | 60–80 | W5 |
| T11 发布 | 30–40 | W6 |
| **小计** | **650–880** | |
| 返工与编排开销（20%） | 130–176 | |
| **总预算** | **780–1056** | |

建议总预算按 **1,000k tokens** 控制；任一波次实际消耗超过该波估算上限 30% 时暂停并复盘，不要继续叠加并发。

并发峰值上下文：3 个开发代理 × 约 50–80k = 150–240k 同时占用，另有编排者上下文。

## 编排协议（新窗口直接照做）

1. 加载 `superpowers:subagent-driven-development` 与本计划。
2. 确认集成分支存在且工作区干净（未跟踪日志可忽略）。
3. 按波次创建 worktree，一次性只派发当前波次的任务。
4. 每个子代理提示词必须包含：worktree 绝对路径、分支名、任务编号、计划路径、文件所有权、TDD 要求、聚焦测试命令、禁止修改其他任务文件、完成报告格式（改动文件、测试输出、遗留问题）。
5. 子代理完成后，编排者自己复核 diff 与测试输出，再合并；不要只信摘要。
6. 每波结束跑全量测试并记录 token 消耗。
7. 全部任务完成后执行 T10 双代理审查，再进入发布。

## 验收标准（产品级）

- 插件能在 TRAE 中安装并完成 `list_courses`、`ask_model`。
- 插件令牌可创建、列表、撤销；数据库无明文令牌。
- 未选模型且无默认模型时，MCP 返回 `MODEL_REQUIRED`，不调用上游。
- 超配额返回 429，且 `model_calls` 无成功记录。
- 设置页可管理令牌与查看本月用量。
- 自托管文档可按步骤起站；无真实密钥入库。
- 全量 Python 测试通过；前端脚本语法检查通过。

## 风险与应对

| 风险 | 应对 |
|---|---|
| TRAE 插件上架流程未知 | 先交付本地安装包，上架材料后补 |
| TRAE 账号 OAuth 未开放 | 插件令牌过渡，预留 OIDC provider 扩展点 |
| 自托管 Supabase 栈较重 | 主推轻量档，完整档标注资源要求 |
| 并行任务契约漂移 | 固定契约写死在本计划，子代理不得自行改字段 |
| 配额统计偏差 | 以 `model_calls` 为准，发布前用测试账号核对 |

## 新窗口启动提示词（复制即用）

```text
加载 superpowers:subagent-driven-development，读取
docs/superpowers/plans/2026-12-03-trae-native-product.md 并严格按计划执行。

当前处于集成分支 feat/trae-native-product。先确认工作区干净，然后只执行 W0（T1）：
为 T1 创建 worktree 与分支，派发一个子代理完成 T1，复核 diff 与测试后合并。
每完成一波向我汇报：任务、测试结果、token 估算偏差。在我确认后再进入下一波。
不要修改计划外的文件，不要提交未跟踪日志，不要推送远端。
```

## 常用命令

```powershell
# 查看 worktree
git worktree list

# 合并任务分支
git switch feat/trae-native-product
git merge --no-ff feat/tnp-t1-schema

# 全量测试
python -B -m unittest discover -s ai-pilot/tests -q

# 前端语法
node --check ai-pilot/ui/assets/settings.js

# 清理 worktree
git worktree remove ..\bcd-local-pilot-opt-p7-wt-t1
git branch -d feat/tnp-t1-schema
```
