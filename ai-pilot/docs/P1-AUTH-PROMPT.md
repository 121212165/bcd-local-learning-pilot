# P1 可执行提示词：Supabase 邮箱登录与版本隔离

> 用途：替换 `V6.2-PLAN.md` 第 6 节里旧的 P1 提示词。旧版失败原因与修正见文末「已知陷阱」。
> 仓库：`C:\Users\lenovo\Documents\Trae-CN\temp_20261125_01\bcd-local-pilot-opt`

---

## 复制以下整段给执行代理

你是本仓库的并行开发代理。仓库根目录：
`C:\Users\lenovo\Documents\Trae-CN\temp_20261125_01\bcd-local-pilot-opt`

分支：`feat/v62-p1-auth`（已对齐 P0 合并点 `c0e1aab`）。

### 0. 硬性前置检查（逐条执行，任一失败立即停止并报告，不要猜）

```powershell
git log --oneline -1
# 期望 c0e1aab 或其后代

git branch --show-current
# 期望 feat/v62-p1-auth

Test-Path ai-pilot/ui/assets/nav.js, ai-pilot/ui/assets/workbench.js, ai-pilot/ui/assets/versions.js
# 三项都必须是 True；否则说明分支基线错误

supabase --version
# 期望 2.101.0 左右

supabase status
# 必须是 running；API URL 必须是 http://127.0.0.1:55321
```

基线错误时（缺 P0 文件）：

```powershell
git checkout optimize/pipeline
git checkout -b feat/v62-p1-auth-v2
```

**禁止** `git reset --hard`、`git branch -f`、`supabase db reset`。只能新建分支或普通提交。

### 1. 环境事实（直接使用，不要查询、不要猜）

| 项 | 值 |
| --- | --- |
| 本地 Supabase URL | `http://127.0.0.1:55321` |
| 本地 anon key | `eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZS1kZW1vIiwicm9sZSI6ImFub24iLCJleHAiOjE5ODM4MTI5OTZ9.CRXP1A7WOeoJeXxjNni43kdQwgnWNReilDMblYTn_I0` |
| 云端 URL | `https://jgqvyupnjaktfydwrbwt.supabase.co` |
| 云端 anon key | `eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImpncXZ5dXBuamFrdGZ5ZHdyYnd0Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTU3ODIxMTMsImV4cCI6MjExMTM1ODExM30.XT2OMKCgAzQj8X_fjJaUXrB9m8jWDXpRU8B0lPZN2mc` |
| 本地 auth 配置 | 注册开启、邮箱确认关闭、密码最短 6 位 |
| 地址判定 | hostname 为 `127.0.0.1` 或 `localhost` → 本地；否则云端 |
| 统一访问 | 只用 `http://127.0.0.1:8777`，不要混用 `localhost` |

本地 anon key 若失效：只允许从 `supabase status -o json` 的 `ANON_KEY` 重新读取并替换常量，不改其他逻辑。

### 2. 必须交付的文件

新建：

1. `ai-pilot/ui/assets/auth.js`
2. `ai-pilot/ui/assets/login.js`
3. `ai-pilot/ui/login.html`
4. `ai-pilot/scripts/verify_auth_isolation.py`
5. `ai-pilot/tests/test_auth_contract.py`
6. `supabase/migrations/20261129000000_v62_auth_isolation.sql`

修改：

7. `ai-pilot/ui/assets/nav.js`（挂账户入口）
8. `ai-pilot/ui/assets/shell.css`（账户入口样式）
9. 7 个内容页（`workbench-demo.html`、`library.html`、`quiz.html`、`wrongbook.html`、`review.html`、`search.html`、`versions-demo.html`）：在 `nav.js` 之前加 `<script defer src="assets/auth.js"></script>`
10. `ai-pilot/scripts/learning_server.py`（白名单、CSP）
11. `ai-pilot/tests/test_shell_contract.py`（脚本顺序断言）

### 3. auth.js 规格（按此实现，不要加依赖）

暴露 `window.WB_AUTH`：

```js
{
  config: { url, anonKey, isLocal },
  session(),                 // 读 lwb:auth:v1，返回 {access_token,refresh_token,expires_at,user}|null
  signUp(email,password),    // -> {ok:true, session}|{ok:false, code}
  signIn(email,password),    // -> {ok:true, session}|{ok:false, code}
  signOut(),                 // 先清本地再尽力 POST logout
  authHeader(),              // {apikey, Authorization:'Bearer '+token}
  refreshIfNeeded(),         // 单飞 Promise；成功返回 session，失败清空返回 null
  mountAccount()             // 渲染顶栏账户入口
}
```

端点与请求：

| 操作 | 请求 |
| --- | --- |
| 注册 | `POST {url}/auth/v1/signup`，头 `apikey`、`Content-Type: application/json`，体 `{email,password}` |
| 登录 | `POST {url}/auth/v1/token?grant_type=password`，头同上，体 `{email,password}` |
| 刷新 | `POST {url}/auth/v1/token?grant_type=refresh_token`，头同上，体 `{refresh_token}` |
| 退出 | `POST {url}/auth/v1/logout`，头 `apikey` + `Authorization: Bearer <access_token>` |
| 取用户 | `GET {url}/auth/v1/user`，头同上 |

