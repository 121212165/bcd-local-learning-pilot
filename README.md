# 学习工作台 Lite

面向 TRAE 用户的 AI 学习工作台：课程资料管理、版本审阅、多模型对话，以及 TRAE 插件与 MCP 集成。

- **在线体验**：https://37l3kc09v678f6hb5gz.traesite.cn
- **开源地址**：https://github.com/121212165/bcd-local-learning-pilot

## 功能

- 课程资料导入、版本列表与 HTML 预览
- 个人设置中管理多组 API 凭据与多个模型，手动设置默认模型
- 聊天页临时选择模型，经服务端代理发起真实调用
- TRAE 插件：一次登录换取插件令牌，本地 stdio MCP 提供课程与模型工具
- 远程 MCP 网关：`initialize` / `tools/list` / `tools/call`
- 三个学习技能包：讲义转卡片、考前突击、每日复习
- 套餐与月度调用配额（默认 `free / 1000 次`）
- 开源自托管：轻量档（静态站 + 云端 Supabase）与完整档（Compose）

## 技术栈

- 前端：原生 HTML / CSS / JavaScript，静态部署
- 后端：Supabase Auth、Postgres + RLS、Deno Edge Functions
- 插件：Node.js stdio MCP，`plugin.json` + `skills/` + `.mcp.json`
- 测试：Python `unittest` 契约测试

## 快速开始（Web）

```powershell
python ai-pilot/scripts/learning_server.py
```

打开本地地址后，在「个人设置」中保存 API Key、创建模型并设置默认模型。

## TRAE 插件

1. 在设置页创建插件令牌，或在终端运行 `node trae-plugin/bin/login.mjs` 用一次性票据登录。
2. 将 `trae-plugin/` 作为本地插件加载。
3. 在 TRAE 中调用 `list_courses`、`ask_model`、`make_cards`。

## DSH 插件生态

本仓同时作为 DSH（DeepSeek Harness）插件开发的协作看板。已发布 3 个 Host 插件（MIT，独立仓库、独立版本 `v0.1.0`）：

| 插件 | 入口 | 作用 |
|---|---|---|
| [工作区护栏](https://github.com/121212165/dsh-plugin-workspace-guard) | `/guard` `/guard-check` `/guard-log` | 写 `.env`、私钥、云凭据前拦截，危险命令执行前拒绝，违规落 JSONL |
| [审计账本](https://github.com/121212165/dsh-plugin-audit-ledger) | `/audit` `/audit-verify` `/audit-stats` `/audit-export` | 工具调用写哈希链 JSONL，可验篡改、按工具统计、导出 |
| [密钥扫描](https://github.com/121212165/dsh-plugin-secret-scan) | `/secrets` `/secrets-export` | 正则 + 熵检测扫工作区密钥，遵守 `.gitignore`，掩码输出，CSV/SARIF |

- 市集上架：[dsh-market-data PR #29](https://github.com/121212165/dsh-market-data/pull/29)
- 多 Agent 协作协议：[docs/agent-workspaces/README.md](docs/agent-workspaces/README.md)
- 开发经验与可复用资源：[DSH 插件开发 Playbook](docs/agent-workspaces/DSH-PLUGIN-PLAYBOOK.md)
- 并行开发时按协议使用独立分支（`agent/workspace-a-20261205` / `agent/workspace-b-20261205`）与独立工作目录，先认领插件 id 再开工。

## 自托管

- 轻量档：静态站 + 你自建的 Supabase 项目，见 [docs/self-hosting.md](docs/self-hosting.md)。
- 完整档：`docker-compose.yml` 的 `full` profile，见 [deploy/self-host/README.md](deploy/self-host/README.md)。

## 安全与隐私

- API Key 使用 AES-256-GCM 加密后存入数据库，明文只在保存时进入服务端。
- 前端不保存明文 Key，凭据列表只展示标签、供应商、末四位与时间戳。
- 插件令牌只存 SHA-256 哈希，可随时撤销。
- 仓库不包含任何真实密钥；本地 `supabase/functions/.env.local` 与 `supabase-config.js` 已被忽略。

## 文档

- [V7.0 发布说明](ai-pilot/docs/V7.0-RELEASE.md)
- [自托管说明](docs/self-hosting.md)
- [实施计划](docs/superpowers/plans/2026-12-03-trae-native-product.md)
- [DSH 插件协作与开发手册](docs/agent-workspaces/DSH-PLUGIN-PLAYBOOK.md)

## 许可证

[AGPL-3.0](LICENSE)
