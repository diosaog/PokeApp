-- Automatic two-badge eggs. Draws and attempts are retained independently;
-- releasing an unapplied claim never changes the drawn individual.
begin;

create table public.badge_egg_rewards (
 id uuid primary key default gen_random_uuid(),
 season_id uuid not null,
 trainer_id uuid not null,
 threshold integer not null check(threshold in (2,4,6,8)),
 earned_save_file_id uuid not null references public.save_files(id),
 earned_identity_revision_id uuid not null references public.pokemon_identity_revisions(id),
 spec jsonb check(spec is null or jsonb_typeof(spec)='object'),
 draw_context jsonb,
 created_at timestamptz not null default clock_timestamp(),
 drawn_at timestamptz,
 completed_at timestamptz,
 unique(season_id,trainer_id,threshold),
 foreign key(season_id,trainer_id) references public.season_players(season_id,trainer_id),
 check((spec is null)=(drawn_at is null)),
 check(completed_at is null or spec is not null)
);
create table public.badge_egg_operations (
 operation_id uuid primary key,
 reward_id uuid not null references public.badge_egg_rewards(id),
 season_id uuid not null,
 trainer_id uuid not null,
 save_file_id uuid not null references public.save_files(id),
 identity_revision_id uuid not null references public.pokemon_identity_revisions(id),
 source_sha256 text not null check(source_sha256 ~ '^[a-f0-9]{64}$'),
 intent jsonb not null check(jsonb_typeof(intent)='object'),
 status text not null check(status in ('RESERVED','COMPLETED','RELEASED')),
 output_sha256 text check(output_sha256 is null or output_sha256 ~ '^[a-f0-9]{64}$'),
 result jsonb,
 reserved_at timestamptz not null default clock_timestamp(),
 finished_at timestamptz,
 foreign key(season_id,trainer_id) references public.season_players(season_id,trainer_id),
 check((status='RESERVED')=(finished_at is null)),
 check(status<>'COMPLETED' or (output_sha256 is not null and result is not null))
);
create unique index badge_egg_reward_reserved on public.badge_egg_operations(reward_id) where status='RESERVED';
create unique index badge_egg_trainer_reserved on public.badge_egg_operations(season_id,trainer_id) where status='RESERVED';
create unique index badge_egg_reward_completed on public.badge_egg_operations(reward_id) where status='COMPLETED';
alter table public.badge_egg_rewards enable row level security;
alter table public.badge_egg_rewards force row level security;
alter table public.badge_egg_operations enable row level security;
alter table public.badge_egg_operations force row level security;
revoke all on public.badge_egg_rewards,public.badge_egg_operations from public,anon,authenticated,service_role;

create function public.badge_egg_reward_immutable() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if (new.id,new.season_id,new.trainer_id,new.threshold,new.earned_save_file_id,new.earned_identity_revision_id,new.created_at)
  is distinct from (old.id,old.season_id,old.trainer_id,old.threshold,old.earned_save_file_id,old.earned_identity_revision_id,old.created_at)
  or (old.spec is not null and (new.spec,new.draw_context,new.drawn_at) is distinct from (old.spec,old.draw_context,old.drawn_at))
  or (old.completed_at is not null and new.completed_at is distinct from old.completed_at) then
  raise exception 'badge_egg_reward_immutable';
 end if;
 return new;
end $$;
create trigger badge_egg_reward_immutable before update on public.badge_egg_rewards
 for each row execute function public.badge_egg_reward_immutable();

create function public.settle_observed_badge_eggs(sid uuid,tid uuid) returns integer
language plpgsql security definer set search_path='' as $$
declare p public.season_players; s public.save_files; h public.pokemon_identity_revisions;
 parsed public.parsed_saves; native jsonb; badges integer; inserted integer;
begin
 select * into p from public.season_players where season_id=sid and trainer_id=tid for update;
 if p.id is null or p.status<>'active' or not exists(select 1 from public.trainers where id=tid and globally_enabled)
  or not exists(select 1 from public.seasons where id=sid and status='active') then return 0; end if;
 select * into s from public.save_files where id=p.current_save_file_id and season_id=sid and trainer_id=tid;
 select * into h from public.pokemon_identity_revisions where season_id=sid and trainer_id=tid order by revision_number desc limit 1;
 if s.id is null or h.save_file_id is distinct from s.id then return 0; end if;
 select * into parsed from public.parsed_saves where id=h.parsed_save_id and save_file_id=s.id;
 native=public.observed_native_progress(s,parsed,tid);
 if parsed.payload->>'game' not in ('X','Y','OR','AS') or native->>'model' is distinct from 'gym_badges' then return 0; end if;
 select count(*) into badges from jsonb_array_elements(native->'badge_flags') flag where flag='true'::jsonb;
 insert into public.badge_egg_rewards(season_id,trainer_id,threshold,earned_save_file_id,earned_identity_revision_id)
  select sid,tid,n,s.id,h.id from (values(2),(4),(6),(8)) thresholds(n) where n<=badges on conflict do nothing;
 get diagnostics inserted=row_count;
 return inserted;
end $$;
alter function public.settle_observed_progress_rewards(uuid,uuid) rename to settle_observed_progress_rewards_v093;
create function public.settle_observed_progress_rewards(sid uuid,tid uuid) returns integer
language plpgsql security definer set search_path='' as $$
declare paid integer;
begin
 paid=public.settle_observed_progress_rewards_v093(sid,tid);
 perform public.settle_observed_badge_eggs(sid,tid);
 return paid;
end $$;

