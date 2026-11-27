-- 090: unrelated, unallocated living Pokemon do not make the dead box unreadable.
-- Identity reconciliation itself is unchanged: an ambiguous Pokemon never gains
-- an entity, an item-use target, or eligibility through this read correction.
-- Only a proven unchanged dead-box chain can clear the old transient blockage;
-- events, confirmed counts, coins, saves and closed snapshots are not rewritten.
begin;

do $$ begin
 if md5(replace(pg_get_functiondef('public.league_death_source(uuid)'::regprocedure),chr(13),''))
      <> 'ac6a6f4b5451b32ff9bd22a45e13a97d'
   or md5(replace(pg_get_functiondef('public.league_track_deaths(uuid)'::regprocedure),chr(13),''))
      <> 'e23b6ff068aa8b8bef5d87e25afb01e3'
   or md5(replace(pg_get_functiondef('public.observed_save_source_valid(public.save_files,public.parsed_saves,uuid)'::regprocedure),chr(13),''))
      <> '970894dc963039d982d631688d0d5cb6' then
   raise exception 'unexpected death source/tracker definition before 090';
 end if;
end $$;

-- The same owned, accepted source and complete box proof as 075, addressable by
-- revision for checking an already stored chain. The public current-source
-- wrapper below still requires the latest revision to match current_save_file_id.
create function public.league_death_revision_source(pid uuid,rid uuid) returns jsonb
language plpgsql stable security invoker set search_path=pg_catalog,public as $$
declare p public.season_players; s public.save_files; r public.pokemon_identity_revisions;
  parsed public.parsed_saves; occupied integer; valid boolean=false;
begin
 select * into p from public.season_players where id=pid;
 select * into r from public.pokemon_identity_revisions where id=rid
   and season_id=p.season_id and trainer_id=p.trainer_id;
 select * into s from public.save_files where id=r.save_file_id
   and season_id=p.season_id and trainer_id=p.trainer_id;
 select * into parsed from public.parsed_saves where id=r.parsed_save_id and save_file_id=s.id;
 occupied=public.league_observed_dead_count(parsed.payload,p.dead_box_number);
 if r.id is not null and r.save_file_id=s.id and occupied is not null
   and public.observed_save_source_valid(s,parsed,p.trainer_id) then
   valid=not exists(select 1 from public.pokemon_observations o where o.revision_id=r.id
       and (o.pokemon_entity_id is null or o.outcome='AMBIGUOUS')
       and (
         -- Every occupied dead-box slot still needs an unambiguous identity.
         (o.source='box' and o.box_number=p.dead_box_number)
         -- A living ambiguity with candidates may concern a known death/life
         -- cycle. It remains blocked, even if it is outside the dead box.
         or cardinality(o.candidate_entity_ids)>0
         -- Do not trust an empty candidate list if its native identifiers
         -- collide with an owned entity or any retained death-history entity.
         or exists(select 1 from public.pokemon_entities e
           where e.season_id=p.season_id
             and (e.owner_trainer_id=p.trainer_id or exists(
               select 1 from public.league_death_events d
               where d.season_player_id=pid and d.pokemon_entity_id=e.id))
             and ((o.evidence->'pid' is not null and o.evidence->'pid'<>'null'::jsonb
                    and e.initial_evidence->'pid'=o.evidence->'pid')
               or (o.evidence->'encryption_constant' is not null
                    and o.evidence->'encryption_constant'<>'null'::jsonb
                    and e.initial_evidence->'encryption_constant'=o.evidence->'encryption_constant')))
       ))
     and occupied=(select count(*) from public.pokemon_observations o
       where o.revision_id=r.id and o.source='box' and o.box_number=p.dead_box_number)
     and not exists(
       (select (slot->>'slot_number')::integer,slot#>'{pokemon,identity_evidence}'
        from jsonb_array_elements(parsed.payload->'boxes') b,lateral jsonb_array_elements(b->'slots') slot
        where b->'box_number'=to_jsonb(p.dead_box_number) and slot->'pokemon'<>'null'::jsonb
        except select slot_number,evidence from public.pokemon_observations
        where revision_id=r.id and source='box' and box_number=p.dead_box_number)
       union all
       (select slot_number,evidence from public.pokemon_observations
        where revision_id=r.id and source='box' and box_number=p.dead_box_number
        except select (slot->>'slot_number')::integer,slot#>'{pokemon,identity_evidence}'
        from jsonb_array_elements(parsed.payload->'boxes') b,lateral jsonb_array_elements(b->'slots') slot
        where b->'box_number'=to_jsonb(p.dead_box_number) and slot->'pokemon'<>'null'::jsonb));
 end if;
 return jsonb_build_object('valid',coalesce(valid,false),'source_save_id',s.id,'source_sha256',s.sha256,
   'identity_revision_id',r.id,'revision_number',r.revision_number,'predecessor_id',r.predecessor_id,
   'observed_at',r.created_at,'dead_box_number',p.dead_box_number,'occupied',occupied);
