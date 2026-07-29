-- Rol del usuario: student (default), campus_admin o admin
alter table public.profiles
  add column if not exists role text not null default 'student'
  check (role in ('student', 'campus_admin', 'admin'));

-- Campus que administra un campus_admin (referencia al centro universitario)
alter table public.profiles
  add column if not exists campus uuid references public.university_centers(id);