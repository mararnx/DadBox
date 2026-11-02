-- box_late waits for the later of 2 x next_checkin_s and 60 min (ADR 0021, revised).
-- On 1-minute polling a two-minute blip on LTE used to push; it no longer does.
create or replace function checkin(p_telemetry jsonb) returns jsonb
language plpgsql as $$
declare
  next_s integer := least(greatest(coalesce((p_telemetry ->> 'next_checkin_s')::integer, 1800), 30), 86400);
  due_in interval := greatest(make_interval(secs => 2 * next_s), interval '60 minutes');
begin
  insert into checkins (telemetry) values (p_telemetry);
  insert into box_status (id, telemetry, last_checkin_at, next_due_at)
    values (true, p_telemetry, now(), now() + due_in)
    on conflict (id) do update set
      telemetry = excluded.telemetry,
      last_checkin_at = excluded.last_checkin_at,
      next_due_at = excluded.next_due_at;
  perform clear_alert('box_late');
  return jsonb_build_object(
    'settings', (select value from settings),
    'inbox', coalesce((select jsonb_agg(id order by uploaded_at, id) from messages
                       where recipient = 'box' and state in ('uploaded', 'delivered')), '[]'::jsonb),
    'doorbell_topic', doorbell_topic());
end $$;

-- The row already there follows the same rule.
update box_status set next_due_at = greatest(next_due_at, last_checkin_at + interval '60 minutes');
