drop policy if exists "Allow public read access to scholarships"
  on public.scholarships;

drop policy if exists "Public can read active scholarships only"
  on public.scholarships;

create policy "Public can read active and closed scholarships"
  on public.scholarships
  as permissive
  for select
  to anon, authenticated
  using (status in ('active', 'closed'));
