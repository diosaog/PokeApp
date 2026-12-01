-- UNAPPLIED PROPOSAL. Not a numbered migration and not part of any release.
-- Disabled/unconfigured by default; no real prizes, percentages or grants.
-- Future HTTP adapter supplies the verified session trainer, never a body actor.
-- Python's server-only CSPRNG supplies integer positions. This transaction
-- independently selects against the immutable catalog; callers supply no winner.
begin;

create table public.weekly_roulette_configurations (
  id uuid primary key,
  catalog jsonb not null,
  created_by_trainer_id uuid not null references public.trainers(id),
  created_at timestamptz not null default clock_timestamp()
);
create table public.weekly_roulette_settings (
  singleton boolean primary key default true check(singleton),
  enabled boolean not null default false,
  configuration_id uuid references public.weekly_roulette_configurations(id),
  revision bigint not null default 0 check(revision>=0),
  check(not enabled or configuration_id is not null)
);
insert into public.weekly_roulette_settings(singleton) values(true);
create table public.weekly_roulette_draws (
  id uuid primary key default gen_random_uuid(),
  trainer_id uuid not null references public.trainers(id),
  configuration_id uuid not null references public.weekly_roulette_configurations(id),
  period_start timestamptz not null,
  week_ends_at timestamptz not null check(week_ends_at>period_start),
  reward jsonb not null,
  created_at timestamptz not null default clock_timestamp(),
  unique(trainer_id,period_start)
);
create table public.weekly_roulette_tickets (
  trainer_id uuid not null references public.trainers(id),
  idempotency_key uuid not null,
  id uuid not null unique default gen_random_uuid(),
  requested_configuration_id uuid not null references public.weekly_roulette_configurations(id),
  settings_revision bigint not null,
  period_start timestamptz not null,
  week_ends_at timestamptz not null check(week_ends_at>period_start),
  draw_id uuid references public.weekly_roulette_draws(id),
  created_at timestamptz not null default clock_timestamp(),
  primary key(trainer_id,idempotency_key)
);
create table public.weekly_roulette_reward_outbox (
  draw_id uuid primary key references public.weekly_roulette_draws(id),
  reward_reference jsonb not null,
  delivery_status text not null default 'pending' check(delivery_status='pending'),
  created_at timestamptz not null default clock_timestamp()
);
-- No dispatcher exists. A receipt means selected/pending, never awarded.
alter table public.weekly_roulette_configurations enable row level security;
alter table public.weekly_roulette_configurations force row level security;
alter table public.weekly_roulette_settings enable row level security;
alter table public.weekly_roulette_settings force row level security;
alter table public.weekly_roulette_draws enable row level security;
alter table public.weekly_roulette_draws force row level security;
alter table public.weekly_roulette_tickets enable row level security;
alter table public.weekly_roulette_tickets force row level security;
alter table public.weekly_roulette_reward_outbox enable row level security;
alter table public.weekly_roulette_reward_outbox force row level security;
revoke all on public.weekly_roulette_configurations,public.weekly_roulette_settings,
 public.weekly_roulette_draws,public.weekly_roulette_tickets,public.weekly_roulette_reward_outbox
 from public,anon,authenticated,service_role;

create function public.roulette_object_keys(v jsonb, required text[], optional text[] default '{}')
returns boolean language plpgsql immutable set search_path='' as $$
begin
 if v is null or jsonb_typeof(v)<>'object' then return false; end if;
 return v ?& required and not exists(select 1 from jsonb_object_keys(v) k where not k=any(required||optional));
end
$$;
create function public.roulette_integer(v jsonb, low bigint, high bigint)
returns boolean language plpgsql immutable set search_path='' as $$
begin
 if v is null or jsonb_typeof(v)<>'number' or v::text !~ '^(0|[1-9][0-9]*)$' then return false; end if;
 return (v::text)::numeric between low and high;
end
$$;
create function public.roulette_validate_catalog(c jsonb) returns void
language plpgsql set search_path='' as $$
declare t jsonb; reward jsonb; p jsonb; idx integer:=0; weight_sum integer:=0;
  ids text[]:='{}'; expected text[]:=array['common','rare','epic','legendary'];
