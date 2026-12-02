-- 098: an administrator's confirmation of an unreadable dead box takes the
-- death history to the confirmed save.
--
-- A source error ("su partida no permite leer la caja de muertos") keeps the
-- old checkpoint on purpose: league_death_recover_unchanged_source may still
-- prove an unchanged chain and lift it alone. When it cannot, an administrator
-- confirms the counts (api_admin_death_history). That confirmation cleared the
-- blocker but left the checkpoint at the old save, so the very next tracking
-- (the next sync, or opening the matchday) found a chain gap and blocked the
-- participant again as death_history_observation_gap: the confirmation never
-- made the history known. Production 2026-12-02: STeeLAG confirmed 7/0/3 at
-- identity revision 40 while the checkpoint stayed at 31; opening matchday 2
-- would have failed.
--
-- 1. A new, authorized reconciliation of a source-error blocker whose current
--    save is readable again is handed to the existing path as what it is, an
--    evidence gap: the checkpoint moves to that save exactly as tracking does
--    for every other blocker, then the unchanged reconciliation runs. A refused
--    confirmation rolls the whole transaction back; replays are untouched.
-- 2. Histories already confirmed this way get the same checkpoint, only when
--    nothing can be counted twice: unblocked, latest confirmation newer than
--    the checkpoint, same dead box, and every Pokémon in the confirmed dead box
--    already has its recorded death.
begin;

alter function public.api_admin_death_history(jsonb) rename to api_admin_death_history_v097;

create function public.api_admin_death_history(p_request jsonb) returns jsonb
language plpgsql security invoker set search_path=pg_catalog,public as $$
declare r jsonb=p_request->'request'; pid uuid; sid uuid; actor uuid; k text; scope text;
  h public.league_death_history; src jsonb;
  uuid_re text='^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$';
begin
  if p_request->>'operation'='reconcile' and jsonb_typeof(r)='object'
     and coalesce(r->>'actor_trainer_id','')~uuid_re and coalesce(r->>'season_id','')~uuid_re
     and coalesce(r->>'resource_id','')~uuid_re and length(coalesce(r->>'idempotency_key','')) between 1 and 128 then
    actor=(r->>'actor_trainer_id')::uuid; sid=(r->>'season_id')::uuid; pid=(r->>'resource_id')::uuid;
    k=r->>'idempotency_key'; scope=public.admin_setup_scope('death_history',r);
    -- Same principal check and lock order as admin_setup_begin and the
    -- reconciliation itself: receipt key, season, participants, history.
    perform public.admin_setup_principal(actor);
    perform pg_advisory_xact_lock(hashtextextended(actor::text||scope||':'||k,0));
    if not exists(select 1 from public.admin_operation_receipts
        where actor_trainer_id=actor and operation_scope=scope and idempotency_key=k) then
      perform 1 from public.seasons where id=sid and status in ('draft','active') for no key update;
      if found then
        perform 1 from public.season_players where season_id=sid order by id for update;
        select h0.* into h from public.league_death_history h0
          join public.season_players p on p.id=h0.season_player_id and p.season_id=sid
          where h0.season_player_id=pid for update of h0;
        if found and h.blocking_reason='death_history_source_unavailable' then
          src=public.league_death_source(pid);
          if coalesce((src->>'valid')::boolean,false)
             and h.dead_box_number=(src->>'dead_box_number')::integer
             and h.last_identity_revision_id is distinct from (src->>'identity_revision_id')::uuid then
            update public.league_death_history set blocking_reason='death_history_observation_gap',
              last_identity_revision_id=(src->>'identity_revision_id')::uuid,updated_at=clock_timestamp()
              where season_player_id=pid;
          end if;
        end if;
      end if;
    end if;
  end if;
  return public.api_admin_death_history_v097(p_request);
end $$;

revoke all on function public.api_admin_death_history(jsonb) from public,anon,authenticated;
grant execute on function public.api_admin_death_history(jsonb) to service_role;
-- The renamed body keeps its own grants (postgres, service_role): this invoker
-- wrapper runs as service_role and must be able to call it.
comment on function public.api_admin_death_history(jsonb) is
 'Admin death-history state/reconcile. A confirmed source-error blocker moves the checkpoint to the confirmed save (098).';

-- Confirmations that already left their checkpoint behind.
update public.league_death_history h
   set last_identity_revision_id=x.identity_revision_id,revision=h.revision+1,updated_at=clock_timestamp()
  from (select distinct on (season_player_id) season_player_id,identity_revision_id,confirmed_at
          from public.league_death_resolutions order by season_player_id,confirmed_at desc,id desc) x,
       public.pokemon_identity_revisions confirmed,public.pokemon_identity_revisions tracked,
       public.season_players p,public.seasons s
 where h.season_player_id=x.season_player_id and confirmed.id=x.identity_revision_id
   and tracked.id=h.last_identity_revision_id and tracked.revision_number<confirmed.revision_number
   and confirmed.season_id=tracked.season_id and confirmed.trainer_id=tracked.trainer_id
   and h.blocking_reason is null and h.confirmed_at>=x.confirmed_at
   and p.id=h.season_player_id and p.status='active' and p.dead_box_number=h.dead_box_number
   and s.id=p.season_id and s.status in ('draft','active')
   and not exists(select 1 from public.pokemon_observations o
     where o.revision_id=confirmed.id and o.source='box' and o.box_number=h.dead_box_number
       and (o.pokemon_entity_id is null or not exists(select 1 from public.league_death_events e
         where e.season_player_id=h.season_player_id and e.pokemon_entity_id=o.pokemon_entity_id)));

notify pgrst,'reload schema';

commit;
