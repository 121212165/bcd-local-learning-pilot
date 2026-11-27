-- 云端策略：静态页直连
-- 未登录只能读（公开站点所有人可见）；登录用户只能写自己的行

alter table public.versions add column if not exists owner uuid default auth.uid();

grant select on public.versions to anon, authenticated;
grant insert on public.versions to authenticated;
grant usage, select on sequence public.versions_id_seq to authenticated;

drop policy if exists versions_public_read on public.versions;
create policy versions_public_read on public.versions
  for select using (true);

drop policy if exists versions_owner_insert on public.versions;
create policy versions_owner_insert on public.versions
  for insert to authenticated with check (auth.uid() = owner);