begin
  if not public.roulette_object_keys(c,array['id','policy','tiers'])
    or coalesce(c->>'id','') !~ '^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$'
    or jsonb_typeof(c->'tiers')<>'array' or jsonb_array_length(c->'tiers')<>4 then
    raise sqlstate 'PT422' using message='roulette_invalid_configuration'; end if;
  p:=c->'policy';
  if not public.roulette_object_keys(p,array['timezone','week_start'])
    or p->>'week_start' is distinct from 'iso_monday_00' or length(p->>'timezone') not between 1 and 80
    or not exists(select 1 from pg_catalog.pg_timezone_names z where z.name=p->>'timezone') then
    raise sqlstate 'PT422' using message='roulette_invalid_week_policy'; end if;
  for t in select value from jsonb_array_elements(c->'tiers') loop
    idx:=idx+1;
    if not public.roulette_object_keys(t,array['tier','weight','rewards'])
      or t->>'tier' is distinct from expected[idx] or not public.roulette_integer(t->'weight',0,10000)
      or jsonb_typeof(t->'rewards')<>'array' or jsonb_array_length(t->'rewards') not between 1 and 100 then
      raise sqlstate 'PT422' using message='roulette_invalid_configuration'; end if;
    weight_sum:=weight_sum+(t->>'weight')::integer;
    for reward in select value from jsonb_array_elements(t->'rewards') loop
      if not public.roulette_object_keys(reward,array['id','name','weight','reference'],array['icon'])
        or jsonb_typeof(reward->'id')<>'string' or coalesce(reward->>'id','') !~ '^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,79}$'
        or reward->>'id'=any(ids)
        or jsonb_typeof(reward->'name')<>'string' or length(reward->>'name') not between 1 and 120
        or length(btrim(reward->>'name'))=0
        or reward->>'name' ~ '[[:cntrl:]]' or not public.roulette_integer(reward->'weight',1,1000000)
        or not public.roulette_object_keys(reward->'reference',array['namespace','key'])
        or jsonb_typeof(reward->'reference'->'namespace')<>'string' or jsonb_typeof(reward->'reference'->'key')<>'string'
        or coalesce(reward->'reference'->>'namespace','') !~ '^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,79}$'
        or coalesce(reward->'reference'->>'key','') !~ '^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,79}$'
        or (reward ? 'icon' and (jsonb_typeof(reward->'icon')<>'string'
          or length(reward->>'icon') not between 1 and 100
          or reward->>'icon' !~ '^[a-zA-Z0-9][a-zA-Z0-9_./-]*$' or position('..' in reward->>'icon')>0)) then
        raise sqlstate 'PT422' using message='roulette_invalid_configuration'; end if;
      ids:=array_append(ids,reward->>'id');
    end loop;
  end loop;
  if weight_sum<>10000 then raise sqlstate 'PT422' using message='roulette_invalid_configuration'; end if;
end $$;

-- Internal helper accepts a timestamp for deterministic local calendar proofs.
-- Public RPC never accepts a timestamp; it always uses database clock_timestamp.
create function public.roulette_week_window(server_time timestamptz, zone text)
returns table(period_start timestamptz,week_ends_at timestamptz)
language sql stable set search_path='' as $$
 select date_trunc('week',server_time at time zone zone) at time zone zone,
   (date_trunc('week',server_time at time zone zone)+interval '7 days') at time zone zone
$$;
create function public.roulette_immutable_history() returns trigger
language plpgsql set search_path='' as $$
begin raise sqlstate 'PT409' using message='roulette_immutable_history'; end $$;
create trigger roulette_configuration_immutable before update or delete on public.weekly_roulette_configurations
 for each row execute function public.roulette_immutable_history();
create trigger roulette_draw_immutable before update or delete on public.weekly_roulette_draws
 for each row execute function public.roulette_immutable_history();
create trigger roulette_outbox_immutable before update or delete on public.weekly_roulette_reward_outbox
 for each row execute function public.roulette_immutable_history();
create function public.roulette_receipt(draw_uuid uuid) returns jsonb
language sql stable set search_path='' as $$
 select jsonb_build_object('spin_id',d.id,'trainer_id',d.trainer_id,'configuration_id',d.configuration_id,
   'period_start',d.period_start,'week_ends_at',d.week_ends_at,'reward',d.reward,'delivery_status',o.delivery_status)
 from public.weekly_roulette_draws d join public.weekly_roulette_reward_outbox o on o.draw_id=d.id
 where d.id=draw_uuid
$$;

