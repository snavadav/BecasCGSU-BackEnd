alter table public.scholarships
  add column if not exists monto numeric,
  add column if not exists duracion text;