-- Season-scoped Showdown protocol attachments, independent of competitive facts.
-- Uploads share-lock the season; terminal transitions purge content atomically.
begin;

create table public.match_replays (
  id uuid primary key default gen_random_uuid(),
  season_id uuid not null references public.seasons(id) on delete cascade,
  -- Logical match reference: setup may regenerate future matches. Such a change
  -- must neither erase a replay mid-season nor be blocked by an attachment.
  match_id uuid not null unique,
  trainer_a_id uuid not null references public.trainers(id),
  trainer_b_id uuid not null references public.trainers(id),
  uploaded_by_trainer_id uuid not null references public.trainers(id),
  filename text not null check(length(filename) between 1 and 200),
  player_a text not null check(length(player_a) between 1 and 80),
  player_b text not null check(length(player_b) between 1 and 80),
  winner text check(winner is null or winner in (player_a,player_b)),
  turns integer not null check(turns between 0 and 30000),
  battle_log text not null check(octet_length(battle_log) between 1 and 2097152),
  watch_token text not null unique check(watch_token ~ '^[a-f0-9]{64}$'),
  revision integer not null default 1 check(revision>0),
  operation_key uuid not null,
  request_sha256 text not null check(request_sha256 ~ '^[a-f0-9]{64}$'),
  uploaded_at timestamptz not null default clock_timestamp(),
  unique(uploaded_by_trainer_id,operation_key),
  check(trainer_a_id<>trainer_b_id)
);
alter table public.match_replays enable row level security;
alter table public.match_replays force row level security;
revoke all on public.match_replays from public,anon,authenticated,service_role;
grant select,insert,update,delete on public.match_replays to service_role;
create index match_replays_season_idx on public.match_replays(season_id);

create function public.replay_season_cleanup() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  if new.status in ('finished','archived','discarded') then
    delete from public.match_replays where season_id=new.id;
  end if;
  return new;
end $$;
revoke all on function public.replay_season_cleanup() from public,anon,authenticated,service_role;
create trigger replay_season_cleanup after update of status on public.seasons
for each row execute function public.replay_season_cleanup();

create function public.api_match_replays(r jsonb) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare
  op text:=r->>'operation'; sid uuid:=(r->>'season_id')::uuid;
  tid uuid:=(r->>'actor_trainer_id')::uuid; mid uuid:=(r->>'match_id')::uuid;
  actor public.trainers; season public.seasons; game public.matches;
  a uuid; b uuid; existing public.match_replays; cached public.match_replays;
  expected integer; key uuid; token text;
