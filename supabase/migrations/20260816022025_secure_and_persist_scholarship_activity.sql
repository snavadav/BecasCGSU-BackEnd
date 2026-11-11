alter table public.scholarship_activity_log
  alter column actor_id drop not null;

alter table public.scholarship_activity_log
  enable row level security;

revoke all on table public.scholarship_activity_log from anon, authenticated;
grant select, insert on table public.scholarship_activity_log to service_role;

create or replace function public.log_scholarship_activity()
returns trigger
language plpgsql
security invoker
set search_path = public
as $$
begin
  insert into public.scholarship_activity_log (
    scholarship_id,
    university_center_id,
    actor_id,
    action,
    scholarship_title
  )
  values (
    coalesce(new.id, old.id),
    coalesce(new.university_center_id, old.university_center_id),
    (select auth.uid()),
    case tg_op
      when 'INSERT' then 'created'
      when 'UPDATE' then 'updated'
      when 'DELETE' then 'deleted'
    end,
    coalesce(new.title, old.title)
  );

  return coalesce(new, old);
end;
$$;

drop trigger if exists scholarships_activity_log_trigger
  on public.scholarships;

create trigger scholarships_activity_log_trigger
after insert or update or delete on public.scholarships
for each row
execute function public.log_scholarship_activity();
