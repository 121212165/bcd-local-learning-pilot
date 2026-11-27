# 学习工作台 v4 实施计划：接后端、接模型、再上线

> **执行方式：** 按任务顺序逐条执行，每个任务先写失败测试再写实现（TDD）。任务前标 `[需授权]` 的必须先拿到用户确认。

**目标：** 把已经上线的 v3 静态 DEMO 从"只能看"推进到"后端可持久化、可对单一供应商做一次受控真实调用"。

**架构：** 保持合成模式为默认。静态页与后端解耦：页面检测到 `/api` 可用就走服务端，不可用回落 `localStorage`。供应商能力由目录中的 `status` 决定，`api_verified` 之外的任何值都不能触发网络调用。

**技术栈：** Python 3.12 标准库（`http.server`、`sqlite3`、`urllib`）、原生 HTML/CSS/JS 单文件页面、`unittest`。

**基线（2026-11-27 实测）：** `ai-pilot/tests` 43 项、根目录 `tests` 46 项，共 89 项通过。线上站点 `37l3kc09v678f6hb5gz.traesite.cn` 为 v3（`dep_6b09916fe32f505e5c881d6a`），可回滚到 `dep_6b01b0787c0630e509bf2017`。

**测试命令（所有任务通用，在仓库根目录执行）：**

```powershell
python -B -m unittest discover -s ai-pilot/tests -t ai-pilot/tests
```

---

## 文件结构

| 文件 | 职责 |
| --- | --- |
| `ai-pilot/ui/index.html` | 站点入口。v4 起改为指向 `workbench-demo.html`，不再维护第二份实现 |
| `ai-pilot/ui/workbench-demo.html` | 工作台首页；导航目标、`learning-workbench-items` 读写 |
| `ai-pilot/ui/assistant-demo.html` | 学习助手工作区；聊天提交、候选生成 |
| `ai-pilot/ui/versions-demo.html` | 版本管理；版本列表、加入工作台 |
| `ai-pilot/scripts/learning_server.py` | HTTP 路由、Host/Origin/CSRF 校验 |
| `ai-pilot/scripts/learning_workflow.py` | `preview` / `confirm` / 供应商放行策略 |
| `ai-pilot/scripts/learning_store.py` | SQLite 读写：会话、节点、事件、版本 |
| `ai-pilot/scripts/provider_catalog.py` | 供应商目录与 `status` 状态机 |
| `ai-pilot/scripts/ai_adapter.py` | OpenAI Responses 契约；只在 `confirm` 后发请求 |
| `ai-pilot/tests/test_learning_server.py` | 路由与鉴权测试 |
| `ai-pilot/tests/test_learning_workflow.py` | 供应商放行与状态流转测试 |
| `ai-pilot/tests/test_learning_store.py` | 持久化测试 |
| `ai-pilot/tests/test_ui_contract.py` | 新增：静态页链接与后端回落约定测试 |

---

## 阶段 A：收口 v3 遗留缺陷（不需要新授权）

### Task A1: 入口页去重

**Files:**
- Modify: `ai-pilot/ui/index.html`
- Test: `ai-pilot/tests/test_ui_contract.py`

- [ ] **Step 1: 写失败测试**

```python
# ai-pilot/tests/test_ui_contract.py
import unittest
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "ui"


class UiContractTests(unittest.TestCase):
    def test_index_is_single_entry_redirect(self):
        html = (UI / "index.html").read_text(encoding="utf-8")
        self.assertIn("workbench-demo.html", html)
        self.assertNotIn("/api/", html)  # 入口页不再内嵌旧合成工作台实现
```

- [ ] **Step 2: 运行确认失败**

```powershell
python -B -m unittest ai-pilot.tests.test_ui_contract -v
```

Expected: FAIL，因为当前 `index.html` 仍是旧合成工作台（含 `/api/`）。

- [ ] **Step 3: 最小实现**

把 `ai-pilot/ui/index.html` 改为同源跳转，内容仅保留：

```html
<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>学习工作台</title>
<meta http-equiv="refresh" content="0;url=workbench-demo.html">
</head><body><a href="workbench-demo.html">进入学习工作台</a></body></html>
```

- [ ] **Step 4: 运行确认通过**

