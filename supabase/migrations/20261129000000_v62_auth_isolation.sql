-- V6.2 版本隔离：匿名仅可读种子数据，登录用户只能读写自己的行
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
