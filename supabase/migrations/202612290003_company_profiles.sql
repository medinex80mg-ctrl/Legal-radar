
-- LEXFORUM: perfiles empresariales multiempresa
-- Migración 202612290003
-- Versión revisada con protecciones adicionales.

begin;

-- 1. Ampliar la información de las empresas.

alter table public.companies
  add column if not exists legal_name text,
  add column if not exists activity_description text,
  add column if not exists headquarters_city text,
  add column if not exists employee_range text,
  add column if not exists website text,
  add column if not exists profile_completed boolean not null default false,
  add column if not exists updated_at timestamptz not null default now();

-- 2. Miembros de cada empresa.

create table if not exists public.company_members (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null default 'member'
    check (role in ('owner', 'admin', 'member')),
  created_at timestamptz not null default now(),
  unique (company_id, user_id)
);

create index if not exists company_members_user_idx
  on public.company_members(user_id);

create index if not exists company_members_company_idx
  on public.company_members(company_id);

-- 3. Sectores asociados a cada empresa.

create table if not exists public.company_sectors (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies(id) on delete cascade,
  sector_id uuid not null references public.sectors(id),
  is_primary boolean not null default false,
  created_at timestamptz not null default now(),
  unique (company_id, sector_id)
);

create index if not exists company_sectors_company_idx
  on public.company_sectors(company_id);

-- 4. Jurisdicciones.

create table if not exists public.company_jurisdictions (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies(id) on delete cascade,
  jurisdiction_id uuid not null references public.jurisdictions(id),
  created_at timestamptz not null default now(),
  unique (company_id, jurisdiction_id)
);

-- 5. Materias de interés.

create table if not exists public.company_interests (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies(id) on delete cascade,
  interest_type text not null
    check (interest_type in (
      'materia', 'subsector', 'actividad', 'producto', 'proceso'
    )),
  interest_value text not null,
  created_at timestamptz not null default now(),
  unique (company_id, interest_type, interest_value)
);

-- 6. Configuración individual.

