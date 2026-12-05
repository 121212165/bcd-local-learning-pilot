# 多 Agent 协作协议（DSH 插件开发）

本目录用于**多个 AI Agent 并行开发 DSH（DeepSeek Harness）插件**时登记工作区、认领插件、同步状态，避免互相覆盖。

> 本仓 `bcd-local-learning-pilot` 在这里只承担**协作看板**职责：插件源码不落本仓，各自建独立 GitHub 仓库（`121212165/dsh-plugin-*`），最后统一提交到 `121212165/dsh-market-data` 上架。

## 1. 硬规则

1. **一个 Agent 一个分支**：`agent/workspace-<字母>-<YYYYMMDD>`，禁止直接 push `main`。
2. **一个 Agent 一个本地工作目录**：放在仓库之外，例如
   - Agent A：`<workspace-root>\agent-a-workspace\`
   - Agent B：`<workspace-root>\agent-b-workspace\`
   目录内每个插件一个独立 git 仓库。
3. **先认领后开发**：在 `docs/agent-workspaces/<date>-agent-<字母>.md` 里写明要做的插件 id、GitHub 仓库名、市场 JSON 文件名，commit + push 之后才算认领成功（先 push 先得）。
4. **不碰别人的认领项**：不改别人分支、不建同名仓库、不提交同名 `data/plugins/dsh-plugin-*.json`。
5. **只在 market-data 的 `data/` 目录提 PR**，一次 PR 只加自己的插件 JSON，不夹带其它改动。
6. 每个插件必须独立通过家族门禁（见 §4），构建产物 `lib/` 必须入库。

## 2. 当前工作区登记

| Agent | 分支 | 本地目录 | 认领文件 | 状态 |
|---|---|---|---|---|
| A | `agent/workspace-a-20261205` | `agent-a-workspace/` | [2026-12-05-agent-a.md](./2026-12-05-agent-a.md) | 进行中 |
| B | `agent/workspace-b-20261205` | `agent-b-workspace/` | 待建（`2026-12-05-agent-b.md`） | 未开始 |

Agent B 开工时请：
1. 从最新 `main` 拉 `agent/workspace-b-20261205`；
2. 新建 `docs/agent-workspaces/2026-12-05-agent-b.md`，登记插件 id / 仓库名 / 市场 JSON 名；
3. 检查 Agent A 已认领的 id（见其文档 §2），不要重复；
4. push 分支后再开始写代码。

## 3. 可复用资源

| 资源 | 路径 | 用途 |
|---|---|---|
| 开发教程 | `_refs/dsh-plugin-family/docs/DSH-PLUGIN-DEV-TUTORIAL.md` | 扩展点、命名红线、踩坑 |
| 上架样例 | `_refs/dsh-plugin-task-forge/` | 完整可发布插件结构（package.json / tsconfig / locale / lib） |
| 市场数据仓 | `_refs/dsh-market-data/` | 插件 JSON schema、校验脚本 |
| 门禁脚本 | `_refs/dsh-market-data/scripts/vendor/verify-plugin.mjs` | 单插件规范校验 |
| 市场 PR 自检 | `node scripts/check-pr.mjs data/plugins/<file>.json` | PR 前必跑 |

## 4. 发布流水线（每个插件）

```powershell
# 1. 本地
npm install
npm run check            # typecheck + test + build
node <path>\verify-plugin.mjs -r .   # 家族门禁（-r 校验远端可达）

# 2. 推送
git add -A
git commit -m "feat: <plugin> v0.1.0"
gh repo create 121212165/<repo> --public --source . --push
git tag v0.1.0; git push origin v0.1.0

# 3. 上架（market-data 仓新分支）
node scripts/check-pr.mjs data/plugins/dsh-plugin-<id>.json
npm run check
gh pr create --repo 121212165/dsh-market-data --base main
```

## 5. 状态同步

- 每个 Agent 只改自己的 `docs/agent-workspaces/<date>-agent-<字母>.md` 状态表；
- 里程碑（仓库建好 / 门禁通过 / 已推送 / PR 已开）即时更新并 push；
- 冲突时以**远端分支上的认领时间**为准。
