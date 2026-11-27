# 学习工作台 DEMO · 状态与交接说明

更新日期：2026-11-27　｜　版本：v3　｜　范围：`ai-pilot/ui/` 下的纯前端 DEMO（隔离区 `bcd-local-pilot-opt`）

> 本文只描述**已经实现且实测过**的能力，以及**明确没有实现**的部分。没有接入真实模型、没有接入后端、没有提交 Git；v3 已作为纯静态站上线，记录见第 9 节。

## 1. 文件与运行方式

| 文件 | 作用 |
| --- | --- |
| `workbench-demo.html` | 学习工作台首页：今日、正在学习、最近打开、轻量学习助手入口、已加入工作台的版本、未实现清单 |
| `assistant-demo.html` | 学习助手工作区：聊天、版本预览、历史对比、人工审核、版本管理入口 |
| `versions-demo.html` | 独立窗口的版本管理：版本列表、正文预览、对比上一版、加入学习工作台、标记已审核、主题切换 |

运行（零依赖，仅静态文件）：

```powershell
cd C:\Users\lenovo\Documents\Trae-CN\temp_20261125_01\bcd-local-pilot-opt\ai-pilot\ui
python -m http.server 4173 --bind 127.0.0.1
```

打开 `http://127.0.0.1:4173/workbench-demo.html`。三个页面都是单文件，内联 CSS/JS，不加载 CDN、字体、图片，也不发送网络请求。

## 2. 已实现（实测通过）

### 工作台首页
- 主题切换：书页绿 / 静谧蓝 / 暖沙粉，写入 `localStorage['learning-demo-theme']`，三个页面共用。
- 左侧导航「整理 → 版本管理」以 `target="_blank"` 打开独立窗口。
- 「已加入工作台的版本」区块读取 `localStorage['learning-workbench-items']`，显示版本号、标题、加入时间；监听 `storage`、`focus`、`visibilitychange` 自动刷新。
- 页面底部「本 DEMO 未实现」清单与页脚隐私说明。

### 学习助手工作区
- 聊天提交后按当前最大版本号生成新候选（仅标题与说明是真实写入本页数据，正文为拼接的合成文本），同步到右侧版本列表与左侧历史。
- 版本列表点选切换预览；「历史对比」标签切换差异区与预览区，带 `aria-selected`。
- 「标记为已审核」按版本记录在本页内存（刷新丢失），按钮禁用防重复。
- 「复制预览文本」调用 `navigator.clipboard`，失败时给出明确提示。
- 窄屏（≤760px）底部「聊天 / 版本预览」标签真实切换：选中版本预览时隐藏中间聊天区。
- 主题切换与持久化；版本管理入口以新窗口打开。

### 独立版本管理页
- 4 个版本（v4/v3/v2/v1）点选切换，正文、元信息、状态同步更新。
- 「对比上一版」展开/收起差异，`aria-expanded` 同步；v1 显示「没有更早版本可对比」。
- 「加入学习工作台」按版本 upsert 写入 `learning-workbench-items`（字段 `version/title/addedAt`），成功后按钮禁用、出现返回工作台链接、顶部 toast。
- 「标记为已审核」更新状态徽标与列表状态，已审核后按钮禁用。
- `aria-live` 播报、`focus-visible` 描边、`<button>` 语义；窄屏单栏无横向溢出。

## 3. 明确没有实现（页面内已标注）

三处页面底部都有「本 DEMO 未实现」区块，逐条带「未实现」标签。汇总如下：

| 项目 | 现状 | 缺失 |
| --- | --- | --- |
| 真实模型生成 | 聊天回复和版本正文均为页面内写死的合成示例 | 未调用任何模型 API，无真实生成 |
| 版本持久化 | 版本数据只在该页 JS 内存中 | 刷新即丢失，未写入数据库/服务端 |
| 加入工作台落库 | 只写本机 `localStorage` | 无服务端记录，无跨设备同步 |
| 真实差异算法 | 差异文本为预置示例 | 没有对两个版本正文做真实 diff |
| 真实回切 | 只改变预览显示 | 不改动项目中的正式内容 |
| 真实资料搜索 | 搜索按钮只弹 toast | 未接入检索 |
| 学习记录 | 统计数字、进度条为静态示例 | 无答题/复习真实数据 |
| 账户与权限 | 无登录 | 无用户隔离、无权限控制 |
| 部署 | 仅本地 `http.server` | 未构建、未部署、未验证公网访问 |

