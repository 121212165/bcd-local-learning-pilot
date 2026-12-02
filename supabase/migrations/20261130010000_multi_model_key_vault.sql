create table if not exists public.user_api_credentials (
  id uuid primary key,
  owner uuid not null references auth.users(id) on delete cascade,
  legacy_provider text,
  label text not null,
  provider text not null,
  ciphertext text not null,
  iv text not null,
  key_version int not null default 1,
  last4 text not null,
  base_url text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (id, owner),
  unique (owner, legacy_provider)
);

insert into public.user_api_credentials (id, owner, legacy_provider, label, provider, ciphertext, iv, key_version, last4, base_url, created_at, updated_at)
select
  md5(owner::text || ':' || provider)::uuid,
  owner,
  provider,
  'Migrated ' || provider,
  provider,
  ciphertext,
  iv,
  key_version,
  last4,
  base_url,
  created_at,
  updated_at
from public.user_api_keys
on conflict (owner, legacy_provider) do update set
  label = excluded.label,
  provider = excluded.provider,
  ciphertext = excluded.ciphertext,
  iv = excluded.iv,
  key_version = excluded.key_version,
  last4 = excluded.last4,
  base_url = excluded.base_url,
  created_at = excluded.created_at,
  updated_at = excluded.updated_at;

do $$
begin
  if exists (
    select 1
    from public.user_api_credentials as current
    left join public.user_api_keys as old
      on old.owner = current.owner
     and old.provider = current.legacy_provider
    where current.legacy_provider is not null
      and (old.owner is null
        or current.id <> md5(old.owner::text || ':' || old.provider)::uuid)
  ) then
    raise exception 'legacy credential mapping is orphaned or has a non-deterministic ID';
  end if;

  if exists (
    select 1
    from public.user_api_keys as old
    left join public.user_api_credentials as current
      on current.owner = old.owner
     and current.legacy_provider = old.provider
    where current.id is null
       or current.id <> md5(old.owner::text || ':' || old.provider)::uuid
  ) then
    raise exception 'legacy source has no matching deterministic credential mapping';
  end if;
end
$$;

create table if not exists public.user_models (
  id uuid primary key default gen_random_uuid(),
  owner uuid not null references auth.users(id) on delete cascade,
  credential_id uuid not null,
  provider text not null,
  model text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (id, owner),
  foreign key (credential_id, owner) references public.user_api_credentials(id, owner) on delete cascade
);

create table if not exists public.user_model_defaults (
  owner uuid primary key references auth.users(id) on delete cascade,
  model_id uuid not null,
  updated_at timestamptz not null default now(),
  foreign key (model_id, owner) references public.user_models(id, owner) on delete cascade
);

alter table public.user_api_credentials enable row level security;
alter table public.user_models enable row level security;
alter table public.user_model_defaults enable row level security;

revoke all on public.user_api_credentials from anon, authenticated;
revoke all on public.user_models from anon, authenticated;
revoke all on public.user_model_defaults from anon, authenticated;
grant all on public.user_api_credentials to service_role;
grant all on public.user_models to service_role;
grant all on public.user_model_defaults to service_role;
