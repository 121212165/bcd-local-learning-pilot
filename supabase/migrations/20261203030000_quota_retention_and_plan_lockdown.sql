-- T10 审查修复：套餐写入锁定、插件令牌列级授权、月度配额保留期
--
-- 背景：
--   * user_plans 之前允许 authenticated 插入/更新，用户可自行把套餐改为无限额度；
--   * plugin_tokens 之前整表授予 select/insert/update，用户可读取他人（或本人）token_hash；
--   * reserve_model_call 每次调用清理 24 小时前的行，导致月度配额实际只统计最近 24 小时。

-- 1) 套餐：authenticated 只读，写入仅由 service_role 完成
revoke insert, update on public.user_plans from authenticated;
grant select on public.user_plans to authenticated;
drop policy if exists user_plans_owner_insert on public.user_plans;
drop policy if exists user_plans_owner_update on public.user_plans;

drop policy if exists user_plans_owner_read on public.user_plans;
create policy user_plans_owner_read on public.user_plans
  for select to authenticated using (auth.uid() = owner);

-- 2) 插件令牌：按列授权，禁止 authenticated 读取 token_hash
revoke all on public.plugin_tokens from authenticated;
grant select (id, owner, name, last_used_at, created_at, revoked_at) on public.plugin_tokens to authenticated;
grant insert (owner, name, token_hash, scopes) on public.plugin_tokens to authenticated;
grant update (name, revoked_at) on public.plugin_tokens to authenticated;
grant all on public.plugin_tokens to service_role;

-- 3) 配额：保留 40 天调用记录，使月度计数覆盖完整自然月
--    除清理阈值外，签名、限流（20/60 次每小时）与 insert 逻辑保持与 V6.3 一致。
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
  delete from public.model_calls where created_at < now() - interval '40 days';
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
