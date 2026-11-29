-- V6.3 加固：种子版本与用户版本显式分离，模型调用配额按账号 + IP
--
-- 背景：service_role 写入时列的 default auth.uid() 为 NULL，旧策略
-- versions_seed_read using (owner is null) 会把本机写入的内容暴露给匿名用户。
-- 这里改为独立的 is_seed 标志，不再依赖 owner 是否为空。

alter table public.versions add column if not exists is_seed boolean not null default false;
update public.versions set is_seed = true where owner is null and is_seed = false;

drop policy if exists versions_seed_read on public.versions;
create policy versions_seed_read on public.versions
  for select using (is_seed = true);

-- 模型调用审计增加来源 IP，用于“账号 + IP”双维度配额
alter table public.model_calls add column if not exists client_ip text;
create index if not exists model_calls_ip_created_idx on public.model_calls (client_ip, created_at desc);
create index if not exists model_calls_created_idx on public.model_calls (created_at);

-- 原子配额：单事务内加咨询锁后计数并预留，避免并发边界抖动；同时清理 24h 前的行。
create or replace function public.reserve_model_call(
  p_owner uuid,
  p_client_ip text,
  p_provider text,
  p_model text,
  p_prompt_chars int
) returns bigint
language plpgsql
security definer
set search_path = public
as $$
declare
  v_id bigint;
  v_owner_count int;
  v_ip_count int;
begin
  perform pg_advisory_xact_lock(
    hashtextextended(p_owner::text || ':' || coalesce(p_client_ip, ''), 0));
  delete from public.model_calls where created_at < now() - interval '24 hours';
  select count(*) into v_owner_count from public.model_calls
    where owner = p_owner and created_at >= now() - interval '1 hour';
  select count(*) into v_ip_count from public.model_calls
    where p_client_ip is not null and client_ip = p_client_ip
      and created_at >= now() - interval '1 hour';
  if v_owner_count >= 20 or v_ip_count >= 60 then
    return null;
  end if;
  insert into public.model_calls
    (owner, client_ip, provider, model, ok, status_code, latency_ms, prompt_chars, response_chars)
  values
    (p_owner, p_client_ip, p_provider, p_model, false, 102, 0, p_prompt_chars, null)
  returning id into v_id;
  return v_id;
end;
$$;

revoke all on function public.reserve_model_call(uuid, text, text, text, int) from public;
revoke all on function public.reserve_model_call(uuid, text, text, text, int) from anon, authenticated;
grant execute on function public.reserve_model_call(uuid, text, text, text, int) to service_role;

-- 仅保留最近 24 小时的调用行，避免表无限增长；由服务端周期执行（可选）
-- delete from public.model_calls where created_at < now() - interval '24 hours';
