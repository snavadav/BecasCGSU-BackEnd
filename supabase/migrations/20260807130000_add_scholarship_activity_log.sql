create table if not exists public.scholarship_activity_log (
  id uuid primary key default gen_random_uuid(),
  scholarship_id uuid,
  university_center_id uuid not null references public.university_centers(id),
  actor_id uuid not null references public.profiles(id),
  action text not null check (action in ('created', 'updated', 'deleted')),
  scholarship_title text not null,
  created_at timestamptz not null default now()
);

create index if not exists scholarship_activity_log_center_created_at_idx
  on public.scholarship_activity_log (university_center_id, created_at desc);
