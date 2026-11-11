-- Defensa en profundidad: el cliente público solo puede leer información publicada.
-- El backend administrativo usa service_role y no se ve afectado por estas reglas.

revoke all on table public.profiles from anon, authenticated;

revoke all on table public.applications from anon, authenticated;

revoke all on table public.scholarships from anon, authenticated;

revoke all on table public.scholarship_types from anon, authenticated;

revoke all on table public.university_centers from anon, authenticated;

revoke all on table public.page_views from anon, authenticated;

grant select on table public.scholarships to anon, authenticated;

grant select on table public.scholarship_types to anon, authenticated;

grant select on table public.university_centers to anon, authenticated;

drop policy if exists "Allow public read access to scholarships" on public.scholarships;

create policy "Public can read active scholarships only"
on public.scholarships
for select
to anon, authenticated
using (status = 'active');

-- La creación del perfil se realiza mediante el trigger de auth; impedir UPDATE
-- directo evita que un usuario cambie su propio role, campus o is_active.
drop policy if exists "Insertar perfil propio" on public.profiles;

drop policy if exists "Users can update their own profile" on public.profiles;

drop policy if exists "Users can see their own profile" on public.profiles;
