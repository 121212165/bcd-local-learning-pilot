-- TRAE 原生插件数据地基：插件令牌、一次性登录票据、套餐配额
--
-- 安全约定：
--   * 令牌与票据仅存哈希，不保存明文；
--   * plugin_tokens 禁止物理删除，撤销只写 revoked_at；
--   * plugin_login_tickets 由服务端校验与核销，authenticated 只能插入自己的票据。

create table if not exists public.plugin_tokens (
  id uuid primary key default gen_random_uuid(),
  owner uuid not null references auth.users(id) on delete cascade,
  name text not null default 'TRAE 插件',
  token_hash text not null unique,
  scopes text[] not null default '{mcp}',
  last_used_at timestamptz,
  created_at timestamptz not null default now(),
  revoked_at timestamptz
);

create table if not exists public.plugin_login_tickets (
  id uuid primary key default gen_random_uuid(),
  owner uuid not null references auth.users(id) on delete cascade,
  ticket_hash text not null unique,
  expires_at timestamptz not null,
  used_at timestamptz,
  created_at timestamptz not null default now()
);

create table if not exists public.user_plans (
  owner uuid primary key references auth.users(id) on delete cascade,
  plan text not null default 'free',
  monthly_call_quota integer not null default 1000,
  period_start date not null default date_trunc('month', now())::date,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.plugin_tokens enable row level security;
alter table public.plugin_login_tickets enable row level security;
alter table public.user_plans enable row level security;

-- 插件令牌：本人可读、可建、可改（撤销），但不可删除
revoke all on public.plugin_tokens from anon, authenticated;
grant select, insert, update on public.plugin_tokens to authenticated;
grant all on public.plugin_tokens to service_role;

drop policy if exists plugin_tokens_owner_read on public.plugin_tokens;
create policy plugin_tokens_owner_read on public.plugin_tokens for select to authenticated using (auth.uid() = owner);
drop policy if exists plugin_tokens_owner_insert on public.plugin_tokens;
create policy plugin_tokens_owner_insert on public.plugin_tokens for insert to authenticated with check (auth.uid() = owner);
drop policy if exists plugin_tokens_owner_update on public.plugin_tokens;
create policy plugin_tokens_owner_update on public.plugin_tokens for update to authenticated using (auth.uid() = owner) with check (auth.uid() = owner);

-- 一次性登录票据：authenticated 只允许插入；查询、核销、清理由 service_role 完成
revoke all on public.plugin_login_tickets from anon, authenticated;
grant insert on public.plugin_login_tickets to authenticated;
grant all on public.plugin_login_tickets to service_role;

drop policy if exists plugin_login_tickets_owner_insert on public.plugin_login_tickets;
create policy plugin_login_tickets_owner_insert on public.plugin_login_tickets for insert to authenticated with check (auth.uid() = owner);

-- 套餐配额：本人可读、可建、可改
revoke all on public.user_plans from anon, authenticated;
grant select, insert, update on public.user_plans to authenticated;
grant all on public.user_plans to service_role;

drop policy if exists user_plans_owner_read on public.user_plans;
create policy user_plans_owner_read on public.user_plans for select to authenticated using (auth.uid() = owner);
drop policy if exists user_plans_owner_insert on public.user_plans;
create policy user_plans_owner_insert on public.user_plans for insert to authenticated with check (auth.uid() = owner);
drop policy if exists user_plans_owner_update on public.user_plans;
create policy user_plans_owner_update on public.user_plans for update to authenticated using (auth.uid() = owner) with check (auth.uid() = owner);
