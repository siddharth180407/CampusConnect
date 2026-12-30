-- Apply this once in the Supabase SQL Editor. A transaction-scoped advisory
-- lock keyed to the event serializes signups, cancellations, and capacity edits.
create unique index if not exists registrations_one_per_user_event
    on public.registrations (user_id, event_id);

create or replace function public.register_for_event(p_user_id uuid, p_event_id uuid)
returns jsonb
language plpgsql
set search_path = public
as $$
declare
    v_event public.events%rowtype;
    v_registration public.registrations%rowtype;
    v_registered integer;
    v_user_role text;
begin
    perform pg_advisory_xact_lock(hashtextextended('event:' || p_event_id::text, 0));

    select role into v_user_role from public.users where id = p_user_id;
    if not found or lower(coalesce(v_user_role, '')) not in ('student', 'attendee') then
        raise exception 'A valid student user is required';
    end if;

    select * into v_event
      from public.events
     where id = p_event_id;

    if not found then
        raise exception 'Event not found';
    end if;
    if v_event.capacity is null or v_event.capacity < 1 then
        raise exception 'Event capacity is not configured';
    end if;
    if lower(coalesce(v_event.status, '')) not in ('upcoming', 'open', 'published') then
        raise exception 'Registration is closed for this event';
    end if;

    if exists (
        select 1 from public.registrations
         where user_id = p_user_id and event_id = p_event_id
    ) then
        raise exception 'User is already registered for this event';
    end if;

    select count(*) into v_registered
      from public.registrations where event_id = p_event_id;
    if v_registered >= v_event.capacity then
        raise exception 'Event is full';
    end if;

    insert into public.registrations (user_id, event_id)
    values (p_user_id, p_event_id)
    returning * into v_registration;
    return to_jsonb(v_registration);
end;
$$;

create or replace function public.delete_event_and_registrations(p_event_id uuid, p_organizer_id uuid)
returns jsonb
language plpgsql
set search_path = public
as $$
declare
    v_event public.events%rowtype;
begin
    -- Match the row-then-advisory lock order used by event capacity updates.
    select * into v_event from public.events where id = p_event_id for update;
    if not found then
        raise exception 'Event not found';
    end if;
    perform pg_advisory_xact_lock(hashtextextended('event:' || p_event_id::text, 0));
    if v_event.organizer_id <> p_organizer_id then
        raise exception 'Organizer does not own this event';
    end if;

    delete from public.registrations where event_id = p_event_id;
    delete from public.events where id = p_event_id;
    return jsonb_build_object('deleted', true);
end;
$$;

create or replace function public.cancel_event_registration(p_user_id uuid, p_event_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_registration public.registrations%rowtype;
begin
    perform pg_advisory_xact_lock(hashtextextended('event:' || p_event_id::text, 0));
    perform 1 from public.events where id = p_event_id;
    if not found then
        raise exception 'Event not found';
    end if;

    delete from public.registrations
     where user_id = p_user_id and event_id = p_event_id
    returning * into v_registration;
    if not found then
        raise exception 'Registration not found';
    end if;
    return jsonb_build_object('deleted', true, 'registration_id', v_registration.id);
end;
$$;

-- The API uses Supabase's publishable/anon key and needs these RPCs available
-- to the anon role. Table grants and RLS policies must still permit the
-- underlying select/insert/delete operations.
revoke all on function public.register_for_event(uuid, uuid) from public;
revoke all on function public.cancel_event_registration(uuid, uuid) from public;
revoke all on function public.delete_event_and_registrations(uuid, uuid) from public;
grant execute on function public.register_for_event(uuid, uuid) to anon, authenticated;
grant execute on function public.cancel_event_registration(uuid, uuid) to anon, authenticated;
grant execute on function public.delete_event_and_registrations(uuid, uuid) to anon, authenticated;

create or replace function public.prevent_capacity_below_registrations()
returns trigger
language plpgsql
set search_path = public
as $$
declare
    v_registered integer;
begin
    if new.capacity is distinct from old.capacity then
        perform pg_advisory_xact_lock(hashtextextended('event:' || old.id::text, 0));
        select count(*) into v_registered
          from public.registrations where event_id = old.id;
        if new.capacity < v_registered then
            raise exception 'Capacity cannot be lower than current registrations';
        end if;
    end if;
    return new;
end;
$$;

drop trigger if exists events_capacity_floor on public.events;
create trigger events_capacity_floor
before update of capacity on public.events
for each row execute function public.prevent_capacity_below_registrations();
