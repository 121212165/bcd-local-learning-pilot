-- 用户学习状态与版本、审核状态均按 owner 隔离
create table if not exists public.learning_answers (
  owner uuid not null default auth.uid() references auth.users(id) on delete cascade,
  qid text not null,
  chosen integer not null,
  correct boolean not null,
  subject text not null,
  answered_at timestamptz not null default now(),
  primary key (owner, qid)
);

create table if not exists public.learning_masters (
  owner uuid not null default auth.uid() references auth.users(id) on delete cascade,
  qid text not null,
  mastered_at timestamptz not null default now(),
  primary key (owner, qid)
);

create table if not exists public.learning_reviews (
  owner uuid not null default auth.uid() references auth.users(id) on delete cascade,
  version_id text not null,
  reviewed_at timestamptz not null default now(),
  primary key (owner, version_id)
);

create table if not exists public.learning_versions (
  owner uuid not null default auth.uid() references auth.users(id) on delete cascade,
  version_id text not null,
  title text not null,
  added_at timestamptz not null default now(),
  primary key (owner, version_id)
);

alter table public.learning_answers enable row level security;
alter table public.learning_masters enable row level security;
alter table public.learning_reviews enable row level security;
alter table public.learning_versions enable row level security;

grant select, insert, update, delete on public.learning_answers to authenticated;
grant select, insert, update, delete on public.learning_masters to authenticated;
grant select, insert, update, delete on public.learning_reviews to authenticated;
grant select, insert, update, delete on public.learning_versions to authenticated;

drop policy if exists learning_answers_owner_all on public.learning_answers;
create policy learning_answers_owner_all on public.learning_answers for all to authenticated using (auth.uid() = owner) with check (auth.uid() = owner);
drop policy if exists learning_masters_owner_all on public.learning_masters;
create policy learning_masters_owner_all on public.learning_masters for all to authenticated using (auth.uid() = owner) with check (auth.uid() = owner);
drop policy if exists learning_reviews_owner_all on public.learning_reviews;
create policy learning_reviews_owner_all on public.learning_reviews for all to authenticated using (auth.uid() = owner) with check (auth.uid() = owner);
drop policy if exists learning_versions_owner_all on public.learning_versions;
create policy learning_versions_owner_all on public.learning_versions for all to authenticated using (auth.uid() = owner) with check (auth.uid() = owner);