```powershell
python -B -m unittest ai-pilot.tests.test_ui_contract -v
```

Expected: PASS。

### Task A2: 侧栏导航不再指向不存在的功能

**Files:**
- Modify: `ai-pilot/ui/workbench-demo.html`
- Test: `ai-pilot/tests/test_ui_contract.py`

- [ ] **Step 1: 写失败测试**

```python
import re
from html.parser import HTMLParser


class _Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.hrefs = set(), []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("href", "").startswith("#"):
            self.hrefs.append(a["href"][1:])


def _parse(name):
    p = _Anchors()
    p.feed((UI / name).read_text(encoding="utf-8"))
    return p


class NavTargetTests(unittest.TestCase):
    def test_every_anchor_resolves(self):
        for page in ("workbench-demo.html", "assistant-demo.html", "versions-demo.html"):
            with self.subTest(page=page):
                p = _parse(page)
                missing = [h for h in p.hrefs if h and h not in p.ids]
                self.assertEqual([], missing)
```

- [ ] **Step 2: 运行确认失败**

Expected: FAIL（`workbench-demo.html` 侧栏 5 项中「自测」「错题本」「复习单」指向 `#subjects`/`#recent`，与标签不符；用下面的断言补一条）

```python
    def test_sidebar_marks_unimplemented_items(self):
        html = (UI / "workbench-demo.html").read_text(encoding="utf-8")
        nav = re.search(r"<nav[^>]*>(.*?)</nav>", html, re.S).group(1)
        for label in ("自测", "错题本", "复习单"):
            self.assertRegex(nav, rf'[^>]*data-unimplemented[^>]*>\s*[^<]*{label}')
```

- [ ] **Step 3: 最小实现**

侧栏保留「今日」「课程与资料」「最近打开」三个真实区块的锚点；「自测」「错题本」「复习单」改为 `<a href="#recent" data-unimplemented="1" title="本 DEMO 未实现">`，样式加 `.nav-disabled{opacity:.55}`。

- [ ] **Step 4: 运行确认通过**

Expected: 新增 2 个测试通过，原有 43 项不回归。

---

## 阶段 B：接后端（本地跑通，不改部署）

### Task B1: 目录状态机 + 工作流放行

**Files:**
- Modify: `ai-pilot/scripts/learning_workflow.py:75-92`
- Modify: `ai-pilot/scripts/provider_catalog.py`
- Test: `ai-pilot/tests/test_learning_workflow.py`

- [ ] **Step 1: 写失败测试**

```python
def test_preview_rejects_unverified_provider(self):
    wf = self.workflow()
    with self.assertRaises(ValueError) as ctx:
        wf.preview(self.sample, "整理药物代谢", provider="deepseek")
    self.assertEqual("provider_not_allowed", str(ctx.exception))


def test_preview_allows_verified_provider(self):
    wf = self.workflow()
    out = wf.preview(self.sample, "整理药物代谢", provider="synthetic")
    self.assertEqual("synthetic", out["provider"])
```

- [ ] **Step 2: 运行确认失败**

Expected: 第二个断言通过、第一个用例证明现状；再补 `provider_catalog` 断言：

```python
def test_catalog_has_no_callable_provider_by_default(self):
    data = list_providers()
    self.assertTrue(all(not p["callable"] for p in data["providers"]))
    self.assertTrue(all(p["status"] == "unverified" for p in data["providers"]))
```

- [ ] **Step 3: 最小实现**

`learning_workflow.preview` 改为查询目录：

```python
def _provider_state(provider: str) -> str:
    if provider == "synthetic":
        return "synthetic"
    for item in list_providers()["providers"]:
        if item["id"] == provider:
            return item["status"]
    return "unknown"


# preview 内
state = _provider_state(provider)
if state != "synthetic":
    raise ValueError("provider_not_allowed")
```

`provider_catalog` 增加 `set_status(provider_id, status)` 与合法状态集合 `{"api_verified","cli_only","oauth_only","unverified","unsupported"}`，写入后 `callable = status == "api_verified"`。

- [ ] **Step 4: 运行确认通过**

Expected: 新增 3 项通过，目录仍无 `callable` 条目。

### Task B2: 版本持久化接口

