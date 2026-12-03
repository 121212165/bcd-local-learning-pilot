# 学习工作台 · 自托管（轻量档）

5 分钟把学习工作台的静态前端跑起来，数据层使用你自己的云 Supabase 项目。
需要 Docker 与 Docker Compose。

## 步骤

1. 复制环境变量模板到仓库根目录：

   ```bash
   cp deploy/self-host/.env.example .env
   ```

2. 编辑 `.env`，填写云 Supabase 项目信息：

   ```
   SUPABASE_URL=https://<你的项目>.supabase.co
   SUPABASE_ANON_KEY=<anon key>
   SUPABASE_SERVICE_ROLE_KEY=<service_role key>
   ```

   `service_role` 仅用于本地脚本与函数，不要写进前端页面。

3. 启动静态站：

   ```bash
   docker compose up -d web
   ```

4. 浏览器访问 <http://localhost:8080>。端口被占用时，在 `.env` 里改
   `WORKBENCH_PORT`，例如 `WORKBENCH_PORT=9090`。

## 常用命令

```bash
docker compose ps          # 查看状态
docker compose logs -f web # 查看日志
docker compose down        # 停止
```

## 说明

- 轻量档只启动 `web`（Nginx 静态站），不启动任何数据库容器。
- 迁移、RLS 策略与 Edge Functions 需要部署到云 Supabase，步骤见
  [docs/self-hosting.md](../../docs/self-hosting.md)。
- 需要完全离线或数据不出本机时，使用完整档（自托管 Supabase 栈）。
