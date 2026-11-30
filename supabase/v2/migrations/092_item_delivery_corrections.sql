-- Audited replacement of an incorrectly delivered Lupa, without another purchase.
-- Historical delivery receipts and original raw saves remain immutable.
begin;

create table public.item_delivery_corrections (
  id uuid primary key default gen_random_uuid(),
  purchase_id uuid not null unique references public.purchases(id),
  season_id uuid not null,
  trainer_id uuid not null,
  actor_trainer_id uuid not null references public.trainers(id),
  reason text not null check(length(btrim(reason)) between 1 and 500),
  from_item text not null check(from_item='zoom_lens'),
  to_item text not null check(to_item='wide_lens'),
  game text not null check(game in ('X','Y','OR','AS','SN','MN','US','UM')),
  authorized_trainer_key text not null check(authorized_trainer_key ~ '^[a-f0-9]{64}$'),
  status text not null default 'PENDING' check(status in ('PENDING','RESERVED','COMPLETED')),
  operation_id uuid,
  claimed_save_file_id uuid references public.save_files(id),
  source_sha256 text check(source_sha256 is null or source_sha256 ~ '^[a-f0-9]{64}$'),
  output_sha256 text check(output_sha256 is null or output_sha256 ~ '^[a-f0-9]{64}$'),
  cloud_source_sha256 text not null check(cloud_source_sha256 ~ '^[a-f0-9]{64}$'),
  cloud_output_sha256 text check(cloud_output_sha256 is null or cloud_output_sha256 ~ '^[a-f0-9]{64}$'),
  created_at timestamptz not null default now(),
  cloud_applied_at timestamptz,
  completed_at timestamptz,
  foreign key(season_id,trainer_id) references public.season_players(season_id,trainer_id),
  check((status='PENDING' and operation_id is null and source_sha256 is null)
    or (status<>'PENDING' and operation_id is not null and source_sha256 is not null)),
  check(status<>'COMPLETED' or (output_sha256 is not null and completed_at is not null
    and output_sha256<>source_sha256)),
  check((cloud_output_sha256 is null)=(cloud_applied_at is null))
);
alter table public.item_delivery_corrections enable row level security;
alter table public.item_delivery_corrections force row level security;
revoke all on public.item_delivery_corrections from public,anon,authenticated,service_role;
grant select,insert,update on public.item_delivery_corrections to service_role;
create index item_correction_owner_idx on public.item_delivery_corrections(season_id,trainer_id,status);

create function public.api_item_delivery_correction(r jsonb) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare
  op text := r->>'operation'; sid uuid := (r->>'season_id')::uuid;
  tid uuid := (r->>'trainer_id')::uuid; cid uuid := (r->>'id')::uuid;
  attempt uuid := (r->>'operation_id')::uuid;
  d public.item_delivery_corrections; p public.purchases;
  original public.item_deliveries; head public.save_files; actor uuid;