-- All accepted revisions count, including dead boxes, traded/stolen individuals
-- and species no longer present. Never use a browser's collection as authority.
create function public.badge_egg_history_species(sid uuid,tid uuid) returns jsonb
language sql stable security definer set search_path='' as $$
 select coalesce(jsonb_agg(species order by species),'[]'::jsonb) from (
  select distinct (regexp_match(pokemon->>'species','#([0-9]+)$'))[1]::integer species
  from public.pokemon_identity_revisions h join public.parsed_saves p on p.id=h.parsed_save_id and p.save_file_id=h.save_file_id
  cross join lateral (
   select item->'pokemon' pokemon from jsonb_array_elements(coalesce(p.payload->'party','[]'::jsonb)) item
   union all select slot->'pokemon' from jsonb_array_elements(coalesce(p.payload->'boxes','[]'::jsonb)) box,
    lateral jsonb_array_elements(coalesce(box->'slots','[]'::jsonb)) slot
  ) slots where h.season_id=sid and h.trainer_id=tid
 ) species where species is not null and species between 1 and 807;
$$;

create function public.badge_egg_receipt(g public.badge_egg_rewards,o public.badge_egg_operations) returns jsonb
language sql stable security definer set search_path='' as $$
 select jsonb_build_object('reward_id',g.id,'season_id',g.season_id,'trainer_id',g.trainer_id,'threshold',g.threshold,
  'status',case when o.status='COMPLETED' then 'COMPLETED' when o.status='RESERVED' then 'RESERVED' else 'PENDING' end,
  'operation_id',o.operation_id,'source_sha256',o.source_sha256,'identity_revision_id',o.identity_revision_id,
  'save_file_id',o.save_file_id,'spec',g.spec,'intent',o.intent,'output_sha256',o.output_sha256,
  'claim_released',coalesce(o.status='RELEASED',false),'created_at',g.created_at,'reserved_at',o.reserved_at,
  'completed_at',case when o.status='COMPLETED' then o.finished_at else null end,'blocked_reason',null);
$$;

