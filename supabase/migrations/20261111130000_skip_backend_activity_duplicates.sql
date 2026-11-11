-- Evita registros duplicados en scholarship_activity_log.
-- Antes, cada cambio hecho desde el panel quedaba dos veces: uno del backend
-- (con actor) y otro de este trigger (sin actor). Se conserva el del backend.

create or replace function public.log_scholarship_activity()
returns trigger
language plpgsql
security invoker
set search_path = public
as $$
declare
  changed_columns text[] := '{}'::text[];
begin
  -- El backend (service_role) registra cada cambio con el actor real
  -- (actor_id) y los campos modificados; aquí se omite para no duplicar.
  -- Los cambios hechos directo en la base (SQL Editor, dashboard) siguen
  -- quedando registrados por este trigger.
  if current_user = 'service_role' then
    return coalesce(new, old);
  end if;

  if tg_op = 'UPDATE' then
    if old.title is distinct from new.title then changed_columns := array_append(changed_columns, 'title'); end if;
    if old.description is distinct from new.description then changed_columns := array_append(changed_columns, 'description'); end if;
    if old.university_center_id is distinct from new.university_center_id then changed_columns := array_append(changed_columns, 'university_center_id'); end if;
    if old.scholarship_type_id is distinct from new.scholarship_type_id then changed_columns := array_append(changed_columns, 'scholarship_type_id'); end if;
    if old.requirements is distinct from new.requirements then changed_columns := array_append(changed_columns, 'requirements'); end if;
    if old.monto is distinct from new.monto then changed_columns := array_append(changed_columns, 'monto'); end if;
    if old.duracion is distinct from new.duracion then changed_columns := array_append(changed_columns, 'duracion'); end if;
    if old.target_audience is distinct from new.target_audience then changed_columns := array_append(changed_columns, 'target_audience'); end if;
    if old.frequency is distinct from new.frequency then changed_columns := array_append(changed_columns, 'frequency'); end if;
    if old.support_type is distinct from new.support_type then changed_columns := array_append(changed_columns, 'support_type'); end if;
    if old.contact is distinct from new.contact then changed_columns := array_append(changed_columns, 'contact'); end if;
    if old.url is distinct from new.url then changed_columns := array_append(changed_columns, 'url'); end if;
    if old.application_start_date is distinct from new.application_start_date then changed_columns := array_append(changed_columns, 'application_start_date'); end if;
    if old.application_end_date is distinct from new.application_end_date then changed_columns := array_append(changed_columns, 'application_end_date'); end if;
    if old.status is distinct from new.status then changed_columns := array_append(changed_columns, 'status'); end if;

    if cardinality(changed_columns) = 0 then
      return new;
    end if;
  end if;

  insert into public.scholarship_activity_log (
    scholarship_id,
    university_center_id,
    actor_id,
    action,
    scholarship_title,
    changed_fields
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
    coalesce(new.title, old.title),
    changed_columns
  );

  return coalesce(new, old);
end;
$$;