会话存储：

```js
localStorage['lwb:auth:v1'] = {
  access_token, refresh_token,
  expires_at: Date.now() + expires_in * 1000,
  user: { id, email }
}
```

规则：

- `refreshIfNeeded()`：距过期 <60 秒才刷新；并发调用复用同一个 Promise；刷新失败清空会话。
- 所有请求 10 秒超时；网络错误统一 `code='network_error'`。
- 日志与错误消息不得包含 token、refresh_token 或完整邮箱。
- 错误码映射（取响应里的 `error`、`error_code`、`msg`、`message`）：
  - `invalid_grant` / `invalid login credentials` → `invalid_credentials`
  - `user_already_exists` / `email_exists` → `email_exists`
  - `weak_password` → `weak_password`
  - `email_not_confirmed` → `email_not_confirmed`
  - `over_email_send_rate_limit` / `over_request_rate_limit` → `rate_limited`
- 注册返回体没有 `access_token` 时返回 `{ok:false, code:'email_confirmation_required'}`。

`mountAccount()`：

- 目标容器 `.top-actions`；不存在则直接返回。
- 先移除已有 `[data-account]`。
- 未登录：插入 `<a data-account class="account-link" href="login.html?return=<当前文件名>">登录</a>`，放在 `.avatar` 前。
- 已登录：插入 `<span data-account class="account-email" title="<email>"><email首字母大写></span><button data-account id="logoutBtn" class="account-link">退出</button>`；同时把 `.avatar` 文本改为邮箱首字母。
- 退出点击：`await signOut()` 后 `location.href='login.html'`。
- `return` 只允许 `[A-Za-z0-9._-]+\.html(\?[^#]*)?`，且不能是 `login.html`。

### 4. login.html + login.js 规格

`login.html` 必须复用 `assets/app.css` 与 `assets/shell.css`，脚本顺序：

```html
<script defer src="assets/auth.js"></script>
<script defer src="assets/login.js"></script>
```

必须存在的 id：`authForm`、`email`、`password`、`confirm`、`submitBtn`、`status`、`toggleMode`、`formTitle`、`returnHint`。不得有内联脚本。

`login.js`：

- 登录/注册切换；注册时显示 `confirm`，登录时隐藏。
- 校验：邮箱非空且含 `@`；密码 ≥6；注册两次密码一致。
- 提交时禁用按钮并显示「处理中…」；结束恢复。
- 成功后跳转 `return` 或 `workbench-demo.html`；`email_confirmation_required` 显示「确认邮件已发送，请查收后再登录」。
- 页面加载时若 `WB_AUTH.session()` 有效，直接跳转。
- `status` 使用 `aria-live="polite"`。

### 5. 版本隔离迁移（完整执行）

文件 `supabase/migrations/20261129000000_v62_auth_isolation.sql`：

```sql
alter table public.versions add column if not exists owner uuid default auth.uid();

-- 修复本地曾出现的 permission denied：重新授权
grant select on public.versions to anon, authenticated;
grant insert, update, delete on public.versions to authenticated;
grant usage, select on sequence public.versions_id_seq to authenticated;

drop policy if exists versions_public_read on public.versions;
create policy versions_seed_read on public.versions
  for select using (owner is null);
create policy versions_owner_read on public.versions
  for select to authenticated using (auth.uid() = owner);

drop policy if exists versions_owner_insert on public.versions;
create policy versions_owner_insert on public.versions
  for insert to authenticated with check (auth.uid() = owner);

drop policy if exists versions_owner_update on public.versions;
create policy versions_owner_update on public.versions
  for update to authenticated using (auth.uid() = owner) with check (auth.uid() = owner);

drop policy if exists versions_owner_delete on public.versions;
create policy versions_owner_delete on public.versions
  for delete to authenticated using (auth.uid() = owner);
```

应用：

```powershell
supabase migration up
```

**不要** `supabase db reset`（用户未授权）。若 `migration up` 报历史不一致，停止并报告，不要自行重置。

### 6. 隔离验证脚本（必须新建并跑通）

`ai-pilot/scripts/verify_auth_isolation.py`：

- 参数：`--url`（默认 `http://127.0.0.1:55321`）、`--anon-key`（必填或环境变量 `LWB_SUPABASE_ANON_KEY`）。
- 用 `urllib.request`，只允许本地/云端 http(s)，不要引入第三方库。
- 步骤：
  1. 注册 A、B（邮箱 `a+<时间戳>@example.test`、`b+<时间戳>@example.test`，密码 `test1234`）。
  2. A 插入版本 `{version:'iso-a-<ts>', title:'A', body:'A'}`，B 插入 `iso-b-<ts>`；请求头带 `Prefer: return=representation`。
  3. 匿名 GET `?version=eq.iso-a-<ts>`：必须 0 行。
  4. A GET 自己的：1 行；B GET A 的：0 行。
  5. B PATCH A 的行：返回空数组或 403；B DELETE A 的行：空数组或 403。
  6. 每步打印 `PASS/FAIL`，失败 exit 1。
