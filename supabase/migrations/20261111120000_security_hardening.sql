-- =====================================================================
-- Endurecimiento complementario (auditoría previa al pentest, 2026-11-11)
--
-- La base ya tiene aplicadas las migraciones de agosto (harden_public_access,
-- secure_and_persist_scholarship_activity, show_active_and_closed_...), que
-- quitan los permisos de anon/authenticated sobre profiles, activan RLS en el
-- historial y limitan la lectura pública de becas a active/closed.
-- Esta migración solo agrega lo que faltaba. Es idempotente.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. Defensa en profundidad para profiles.
-- Hoy anon/authenticated no tienen permisos sobre profiles. Si en el futuro
-- alguien vuelve a crear una política "editar mi perfil", este trigger impide
-- que un usuario se asigne role/campus/is_active (escalamiento a admin).
-- service_role (backend) y el trigger de alta de usuarios no se ven afectados.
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

-- ---------------------------------------------------------------------
-- 2. scholarship_clicks: anon/authenticated conservaban INSERT, UPDATE,
-- DELETE y TRUNCATE (TRUNCATE no lo frena RLS). Solo necesitan leer; las
-- escrituras las hace el backend con service_role.
-- ---------------------------------------------------------------------
revoke insert, update, delete, truncate, references, trigger
  on table public.scholarship_clicks from anon, authenticated;