begin
  if sid is null or tid is null then
    raise sqlstate 'PT422' using message='correction_invalid_request'; end if;
  perform 1 from public.trainers where id=tid and globally_enabled for share;
  if not found then raise sqlstate 'PT403' using message='correction_owner_required'; end if;
  if op='list' then
    return jsonb_build_object('items',coalesce((select jsonb_agg(to_jsonb(c) order by c.created_at)
      from public.item_delivery_corrections c where c.season_id=sid and c.trainer_id=tid
      and c.status<>'COMPLETED'),'[]'::jsonb));
  end if;
  select s.* into head from public.season_players sp join public.save_files s
    on s.id=sp.current_save_file_id where sp.season_id=sid and sp.trainer_id=tid for share of sp;
  if op='queue' then
    actor := (r->>'actor_trainer_id')::uuid;
    perform 1 from public.trainers where id=actor and is_admin and globally_enabled for share;
    if not found then raise sqlstate 'PT403' using message='correction_admin_required'; end if;
    select * into p from public.purchases where id=(r->>'purchase_id')::uuid
      and season_id=sid and trainer_id=tid for update;
    if not found then raise sqlstate 'PT404' using message='correction_purchase_not_found'; end if;
    select * into d from public.item_delivery_corrections where purchase_id=p.id;
    if found then return to_jsonb(d); end if;
    select * into original from public.item_deliveries where purchase_id=p.id and status='DELIVERED';
    if original.id is null or original.item_code<>'zoom_lens' or original.game_item_id<>276
      or p.status<>'used' or p.quantity<>1 or p.acquisition_type<>'paid'
      or not exists(select 1 from public.shop_items where id=p.shop_item_id and code='lupa') then
      raise sqlstate 'PT409' using message='correction_purchase_ineligible'; end if;
    if head.id is null or head.sha256 is distinct from r->>'cloud_source_sha256'
      or original.game is distinct from r->>'game' then
      raise sqlstate 'PT409' using message='correction_source_changed'; end if;
    insert into public.item_delivery_corrections(id,purchase_id,season_id,trainer_id,actor_trainer_id,
      reason,from_item,to_item,game,authorized_trainer_key,cloud_source_sha256)
    values(cid,p.id,sid,tid,actor,r->>'reason','zoom_lens','wide_lens',original.game,
      r->>'authorized_trainer_key',head.sha256) returning * into d;
    return to_jsonb(d);
  end if;
  select * into d from public.item_delivery_corrections where id=cid
    and season_id=sid and trainer_id=tid for update;
  if not found then raise sqlstate 'PT404' using message='correction_not_found'; end if;
  if op='load' then return to_jsonb(d); end if;
  if op='cloud' then
    if coalesce(r->>'output_sha256','') !~ '^[a-f0-9]{64}$'
      or r->>'output_sha256'=d.cloud_source_sha256 then
      raise sqlstate 'PT422' using message='correction_invalid_request'; end if;
    if head.id is null or head.sha256 is distinct from r->>'output_sha256'
      or d.cloud_source_sha256 is distinct from r->>'source_sha256' then
      raise sqlstate 'PT409' using message='correction_source_changed'; end if;
    if d.cloud_output_sha256 is not null and d.cloud_output_sha256<>r->>'output_sha256' then
      raise sqlstate 'PT409' using message='correction_idempotency_conflict'; end if;
    update public.item_delivery_corrections set cloud_output_sha256=r->>'output_sha256',
      cloud_applied_at=coalesce(cloud_applied_at,now()) where id=cid returning * into d;
  elsif op='claim' then
    if attempt is null or coalesce(r->>'source_sha256','') !~ '^[a-f0-9]{64}$'
      or r->>'game' is distinct from d.game then
      raise sqlstate 'PT422' using message='correction_invalid_request'; end if;
    if d.status<>'PENDING' then
      if d.operation_id<>attempt or d.source_sha256<>r->>'source_sha256' then
        raise sqlstate 'PT409' using message='correction_in_progress'; end if;
      return to_jsonb(d);
    end if;
    if head.id is null or not(head.sha256=r->>'source_sha256'
      or (d.cloud_output_sha256 is not null and head.sha256=d.cloud_output_sha256
        and d.cloud_source_sha256=r->>'source_sha256')) then
      raise sqlstate 'PT409' using message='correction_source_not_synced'; end if;
    update public.item_delivery_corrections set status='RESERVED',operation_id=attempt,
      source_sha256=r->>'source_sha256',claimed_save_file_id=head.id where id=cid returning * into d;
  elsif op='release' then
    if d.status='COMPLETED' or d.status='PENDING' then return to_jsonb(d); end if;
    if d.operation_id is distinct from attempt then
      raise sqlstate 'PT409' using message='correction_idempotency_conflict'; end if;
    update public.item_delivery_corrections set status='PENDING',operation_id=null,
      source_sha256=null,claimed_save_file_id=null where id=cid returning * into d;
  elsif op='complete' then
    if coalesce(r->>'output_sha256','') !~ '^[a-f0-9]{64}$'
      or r->>'output_sha256'=r->>'source_sha256' then
      raise sqlstate 'PT422' using message='correction_invalid_request'; end if;
    if d.operation_id is distinct from attempt or d.source_sha256 is distinct from r->>'source_sha256' then
      raise sqlstate 'PT409' using message='correction_idempotency_conflict'; end if;
    if d.status='COMPLETED' then
      if d.output_sha256 is distinct from r->>'output_sha256' then
        raise sqlstate 'PT409' using message='correction_idempotency_conflict'; end if;
      return to_jsonb(d);
    end if;
    if d.status<>'RESERVED' or head.sha256 is distinct from r->>'output_sha256' then
      raise sqlstate 'PT409' using message='correction_source_changed'; end if;
    update public.item_delivery_corrections set status='COMPLETED',output_sha256=r->>'output_sha256',
      completed_at=now() where id=cid returning * into d;
  else raise sqlstate 'PT422' using message='correction_invalid_request';
  end if;
  return to_jsonb(d);
end $$;
revoke all on function public.api_item_delivery_correction(jsonb) from public,anon,authenticated;
grant execute on function public.api_item_delivery_correction(jsonb) to service_role;
commit;
