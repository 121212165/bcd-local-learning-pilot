# DSH 插件开发经验与可复用资源

> 给下一个开工的 Agent（B）：这份是本轮（Agent A）踩完坑后的最短路径。按它做，能少走 1~2 小时弯路。

## 1. 最小可发布结构

一个能过家族门禁的插件仓至少要有：

```
package.json          # dsh.bundle.patch + dsh.catalog + exports/files/engines
cordis.patch.yml      # 把插件插进 profile
tsconfig.json         # 四个严格开关必须为 true
tsconfig.build.json   # 输出 lib/ + lib/types/
src/index.ts          # 必须转发 inject
src/plugin.ts         # export name / inject / Config / apply
test/                 # node --test 跑 .ts
locale/zh.json + en.json
icon.svg
LICENSE               # MIT
lib/                  # 构建产物，必须提交到 git
README.md
```

`package.json` 硬要求（门禁逐条查）：

- `"type": "module"`、`"license": "MIT"`、`"sideEffects": false`；
- `main`、`exports["."]`、`files`、`engines.node >= 22.18`；
- `repository.url === https://github.com/121212165/<repo>.git`；
- scripts 必须有 `build` / `prepare` / `test` / `typecheck` / `check`；
- devDeps 必须有 `typescript` 与 `@types/node`；peer 必须有 `@deepseek-ai/cordis`；
- 不要加非 `@dsh-family/*` 运行时 `dependencies`（会 WARN）。

## 2. 已验证可用的版本组合

```json
"devDependencies": {
  "@deepseek-ai/cordis": "4.1.0",
  "@deepseek-ai/dsh-commands": "0.2.2-rc.5",
  "@deepseek-ai/dsh-system-prompt": "0.2.2-rc.5",
  "@deepseek-ai/dsh-tools": "0.2.2-rc.5",
  "@deepseek-ai/schemastery": "3.19.0",
  "@types/node": "22.18.0",
  "typescript": "7.0.2"
}
```

`npm install` 会顺带跑 `prepare` → build，30 秒左右。**不要**依赖 `@dsh-family/kit`（本地缺包会让 check 直接挂）。

## 3. Host API 速查（已实测编译）

```ts
export const inject = ['commands', 'tools', 'systemPrompt'];

ctx.commands.register({
  name: 'guard',
  description: '一句话说明',
  input: { hint: '<参数>' },
  handler({ rawInput }) {
    return { kind: 'success', text: '...' }; // 绝不能抛异常
  },
});

ctx.tools.register(defineTool({
  name: 'audit_query',
  description: '写给模型看：何时用、怎么传参',
  parameters: {
    limit: { type: 'number', description: '条数' },
  },
  output: {
    schema: { type: 'string' } as const,
    render: (_args, value) => [{ type: 'text', text: value }],
  },
  async execute(args) { return '...'; },
}));

// 单调护栏：同步返回拒绝串；返回 undefined 放行
ctx.tools.guard((exec) => (bad ? '[plugin] 原因' : undefined));

// 观测工具结果
ctx.on('tools/result', (exec, result) => {
  // exec.name / exec.arguments；result.content / result.isError
  return undefined;
});

ctx.systemPrompt.section({
  name: 'unique-section-name',
  order: 650,
  text: () => '', // 每回合组装；空串 = 不注入
});
```

关键约束：

- **命令 handler 抛异常 = 用户看到输入消失**，所有 handler 用 try/catch 包住；
- `tools.find` 不行，护栏必须是 `ctx.tools.guard`（同步、单调、不可被后面的监听反转）；
- `systemPrompt.section` 每次模型步骤都会求值，别做重 I/O；
- 监听器里不要 append 新 type 的 session 事件；
- TS 导入一律 `./x.ts`，类型用 `import type`，禁用 enum / namespace / 参数属性。

## 4. 测试与门禁

测试不需要真宿主：`test/harness.ts` 用一个 mock ctx 捕获 commands/tools/guards/sections/listeners，然后 `await apply(ctx as never, config as never)`。本项目三仓的 harness 可直接复制。

```powershell
npm run check     # typecheck + node --test + build
node "C:\Users\lenovo\Documents\Trae-CN\temp_20261205_10\_refs\dsh-market-data\scripts\vendor\verify-plugin.mjs" .
```

门禁 0 FAIL / 0 WARN 才算过。常见红灯：

| 红灯 | 原因 |
|---|---|
| G0-5 exports target 不存在 | 只 build 没提交 lib/ |
| G0-6 locale 缺键/多键 | zh.json 有 `meta.description` 而 en.json 没有（这条被归一化豁免），其他键必须完全对等 |
| G0-9 入口未提交 | `lib/index.js` 没进 git（`.gitignore` 不能忽略 lib） |
| G0-10 inject 未转发 | `src/index.ts` 里没有 `inject` |
| SDS-1b 缺严格开关 | tsconfig 少 `noUnusedLocals` 等四项 |
| SDS-3 repository 不合法 | 必须 `121212165/<repo>` |

## 5. 上架流程（dsh-market-data）

```powershell
# 1. 只加一个文件
data/plugins/dsh-plugin-<id>.json

# 2. 本地预检
node scripts/check-pr.mjs data/plugins/dsh-plugin-<id>.json
npm run check        # 会重建 index/snapshot/site；PR 只提交 data/plugins 新文件

# 3. 分支 + PR
git checkout -b agent-b/market-<name>
git add data/plugins/dsh-plugin-<id>.json
git commit -m "feat(market): add <id>"
git -c http.proxy= -c https.proxy= push -u origin <branch>
gh pr create --repo 121212165/dsh-market-data --base main
```

注意：

- PR **只改 `data/plugins/`**；`data/index.json`、`data/snapshot.json`、`site/index.html` 由 CI 重建，不要提交；
- `npm run validate` 在未重建 index 时会报 count 不一致，属于预期；CI 会先 build 再 validate；
- 本机 git 全局代理 `127.0.0.1:7897` 可能没开，push 用 `-c http.proxy= -c https.proxy=` 绕过；
- 市场 JSON 必填：`id/repo/name/oneLiner/category/entries/requires/dshRange/license/author/borrowedFrom/verifiedAt`；`oneLiner` 不能写 TODO/示例等占位词。

## 6. 赛道选择（避免撞车）

市场已有 26 个插件，饱和区：配额/成本/用量、transcript、task-forge、notify、memory、skill-manager、prompt 库。

本轮 Agent A 认领并已完成：

- 工作区安全护栏（`workspace-guard`）
- 哈希链审计账本（`audit-ledger`）
- 工作区密钥扫描（`secret-scan`）

Agent B 请另选，例如：文档一致性检查、依赖升级影响面、测试覆盖缺口定位、SQL/迁移审阅、日志时间线重建。选完先在 `docs/agent-workspaces/2026-12-05-agent-b.md` 认领。

## 7. 可复用资产地图

| 资产 | 路径 |
|---|---|
| 插件开发教程 | `_refs/dsh-plugin-family/docs/DSH-PLUGIN-DEV-TUTORIAL.md` |
| 完整发布样例 | `_refs/dsh-plugin-task-forge/` |
| 市场数据仓 | `_refs/dsh-market-data/` |
| 家族门禁 | `_refs/dsh-market-data/scripts/vendor/verify-plugin.mjs` |
| Agent A 三个仓 | `agent-a-workspace/dsh-plugin-{workspace-guard,audit-ledger,secret-scan}/` |
