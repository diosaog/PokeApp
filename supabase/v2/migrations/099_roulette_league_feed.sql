-- 099: Ruleta › Historial. What the roulette gave to every trainer of the
-- League, newest first (owner, 2026-12-10: «que salga todo lo que le toca a la
-- gente»).
--
-- One new read, nothing else changes. api_roulette('history') stays the
-- private, per-trainer list with delivery state; this feed shows only what was
-- won: who, which prize, its rarity, which kind of spin and when. It never
-- shows delivery, purchases, coin movements, egg plans or rolls.
--
-- Same rules as the rest of the roulette: the API calls it as service_role for
-- an enabled trainer who takes part in that season (any participant status, so
-- a paused participant still sees the League). Read-only: no lock, no credit
-- materialization, no row written. The newest 300 draws are returned.
begin;

create function public.api_roulette_feed(r jsonb) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare tid uuid; sid uuid;
begin
 if jsonb_typeof(r) is distinct from 'object'
  or exists(select 1 from jsonb_object_keys(r) x where x not in ('season_id','trainer_id'))
  or not public.roulette_is_uuid(r->'season_id') or not public.roulette_is_uuid(r->'trainer_id') then
  raise sqlstate 'PT422' using message='roulette_invalid_request'; end if;
 tid=(r->>'trainer_id')::uuid; sid=(r->>'season_id')::uuid;
 if not exists(select 1 from public.trainers where id=tid and globally_enabled) then
  raise sqlstate 'PT403' using message='roulette_trainer_disabled'; end if;
 if not exists(select 1 from public.season_players where season_id=sid and trainer_id=tid) then
  raise sqlstate 'PT404' using message='roulette_not_participant'; end if;
 return jsonb_build_object('items',coalesce((select jsonb_agg(jsonb_build_object(
   'spin_id',d.id,'season_id',d.season_id,'trainer_id',d.trainer_id,'display_name',t.display_name,
   'credit_kind',c.kind,'created_at',d.created_at,
   'reward',jsonb_build_object('id',d.reward->>'id','name',d.reward->>'name','tier',d.tier)
    ||case when d.reward ? 'icon' then jsonb_build_object('icon','/'||(d.reward->>'icon')) else '{}'::jsonb end)
   order by d.created_at desc,d.id)
  from (select y.* from public.roulette_draws y where y.season_id=sid
        order by y.created_at desc,y.id limit 300) d
  join public.roulette_credits c on c.id=d.credit_id
  join public.trainers t on t.id=d.trainer_id),'[]'::jsonb));
end $$;

revoke all on function public.api_roulette_feed(jsonb) from public,anon,authenticated,service_role;
grant execute on function public.api_roulette_feed(jsonb) to service_role;

comment on function public.api_roulette_feed(jsonb) is
 'League roulette feed: the newest 300 prizes of a season, for an enabled participant. Read-only.';

notify pgrst, 'reload schema';

commit;