end $$;

create or replace function public.league_death_source(pid uuid) returns jsonb
language plpgsql stable security invoker set search_path=pg_catalog,public as $$
declare p public.season_players; s public.save_files; r public.pokemon_identity_revisions; src jsonb;
begin
 select * into p from public.season_players where id=pid;
 select * into s from public.save_files where id=p.current_save_file_id
   and season_id=p.season_id and trainer_id=p.trainer_id;
 select * into r from public.pokemon_identity_revisions
   where season_id=p.season_id and trainer_id=p.trainer_id order by revision_number desc limit 1;
 src=public.league_death_revision_source(pid,r.id);
 if s.id is null or r.save_file_id is distinct from s.id then
   return src||jsonb_build_object('valid',false,'source_save_id',s.id,'source_sha256',s.sha256,'occupied',null);
 end if;
 return src;
end $$;

-- Recover only a checkpoint that proves no death or life-cycle boundary was
-- skipped. A changed slot, entity, evidence, partial box, gap, revive, correction
-- or new event leaves the old blocker intact for its existing reconciliation.
create function public.league_death_recover_unchanged_source(pid uuid) returns boolean
language plpgsql security invoker set search_path=pg_catalog,public as $$
declare p public.season_players; h public.league_death_history;
  anchor public.pokemon_identity_revisions; head public.pokemon_identity_revisions;
  item public.pokemon_identity_revisions; previous public.pokemon_identity_revisions;
  src jsonb; expected_tuples jsonb; tuples jsonb; next_number bigint; window_start timestamptz;
begin
 select * into p from public.season_players where id=pid for update;
 if not found or p.status<>'active' or not exists(select 1 from public.seasons
     where id=p.season_id and status in ('draft','active')) then return false; end if;
 select * into h from public.league_death_history where season_player_id=pid for update;
 if not found or h.blocking_reason is distinct from 'death_history_source_unavailable'
   or h.dead_box_number<>p.dead_box_number or h.last_identity_revision_id is null then return false; end if;
 src=public.league_death_source(pid);
 if not coalesce((src->>'valid')::boolean,false) then return false; end if;
 select * into anchor from public.pokemon_identity_revisions where id=h.last_identity_revision_id
   and season_id=p.season_id and trainer_id=p.trainer_id;
 select * into head from public.pokemon_identity_revisions where id=(src->>'identity_revision_id')::uuid
   and season_id=p.season_id and trainer_id=p.trainer_id;
 if anchor.id is null or head.id is null or anchor.revision_number>=head.revision_number then return false; end if;
 -- A confirmation of this very checkpoint can follow its capture. It does
 -- not belong to the subsequent interrupted observation window.
 window_start=greatest(anchor.created_at,coalesce(h.confirmed_at,anchor.created_at));
 if h.confirmed_at>anchor.created_at and not exists(
     select 1 from public.league_death_resolutions resolution
     where resolution.season_player_id=pid and resolution.identity_revision_id=anchor.id
       and resolution.confirmed_at<=h.confirmed_at) then return false; end if;
 -- Before 090, a later readable revision could advance this pointer while
 -- an older source blocker remained, without recording intervening deaths.
 -- Do not mistake that advanced pointer for a successfully tracked boundary.
 -- Every accepted source since the last explicit baseline, through the anchor,
 -- must also satisfy the old global identity guard. Earlier uncertainty is
 -- recoverable only through the existing explicit reconciliation, not here.
 if exists(select 1 from public.pokemon_identity_revisions prior
     where prior.season_id=p.season_id and prior.trainer_id=p.trainer_id
       and prior.revision_number<=anchor.revision_number
       and prior.created_at>=coalesce(h.confirmed_at,'-infinity'::timestamptz)
       and (not coalesce((public.league_death_revision_source(pid,prior.id)->>'valid')::boolean,false)
         or exists(select 1 from public.pokemon_observations observation
           where observation.revision_id=prior.id
             and (observation.pokemon_entity_id is null or observation.outcome='AMBIGUOUS')))) then
   return false;
 end if;
 if exists(select 1 from public.redemptions redemption
     where redemption.season_player_id=pid and redemption.effect_code='revive'
       and redemption.status='applied' and redemption.redeemed_at>window_start)
   or exists(select 1 from public.league_death_resolutions resolution
     where resolution.season_player_id=pid and resolution.confirmed_at>window_start)
   or exists(select 1 from public.league_death_events event
     join public.pokemon_identity_revisions revision on revision.id=event.identity_revision_id
     where event.season_player_id=pid and revision.revision_number>anchor.revision_number)
   or exists(select 1 from jsonb_each(h.revived_entities) rearm(entity,value)
     where jsonb_typeof(rearm.value) is distinct from 'object'
       or coalesce(rearm.value->>'after_revision_number','')!~'^(0|[1-9][0-9]{0,15})$'
       or case when coalesce(rearm.value->>'after_revision_number','')~'^(0|[1-9][0-9]{0,15})$'
         then (rearm.value->>'after_revision_number')::bigint>=anchor.revision_number else true end)
   or coalesce(h.confirmed_unmapped_revives,0) is distinct from public.league_unmapped_revives(pid) then
   return false;
 end if;
 select coalesce(jsonb_agg(jsonb_build_object('entity',o.pokemon_entity_id,
     'slot',o.slot_number,'evidence',o.evidence) order by o.slot_number),'[]'::jsonb)
   into expected_tuples from public.pokemon_observations o
   where o.revision_id=anchor.id and o.source='box' and o.box_number=p.dead_box_number;
 next_number=anchor.revision_number;
 for item in select revision.* from public.pokemon_identity_revisions revision
   where revision.season_id=p.season_id and revision.trainer_id=p.trainer_id
     and revision.revision_number between anchor.revision_number and head.revision_number
   order by revision.revision_number loop
   if item.revision_number<>next_number
     or (previous.id is not null and (item.predecessor_id is distinct from previous.id
       or item.capture_stream_id is distinct from previous.capture_stream_id
       or item.capture_sequence<=previous.capture_sequence or item.created_at<previous.created_at)) then return false; end if;
   src=public.league_death_revision_source(pid,item.id);
   if not coalesce((src->>'valid')::boolean,false) then return false; end if;
   select coalesce(jsonb_agg(jsonb_build_object('entity',o.pokemon_entity_id,
       'slot',o.slot_number,'evidence',o.evidence) order by o.slot_number),'[]'::jsonb)
     into tuples from public.pokemon_observations o
     where o.revision_id=item.id and o.source='box' and o.box_number=p.dead_box_number;
   if tuples is distinct from expected_tuples then return false; end if;
   previous=item;
   next_number=next_number+1;
 end loop;
 if previous.id is distinct from head.id or next_number<>head.revision_number+1 then return false; end if;
 update public.league_death_history set blocking_reason=null,last_identity_revision_id=head.id,
   revision=revision+1,updated_at=clock_timestamp() where season_player_id=pid;
 return true;