- 不得使用 service_role。

### 7. 服务端与页面改动

`learning_server.py`：

- `PAGES` 增加 `/login.html`。
- `ASSETS` 增加 `/assets/auth.js`、`/assets/login.js`。
- `CSP` 的 `connect-src` 增加 `http://127.0.0.1:55321`（保留云端域名）。

7 个内容页：`auth.js` 必须在 `nav.js` 之前。`nav.js` 的 `mount()` 末尾调用：

```js
if (window.WB_AUTH && window.WB_AUTH.mountAccount) window.WB_AUTH.mountAccount();
```

`shell.css` 增加：

```css
.account-link{font-size:12px;color:var(--green);border:1px solid var(--line);border-radius:8px;padding:6px 10px;background:var(--surface);cursor:pointer}
.account-link:hover{text-decoration:none;border-color:var(--side-active-line)}
.account-email{font-size:11px;color:var(--muted);max-width:120px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
```

### 8. 契约测试

`tests/test_auth_contract.py` 至少断言：

- `auth.js` 含 `/auth/v1/signup`、`grant_type=password`、`grant_type=refresh_token`、`/auth/v1/logout`、`/auth/v1/user`、`lwb:auth:v1`、两个 anon key、单飞刷新（`refreshPromise`）。
- `login.html` 含 `authForm`/`email`/`password`/`confirm`/`submitBtn`/`status`，且无内联脚本。
- `nav.js` 含 `mountAccount`。
- 迁移 SQL 含 4 条策略名与 3 条 grant。
- 前端所有 `ai-pilot/ui` 文件不含 `service_role`。
- `test_shell_contract.py` 断言 `auth.js` 在 `nav.js` 之前。

### 9. 验收命令（按序执行，全绿才算完成）

```powershell
supabase migration up
# 期望无错误

$key='<本地 anon key>'
$r=Invoke-WebRequest -Uri 'http://127.0.0.1:55321/rest/v1/versions?select=version&limit=1' -Headers @{apikey=$key} -SkipHttpErrorCheck
$r.StatusCode
# 期望 200；若 401 说明 grant 未生效，先查迁移是否真正执行

python -B ai-pilot/scripts/verify_auth_isolation.py --url http://127.0.0.1:55321 --anon-key $key
# 期望全部 PASS

python -B -m unittest discover -s ai-pilot/tests -t ai-pilot/tests
# 期望 87 + 新增 全绿

python -B ai-pilot/scripts/learning_server.py ai-pilot/learning.db 8777
```

浏览器（只用 `http://127.0.0.1:8777`）：

1. 打开 `login.html`，注册 A → 跳工作台 → 顶栏显示邮箱首字母与「退出」→ 刷新仍登录。
2. 退出 → 重新登录 A → 成功；错误密码显示「邮箱或密码不正确」。
3. 注册 B → 版本页看不到 A 的私有版本；A 重新登录仍能看到自己的。
4. 控制台无错误。

### 10. 禁止事项

- 禁止 `service_role` 出现在任何前端文件。
- 禁止把 token 写进 URL、日志或错误提示。
- 禁止 `supabase db reset`、`git reset --hard`、`git branch -f`。
- 禁止引入 CDN 的 supabase-js 或任何新依赖。
- 禁止修改 P0 之外的文件（除上面列出的）。
- 禁止部署、禁止 push、禁止改云端数据库。

### 11. 提交

```powershell
git add -A
git commit -m "feat(auth): Supabase 邮箱登录、会话与版本隔离"
```

完成后只报告：改了哪些文件、测试数量、隔离脚本结果、浏览器验收结果、仍未做的事。

---

## 已知陷阱（本次实际踩到）

1. **分支基线错误**：`feat/v62-p1-*` 最初指向 `221b0be`（P0 之前），导致 `assets/nav.js` 等文件不存在。现已快进到 `c0e1aab`；提示词第 0 步必须先检查。
2. **本地 anon 读 versions 返回 401**：实测 `{"code":"42501","message":"permission denied for table versions"}`，即使迁移历史显示已应用。修正迁移里重新 `grant select`，并把「匿名 GET = 200」列为验收项；不要用 `db reset`。
3. **注册是否直接返回 session** 取决于本地 `enable_confirmations=false`；云端可能返回「需确认邮件」，必须单独处理，不能假设一定有 session。
4. **Auth 请求头**：GoTrue 只要求 `apikey`；数据 REST 才需要 `Authorization: Bearer <user token>`。两者不要混。
5. **刷新并发**：多个 401 同时触发会重复刷新并互相作废；必须单飞。
6. **地址一致性**：只用 `127.0.0.1`，不要 `localhost` 与 `127.0.0.1` 混用，避免 CORS 与 return 跳转不一致。