begin
  if op='watch' then
    token:=r->>'watch_token';
    if token is null or token !~ '^[a-f0-9]{64}$' then
      raise sqlstate 'PT404' using message='replay_not_found'; end if;
    select p.* into existing from public.match_replays p join public.seasons s on s.id=p.season_id
      where p.watch_token=token and s.status in ('draft','active');
    if not found then raise sqlstate 'PT404' using message='replay_not_found'; end if;
    return jsonb_build_object('battle_log',existing.battle_log,'player_a',existing.player_a,
      'player_b',existing.player_b,'winner',existing.winner,'turns',existing.turns);
  end if;
  if op is null or op not in ('list','access','put') or sid is null or tid is null then
    raise sqlstate 'PT422' using message='replay_invalid_request'; end if;
  -- Lock before touching the attachment: finish/archive/discard must either
  -- wait for this upload and then purge it, or win and refuse this upload.
  select * into season from public.seasons where id=sid for share;
  if not found then raise sqlstate 'PT404' using message='replay_season_not_found'; end if;
  select * into actor from public.trainers where id=tid and globally_enabled for share;
  if not found then raise sqlstate 'PT403' using message='replay_reader_required'; end if;
  if op='list' then
    if season.status not in ('draft','active') then return jsonb_build_object('items','[]'::jsonb); end if;
    return jsonb_build_object('items',coalesce((select jsonb_agg(
      (to_jsonb(p)-array['battle_log','request_sha256','operation_key','trainer_a_id','trainer_b_id','uploaded_by_trainer_id'])
      ||jsonb_build_object('can_edit',season.status='active' and exists(
        select 1 from public.matches m join public.season_players pa on pa.id=m.player_a_id and pa.season_id=sid
          join public.season_players pb on pb.id=m.player_b_id and pb.season_id=sid
          join public.matchdays md on md.id=m.matchday_id and md.season_id=sid
        where m.id=p.match_id and m.season_id=sid and m.status<>'void' and md.status<>'cancelled'
          and (actor.is_admin or tid in (pa.trainer_id,pb.trainer_id))))
      order by p.uploaded_at,p.id) from public.match_replays p where p.season_id=sid),'[]'::jsonb));
  end if;
  if season.status<>'active' then
    raise sqlstate 'PT409' using message='replay_season_closed'; end if;
  if mid is null then raise sqlstate 'PT422' using message='replay_invalid_request'; end if;
  select * into game from public.matches where id=mid and season_id=sid for update;
  if not found then raise sqlstate 'PT404' using message='replay_match_not_found'; end if;
  if game.status='void' or exists(select 1 from public.matchdays where id=game.matchday_id and status='cancelled') then
    raise sqlstate 'PT409' using message='replay_match_not_editable'; end if;
  select trainer_id into a from public.season_players where id=game.player_a_id and season_id=sid;
  select trainer_id into b from public.season_players where id=game.player_b_id and season_id=sid;
  if a is null or b is null or a=b then
    raise sqlstate 'PT404' using message='replay_match_not_found'; end if;
  if not actor.is_admin and tid not in (a,b) then
    raise sqlstate 'PT403' using message='replay_contender_required'; end if;
  if op='access' then return jsonb_build_object('can_edit',true); end if;
  if jsonb_typeof(r->'expected_revision') is distinct from 'number'
    or coalesce(r->>'expected_revision','') !~ '^[0-9]{1,10}$'
    or (r->>'expected_revision')::numeric>2147483646
    or coalesce(r->>'watch_token','') !~ '^[a-f0-9]{64}$'
    or coalesce(r->>'request_sha256','') !~ '^[a-f0-9]{64}$'
    or jsonb_typeof(r->'filename') is distinct from 'string'
    or jsonb_typeof(r->'battle_log') is distinct from 'string'
    or jsonb_typeof(r->'player_a') is distinct from 'string'
    or jsonb_typeof(r->'player_b') is distinct from 'string'
    or jsonb_typeof(r->'turns') is distinct from 'number'
    or r->>'operation_key' is null then
    raise sqlstate 'PT422' using message='replay_invalid_request'; end if;
  key:=(r->>'operation_key')::uuid; expected:=(r->>'expected_revision')::integer;
  -- Also serialize an accidentally reused idempotency key across matches.
  perform pg_advisory_xact_lock(hashtextextended(tid::text||':'||key::text,0));
  select * into cached from public.match_replays where uploaded_by_trainer_id=tid and operation_key=key;
  if found then
    if cached.match_id<>mid or cached.season_id<>sid or cached.request_sha256<>r->>'request_sha256' then
      raise sqlstate 'PT409' using message='replay_idempotency_conflict'; end if;
    return (to_jsonb(cached)-'battle_log')||jsonb_build_object('can_edit',true,'replayed',true);
  end if;
  select * into existing from public.match_replays where match_id=mid for update;
  if (existing.id is null and expected<>0) or (existing.id is not null and expected<>existing.revision) then
    raise sqlstate 'PT409' using message='replay_revision_conflict'; end if;
  if existing.id is null then
    insert into public.match_replays(season_id,match_id,trainer_a_id,trainer_b_id,uploaded_by_trainer_id,
      filename,player_a,player_b,winner,turns,battle_log,watch_token,operation_key,request_sha256)
    values(sid,mid,a,b,tid,r->>'filename',r->>'player_a',r->>'player_b',r->>'winner',
      (r->>'turns')::integer,r->>'battle_log',r->>'watch_token',key,r->>'request_sha256') returning * into existing;
  else
    update public.match_replays set uploaded_by_trainer_id=tid,filename=r->>'filename',
      player_a=r->>'player_a',player_b=r->>'player_b',winner=r->>'winner',turns=(r->>'turns')::integer,
      battle_log=r->>'battle_log',watch_token=r->>'watch_token',revision=revision+1,
      operation_key=key,request_sha256=r->>'request_sha256',uploaded_at=clock_timestamp()
      where id=existing.id returning * into existing;
  end if;
  return (to_jsonb(existing)-'battle_log')||jsonb_build_object('can_edit',true,'replayed',false);
end $$;
revoke all on function public.api_match_replays(jsonb) from public,anon,authenticated;
grant execute on function public.api_match_replays(jsonb) to service_role;
notify pgrst,'reload schema';
commit;
