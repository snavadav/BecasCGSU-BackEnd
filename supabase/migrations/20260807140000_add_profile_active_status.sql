alter table public.profiles
  add column if not exists is_active boolean not null default true;

-- Las cuentas existentes permanecen activas al aplicar la migración.
update public.profiles
set is_active = true
where is_active is null;
