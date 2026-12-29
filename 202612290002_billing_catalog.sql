
-- LEXFORUM SaaS Billing Foundation
-- Migration: 202612290002_billing_catalog.sql

-- 1. Commercial plans
create table if not exists public.billing_plans (
  plan_key text primary key,
  name text not null,
  description text not null default '',
  monthly_price_cents integer not null check (monthly_price_cents >= 0),
  annual_price_cents integer,
  currency text not null default 'eur',
  monthly_stripe_price_id text,
  annual_stripe_price_id text,
  max_users integer,
  features jsonb not null default '[]'::jsonb,
  active boolean not null default true,
  sort_order integer not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 2. Additional Bundle Packs
create table if not exists public.billing_bundles (
  bundle_key text primary key,
  name text not null,
  description text not null default '',
  monthly_price_cents integer not null check (monthly_price_cents >= 0),
  annual_price_cents integer,
  currency text not null default 'eur',
  monthly_stripe_price_id text,
  annual_stripe_price_id text,
  features jsonb not null default '[]'::jsonb,
  compatible_plans jsonb not null default '[]'::jsonb,
  active boolean not null default true,
  sort_order integer not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 3. Extend existing subscriptions table
alter table public.subscriptions
  add column if not exists stripe_customer_id text,
  add column if not exists stripe_subscription_id text,
  add column if not exists stripe_price_id text,
  add column if not exists billing_interval text
    check (billing_interval in ('month', 'year')),
  add column if not exists currency text default 'eur',
  add column if not exists current_period_start timestamptz,
  add column if not exists current_period_end timestamptz,
  add column if not exists cancel_at_period_end boolean not null default false,
  add column if not exists updated_at timestamptz not null default now();

create unique index if not exists subscriptions_stripe_id_unique
  on public.subscriptions (stripe_subscription_id)
  where stripe_subscription_id is not null;

create index if not exists subscriptions_customer_idx
  on public.subscriptions (stripe_customer_id);

-- 4. Packs attached to subscriptions
create table if not exists public.subscription_items (
  id uuid primary key default gen_random_uuid(),
  subscription_id uuid not null
    references public.subscriptions(id) on delete cascade,
  item_type text not null check (item_type in ('plan', 'bundle')),
  item_key text not null,
  stripe_subscription_item_id text unique,
  stripe_price_id text,
  quantity integer not null default 1 check (quantity > 0),
  status text not null default 'active'
    check (status in ('active', 'pending', 'cancelled')),
  created_at timestamptz not null default now(),
  unique (subscription_id, item_type, item_key)
);

-- 5. Stripe webhook idempotency
create table if not exists public.stripe_webhook_events (
  event_id text primary key,
  event_type text not null,
  processed_at timestamptz,
  processing_status text not null default 'received'
    check (processing_status in ('received', 'processed', 'failed')),
  error_message text,
  created_at timestamptz not null default now()
);

-- 6. Security
alter table public.billing_plans enable row level security;
alter table public.billing_bundles enable row level security;
alter table public.subscription_items enable row level security;
alter table public.stripe_webhook_events enable row level security;

drop policy if exists "Active billing plans are public"
  on public.billing_plans;

create policy "Active billing plans are public"
  on public.billing_plans
  for select
  to anon, authenticated
  using (active = true);

drop policy if exists "Active billing bundles are public"
  on public.billing_bundles;

create policy "Active billing bundles are public"
  on public.billing_bundles
  for select
  to anon, authenticated
  using (active = true);

drop policy if exists "Users read own subscription items"
  on public.subscription_items;

create policy "Users read own subscription items"
  on public.subscription_items
  for select
  to authenticated
  using (
    exists (
      select 1
      from public.subscriptions s
      where s.id = subscription_items.subscription_id
        and s.user_id = auth.uid()
    )
  );

-- No public policies for stripe_webhook_events.
-- Only trusted server-side code using the service role may manage events.

-- 7. Initial commercial plans
insert into public.billing_plans (
  plan_key, name, description,
  monthly_price_cents, annual_price_cents,
  max_users, sort_order, features
)
values
(
  'startup',
  'Startup',
  'Inteligencia regulatoria para empresas emergentes.',
  49900, 499000, 3, 1,
  '["España","Unión Europea","Vigilancia regulatoria","Alertas inteligentes","5 sectores","Historial legislativo","Informes"]'::jsonb
),
(
  'business',
  'Business',
  'Inteligencia regulatoria y cumplimiento para equipos.',
  99900, 999000, 10, 2,
  '["Todas las funciones Startup","Panel de cumplimiento","Análisis de impacto","Seguimiento de obligaciones","Informes ejecutivos","Alertas prioritarias"]'::jsonb
),
(
  'corporate',
  'Corporate',
  'Control regulatorio avanzado para organizaciones.',
  199900, 1999000, 30, 3,
  '["Todas las funciones Business","Varios departamentos","Permisos avanzados","API empresarial","Informes personalizados","Auditoría"]'::jsonb
),
(
  'enterprise',
  'Enterprise',
  'Solución empresarial configurada a medida.',
  399900, null, null, 4,
  '["Usuarios personalizados","Jurisdicciones configurables","Integraciones","SLA negociado","Onboarding especializado","Contrato personalizado"]'::jsonb
)
on conflict (plan_key) do update set
  name = excluded.name,
  description = excluded.description,
  monthly_price_cents = excluded.monthly_price_cents,
  annual_price_cents = excluded.annual_price_cents,
  max_users = excluded.max_users,
  features = excluded.features,
  sort_order = excluded.sort_order,
  updated_at = now();

-- 8. Initial Bundle Packs
insert into public.billing_bundles (
  bundle_key, name, description,
  monthly_price_cents, annual_price_cents,
  sort_order, features, compatible_plans
)
values
(
  'regulatory-intelligence',
  'Regulatory Intelligence',
  'Vigilancia regulatoria ampliada.',
  29900, 299000, 1,
  '["Seguimiento normativo ampliado","Comparación de versiones","Alertas regulatorias"]'::jsonb,
  '["startup","business","corporate","enterprise"]'::jsonb
),
(
  'advanced-compliance',
  'Advanced Compliance',
  'Herramientas avanzadas de cumplimiento.',
  39900, 399000, 2,
  '["Obligaciones","Responsables","Estado de cumplimiento","Historial"]'::jsonb,
  '["startup","business","corporate","enterprise"]'::jsonb
),
(
  'ai-intelligence',
  'AI Intelligence',
  'Análisis asistido de información regulatoria.',
  49900, 499000, 3,
  '["Resúmenes asistidos por IA","Clasificación temática","Análisis de posibles impactos"]'::jsonb,
  '["startup","business","corporate","enterprise"]'::jsonb
),
(
  'corporate-api',
  'Corporate API',
  'Acceso de integración empresarial.',
  59900, 599000, 4,
  '["API empresarial","Integraciones","Acceso programático"]'::jsonb,
  '["business","corporate","enterprise"]'::jsonb
),
(
  'executive-reporting',
  'Executive Reporting',
  'Informes ejecutivos y exportación avanzada.',
  24900, 249000, 5,
  '["Informes ejecutivos","Exportaciones avanzadas","Resúmenes para dirección"]'::jsonb,
  '["startup","business","corporate","enterprise"]'::jsonb
)
on conflict (bundle_key) do update set
  name = excluded.name,
  description = excluded.description,
  monthly_price_cents = excluded.monthly_price_cents,
  annual_price_cents = excluded.annual_price_cents,
  features = excluded.features,
  compatible_plans = excluded.compatible_plans,
  sort_order = excluded.sort_order,
  updated_at = now();
