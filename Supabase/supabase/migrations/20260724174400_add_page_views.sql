-- Tabla para registrar visitas al sitio (usada para el contador de "consultas totales")
create table if not exists page_views (
    id uuid primary key default gen_random_uuid(),
    created_at timestamptz not null default now()
);

-- Índice para que contar/filtrar por fecha sea rápido aunque la tabla crezca mucho
create index if not exists idx_page_views_created_at on page_views (created_at);

-- Habilitamos RLS y permitimos lectura pública (solo necesitamos que cualquiera
-- pueda leer el conteo; las escrituras las hace el backend con la service_role key,
-- que de todas formas se salta RLS).
alter table page_views enable row level security;

-- "drop policy if exists" antes de crearla hace que este script se pueda
-- volver a correr sin tronar, sin importar si la política ya existía o no.
drop policy if exists "Allow public read on page_views" on page_views;
create policy "Allow public read on page_views"
on page_views
for select
using (true);