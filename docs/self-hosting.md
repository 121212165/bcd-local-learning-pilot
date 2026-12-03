# 自托管部署指南

学习工作台支持两种开源自托管形态：轻量档与完整档。二者使用同一套前端与
`docker-compose.yml`，通过 Compose profile 切换。

## 两种形态对比

| 维度 | 轻量档 | 完整档 |
| --- | --- | --- |
| 启动命令 | `docker compose up -d web` | `docker compose --profile full up -d` |
| 容器 | `web`（Nginx 静态站） | `web` + `supabase-db` / `supabase-auth` / `supabase-rest` / `supabase-functions` |
| 数据层 | 云 Supabase（托管） | 自托管 Supabase 栈 |
| 数据位置 | 第三方云 | 自己服务器 / 本机 |
| 资源要求 | 1C1G 即可 | 建议 ≥ 4C8G，磁盘 ≥ 40G |
| 适用 | 个人使用、快速试跑 | 内网、数据合规、离线环境 |
| 运维成本 | 低 | 中（备份、升级、证书） |

## 轻量档（推荐起步）

1. 复制模板：`cp deploy/self-host/.env.example .env`。
2. 在 `.env` 填写云 Supabase 的 `SUPABASE_URL`、`SUPABASE_ANON_KEY` 与
   `SUPABASE_SERVICE_ROLE_KEY`。
3. `docker compose up -d web`，访问 `http://localhost:8080`。

详细步骤见 [deploy/self-host/README.md](../deploy/self-host/README.md)。

## 完整档（自托管 Supabase 栈）

### 资源要求

- CPU ≥ 4 核，内存 ≥ 8G（4C8G 起步），否则 Postgres 与 Edge Runtime 容易 OOM。
- 磁盘 ≥ 40G，建议独立数据盘挂载 `supabase-db-data` 卷。
- 生产环境需自备反向代理与 TLS 证书。

### 启动

1. 在 `.env` 中至少设置 `POSTGRES_PASSWORD` 与 `JWT_SECRET`（32 位以上随机串），
   需要 Edge Functions 时再设置 `ANON_KEY` / `SERVICE_ROLE_KEY`。
2. 启动：

   ```bash
   docker compose --profile full up -d
   ```

3. 查看状态与日志：

   ```bash
   docker compose --profile full ps
   docker compose --profile full logs -f supabase-auth
   ```

### 迁移与函数部署

数据库结构通过 `supabase/migrations` 下的 SQL 迁移管理。首次初始化或升级时，
按文件名顺序执行迁移（可使用 Supabase CLI 或 psql）：

```bash
supabase db push --db-url "postgres://postgres:<password>@localhost:5432/postgres"
```

Edge Functions 位于 `supabase/functions`，部署到自托管实例：

```bash
supabase functions deploy --project-ref <self-hosted-ref>
```

也可以直接用容器内已挂载的目录运行。部署后确认 `supabase-functions` 健康：
`docker compose --profile full logs -f supabase-functions`。

### TRAE 插件相关函数

`plugin-auth`、`mcp-gateway`、`model-proxy` 需要关闭平台级 JWT 预校验，
由函数内部自行校验 Supabase JWT、一次性票据或插件令牌：

```bash
supabase functions deploy plugin-auth mcp-gateway model-proxy \
  --no-verify-jwt --project-ref <self-hosted-ref>
```

部署后，前端设置页的「TRAE 插件」卡片即可创建令牌与查看用量。

## 常见问题

**端口 8080 被占用？**
在 `.env` 中改 `WORKBENCH_PORT=9090` 后重启 `web`。

**没有 `.env` 能启动吗？**
可以。Compose 中所有敏感项都写成 `${VAR:-default}`，`docker compose config -q`
可直接通过；但默认值仅供本地体验，不可用于生产。

**完整档启动后 auth 报数据库连接错误？**
确认 `supabase-db` 已通过健康检查，且 `POSTGRES_PASSWORD` 在 db、auth、rest
三者间一致。

**迁移时报缺少 auth 角色 / 函数？**
自托管栈需要先初始化 Supabase 的 `auth` schema 与 `anon` / `authenticated`
角色，再执行业务迁移。

**如何备份？**
定期备份 `supabase-db-data` 卷（`pg_dump`），并把 `.env` 单独安全保管。

## 安全注意

- `service_role` 密钥拥有绕过 RLS 的全部权限，仅服务端使用：只放在 `.env`
  与 Edge Functions 环境变量中，绝不能出现在前端 JS、静态资源或公开仓库。
- `JWT_SECRET` 与 `POSTGRES_PASSWORD` 使用强随机值，定期轮换；`.env` 不入库。
- 完整档不要把 Postgres、REST、Functions 端口直接暴露到公网，统一经反向代理
  并启用 TLS。
- 前端只使用 anon key，配合迁移中的 RLS 策略限制数据访问范围。
- 升级镜像前先备份数据卷，并阅读对应版本的迁移说明。
