-- Optional Supabase persistence for the private, multi-user product.
-- The public GitHub Pages app reads the generated static catalogue instead.
create table public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  display_name text,
  created_at timestamptz not null default now()
);

create table public.jurisdictions (
  id uuid primary key default gen_random_uuid(),
  name text not null unique,
  country_code text not null unique,
  active boolean not null default true,
  created_at timestamptz not null default now()
);

create table public.sources (
  id uuid primary key default gen_random_uuid(),
  name text not null unique,
  url text not null check (url ~ '^https://'),
  jurisdiction_id uuid references public.jurisdictions(id),
  active boolean not null default true,
  last_checked_at timestamptz,
  created_at timestamptz not null default now()
);

create table public.sectors (
  id uuid primary key default gen_random_uuid(),
  name text not null unique,
  created_at timestamptz not null default now()
);

create table public.companies (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  name text not null,
  sector_id uuid references public.sectors(id),
  jurisdiction_id uuid references public.jurisdictions(id),
  created_at timestamptz not null default now()
);

create table public.legal_updates (
  id uuid primary key default gen_random_uuid(),
  external_id text not null unique,
  title text not null,
  summary text not null,
  content text not null default '',
  update_type text not null default 'otro',
  status text not null default 'publicado',
  jurisdiction_id uuid not null references public.jurisdictions(id),
  source_id uuid not null references public.sources(id),
  source_url text not null check (source_url ~ '^https://'),
  publication_date date not null,
  ai_analysis jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table public.impact_assessments (
  id uuid primary key default gen_random_uuid(),
  legal_update_id uuid not null references public.legal_updates(id) on delete cascade,
  owner_id uuid references auth.users(id) on delete cascade,
  department text not null default 'No disponible',
  sector text not null default 'No disponible',
  impact_level text not null default 'por_determinar',
  explanation text not null,
  recommended_action text not null,
  created_at timestamptz not null default now()
);

create table public.alerts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  legal_update_id uuid not null references public.legal_updates(id) on delete cascade,
  read_at timestamptz,
  created_at timestamptz not null default now(),
  unique (user_id, legal_update_id)
);

create table public.favorites (
  user_id uuid not null references auth.users(id) on delete cascade,
  legal_update_id uuid not null references public.legal_updates(id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (user_id, legal_update_id)
);

create table public.legal_update_changes (
  id uuid primary key default gen_random_uuid(),
  legal_update_id uuid not null references public.legal_updates(id) on delete cascade,
  detected_at timestamptz not null default now(),
  previous_data jsonb not null,
  current_data jsonb not null
);

create table public.subscriptions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  status text not null default 'pending' check (status in ('pending', 'active', 'cancelled', 'expired')),
  plan text not null,
  provider_reference text,
  created_at timestamptz not null default now(),
  unique (user_id, provider_reference)
);

create table public.ingestion_runs (
  id uuid primary key default gen_random_uuid(),
  source_id uuid not null references public.sources(id),
  started_at timestamptz not null,
  finished_at timestamptz,
  status text not null check (status in ('running', 'success', 'partial', 'error')),
  items_found integer not null default 0 check (items_found >= 0),
  items_created integer not null default 0 check (items_created >= 0),
  error_message text
);

create index legal_updates_publication_date_idx on public.legal_updates (publication_date desc);
create index legal_updates_source_idx on public.legal_updates (source_id, external_id);
create index companies_owner_idx on public.companies (owner_id);
create index alerts_user_idx on public.alerts (user_id, created_at desc);
create index legal_update_changes_update_idx on public.legal_update_changes (legal_update_id, detected_at desc);

alter table public.profiles enable row level security;
alter table public.jurisdictions enable row level security;
alter table public.sources enable row level security;
alter table public.sectors enable row level security;
alter table public.companies enable row level security;
alter table public.legal_updates enable row level security;
alter table public.impact_assessments enable row level security;
alter table public.alerts enable row level security;
alter table public.favorites enable row level security;
alter table public.legal_update_changes enable row level security;
alter table public.subscriptions enable row level security;
alter table public.ingestion_runs enable row level security;

create policy "Active jurisdictions are public" on public.jurisdictions
  for select using (active);
create policy "Active sources are public" on public.sources
  for select using (active);
create policy "Sectors are public" on public.sectors
  for select using (true);
create policy "Official publications are public" on public.legal_updates
  for select using (true);
create policy "Users read own profile" on public.profiles
  for select to authenticated using (auth.uid() = id);
create policy "Users create own profile" on public.profiles
  for insert to authenticated with check (auth.uid() = id);
create policy "Users update own profile" on public.profiles
  for update to authenticated using (auth.uid() = id) with check (auth.uid() = id);
create policy "Users manage own companies" on public.companies
  for all to authenticated using (auth.uid() = owner_id) with check (auth.uid() = owner_id);
create policy "Users read own alerts" on public.alerts
  for select to authenticated using (auth.uid() = user_id);
create policy "Users update own alerts" on public.alerts
  for update to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "Users manage own favorites" on public.favorites
  for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "Users read own subscriptions" on public.subscriptions
  for select to authenticated using (auth.uid() = user_id);
create policy "Users read own impact assessments" on public.impact_assessments
  for select to authenticated using (auth.uid() = owner_id);
create policy "Users read change history" on public.legal_update_changes
  for select to authenticated using (true);

insert into public.jurisdictions (name, country_code)
values ('España', 'ES'), ('Unión Europea', 'EU')
on conflict (country_code) do update set name = excluded.name, active = true;

insert into public.sources (name, url, jurisdiction_id)
select 'Boletín Oficial del Estado', 'https://www.boe.es/datosabiertos/', id
from public.jurisdictions where country_code = 'ES'
on conflict (name) do update set url = excluded.url, jurisdiction_id = excluded.jurisdiction_id, active = true;

insert into public.sources (name, url, jurisdiction_id)
select 'EUR-Lex / CELLAR', 'https://eur-lex.europa.eu/', id
from public.jurisdictions where country_code = 'EU'
on conflict (name) do update set url = excluded.url, jurisdiction_id = excluded.jurisdiction_id, active = true;