**Files:**
- Modify: `ai-pilot/scripts/learning_store.py`
- Modify: `ai-pilot/scripts/learning_server.py:63-102`
- Test: `ai-pilot/tests/test_learning_server.py`

- [ ] **Step 1: 写失败测试**

```python
def test_versions_roundtrip(self):
    srv = self.server()
    created = self.post(srv, "/api/versions", {"version": "v1", "title": "药物代谢", "body": "示例正文"})
    self.assertEqual(201, created["status"])
    listed = self.get(srv, "/api/versions")
    self.assertEqual(200, listed["status"])
    self.assertEqual("药物代谢", listed["body"]["items"][0]["title"])
```

- [ ] **Step 2: 运行确认失败**

Expected: FAIL，`/api/versions` 不存在（404）。

- [ ] **Step 3: 最小实现**

`LearningStore` 增加表与方法：

```python
self._db.execute("CREATE TABLE IF NOT EXISTS versions ("
                 "id INTEGER PRIMARY KEY AUTOINCREMENT, version TEXT NOT NULL,"
                 "title TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL)")
```

`learning_server` 增加 `GET /api/versions` 与 `POST /api/versions`，写入前校验字段集合 `{"version","title","body"}`，超集或缺失返回 400。

- [ ] **Step 4: 运行确认通过**

Expected: 新增 1 项通过；`test_learning_server.py` 原有的 Host/Origin 拒绝用例仍通过。

### Task B3: 页面后端探测与回落

**Files:**
- Modify: `ai-pilot/ui/workbench-demo.html`、`assistant-demo.html`、`versions-demo.html`
- Test: `ai-pilot/tests/test_ui_contract.py`

- [ ] **Step 1: 写失败测试**

```python
    def test_pages_support_backend_with_local_fallback(self):
        for page in ("workbench-demo.html", "versions-demo.html"):
            with self.subTest(page=page):
                html = (UI / page).read_text(encoding="utf-8")
                self.assertIn("/api/versions", html)
                self.assertIn("localStorage", html)  # 无后端时必须仍可用
```

- [ ] **Step 2: 运行确认失败**

Expected: FAIL，两页当前既无 `/api/versions` 也无并发回落分支。

- [ ] **Step 3: 最小实现**

每页增加统一的小函数：

```js
async function loadVersions(){
  try{
    const r = await fetch('/api/versions', {headers:{'Accept':'application/json'}});
    if(!r.ok) throw new Error('api');
    return (await r.json()).items;
  }catch(e){
    return JSON.parse(localStorage.getItem('learning-workbench-items') || '[]');
  }
}
```

读取处全部改调 `loadVersions()`，写入处先 `POST /api/versions`，失败再写 `localStorage`。

- [ ] **Step 4: 运行确认通过并人工验证**

```powershell
python -B -m unittest ai-pilot.tests.test_ui_contract -v
```

Expected: PASS。再用 `python -B ai-pilot/scripts/learning_server.py 8770` 起服务，确认有后端时走接口、停掉服务后页面仍可操作。

---

## 阶段 C：接模型（`[需授权]`）

> 开工前必须确认：供应商与型号、输入数据是否含个人信息、预算上限与批次规模、密钥存放方式、结果保存路径。

**已确认（2026-11-27）：** 首发供应商 `deepseek`，型号 `deepseek-flash`。
官方文档：`https://api-docs.deepseek.com/zh-cn/`，base_url `https://api.deepseek.com`。
注意：DeepSeek 官方快速开始给的是 **Chat Completions**（`/chat/completions`），而 `ai_adapter.py` 当前固定请求 `/responses`。C2 必须补协议切换，或先确认 DeepSeek 是否提供 Responses 端点，否则 C3 烟测会直接 404。

### Task C1: 单家供应商转为 `api_verified`

**Files:**
- Modify: `ai-pilot/scripts/provider_catalog.py`
- Test: `ai-pilot/tests/test_learning_workflow.py`

- [ ] **Step 1: 写失败测试**（只允许一家可调用）

```python
def test_only_one_certified_provider_is_callable(self):
    callable_ids = [p["id"] for p in list_providers()["providers"] if p["callable"]]
    self.assertEqual(["deepseek"], callable_ids)
```