create function public.api_weekly_roulette(r jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare
 op text:=r->>'operation'; tid uuid; key uuid; requested uuid;
 settings public.weekly_roulette_settings; ticket public.weekly_roulette_tickets;
 existing public.weekly_roulette_draws; cfg jsonb; start_at timestamptz; end_at timestamptz;
 at_time timestamptz; eligible boolean; t jsonb; chosen_tier jsonb; reward jsonb; chosen_reward jsonb;
 cumulative bigint; total bigint; tier_position integer; reward_position bigint; draw_uuid uuid;
 public_catalog jsonb:='[]'::jsonb;
 allowed text[]; requested_revision bigint;
begin
 if op='configure' then
   allowed:=array['operation','trainer_id','expected_revision','enabled','catalog'];
 elsif op in ('state') then allowed:=array['operation','trainer_id'];
 elsif op in ('prepare','recover') then allowed:=array['operation','trainer_id','configuration_id','idempotency_key'];
 elsif op='commit' then allowed:=array['operation','trainer_id','configuration_id','idempotency_key',
   'ticket_id','settings_revision','tier_roll','reward_roll'];
 else raise sqlstate 'PT422' using message='roulette_invalid_request'; end if;
 if not public.roulette_object_keys(r,allowed)
   or coalesce(r->>'trainer_id','') !~ '^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$' then
   raise sqlstate 'PT422' using message='roulette_invalid_request'; end if;
 tid:=(r->>'trainer_id')::uuid;
 -- Actor is injected from verified auth by a future server adapter, never a
 -- public request body. Browser roles cannot execute this RPC at all.
 perform 1 from public.trainers where id=tid and globally_enabled for share;
 if not found then raise sqlstate 'PT403' using message='roulette_trainer_disabled'; end if;

 if op='configure' then
   if not exists(select 1 from public.trainers where id=tid and is_admin) then
     raise sqlstate 'PT403' using message='roulette_admin_required'; end if;
   if not public.roulette_integer(r->'expected_revision',0,9223372036854775807)
     or jsonb_typeof(r->'enabled')<>'boolean' then
     raise sqlstate 'PT422' using message='roulette_invalid_request'; end if;
   select * into settings from public.weekly_roulette_settings where singleton for update;
   if settings.revision<>(r->>'expected_revision')::bigint then
     raise sqlstate 'PT409' using message='roulette_configuration_changed'; end if;
   if r->'catalog'<>'null'::jsonb then
     cfg:=r->'catalog'; perform public.roulette_validate_catalog(cfg);
     requested:=(cfg->>'id')::uuid;
     if exists(select 1 from public.weekly_roulette_configurations c where c.id=requested and c.catalog<>cfg) then
       raise sqlstate 'PT409' using message='roulette_immutable_configuration'; end if;
     insert into public.weekly_roulette_configurations(id,catalog,created_by_trainer_id)
       values(requested,cfg,tid) on conflict(id) do nothing;
   elsif (r->>'enabled')::boolean then
     raise sqlstate 'PT422' using message='roulette_unconfigured';
   else requested:=settings.configuration_id; end if;
   update public.weekly_roulette_settings set configuration_id=requested,enabled=(r->>'enabled')::boolean,
     revision=revision+1 where singleton returning * into settings;
   return jsonb_build_object('configuration',jsonb_build_object('id',settings.configuration_id,'enabled',settings.enabled),
     'revision',settings.revision);
 end if;

 if op in ('prepare','commit','recover') then
   if coalesce(r->>'configuration_id','') !~ '^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$'
     or coalesce(r->>'idempotency_key','') !~ '^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$' then
     raise sqlstate 'PT422' using message='roulette_invalid_request'; end if;
   requested:=(r->>'configuration_id')::uuid; key:=(r->>'idempotency_key')::uuid;
   -- Global trainer lock: season switches and simultaneous keys/devices cannot
   -- create two draws. Hash collisions only serialize unrelated trainers.
   perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('weekly-roulette:'||tid::text,0));
   select * into ticket from public.weekly_roulette_tickets where trainer_id=tid and idempotency_key=key for update;
   if ticket.id is not null and ticket.requested_configuration_id<>requested then
     raise sqlstate 'PT409' using message='roulette_idempotency_conflict'; end if;
   if ticket.draw_id is not null then
     -- Lost-response replay works even after disable/config/week changes.
     return jsonb_build_object('receipt',public.roulette_receipt(ticket.draw_id));
   end if;
   if op='recover' then return jsonb_build_object('receipt',null); end if;
 end if;

 select * into settings from public.weekly_roulette_settings where singleton for share;
 if settings.configuration_id is not null then
   select catalog into cfg from public.weekly_roulette_configurations where id=settings.configuration_id;
   perform public.roulette_validate_catalog(cfg);
 end if;
 at_time:=clock_timestamp();
 eligible:=exists(select 1 from public.season_players p join public.seasons s on s.id=p.season_id
   where p.trainer_id=tid and p.status='active' and s.status='active');
 if cfg is not null then
   select w.period_start,w.week_ends_at into start_at,end_at
     from public.roulette_week_window(at_time,cfg->'policy'->>'timezone') w;
 end if;
 if op='state' then
   if cfg is not null then
     for t in select value from jsonb_array_elements(cfg->'tiers') loop
       for reward in select value from jsonb_array_elements(t->'rewards') loop
         public_catalog:=public_catalog||jsonb_build_array((reward-'weight'-'reference')||jsonb_build_object('tier',t->>'tier')
           ||case when reward ? 'icon' then jsonb_build_object('icon','/'||(reward->>'icon')) else '{}'::jsonb end);
       end loop;
     end loop;
   end if;
   select * into existing from public.weekly_roulette_draws where trainer_id=tid order by created_at desc,id limit 1;
   return jsonb_build_object('configuration',jsonb_build_object('id',settings.configuration_id,'enabled',settings.enabled),
     'catalog',public_catalog,
     'server_time',at_time,'period_start',start_at,'week_ends_at',end_at,
     'available',settings.enabled and cfg is not null and eligible and not exists(
       select 1 from public.weekly_roulette_draws where trainer_id=tid and period_start<end_at and week_ends_at>start_at),
     'available_at',case when settings.enabled and eligible and cfg is not null then
       case when exists(select 1 from public.weekly_roulette_draws where trainer_id=tid
         and period_start<end_at and week_ends_at>start_at) then end_at else null end else null end,
     'last_draw',case when existing.id is not null then public.roulette_receipt(existing.id) else null end);
 end if;

 if op='commit' then
   if ticket.id is null or coalesce(r->>'ticket_id','')<>ticket.id::text then
     raise sqlstate 'PT409' using message='roulette_ticket_scope_mismatch'; end if;
   -- A committed concurrent device is authoritative, regardless of which
   -- catalog/settings is now active. Bind this key to the same frozen receipt.
   select * into existing from public.weekly_roulette_draws where trainer_id=tid
     and period_start<ticket.week_ends_at and week_ends_at>ticket.period_start order by created_at,id limit 1;
   if existing.id is not null then
     update public.weekly_roulette_tickets set draw_id=existing.id where trainer_id=tid and idempotency_key=key;
     return jsonb_build_object('receipt',public.roulette_receipt(existing.id));
   end if;
 end if;
 if not settings.enabled or cfg is null then raise sqlstate 'PT409' using message='roulette_disabled'; end if;
 if not eligible then raise sqlstate 'PT403' using message='roulette_not_eligible'; end if;
 -- Lock the qualifying active season/membership through commit, so a terminal
 -- transition cannot race a newly consumed week.
 perform 1 from public.season_players p join public.seasons s on s.id=p.season_id
   where p.trainer_id=tid and p.status='active' and s.status='active' limit 1 for share of p,s;
 if not found then raise sqlstate 'PT403' using message='roulette_not_eligible'; end if;

 if op='prepare' then
   if ticket.id is not null and (ticket.period_start<>start_at or ticket.week_ends_at<>end_at) then
     raise sqlstate 'PT409' using message='roulette_ticket_expired'; end if;
   select * into existing from public.weekly_roulette_draws where trainer_id=tid
     and period_start<end_at and week_ends_at>start_at order by created_at,id limit 1;
   if existing.id is not null then
     if not exists(select 1 from public.weekly_roulette_configurations where id=requested) then
       raise sqlstate 'PT409' using message='roulette_configuration_changed'; end if;
     insert into public.weekly_roulette_tickets(trainer_id,idempotency_key,requested_configuration_id,settings_revision,
       period_start,week_ends_at,draw_id) values(tid,key,requested,settings.revision,start_at,end_at,existing.id)
       on conflict(trainer_id,idempotency_key) do update set draw_id=excluded.draw_id;
     return jsonb_build_object('receipt',public.roulette_receipt(existing.id));
   end if;
   if settings.configuration_id<>requested then raise sqlstate 'PT409' using message='roulette_configuration_changed'; end if;
   insert into public.weekly_roulette_tickets(trainer_id,idempotency_key,requested_configuration_id,settings_revision,
     period_start,week_ends_at) values(tid,key,requested,settings.revision,start_at,end_at)
     on conflict(trainer_id,idempotency_key) do update set settings_revision=excluded.settings_revision
     returning * into ticket;
   return jsonb_build_object('ticket',jsonb_build_object('ticket_id',ticket.id,'trainer_id',tid,
     'configuration_id',requested,'idempotency_key',key,'settings_revision',ticket.settings_revision,
     'period_start',ticket.period_start,'week_ends_at',ticket.week_ends_at,'server_time',at_time,'catalog',cfg));
 end if;

 if settings.configuration_id<>requested or not public.roulette_integer(r->'settings_revision',1,9223372036854775807)
   or settings.revision<>(r->>'settings_revision')::bigint or ticket.settings_revision<>settings.revision then
   raise sqlstate 'PT409' using message='roulette_configuration_changed'; end if;
 if at_time<ticket.period_start or at_time>=ticket.week_ends_at or ticket.period_start<>start_at or ticket.week_ends_at<>end_at then
   raise sqlstate 'PT409' using message='roulette_ticket_expired'; end if;
 if not public.roulette_integer(r->'tier_roll',0,9999) then
   raise sqlstate 'PT422' using message='roulette_invalid_entropy'; end if;
 tier_position:=(r->>'tier_roll')::integer; cumulative:=0;
 for t in select value from jsonb_array_elements(cfg->'tiers') loop
   cumulative:=cumulative+(t->>'weight')::integer;
   if tier_position<cumulative then chosen_tier:=t; exit; end if;
 end loop;
 select sum((value->>'weight')::bigint) into total from jsonb_array_elements(chosen_tier->'rewards');
 if not public.roulette_integer(r->'reward_roll',0,total-1) then
   raise sqlstate 'PT422' using message='roulette_invalid_entropy'; end if;
 reward_position:=(r->>'reward_roll')::bigint; cumulative:=0;
 for reward in select value from jsonb_array_elements(chosen_tier->'rewards') loop
   cumulative:=cumulative+(reward->>'weight')::bigint;
   if reward_position<cumulative then chosen_reward:=reward; exit; end if;
 end loop;
 if chosen_reward is null then raise sqlstate 'PT422' using message='roulette_invalid_configuration'; end if;
 insert into public.weekly_roulette_draws(trainer_id,configuration_id,period_start,week_ends_at,reward)
   values(tid,requested,start_at,end_at,(chosen_reward-'weight'-'reference')||jsonb_build_object('tier',chosen_tier->>'tier')
     ||case when chosen_reward ? 'icon' then jsonb_build_object('icon','/'||(chosen_reward->>'icon')) else '{}'::jsonb end)
   returning id into draw_uuid;
 insert into public.weekly_roulette_reward_outbox(draw_id,reward_reference) values(draw_uuid,chosen_reward->'reference');
 update public.weekly_roulette_tickets set draw_id=draw_uuid where trainer_id=tid and idempotency_key=key;
 return jsonb_build_object('receipt',public.roulette_receipt(draw_uuid));
exception when invalid_text_representation or numeric_value_out_of_range or invalid_parameter_value then
 raise sqlstate 'PT422' using message='roulette_invalid_request';
end $$;

revoke all on function public.roulette_object_keys(jsonb,text[],text[]),public.roulette_integer(jsonb,bigint,bigint),
 public.roulette_validate_catalog(jsonb),public.roulette_week_window(timestamptz,text),
 public.roulette_immutable_history(),public.roulette_receipt(uuid),public.api_weekly_roulette(jsonb)
 from public,anon,authenticated,service_role;
grant execute on function public.api_weekly_roulette(jsonb) to service_role;
comment on function public.api_weekly_roulette(jsonb) is
 'UNMOUNTED PROPOSAL: verified server actor only; catalog/tickets/private entropy never exposed to browsers. No reward delivery consumer.';
commit;