create function public.badge_egg_context(sid uuid,tid uuid,gid uuid) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare c jsonb; history jsonb; reserved jsonb; fingerprint text;
begin
 c=public.training_context(sid,tid);
 if c#>>'{payload,game}' not in ('X','Y','OR','AS') then raise sqlstate 'PT409' using message='egg_reward_game_unsupported'; end if;
 history=public.badge_egg_history_species(sid,tid);
 select coalesce(jsonb_agg(jsonb_build_object('reward_id',g.id,'spec',g.spec) order by g.id),'[]'::jsonb) into reserved
  from public.badge_egg_rewards g where g.season_id=sid and g.trainer_id=tid and g.id is distinct from gid and g.spec is not null;
 fingerprint=encode(sha256(convert_to(jsonb_build_object('revision',c#>'{revision,id}','history',history,'draws',reserved)::text,'UTF8')),'hex');
 return c||jsonb_build_object('history_species',history,'prior_draws',reserved,'context_hash',fingerprint);
end $$;

create function public.badge_egg_assert_available(sid uuid,tid uuid) returns void
language plpgsql security definer set search_path='' as $$
begin
 perform public.training_assert_available(sid,tid);
 if exists(select 1 from public.season_players where season_id=sid and trainer_id=tid and dead_box_number=6) then
  raise sqlstate 'PT409' using message='egg_reward_box6_is_dead_box'; end if;
 if exists(select 1 from public.training_operations where season_id=sid and trainer_id=tid and status='RESERVED')
  or exists(select 1 from public.item_delivery_corrections where season_id=sid and trainer_id=tid and status='RESERVED') then
  raise sqlstate 'PT409' using message='egg_reward_save_busy'; end if;
end $$;

create function public.api_badge_egg_operation(r jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare sid uuid=(r->>'season_id')::uuid; tid uuid=(r->>'trainer_id')::uuid; gid uuid=(r->>'reward_id')::uuid;
 op uuid=(r->>'operation_id')::uuid; action text=r->>'operation'; g public.badge_egg_rewards; o public.badge_egg_operations;
 c jsonb; identity jsonb; v_spec jsonb; v_result jsonb;
begin
 if not exists(select 1 from public.season_players p join public.trainers t on t.id=p.trainer_id
   where p.season_id=sid and p.trainer_id=tid and t.globally_enabled) then
  raise sqlstate 'PT403' using message='egg_reward_participant_required'; end if;
 if action='list' then
  c=public.badge_egg_context(sid,tid,null);
  return jsonb_build_object('season_id',sid,'trainer_id',tid,'source_sha256',c#>'{save,sha256}',
   'identity_revision_id',c#>'{revision,id}','items',coalesce((select jsonb_agg(public.badge_egg_receipt(q,a) order by q.threshold)
    from public.badge_egg_rewards q left join lateral (select * from public.badge_egg_operations x
     where x.reward_id=q.id and x.status in ('RESERVED','COMPLETED') order by x.reserved_at desc limit 1) a on true
    where q.season_id=sid and q.trainer_id=tid),'[]'::jsonb));
 end if;
 if action='context' then return public.badge_egg_context(sid,tid,gid); end if;
 if action not in ('load','reserve','release','complete') or gid is null then
  raise sqlstate 'PT422' using message='egg_reward_invalid_request'; end if;
 if action='load' then
  select * into g from public.badge_egg_rewards where id=gid and season_id=sid and trainer_id=tid;
  if g.id is null then raise sqlstate 'PT404' using message='egg_reward_not_found'; end if;
  select * into o from public.badge_egg_operations where reward_id=gid and (op is null or operation_id=op)
   and (op is not null or status in ('RESERVED','COMPLETED')) order by reserved_at desc limit 1;
  if op is not null and o.operation_id is null then raise sqlstate 'PT404' using message='egg_reward_operation_not_found'; end if;
  return public.badge_egg_receipt(g,o);
 end if;
 if op is null then raise sqlstate 'PT422' using message='egg_reward_invalid_request'; end if;
 -- Use accepted-save lock order before the entitlement lock to serialize
 -- source promotion, competing native operations and other device claims.
 select s.metadata->'save_identity' into identity from public.season_players p
  join public.save_files s on s.id=p.current_save_file_id where p.season_id=sid and p.trainer_id=tid;
 if identity is not null then perform pg_advisory_xact_lock(hashtextextended(sid::text||identity::text,0)); end if;
 perform 1 from public.seasons where id=sid for share;
 perform 1 from public.season_players where season_id=sid and trainer_id=tid for update;
 select * into g from public.badge_egg_rewards where id=gid and season_id=sid and trainer_id=tid for update;
 if g.id is null then raise sqlstate 'PT404' using message='egg_reward_not_found'; end if;
 select * into o from public.badge_egg_operations where operation_id=op for update;
 if o.operation_id is not null and (o.reward_id<>gid or o.season_id<>sid or o.trainer_id<>tid) then
  raise sqlstate 'PT409' using message='egg_reward_idempotency_conflict'; end if;
 if action='release' then
  if o.operation_id is null then raise sqlstate 'PT404' using message='egg_reward_operation_not_found'; end if;
  if o.status='COMPLETED' then return public.badge_egg_receipt(g,o); end if;
  update public.badge_egg_operations set status='RELEASED',finished_at=coalesce(finished_at,clock_timestamp())
   where operation_id=op returning * into o;
  return public.badge_egg_receipt(g,o);
 end if;
 if action='reserve' and o.operation_id is not null then
  if o.source_sha256 is distinct from r->>'source_sha256' or o.identity_revision_id::text is distinct from r->>'identity_revision_id' then
   raise sqlstate 'PT409' using message='egg_reward_idempotency_conflict'; end if;
  return public.badge_egg_receipt(g,o);
 end if;
 if action='complete' then
  if o.operation_id is null then raise sqlstate 'PT404' using message='egg_reward_operation_not_found'; end if;
  if o.status='COMPLETED' then
   if o.output_sha256 is distinct from r->>'output_sha256' then raise sqlstate 'PT409' using message='egg_reward_idempotency_conflict'; end if;
   return public.badge_egg_receipt(g,o);
  end if;
  if o.status<>'RESERVED' then raise sqlstate 'PT409' using message='egg_reward_not_reserved'; end if;
 end if;
 c=public.badge_egg_context(sid,tid,gid);
 perform public.badge_egg_assert_available(sid,tid);
 if action='reserve' then
  if g.completed_at is not null then raise sqlstate 'PT409' using message='egg_reward_already_completed'; end if;
  if exists(select 1 from public.badge_egg_operations where season_id=sid and trainer_id=tid and status='RESERVED') then
   raise sqlstate 'PT409' using message='egg_reward_claimed'; end if;
  if r->>'source_sha256' is distinct from c#>>'{save,sha256}'
   or r->>'save_file_id' is distinct from c#>>'{save,id}'
   or r->>'identity_revision_id' is distinct from c#>>'{revision,id}' then
   raise sqlstate 'PT409' using message='egg_reward_source_changed'; end if;
  if r->>'context_hash' is distinct from c->>'context_hash' then raise sqlstate 'PT409' using message='egg_reward_draw_context_changed'; end if;
  v_spec=r->'spec';
  if jsonb_typeof(v_spec) is distinct from 'object'
   or v_spec-array['schema_version','catalog_version','pool_hash','species_id','egg_seed','awarded_on']<>'{}'::jsonb
   or not(v_spec ?& array['schema_version','catalog_version','pool_hash','species_id','egg_seed','awarded_on'])
   or v_spec->'schema_version'<>'1'::jsonb or (v_spec->>'species_id')::integer not between 1 and 721
   or v_spec->>'egg_seed' !~ '^[a-f0-9]{64}$' or v_spec->>'pool_hash' !~ '^[a-f0-9]{64}$'
   or length(v_spec->>'catalog_version') not between 1 and 100
   or v_spec->>'awarded_on' !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
   or jsonb_typeof(r->'eligible_pool') is distinct from 'array'
   or not(r->'eligible_pool' @> jsonb_build_array((v_spec->>'species_id')::integer)) then
   raise sqlstate 'PT422' using message='egg_reward_invalid_spec'; end if;
  perform (v_spec->>'awarded_on')::date;
  if g.spec is not null and g.spec is distinct from v_spec then raise sqlstate 'PT409' using message='egg_reward_draw_immutable'; end if;
  if r#>>'{intent,expected_sha256}' is distinct from c#>>'{save,sha256}'
   or r#>>'{intent,game}' is distinct from c#>>'{payload,game}'
   or r#>>'{intent,mutation,kind}' is distinct from 'grant_badge_egg'
   or r#>>'{intent,mutation,reward_id}' is distinct from gid::text
   or r#>'{intent,mutation,species_id}' is distinct from v_spec->'species_id'
   or r#>'{intent,mutation,egg_seed}' is distinct from v_spec->'egg_seed'
   or r#>'{intent,mutation,awarded_on}' is distinct from v_spec->'awarded_on' then
   raise sqlstate 'PT422' using message='egg_reward_invalid_spec'; end if;
  if g.spec is null then
   update public.badge_egg_rewards set spec=v_spec,draw_context=jsonb_build_object('history_species',c->'history_species',
     'prior_draws',c->'prior_draws','context_hash',c->'context_hash','eligible_pool',r->'eligible_pool'),drawn_at=clock_timestamp()
    where id=gid returning * into g;
  end if;
  insert into public.badge_egg_operations(operation_id,reward_id,season_id,trainer_id,save_file_id,identity_revision_id,
   source_sha256,intent,status) values(op,gid,sid,tid,(r->>'save_file_id')::uuid,(r->>'identity_revision_id')::uuid,
   r->>'source_sha256',r->'intent','RESERVED') returning * into o;
  return public.badge_egg_receipt(g,o);
 end if;
 if c#>>'{save,id}' is distinct from o.save_file_id::text or c#>>'{revision,id}' is distinct from o.identity_revision_id::text
  or c#>>'{save,sha256}' is distinct from o.source_sha256 then raise sqlstate 'PT409' using message='egg_reward_source_changed'; end if;
 if r->>'output_sha256' is null or r->>'output_sha256' !~ '^[a-f0-9]{64}$' or r->>'output_sha256'=o.source_sha256
  or r#>>'{registration,sha256}' is distinct from r->>'output_sha256'
  or r#>>'{registration,expected_save_id}' is distinct from o.save_file_id::text then
  raise sqlstate 'PT422' using message='egg_reward_verification_required'; end if;
 -- A new identity/provenance helper is added below with the restricted egg
 -- reconciliation contract. It runs in this same transaction before ingestion.
 update public.badge_egg_operations set status='COMPLETED',output_sha256=r->>'output_sha256',
  finished_at=clock_timestamp(),result=r->'result' where operation_id=op returning * into o;
 update public.badge_egg_rewards set completed_at=o.finished_at where id=gid returning * into g;
 perform public.badge_egg_record_provenance(r->'registration');
 v_result=public.api_register_save((r->'registration')||jsonb_build_object('operation','register'));
 update public.badge_egg_operations set result=coalesce(r->'result','{}'::jsonb)||jsonb_build_object('registration',v_result)
  where operation_id=op returning * into o;
 return public.badge_egg_receipt(g,o);
end $$;

-- No ordinary sync or competing physical writer may invalidate a reserved
-- exact-source operation. Completion changes status in its own transaction.
alter function public.api_register_save(jsonb) rename to api_register_save_v093;
create function public.api_register_save(p_request jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
begin
 if p_request->>'operation'='register' then
  perform pg_advisory_xact_lock(hashtextextended((p_request->>'season_id')||(p_request->'save_identity')::text,0));
  perform 1 from public.seasons where id=(p_request->>'season_id')::uuid for share;
  perform 1 from public.season_players where season_id=(p_request->>'season_id')::uuid
   and trainer_id=(p_request->>'trainer_id')::uuid for update;
  if exists(select 1 from public.badge_egg_operations where season_id=(p_request->>'season_id')::uuid
    and trainer_id=(p_request->>'trainer_id')::uuid and status='RESERVED') then
   raise sqlstate 'PT409' using message='egg_reward_reconciliation_required'; end if;
 end if;
 if p_request->>'operation'='context' then
  return public.api_register_save_v093(p_request)||jsonb_build_object('badge_egg_provenance',
   public.badge_egg_provenance_context((p_request->>'season_id')::uuid,(p_request->>'trainer_id')::uuid));
 end if;
 return public.api_register_save_v093(p_request);
end $$;
create function public.badge_egg_guard_competing_write() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 perform 1 from public.season_players where season_id=new.season_id and trainer_id=new.trainer_id for update;
 if exists(select 1 from public.badge_egg_operations where season_id=new.season_id and trainer_id=new.trainer_id and status='RESERVED') then
  raise sqlstate 'PT409' using message='egg_reward_save_busy'; end if;
 return new;
end $$;
create trigger badge_egg_guard_lock before insert or update on public.team_locks for each row execute function public.badge_egg_guard_competing_write();
create trigger badge_egg_guard_item before insert or update on public.item_use_authorizations for each row execute function public.badge_egg_guard_competing_write();
create trigger badge_egg_guard_transfer before insert or update on public.item_use_transfer_legs for each row execute function public.badge_egg_guard_competing_write();
create trigger badge_egg_guard_delivery before insert or update on public.item_deliveries for each row execute function public.badge_egg_guard_competing_write();
create trigger badge_egg_guard_training before insert or update on public.training_operations for each row execute function public.badge_egg_guard_competing_write();
create trigger badge_egg_guard_correction before insert or update on public.item_delivery_corrections for each row execute function public.badge_egg_guard_competing_write();

alter function public.lifecycle_physical_counts(uuid) rename to lifecycle_physical_counts_v093;
create function public.lifecycle_physical_counts(sid uuid) returns jsonb
language sql stable security definer set search_path='' as $$
 select jsonb_set(c,'{open_item_uses}',to_jsonb((c->>'open_item_uses')::bigint+
  (select count(*) from public.badge_egg_operations where season_id=sid and status='RESERVED')))
 from (select public.lifecycle_physical_counts_v093(sid) c) old_counts;
$$;
create function public.badge_egg_guard_context_transition() returns trigger
language plpgsql security definer set search_path='' as $$
declare sid uuid; tid uuid;
begin
 if tg_table_name='season_players' then
  sid=old.season_id; tid=old.trainer_id;
  if new.status is not distinct from old.status and new.dead_box_number=old.dead_box_number
   and new.current_save_file_id is not distinct from old.current_save_file_id then return new; end if;
 elsif tg_table_name='seasons' then sid=old.id;
  if new.status is not distinct from old.status then return new; end if;
 else sid=old.season_id;
  if new.status is not distinct from old.status then return new; end if;
 end if;
 if exists(select 1 from public.badge_egg_operations where season_id=sid and status='RESERVED'
  and (tid is null or trainer_id=tid)) then raise sqlstate 'PT409' using message='egg_reward_save_busy'; end if;
 return new;
end $$;
create trigger badge_egg_guard_player_context before update of status,dead_box_number,current_save_file_id on public.season_players
 for each row execute function public.badge_egg_guard_context_transition();
create trigger badge_egg_guard_season_context before update of status on public.seasons
 for each row execute function public.badge_egg_guard_context_transition();
create trigger badge_egg_guard_matchday_context before update of status on public.matchdays
 for each row execute function public.badge_egg_guard_context_transition();

-- Provenance is private authority, never a field accepted from a Launcher.
create table public.badge_egg_provenance (
 reward_id uuid primary key references public.badge_egg_rewards(id),
 season_id uuid not null references public.seasons(id),
 trainer_id uuid not null references public.trainers(id),
 pokemon_entity_id uuid not null unique references public.pokemon_entities(id) deferrable initially deferred,
 egg_evidence jsonb not null check(jsonb_typeof(egg_evidence)='object'),
 created_at timestamptz not null default clock_timestamp()
);
alter table public.badge_egg_provenance enable row level security;
alter table public.badge_egg_provenance force row level security;
revoke all on public.badge_egg_provenance from public,anon,authenticated,service_role;

create function public.badge_egg_record_provenance(r jsonb) returns void
language plpgsql security definer set search_path='' as $$
declare proof jsonb=r->'badge_egg_provenance'; g public.badge_egg_rewards;
 o public.badge_egg_operations; b jsonb; e jsonb; p jsonb;
begin
 select * into g from public.badge_egg_rewards where id=(proof->>'reward_id')::uuid for update;
 select * into o from public.badge_egg_operations where reward_id=g.id and status='COMPLETED';
 e=proof->'egg_evidence';
 select value into b from jsonb_array_elements(r#>'{identity_plan,bindings}') where
  value->>'pokemon_entity_id'=proof->>'pokemon_entity_id' and value->>'source'='box'
  and value->>'box_number'='6' and value->>'outcome'='NEW';
 select slot->'pokemon' into p from jsonb_array_elements(r#>'{payload,boxes}') box,
  lateral jsonb_array_elements(box->'slots') slot where box->>'box_number'='6'
  and slot->>'slot_number'=b->>'slot_number';
 if g.id is null or o.operation_id is null or g.completed_at is null
  or g.season_id is distinct from (r->>'season_id')::uuid
  or g.trainer_id is distinct from (r->>'trainer_id')::uuid
  or o.output_sha256 is distinct from r->>'sha256'
  or o.save_file_id is distinct from (r->>'expected_save_id')::uuid
  or b is null or b->'evidence' is distinct from e or p->'identity_evidence' is distinct from e
  or e->'schema_version' is distinct from '2'::jsonb or e->'is_egg' is distinct from 'true'::jsonb
  or e->'source_trainer_match' is distinct from 'true'::jsonb
  or e->'met_location' is distinct from '0'::jsonb or e->'met_date' is distinct from 'null'::jsonb
  or e->>'egg_date' is distinct from g.spec->>'awarded_on'
  or (regexp_match(p->>'species','#([0-9]+)$'))[1]::integer is distinct from (g.spec->>'species_id')::integer
  or p->'level' is distinct from '1'::jsonb or p->>'ability' is distinct from 'Ability #54' then
  raise sqlstate 'PT409' using message='egg_reward_provenance_invalid'; end if;
 insert into public.badge_egg_provenance(reward_id,season_id,trainer_id,pokemon_entity_id,egg_evidence)
  values(g.id,g.season_id,g.trainer_id,(proof->>'pokemon_entity_id')::uuid,e);
end $$;

create function public.badge_egg_identity_proven(sid uuid,tid uuid,v jsonb) returns boolean
language sql stable security definer set search_path='' as $$
 select exists(select 1 from public.badge_egg_provenance p
  join public.badge_egg_rewards g on g.id=p.reward_id and g.completed_at is not null
  left join public.pokemon_entities e on e.id=p.pokemon_entity_id
  where p.season_id=sid and ((e.id is null and p.trainer_id=tid) or e.owner_trainer_id=tid)
  and (v->'source_trainer_match'='true'::jsonb or public.transfer_identity_proven(e.id,tid,v))
  and case when e.initial_evidence->'is_egg'='false'::jsonb then
   (e.initial_evidence-'source_trainer_match')=(v-'source_trainer_match')
  when v->'is_egg'='true'::jsonb then v=p.egg_evidence
  else v->'is_egg'='false'::jsonb
   and (v-array['is_egg','met_location','met_level','met_date'])=
       (p.egg_evidence-array['is_egg','met_location','met_level','met_date'])
   and v->'met_level'='1'::jsonb
   and jsonb_typeof(v->'met_location')='number' and (v->>'met_location')::integer between 1 and 65535
   and jsonb_typeof(v->'met_date')='string' and (v->>'met_date')::date >= (p.egg_evidence->>'egg_date')::date
  end);
$$;

create function public.badge_egg_provenance_context(sid uuid,tid uuid) returns jsonb
language sql stable security definer set search_path='' as $$
 select coalesce(jsonb_agg(jsonb_build_object('reward_id',p.reward_id,'pokemon_entity_id',p.pokemon_entity_id,
  'egg_evidence',p.egg_evidence,'current_evidence',coalesce(e.initial_evidence,p.egg_evidence)) order by p.reward_id),'[]'::jsonb)
 from public.badge_egg_provenance p join public.badge_egg_rewards g on g.id=p.reward_id and g.completed_at is not null
 left join public.pokemon_entities e on e.id=p.pokemon_entity_id
 where p.season_id=sid and ((e.id is null and p.trainer_id=tid) or e.owner_trainer_id=tid);
$$;
revoke all on function public.badge_egg_record_provenance(jsonb),public.badge_egg_identity_proven(uuid,uuid,jsonb),
 public.badge_egg_provenance_context(uuid,uuid) from public,anon,authenticated,service_role;

create or replace function public.commit_pokemon_identity_v038(p_request jsonb) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare
  season uuid := (p_request->>'season_id')::uuid;
  trainer uuid := (p_request->>'trainer_id')::uuid;
  save_id uuid := (p_request->>'save_file_id')::uuid;
  head public.pokemon_identity_revisions;
  revision public.pokemon_identity_revisions;
  saved public.save_files;
  parsed public.parsed_saves;
  item jsonb;
  v_evidence jsonb;
  raw_pokemon jsonb;
  entity public.pokemon_entities;
  entity_id uuid;
  candidate_ids uuid[];
  submitted_ids uuid[];
  occurrence_count integer;
  collision_count integer;
  poisoned boolean;
  eligible boolean;
  trainer_match boolean;
  expected_outcome text;
begin
  if p_request->>'identity_schema_version'='1' and p_request->>'reconciliation_version'='1' then
    if p_request->'parsed_payload'->>'generation' in ('6','7')
      or p_request->'parsed_payload'->'identity_policy_version'='2'::jsonb then
      raise sqlstate 'PT409' using message='identity_legacy_native_forbidden'; end if;
    return public.commit_pokemon_identity_legacy_v1(p_request);
  end if;
  if p_request->>'identity_schema_version' is distinct from '2'
    or p_request->>'reconciliation_version' is distinct from '2'
    or jsonb_typeof(p_request->'bindings') is distinct from 'array' then
    raise sqlstate 'PT409' using message='identity_invalid_plan'; end if;

  perform 1 from public.season_players where season_id=season and trainer_id=trainer for update;
  if not found then raise sqlstate 'PT404' using message='identity_player_not_found'; end if;
  select * into saved from public.save_files where id=save_id and season_id=season and trainer_id=trainer for share;
  if not found or saved.deleted_at is not null or saved.parser_status<>'parsed'
    or saved.parser_version is distinct from 'pokeapp-reader/3;pkhex/24.11.11'
    or jsonb_typeof(saved.metadata->'trusted_registration') is distinct from 'object' then
    raise sqlstate 'PT409' using message='identity_save_not_ready'; end if;
  select * into parsed from public.parsed_saves where id=(p_request->>'parsed_save_id')::uuid
    and save_file_id=save_id for share;
  if not found or parsed.status<>'parsed' or parsed.payload is distinct from p_request->'parsed_payload'
    or parsed.parser_version is distinct from saved.parser_version
    or parsed.payload->'identity_policy_version' is distinct from '2'::jsonb
    or parsed.payload->'native_progress'->'schema_version' is distinct from '1'::jsonb
    or saved.metadata->'save_identity'->'trainer' is distinct from parsed.payload->'trainer'
    or saved.metadata->'save_identity'->>'game' is distinct from parsed.payload->>'game'
    or not coalesce(((parsed.payload->'generation'='6'::jsonb and parsed.payload->>'game' in ('X','Y','OR','AS'))
      or (parsed.payload->'generation'='7'::jsonb and parsed.payload->>'game' in ('SN','MN','US','UM'))),false) then
    raise sqlstate 'PT409' using message='identity_parsed_source_changed'; end if;
  if jsonb_typeof(parsed.payload->'party') is distinct from 'array'
    or jsonb_typeof(parsed.payload->'boxes') is distinct from 'array' then
    raise sqlstate 'PT409' using message='identity_incomplete_payload'; end if;
  if jsonb_array_length(parsed.payload->'party')<>6
    or jsonb_array_length(parsed.payload->'boxes')<>(case when parsed.payload->'generation'='6'::jsonb then 31 else 32 end)
    or exists(select 1 from jsonb_array_elements(parsed.payload->'party') with ordinality x(s,n)
      where s->'slot_number' is distinct from to_jsonb(n) or not(s ? 'pokemon')
        or jsonb_typeof(s->'pokemon') not in ('object','null'))
    or exists(select 1 from jsonb_array_elements(parsed.payload->'boxes') with ordinality x(b,n)
      where b->'box_number' is distinct from to_jsonb(n) or jsonb_typeof(b->'slots') is distinct from 'array') then
    raise sqlstate 'PT409' using message='identity_incomplete_payload'; end if;
  if exists(select 1 from jsonb_array_elements(parsed.payload->'boxes') b
      where jsonb_array_length(b->'slots')<>30)
    or exists(select 1 from jsonb_array_elements(parsed.payload->'boxes') b,
      lateral jsonb_array_elements(b->'slots') with ordinality x(s,n)
      where s->'slot_number' is distinct from to_jsonb(n) or not(s ? 'pokemon')
        or jsonb_typeof(s->'pokemon') not in ('object','null')) then
    raise sqlstate 'PT409' using message='identity_incomplete_payload'; end if;
  select count(*) into occurrence_count from (
    select s->'pokemon' p from jsonb_array_elements(parsed.payload->'party') s
    union all select s->'pokemon' from jsonb_array_elements(parsed.payload->'boxes') b,
      lateral jsonb_array_elements(b->'slots') s
  ) occurrences where p is not null and p<>'null'::jsonb;
  if occurrence_count<>jsonb_array_length(p_request->'bindings') then
    raise sqlstate 'PT409' using message='identity_incomplete_plan'; end if;

  select * into revision from public.pokemon_identity_revisions where save_file_id=save_id;
  if found then
    if revision.input_signature is distinct from p_request->>'input_signature'
      or revision.identity_schema_version<>2 or revision.reconciliation_version<>2 then
      raise sqlstate 'PT409' using message='identity_reparse_requires_review'; end if;
  else
    select * into head from public.pokemon_identity_revisions where season_id=season and trainer_id=trainer
      order by revision_number desc limit 1;
    if head.id is distinct from (p_request->>'expected_predecessor_id')::uuid then
      raise sqlstate 'PT409' using message='identity_head_changed'; end if;
    if p_request->>'capture_stream_id' is null or p_request->>'capture_sequence' is null then
      raise sqlstate 'PT409' using message='trusted_capture_order_required'; end if;
    if head.id is not null and (head.capture_stream_id is distinct from (p_request->>'capture_stream_id')::uuid
      or head.capture_sequence >= (p_request->>'capture_sequence')::bigint
      or saved.uploaded_at <= (select uploaded_at from public.save_files where id=head.save_file_id)) then
      raise sqlstate 'PT409' using message='identity_out_of_order'; end if;
    insert into public.pokemon_identity_revisions(season_id,trainer_id,save_file_id,parsed_save_id,
      predecessor_id,revision_number,capture_stream_id,capture_sequence,input_signature,
      identity_schema_version,reconciliation_version)
    values(season,trainer,save_id,parsed.id,head.id,coalesce(head.revision_number,0)+1,
      (p_request->>'capture_stream_id')::uuid,(p_request->>'capture_sequence')::bigint,
      p_request->>'input_signature',2,2) returning * into revision;

    for item in select value from jsonb_array_elements(p_request->'bindings') loop
      raw_pokemon := null;
      if item->>'source'='party' then
        select s->'pokemon' into raw_pokemon from jsonb_array_elements(parsed.payload->'party') s
          where s->>'slot_number'=item->>'slot_number';
      elsif item->>'source'='box' then
        select s->'pokemon' into raw_pokemon from jsonb_array_elements(parsed.payload->'boxes') b,
          lateral jsonb_array_elements(b->'slots') s where b->>'box_number'=item->>'box_number'
          and s->>'slot_number'=item->>'slot_number';
      end if;
      v_evidence := item->'evidence';
      if raw_pokemon is null or raw_pokemon->'identity_evidence' is distinct from v_evidence
        or v_evidence->'schema_version' is distinct from '2'::jsonb
        or v_evidence->'format' is distinct from parsed.payload->'generation'
        or jsonb_typeof(item->'candidate_entity_ids') is distinct from 'array'
        or jsonb_typeof(v_evidence->'is_egg') is distinct from 'boolean'
        or raw_pokemon->'is_egg' is distinct from v_evidence->'is_egg'
        or jsonb_typeof(v_evidence->'source_trainer_match') is distinct from 'boolean'
        or jsonb_typeof(v_evidence->'pid') is distinct from 'number'
        or jsonb_typeof(v_evidence->'encryption_constant') is distinct from 'number'
        or (v_evidence->>'pid')::numeric not between 0 and 4294967295
        or (v_evidence->>'encryption_constant')::numeric not between 0 and 4294967295
        or (v_evidence->>'pid') !~ '^[0-9]+$' or (v_evidence->>'encryption_constant') !~ '^[0-9]+$'
        or exists(select 1 from (values
            ('ot_tid',0,65535),('ot_sid',0,65535),('origin_version',1,255),
            ('language',1,255),('ot_gender',0,1)) limits(field,minimum,maximum)
          where jsonb_typeof(v_evidence->field) is distinct from 'number'
            or (v_evidence->>field) !~ '^[0-9]+$'
            or (v_evidence->>field)::numeric not between minimum and maximum)
        or jsonb_typeof(v_evidence->'ot_name') is distinct from 'string'
        or btrim(v_evidence->>'ot_name')=''
        or exists(select 1 from (values ('met_location',65535),('met_level',100),
            ('egg_location',65535)) limits(field,maximum)
          where v_evidence->field is null or (v_evidence->field<>'null'::jsonb and
            (jsonb_typeof(v_evidence->field) is distinct from 'number'
              or (v_evidence->>field) !~ '^[0-9]+$'
              or (v_evidence->>field)::numeric not between 0 and maximum)))
        or exists(select 1 from (values ('met_date'),('egg_date')) dates(field)
          where v_evidence->field is null or (v_evidence->field<>'null'::jsonb and
            (jsonb_typeof(v_evidence->field) is distinct from 'string'
              or (v_evidence->>field) !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')))
        or jsonb_typeof(v_evidence->'ivs') is distinct from 'array'
        or jsonb_array_length(v_evidence->'ivs')<>6
        or exists(select 1 from jsonb_array_elements(v_evidence->'ivs') iv
          where jsonb_typeof(iv)<>'number' or iv::text !~ '^([0-9]|[12][0-9]|3[01])$')
        or item->'legacy_fingerprints' is distinct from '[]'::jsonb then
        raise sqlstate 'PT409' using message='identity_evidence_source_mismatch'; end if;
      -- Invalid calendar dates fail the transaction even when all shape guards pass.
      perform (v_evidence->>'met_date')::date, (v_evidence->>'egg_date')::date;
      trainer_match := coalesce(
        v_evidence->'ot_name'=parsed.payload->'trainer'->'name'
        and v_evidence->'ot_tid'=parsed.payload->'trainer'->'tid'
        and v_evidence->'ot_sid'=parsed.payload->'trainer'->'sid'
        and v_evidence->'ot_gender'=parsed.payload->'trainer'->'gender'
        and v_evidence->'language'=parsed.payload->'trainer'->'language',false);
      if v_evidence->'source_trainer_match' is distinct from to_jsonb(trainer_match) then
        raise sqlstate 'PT409' using message='identity_trainer_evidence_mismatch'; end if;

      select coalesce(array_agg(e.id order by e.id),'{}'::uuid[]) into candidate_ids
      from public.pokemon_entities e where e.season_id=season and e.owner_trainer_id=trainer
        and (e.initial_evidence->'pid'=v_evidence->'pid'
          or e.initial_evidence->'encryption_constant'=v_evidence->'encryption_constant');
      select count(*) into collision_count from jsonb_array_elements(p_request->'bindings') b
        where b->'evidence'->'pid'=v_evidence->'pid'
          or b->'evidence'->'encryption_constant'=v_evidence->'encryption_constant';
      select exists(select 1 from public.pokemon_observations o
        where o.season_id=season and o.trainer_id=trainer and o.outcome='AMBIGUOUS'
          and o.revision_id<>revision.id and (o.evidence->'pid'=v_evidence->'pid'
            or o.evidence->'encryption_constant'=v_evidence->'encryption_constant')) into poisoned;
      poisoned := poisoned or public.transfer_foreign_collision(season,trainer,v_evidence);
      eligible := coalesce((trainer_match or (cardinality(candidate_ids)=1 and public.transfer_identity_proven(candidate_ids[1],trainer,v_evidence))) and v_evidence->'is_egg'='false'::jsonb
        and v_evidence->'egg_location'='0'::jsonb and v_evidence->'egg_date'='null'::jsonb
        and jsonb_typeof(v_evidence->'met_location')='number'
        and (v_evidence->>'met_location')::integer between 1 and 65535
        and jsonb_typeof(v_evidence->'met_level')='number'
        and (v_evidence->>'met_level')::integer between 1 and 100
        and jsonb_typeof(v_evidence->'met_date')='string'
        and (v_evidence->>'met_date') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$',false)
        or public.badge_egg_identity_proven(season,trainer,v_evidence);
      expected_outcome := 'AMBIGUOUS';
      if eligible and collision_count=1 and not poisoned then
        if cardinality(candidate_ids)=0 then expected_outcome := 'NEW';
        elsif cardinality(candidate_ids)=1 then
          select * into entity from public.pokemon_entities where id=candidate_ids[1] for update;
          if entity.identity_status='unambiguous' and entity.identity_schema_version=2
            and ((entity.initial_evidence=v_evidence and entity.candidate_key=item->>'candidate_key')
              or public.transfer_identity_proven(entity.id,trainer,v_evidence)
              or public.badge_egg_identity_proven(season,trainer,v_evidence)) then
            -- The first real hatch freezes its met facts. Later changes must
            -- match this exact identity, including after audited IV training.
            if entity.initial_evidence->'is_egg'='true'::jsonb
              and v_evidence->'is_egg'='false'::jsonb
              and public.badge_egg_identity_proven(season,trainer,v_evidence) then
              update public.pokemon_entities set initial_evidence=v_evidence,
                candidate_key=item->>'candidate_key',updated_at=now() where id=entity.id;
            end if;
            expected_outcome := 'MATCHED';
          end if;
        end if;
      end if;
      if item->>'outcome' is distinct from expected_outcome then
        raise sqlstate 'PT409' using message='identity_invalid_binding'; end if;
      entity_id := (item->>'pokemon_entity_id')::uuid;
      select coalesce(array_agg(value::uuid order by value::uuid),'{}'::uuid[]) into submitted_ids
        from jsonb_array_elements_text(item->'candidate_entity_ids');
      if expected_outcome='NEW' then
        if entity_id is null or cardinality(submitted_ids)<>0 then
          raise sqlstate 'PT409' using message='identity_invalid_binding'; end if;
        insert into public.pokemon_entities(id,season_id,owner_trainer_id,identity_status,
          identity_schema_version,candidate_key,initial_evidence)
        values(entity_id,season,trainer,'unambiguous',2,item->>'candidate_key',v_evidence);
      elsif expected_outcome='MATCHED' then
        if entity_id is distinct from candidate_ids[1] or cardinality(submitted_ids)<>0 then
          raise sqlstate 'PT409' using message='identity_invalid_binding'; end if;
      else
        if entity_id is not null or submitted_ids is distinct from candidate_ids then
          raise sqlstate 'PT409' using message='identity_invalid_candidate'; end if;
        update public.pokemon_entities set identity_status='ambiguous',updated_at=now()
          where id=any(candidate_ids) and season_id=season and owner_trainer_id=trainer;
      end if;
      insert into public.pokemon_observations(revision_id,season_id,trainer_id,save_file_id,
        pokemon_entity_id,source,box_number,slot_number,outcome,candidate_entity_ids,evidence,
        candidate_key,observation_signature,legacy_fingerprints)
      values(revision.id,season,trainer,save_id,entity_id,item->>'source',
        (item->>'box_number')::int,(item->>'slot_number')::int,expected_outcome,submitted_ids,v_evidence,
        item->>'candidate_key',item->>'observation_signature','{}');
    end loop;
    update public.pokemon_entities e set identity_status='missing',updated_at=now()
      where e.season_id=season and e.owner_trainer_id=trainer and e.identity_status='unambiguous'
        and not exists(select 1 from public.pokemon_observations o
          where o.revision_id=revision.id and o.pokemon_entity_id=e.id);
  end if;
  return jsonb_build_object('revision',to_jsonb(revision),'observations',coalesce(
    (select jsonb_agg(to_jsonb(o) order by source,box_number,slot_number)
      from public.pokemon_observations o where revision_id=revision.id),'[]'::jsonb));
end $$;

-- Already attained thresholds qualify exactly once when this feature activates.
do $$ declare p record; begin
 for p in select season_id,trainer_id from public.season_players where status='active' order by season_id,trainer_id loop
  perform public.settle_observed_badge_eggs(p.season_id,p.trainer_id);
 end loop;
end $$;

revoke all on function public.badge_egg_reward_immutable(),public.settle_observed_badge_eggs(uuid,uuid),
 public.badge_egg_history_species(uuid,uuid),public.badge_egg_receipt(public.badge_egg_rewards,public.badge_egg_operations),
 public.badge_egg_context(uuid,uuid,uuid),public.badge_egg_assert_available(uuid,uuid),public.badge_egg_guard_competing_write(),
 public.badge_egg_guard_context_transition(),public.api_register_save_v093(jsonb),public.settle_observed_progress_rewards_v093(uuid,uuid),
 public.lifecycle_physical_counts_v093(uuid)
 from public,anon,authenticated,service_role;
revoke all on function public.api_badge_egg_operation(jsonb),public.api_register_save(jsonb),public.settle_observed_progress_rewards(uuid,uuid)
 from public,anon,authenticated;
revoke all on function public.lifecycle_physical_counts(uuid) from public,anon,authenticated,service_role;
grant execute on function public.api_badge_egg_operation(jsonb),public.api_register_save(jsonb),public.settle_observed_progress_rewards(uuid,uuid) to service_role;

commit;