- [ ] **Step 2: 运行确认失败**：Expected FAIL，当前 `callable_ids == []`。

- [ ] **Step 3: 实现**：对该条目写 `status="api_verified"`，并在 `notes` 记录官方文档链接与验证日期；其余 18 家保持原状态。

- [ ] **Step 4: 运行确认通过**。

### Task C2: 适配器接入工作流

**Files:**
- Modify: `ai-pilot/scripts/learning_workflow.py`
- Test: `ai-pilot/tests/test_learning_workflow.py`

- [ ] **Step 1: 写失败测试**：`confirm` 传入 `api_verified` 供应商时，必须先生成确认令牌，未确认时不发请求。

```python
def test_confirm_requires_token_before_provider_call(self):
    wf = self.workflow(transport=FakeTransport([]))
    with self.assertRaises(ValueError):
        wf.confirm(self.session, approval="wrong-token")
    self.assertEqual([], wf.transport.calls)
```

- [ ] **Step 2: 运行确认失败**。

- [ ] **Step 3: 实现**：`confirm` 内部调用 `ai_adapter.execute_run(..., confirm_token=approval)`，结果写 `needs_human_review`，任何异常都落 `failed` 且不重试。

- [ ] **Step 4: 运行确认通过**（全部走 `FakeTransport`，不联网）。

### Task C3: 一次受控烟测（人工执行）

**授权记录（2026-11-27）：** 预算上限 100,000 token（总量）；测试材料 `https://www.biji.com/note/share_note/v7pxBPmzdlajo`（药理学课程笔记，作用于血液及造血器官的药物，无患者个人信息）；密钥只允许通过环境变量 `DEEPSEEK_API_KEY` 注入，禁止写入仓库任何文件或聊天记录。

- [ ] 用非敏感合成数据、1 家供应商、1 次请求。
- [ ] 记录：请求体、令牌、响应码、耗时、token 用量、输出校验结果。
- [ ] 日志与 `learning.db` 中不得出现密钥。
- [ ] 输出必须停在 `needs_human_review`，不得自动发布。

---

## 阶段 D：上线（`[需授权]`）

### Task D1: 后端可达性改造

状态：**进行中**（2026-11-28 决策改为静态页直连 Supabase 云，不重写 Node 后端）。

四项要求对应落地方式：
1. 可达性：不再需要绑定地址，改为浏览器直连 Supabase REST
2. 鉴权：Supabase Auth 邮箱登录（云端需配 SMTP）
3. 存储：Supabase 云项目，`versions` 表 + RLS（登录用户可读写自己的行）
4. HTTPS：Supabase 与静态站均为 https

阻塞项：云项目需要 `supabase login` 与 `supabase link`，必须由账号持有人完成；anon key 会随页面对外公开，这是 Supabase 既定设计。

### Task D2: 静态站同步 v4

`deployments create --site-id 37l3kc09v678f6hb5gz --type static-web`，发布 `index.html`（跳转页）、`workbench-demo.html`、`assistant-demo.html`、`versions-demo.html`。

### Task D3: 参赛帖同步（人工）

正文改为 v3/v4 三页描述；替换为当前截图；删除或改写已失效的 4 个旧入口链接。

---

## 未决决策（阻塞 C1 与 D1）

1. ~~首发供应商与型号~~ 已定：`deepseek` / `deepseek-flash`。
2. ~~学习材料是否含个人信息或患者数据~~ 已定：课程笔记，无个人信息。
3. ~~预算上限~~ 已定：100,000 token 总量。
4. ~~密钥存放~~ 已定：环境变量 `DEEPSEEK_API_KEY`，禁止入库、禁止贴到聊天。
5. ~~后端托管方式与域名、认证方式、可见范围~~ 已定（2026-11-28）：**静态页直连 Supabase 云**，不重写 Node 后端；鉴权用 **Supabase 邮箱登录**；版本数据存 **Supabase 云托管**；站点 **所有人可见**。

## 明确不做

- 不复刻 CC Switch 的本地 CLI 配置改写、桌面 OAuth、本地路由。
- 不为未验证供应商开放调用入口。
- 不自动发布生成内容，人工复核闸门保留。
