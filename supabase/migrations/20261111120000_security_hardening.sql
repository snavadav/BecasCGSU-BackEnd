-- =====================================================================
-- Endurecimiento de seguridad (auditoría previa al pentest)
-- Idempotente: se puede ejecutar más de una vez.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. [CRÍTICO] Escalamiento de privilegios vía profiles
-- La política "Users can update their own profile" permitía a cualquier
-- usuario autenticado hacer PATCH /rest/v1/profiles?id=eq.<su id> con
-- {"role":"admin"} usando la anon key, y el backend lo trataba como admin.
-- Este trigger impide que los roles de la API pública (anon/authenticated)
-- modifiquen columnas de privilegio. El backend usa service_role y no se ve
-- afectado; tampoco el trigger handle_new_user (SECURITY DEFINER).
-- ---------------------------------------------------------------------
create or replace function public.protect_profile_privileged_columns()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if current_user not in ('anon', 'authenticated') then
    return new;
  end if;

  if tg_op = 'INSERT' then
    new.role := 'student';
    new.campus := null;
    new.is_active := true;
    return new;
  end if;

  if new.role is distinct from old.role
     or new.campus is distinct from old.campus
     or new.is_active is distinct from old.is_active
     or new.email is distinct from old.email
     or new.id is distinct from old.id then
    raise exception 'No autorizado para modificar campos protegidos del perfil'
      using errcode = '42501';
  end if;

  return new;
end;
$$;

drop trigger if exists protect_profile_privileged_columns on public.profiles;
create trigger protect_profile_privileged_columns
  before insert or update on public.profiles
  for each row execute function public.protect_profile_privileged_columns();

-- anon nunca necesita escribir perfiles.
revoke insert, update, delete, truncate on table public.profiles from anon;
revoke delete, truncate on table public.profiles from authenticated;

-- ---------------------------------------------------------------------
-- 2. [ALTO] scholarship_activity_log se creó sin RLS: con los permisos por
-- defecto de Supabase, anon podía leer (actor_id de administradores) y
-- escribir registros falsos. Solo el backend (service_role) lo usa.
-- ---------------------------------------------------------------------
alter table public.scholarship_activity_log enable row level security;
revoke all on table public.scholarship_activity_log from anon, authenticated;

-- ---------------------------------------------------------------------
-- 3. [ALTO] scholarship_clicks no está en las migraciones; si existe sin
-- RLS, anon puede insertar/borrar clics y manipular el ranking. Se habilita
-- RLS con lectura pública (el ranking la necesita) y sin escritura pública.
-- ---------------------------------------------------------------------
do $$
begin
  if to_regclass('public.scholarship_clicks') is not null then
    execute 'alter table public.scholarship_clicks enable row level security';
    execute 'drop policy if exists "Allow public read on scholarship_clicks" on public.scholarship_clicks';
    execute 'create policy "Allow public read on scholarship_clicks" on public.scholarship_clicks for select using (true)';
    execute 'revoke insert, update, delete, truncate on table public.scholarship_clicks from anon, authenticated';
  end if;
end;
$$;

-- page_views: solo lectura pública; las escrituras van por el backend.
revoke insert, update, delete, truncate on table public.page_views from anon, authenticated;

-- ---------------------------------------------------------------------
-- 4. [MEDIO] Borradores y becas archivadas eran legibles por cualquiera.
-- ---------------------------------------------------------------------
drop policy if exists "Allow public read access to scholarships" on public.scholarships;
create policy "Allow public read access to scholarships"
  on public.scholarships
  for select
  to public
  using (status is null or status not in ('draft', 'archived'));

-- ---------------------------------------------------------------------
-- 5. Catálogos y becas: solo lectura para la API pública (las escrituras
-- ya estaban bloqueadas por RLS; esto es defensa en profundidad).
-- ---------------------------------------------------------------------
revoke insert, update, delete, truncate on table public.scholarships from anon, authenticated;
revoke insert, update, delete, truncate on table public.scholarship_types from anon, authenticated;
revoke insert, update, delete, truncate on table public.university_centers from anon, authenticated;