end $$;

create or replace function public.league_track_deaths(pid uuid) returns void
language plpgsql security invoker set search_path=pg_catalog,public as $$
declare p public.season_players; h public.league_death_history; src jsonb; o public.pokemon_observations;
  previous public.league_death_events; token text; rearm jsonb; d public.matchdays;
  phase text; last_number bigint; cycle text;
begin
 select * into p from public.season_players where id=pid for update;
 if not found then return; end if;
 insert into public.league_death_history(season_player_id,dead_box_number)
   values(pid,p.dead_box_number) on conflict do nothing;
 select * into h from public.league_death_history where season_player_id=pid for update;
 src=public.league_death_source(pid);
 if not (src->>'valid')::boolean then
   -- A temporary source error must not erase an earlier, independent history
   -- gap or changed-box reason that still requires explicit reconciliation.
   update public.league_death_history set blocking_reason=coalesce(blocking_reason,'death_history_source_unavailable'),
     updated_at=clock_timestamp() where season_player_id=pid;
   return;
 end if;
 if h.dead_box_number<>p.dead_box_number then
   update public.league_death_history set dead_box_number=p.dead_box_number,blocking_reason='death_history_dead_box_changed',
     revision=revision+1,last_identity_revision_id=(src->>'identity_revision_id')::uuid,updated_at=clock_timestamp() where season_player_id=pid;
   return;
 end if;
 -- Do not let the early replay return keep a transient source error forever.
 -- If recovery cannot prove an unchanged chain, retain its original checkpoint
 -- instead of advancing past potentially unrecorded deaths.
 if h.blocking_reason='death_history_source_unavailable' then
   perform public.league_death_recover_unchanged_source(pid);
   return;
 end if;
 if h.last_identity_revision_id=(src->>'identity_revision_id')::uuid and h.dead_box_number=p.dead_box_number then return; end if;
 if h.blocking_reason is not null then
   update public.league_death_history set revision=revision+1,
     last_identity_revision_id=(src->>'identity_revision_id')::uuid,updated_at=clock_timestamp() where season_player_id=pid;
   return;
 end if;
 if h.last_identity_revision_id is not null and h.last_identity_revision_id is distinct from (src->>'predecessor_id')::uuid then
   update public.league_death_history set blocking_reason='death_history_observation_gap',
     revision=revision+1,last_identity_revision_id=(src->>'identity_revision_id')::uuid,updated_at=clock_timestamp() where season_player_id=pid;
   return;
 end if;
 select m.* into d from public.seasons s join public.matchdays m on m.id=s.current_matchday_id where s.id=p.season_id;
 phase=case when d.status='open' or (d.status='scheduled' and exists(select 1 from public.matchday_start_evidence
     where matchday_id=d.id and first_started_at is not null)) then 'battle' when d.status='scheduled' then 'progression'
   when d.id is null and not exists(select 1 from public.matchdays where season_id=p.season_id) then 'preseason' else 'postseason' end;
 for o in select * from public.pokemon_observations where revision_id=(src->>'identity_revision_id')::uuid
   and source='box' and box_number=p.dead_box_number order by id loop
   select e.* into previous from public.league_effective_death_events(pid) e join public.pokemon_identity_revisions r on r.id=e.identity_revision_id
     where e.season_player_id=pid and e.pokemon_entity_id=o.pokemon_entity_id order by r.revision_number desc,e.recorded_at desc limit 1;
   cycle='initial';
   rearm=h.revived_entities->o.pokemon_entity_id::text;
   if previous.id is null and rearm->>'token' like 'correction:%'
     and (rearm->>'after_revision_number')::bigint<(src->>'revision_number')::bigint then
     cycle=rearm->>'token';
   end if;
   if previous.id is not null then
     cycle=null;
     select 'normal:'||e.id::text into cycle from public.redemptions e
       join public.pokemon_identity_revisions used on used.id=e.identity_revision_id
       join public.pokemon_identity_revisions died on died.id=previous.identity_revision_id
       where e.season_player_id=pid and e.status='applied' and e.effect_code='revive'
         and e.target_pokemon_entity_id=o.pokemon_entity_id and used.revision_number>=died.revision_number
         and exists(select 1 from public.pokemon_observations alive join public.pokemon_identity_revisions r on r.id=alive.revision_id
           where alive.season_id=p.season_id and alive.trainer_id=p.trainer_id and alive.pokemon_entity_id=o.pokemon_entity_id
             and r.revision_number>used.revision_number and r.revision_number<(src->>'revision_number')::bigint
             and (alive.source='party' or alive.box_number<>p.dead_box_number))
         order by used.revision_number desc,e.redeemed_at desc,e.id desc limit 1;
     rearm=h.revived_entities->o.pokemon_entity_id::text;
     if rearm is not null and (rearm->>'after_revision_number')::bigint<(src->>'revision_number')::bigint
       and (select revision_number from public.pokemon_identity_revisions where id=previous.identity_revision_id)<(rearm->>'after_revision_number')::bigint then
       cycle=rearm->>'token';
     end if;
   end if;
   if cycle is not null then
     insert into public.league_death_events(season_player_id,pokemon_entity_id,identity_revision_id,observation_id,
       source_save_id,source_sha256,dead_box_number,cycle_key,matchday_id,phase,observed_at)
       values(pid,o.pokemon_entity_id,o.revision_id,o.id,o.save_file_id,src->>'source_sha256',p.dead_box_number,cycle,d.id,phase,(src->>'observed_at')::timestamptz)
       on conflict do nothing;
   end if;
 end loop;
 update public.league_death_history set last_identity_revision_id=(src->>'identity_revision_id')::uuid,
   revision=revision+1,updated_at=clock_timestamp() where season_player_id=pid;
end $$;

do $$ declare f regprocedure; begin
 foreach f in array array[
   'public.league_death_revision_source(uuid,uuid)'::regprocedure,
   'public.league_death_source(uuid)'::regprocedure,
   'public.league_death_recover_unchanged_source(uuid)'::regprocedure,
   'public.league_track_deaths(uuid)'::regprocedure
 ] loop
   execute format('revoke all on function %s from public,anon,authenticated,service_role',f);
   execute format('grant execute on function %s to service_role',f);
 end loop;
end $$;

-- Existing affected sources contain all the proof already. Re-evaluate only
-- active source-error histories; the helper makes no change without that proof.
do $$ declare player_id uuid; begin
 for player_id in select p.id from public.season_players p
   join public.seasons season on season.id=p.season_id
   join public.league_death_history h on h.season_player_id=p.id
   where p.status='active' and season.status in ('draft','active')
     and h.blocking_reason='death_history_source_unavailable' order by p.id loop
   perform public.league_death_recover_unchanged_source(player_id);
 end loop;
end $$;

commit;
