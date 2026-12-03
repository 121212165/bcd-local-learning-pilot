-- 本月模型调用用量：供设置页读取（service definer，仅 authenticated 可执行）

create index if not exists model_calls_owner_created_idx on public.model_calls (owner, created_at);

create or replace function public.model_call_usage()
returns jsonb
language sql
security definer
set search_path = public
as $$
  select jsonb_build_object(
    'plan', coalesce((select plan from public.user_plans where owner = auth.uid()), 'free'),
    'quota', coalesce((select monthly_call_quota from public.user_plans where owner = auth.uid()), 1000),
    'used', (select count(*) from public.model_calls where owner = auth.uid() and created_at >= date_trunc('month', now())),
    'period_start', date_trunc('month', now())::date
  );
$$;
revoke all on function public.model_call_usage() from public;
revoke all on function public.model_call_usage() from anon;
grant execute on function public.model_call_usage() to authenticated;