create table if not exists public.company_settings (
  company_id uuid primary key
    references public.companies(id) on delete cascade,
  notification_preferences jsonb not null default '{}'::jsonb
    check (jsonb_typeof(notification_preferences) = 'object'),
  display_preferences jsonb not null default '{}'::jsonb
    check (jsonb_typeof(display_preferences) = 'object'),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 7. Funciones de autorización.

create or replace function public.is_company_member(target_company uuid)
returns boolean
language sql stable security definer
set search_path = ''
as $$
  select exists (
    select 1
    from public.company_members m
    where m.company_id = target_company
      and m.user_id = (select auth.uid())
  );
$$;

create or replace function public.can_manage_company(target_company uuid)
returns boolean
language sql stable security definer
set search_path = ''
as $$
  select exists (
    select 1
    from public.company_members m
    where m.company_id = target_company
      and m.user_id = (select auth.uid())
      and m.role in ('owner', 'admin')
  );
$$;

create or replace function public.is_company_owner(target_company uuid)
returns boolean
language sql stable security definer
set search_path = ''
as $$
  select exists (
    select 1
    from public.company_members m
    where m.company_id = target_company
      and m.user_id = (select auth.uid())
      and m.role = 'owner'
  );
$$;

revoke all on function public.is_company_member(uuid) from public;
revoke all on function public.can_manage_company(uuid) from public;
revoke all on function public.is_company_owner(uuid) from public;

grant execute on function public.is_company_member(uuid) to authenticated;
grant execute on function public.can_manage_company(uuid) to authenticated;
grant execute on function public.is_company_owner(uuid) to authenticated;

-- 8. Impedir cambios directos del propietario.

create or replace function public.prevent_company_owner_change()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if new.owner_id is distinct from old.owner_id then
    raise exception 'El propietario no puede cambiarse mediante esta operación.';
  end if;

  return new;
end;
$$;

drop trigger if exists protect_company_owner on public.companies;

create trigger protect_company_owner
before update of owner_id on public.companies
for each row
execute function public.prevent_company_owner_change();

-- 9. Crear automáticamente el miembro propietario.

create or replace function public.add_company_owner()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.company_members (company_id, user_id, role)
  values (new.id, new.owner_id, 'owner')
  on conflict (company_id, user_id) do nothing;

  return new;
end;
$$;

drop trigger if exists company_owner_after_insert on public.companies;

create trigger company_owner_after_insert
after insert on public.companies
for each row
execute function public.add_company_owner();

-- 10. Registrar propietarios de empresas existentes.

insert into public.company_members (company_id, user_id, role)
select c.id, c.owner_id, 'owner'
from public.companies c
on conflict (company_id, user_id) do nothing;

-- 11. Activar RLS.

alter table public.company_members enable row level security;
alter table public.company_sectors enable row level security;
alter table public.company_jurisdictions enable row level security;
alter table public.company_interests enable row level security;
alter table public.company_settings enable row level security;

-- 12. Eliminar políticas anteriores de esta migración.

drop policy if exists "Users manage own companies" on public.companies;
drop policy if exists "Company members can view company" on public.companies;
drop policy if exists "Authenticated users create company" on public.companies;
drop policy if exists "Company admins update company" on public.companies;
drop policy if exists "Company owners delete company" on public.companies;

drop policy if exists "Company members view memberships" on public.company_members;
drop policy if exists "Admins add company members" on public.company_members;
drop policy if exists "Admins update company members" on public.company_members;
drop policy if exists "Admins remove company members" on public.company_members;

drop policy if exists "Members view company sectors" on public.company_sectors;
drop policy if exists "Admins manage company sectors" on public.company_sectors;

drop policy if exists "Members view company jurisdictions" on public.company_jurisdictions;
drop policy if exists "Admins manage company jurisdictions" on public.company_jurisdictions;

drop policy if exists "Members view company interests" on public.company_interests;
drop policy if exists "Admins manage company interests" on public.company_interests;

drop policy if exists "Members view company settings" on public.company_settings;
drop policy if exists "Admins manage company settings" on public.company_settings;

-- 13. Políticas de empresas.

create policy "Company members can view company"
on public.companies for select to authenticated
using (public.is_company_member(id));

create policy "Authenticated users create company"
on public.companies for insert to authenticated
with check (owner_id = (select auth.uid()));

create policy "Company admins update company"
on public.companies for update to authenticated
using (public.can_manage_company(id))
with check (public.can_manage_company(id));

create policy "Company owners delete company"
on public.companies for delete to authenticated
using (public.is_company_owner(id));

-- 14. Políticas de miembros.
-- Los administradores solo gestionan miembros normales.
-- El propietario puede gestionar administradores y miembros.

create policy "Company members view memberships"
on public.company_members for select to authenticated
using (public.is_company_member(company_id));

create policy "Company managers add members"
on public.company_members for insert to authenticated
with check (
  role <> 'owner'
  and (
    public.is_company_owner(company_id)
    or (
      public.can_manage_company(company_id)
      and role = 'member'
    )
  )
);

create policy "Company managers update members"
on public.company_members for update to authenticated
using (
  role <> 'owner'
  and (
    public.is_company_owner(company_id)
    or (
      public.can_manage_company(company_id)
      and role = 'member'
    )
  )
)
with check (
  role <> 'owner'
  and (
    public.is_company_owner(company_id)
    or (
      public.can_manage_company(company_id)
      and role = 'member'
    )
  )
);

create policy "Company managers remove members"
on public.company_members for delete to authenticated
using (
  role <> 'owner'
  and (
    public.is_company_owner(company_id)
    or (
      public.can_manage_company(company_id)
      and role = 'member'
    )
  )
);

-- 15. Sectores.

create policy "Members view company sectors"
on public.company_sectors for select to authenticated
using (public.is_company_member(company_id));

create policy "Admins manage company sectors"
on public.company_sectors for all to authenticated
using (public.can_manage_company(company_id))
with check (public.can_manage_company(company_id));

-- 16. Jurisdicciones.

create policy "Members view company jurisdictions"
on public.company_jurisdictions for select to authenticated
using (public.is_company_member(company_id));

create policy "Admins manage company jurisdictions"
on public.company_jurisdictions for all to authenticated
using (public.can_manage_company(company_id))
with check (public.can_manage_company(company_id));

-- 17. Materias de interés.

create policy "Members view company interests"
on public.company_interests for select to authenticated
using (public.is_company_member(company_id));

create policy "Admins manage company interests"
on public.company_interests for all to authenticated
using (public.can_manage_company(company_id))
with check (public.can_manage_company(company_id));

-- 18. Configuración.

create policy "Members view company settings"
on public.company_settings for select to authenticated
using (public.is_company_member(company_id));

create policy "Admins manage company settings"
on public.company_settings for all to authenticated
using (public.can_manage_company(company_id))
with check (public.can_manage_company(company_id));

-- 19. Sector inicial para la simulación.

insert into public.sectors (name)
values ('Industria y fabricación')
on conflict (name) do nothing;

commit;
