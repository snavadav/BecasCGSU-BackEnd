-- Roles de personal: administrador global, subadministrador por centro y revisor de solo lectura.
alter table public.profiles
  drop constraint if exists profiles_role_check;

alter table public.profiles
  add constraint profiles_role_check
  check (role in ('student', 'admin', 'campus_admin', 'reviewer'));

-- Los roles ligados a un centro siempre deben tenerlo asignado.
alter table public.profiles
  add constraint profiles_staff_campus_check
  check (
    (role in ('campus_admin', 'reviewer') and campus is not null)
    or role in ('student', 'admin')
  );