## 4. 本机数据契约

```
localStorage['learning-demo-theme']       // 'sage' | 'blue' | 'rose'
localStorage['learning-workbench-items']  // [{ version:'v3', title:'…', addedAt:'ISO 字符串' }]
```

读取时都会做容错（非数组、非法主题值、非法 JSON 均回退到默认）。版本页初始写入了 1 条 v2 示例记录，用于演示「已加入工作台」状态；如需干净状态，在浏览器控制台执行 `localStorage.removeItem('learning-workbench-items')` 后刷新。

## 5. 本次验收记录

- 方式：本地 `python -m http.server 4173` + 浏览器工具真实点击/填写/读取。
- 视口 598×729：三页均无横向溢出（`scrollWidth - innerWidth = -15`）；控制台无报错。
- 工作台：主题切到 `blue` 后刷新仍为 `blue`；「已加入工作台的版本」显示 v3、v2 两条，含时间，空态正确隐藏。
- 版本页：点 v3 → 标题与状态更新；对比展开（`aria-expanded=true`、差异区可见、6 行内容）；加入工作台后按钮变「已加入学习工作台 ✓」且 `localStorage` 出现 v3 记录；标记审核后按钮禁用。
- 助手页：窄屏切到「版本预览」时中间聊天区隐藏；点 v2 后标题变为「药物代谢 · 首过效应补充」、状态「历史草稿」；「历史对比」切换后差异可见、预览隐藏；提交消息生成 v4，审核按钮可用，控制台为空。
- 1180/1000/768/320 等宽度由子代理用无头 Edge 脚本检查，均无横向溢出；桌面宽屏三栏为**静态检查**，未做逐项人工点击。

## 6. 接入真实 API 前必须先获批

以下事项未获授权，因此均未执行，且不会在未确认前执行：

1. 供应商与模型型号、字段示例及数据敏感性（是否含个人信息/患者数据）。
2. 数据留存、用于训练、存储地域、删除机制。
3. 预算上限、批次规模、失败与停止阈值。
4. 生成结果的保存路径与版本命名规则。
5. 部署平台、域名、认证方式、可见性与预估成本。
6. 密钥管理：仅用环境变量或平台 secret，禁止写入仓库；日志脱敏。

落地顺序建议：mock → 用户批准的**非敏感合成数据**烟测 → 再申请真实批次。任何自动生成都必须保留人工审核，不得绕过。

## 7. 后续接线点

- 生成：`assistant-demo.html` 的 `composer` 提交处理器（当前直接拼接文本），替换为受控后端调用后返回结构化 `{title, sections, citations}`。
- 版本：`versions-demo.html` 的 `versions` 数组与 `render()`，替换为接口返回；`saveItems` 换为接口写入。
- 首页：`workbench-demo.html` 的 `renderJoined()`，改为读取接口；保留 localStorage 仅作离线缓存。
- 主题：三页共用 `learning-demo-theme`，如需跟随系统，可在此基础上加 `prefers-color-scheme` 映射。

## 8. 上线记录（v3，2026-11-27）

| 项 | 值 |
| --- | --- |
| 站点 | `37l3kc09v678f6hb5gz.traesite.cn`（原「学习工作台 Lite」站点，同 URL 原地更新） |
| 部署 | `dep_6b09916fe32f505e5c881d6a`，静态站，成功 |
| 发布文件 | `index.html`（`workbench-demo.html` 副本）、`workbench-demo.html`、`assistant-demo.html`、`versions-demo.html`，共 4 个、约 90.55 KB |
| 可见性 | 所有人可见 |
| 影响 | v2 的 `library.html`、`quiz.html`、`wrongbook.html`、`review.html` 已随本次发布移除，旧深链返回 404 |
| 回滚 | 可用上一版部署 `dep_6b01b0787c0630e509bf2017` 直接回滚 |

## 9. Git 状态

- 分支 `optimize/pipeline`，HEAD `ace5342`，**全部改动未提交**。
- 本次只新增 `ai-pilot/ui/versions-demo.html`、`ai-pilot/ui/DEMO-STATUS.md`，并修改 `ai-pilot/ui/assistant-demo.html`、`ai-pilot/ui/workbench-demo.html`。
- 原始工作区 `bcd-local-pilot` 未做任何改动；未执行 add/commit/push/merge/deploy。
