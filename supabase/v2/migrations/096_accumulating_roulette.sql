-- 096: the League roulette. One spin every 72 hours (they accumulate while
-- the League is active), one extra spin for every participant whenever a
-- matchday closes, and an immutable reward drawn by the database itself with
-- the server's cryptographically strong generator.
--
-- Every prize reuses an existing, audited path; none edits a save here:
--   coins       -> one coin ledger row ('roulette_reward');
--   objects     -> a zero-price reward purchase, used exactly like a paid one
--                  (bag delivery, choice vouchers, Captura Extra, Mint/Cap);
--   egg         -> a Box 6 egg in the badge egg queue (same draw rules);
--   extra spins -> two bonus credits that cannot win more extra spins.
-- Prices, existing purchases, coins and eggs are unchanged.
begin;

-- ---------------------------------------------------------------------------
-- Approved catalog. Mirrors app/domain/roulette.py DEFAULT_CATALOG exactly
-- (tests compare both). Weights are basis points of a whole spin.
-- ---------------------------------------------------------------------------
create function public.roulette_approved_catalog() returns jsonb
language sql immutable set search_path='' as $catalog$
 select '{"schema_version":1,"id":"7c1f3a52-96d4-4b8e-a0f5-2d6e8b9c4a17","tiers":[
  {"tier":"common","weight":5000,"rewards":[
   {"id":"common.coins","name":"Saco de 2 monedas","weight":3500,"reference":{"namespace":"coins","key":"2"}},
   {"id":"common.berry-voucher","name":"Vale Bayas","weight":1500,"reference":{"namespace":"purchase","key":"bayas_ruleta"},"icon":"visuals/v1/items/158.png"}]},
  {"tier":"rare","weight":3500,"rewards":[
   {"id":"rare.coins","name":"Saco de 4 monedas","weight":650,"reference":{"namespace":"coins","key":"4"}},
   {"id":"rare.gem-voucher","name":"Vale Gema Elemental","weight":600,"reference":{"namespace":"purchase","key":"gemas_elementales"},"icon":"visuals/v1/items/548.png"},
   {"id":"rare.white-herb","name":"Hierba Blanca","weight":500,"reference":{"namespace":"purchase","key":"hierba_blanca"},"icon":"visuals/v1/items/214.png"},
   {"id":"rare.wide-lens","name":"Lupa","weight":400,"reference":{"namespace":"purchase","key":"lupa"},"icon":"visuals/v1/items/265.png"},
   {"id":"rare.scope-lens","name":"Periscopio","weight":300,"reference":{"namespace":"purchase","key":"periscopio"},"icon":"visuals/v1/items/232.png"},
   {"id":"rare.type-booster-voucher","name":"Vale Potenciador de Tipo","weight":650,"reference":{"namespace":"purchase","key":"objeto_potenciador_tipo"},"icon":"visuals/v1/items/251.png"},
   {"id":"rare.eject-button","name":"Botón Escape","weight":200,"reference":{"namespace":"purchase","key":"boton_escape"},"icon":"visuals/v1/items/547.png"},
   {"id":"rare.red-card","name":"Tarjeta Roja","weight":200,"reference":{"namespace":"purchase","key":"tarjeta_roja"},"icon":"visuals/v1/items/542.png"}]},
  {"tier":"epic","weight":1200,"rewards":[
   {"id":"epic.coins","name":"Saco de 6 monedas","weight":360,"reference":{"namespace":"coins","key":"6"}},
   {"id":"epic.focus-sash","name":"Banda Focus","weight":150,"reference":{"namespace":"purchase","key":"banda_focus"},"icon":"visuals/v1/items/275.png"},
   {"id":"epic.air-balloon","name":"Globo Helio","weight":100,"reference":{"namespace":"purchase","key":"globo_helio"},"icon":"visuals/v1/items/541.png"},
   {"id":"epic.toxic-orb","name":"Toxisfera","weight":60,"reference":{"namespace":"purchase","key":"toxisfera"},"icon":"visuals/v1/items/272.png"},
   {"id":"epic.flame-orb","name":"Llamasfera","weight":60,"reference":{"namespace":"purchase","key":"llamasfera"},"icon":"visuals/v1/items/273.png"},
   {"id":"epic.egg","name":"Huevo misterioso","weight":150,"reference":{"namespace":"egg","key":"random"},"icon":"visuals/v1/pokemon/egg.png"},
   {"id":"epic.fossil-voucher","name":"Vale Fósil","weight":100,"reference":{"namespace":"purchase","key":"fosil"},"icon":"visuals/v1/shop/fosil.png"},
   {"id":"epic.extra-spins","name":"Vale de 2 tiradas extra","weight":100,"reference":{"namespace":"spins","key":"2"}},
   {"id":"epic.extra-capture","name":"Captura Extra","weight":120,"reference":{"namespace":"purchase","key":"captura_extra"},"icon":"visuals/v1/shop/captura-extra.png"}]},
  {"tier":"legendary","weight":300,"rewards":[
   {"id":"legendary.coins","name":"Saco de 8 monedas","weight":60,"reference":{"namespace":"coins","key":"8"}},
   {"id":"legendary.leftovers","name":"Restos","weight":40,"reference":{"namespace":"purchase","key":"restos"},"icon":"visuals/v1/items/234.png"},
   {"id":"legendary.life-orb","name":"Vidasfera","weight":20,"reference":{"namespace":"purchase","key":"vidasfera"},"icon":"visuals/v1/items/270.png"},
   {"id":"legendary.ability-capsule","name":"Cápsula Habilidad","weight":40,"reference":{"namespace":"purchase","key":"capsula_habilidad"},"icon":"visuals/v1/items/645.png"},
   {"id":"legendary.mint","name":"Menta de Naturaleza","weight":30,"reference":{"namespace":"purchase","key":"menta_naturaleza"},"icon":"visuals/v1/shop/menta.svg"},
   {"id":"legendary.silver-cap","name":"Chapa Plateada","weight":20,"reference":{"namespace":"purchase","key":"chapa_plateada"},"icon":"visuals/v1/shop/bottle-cap.png"},
   {"id":"legendary.choice-scarf","name":"Pañuelo Elegido","weight":30,"reference":{"namespace":"purchase","key":"panuelo_elegido"},"icon":"visuals/v1/items/287.png"},
   {"id":"legendary.choice-specs","name":"Gafas Elegidas","weight":30,"reference":{"namespace":"purchase","key":"gafas_elegidas"},"icon":"visuals/v1/items/297.png"},
   {"id":"legendary.choice-band","name":"Cinta Elegida","weight":30,"reference":{"namespace":"purchase","key":"cinta_elegida"},"icon":"visuals/v1/items/220.png"}]}]}'::jsonb
$catalog$;

-- ---------------------------------------------------------------------------
-- Private state. Nothing here is readable or writable by browsers or by direct
-- service-role table access: only the definer functions below touch it.
-- ---------------------------------------------------------------------------
create table public.roulette_configurations (
 id uuid primary key,
 catalog jsonb not null check (jsonb_typeof(catalog)='object' and catalog->>'id'=id::text),
 created_at timestamptz not null default clock_timestamp()
);

create table public.roulette_settings (
 singleton boolean primary key default true check (singleton),
 enabled boolean not null,
 configuration_id uuid not null references public.roulette_configurations(id),
 -- Fixed once: the 72-hour clock of every League participant starts here.
 activated_at timestamptz not null,
 updated_at timestamptz not null default clock_timestamp()
);

-- A credit is one spin a trainer owns in one season. Periodic credits are
-- materialized lazily from the clock; matchday credits come from the official
-- close; bonus credits come from the «2 tiradas extra» prize.
create table public.roulette_credits (
 id uuid primary key default gen_random_uuid(),
 season_id uuid not null,
 trainer_id uuid not null,
 kind text not null check (kind in ('periodic','matchday','bonus')),
 origin_key text not null check (length(origin_key) between 1 and 100),
 earned_at timestamptz not null,
 created_at timestamptz not null default clock_timestamp(),
 unique (season_id,trainer_id,kind,origin_key),
 foreign key (season_id,trainer_id) references public.season_players(season_id,trainer_id)
);
create index roulette_credits_owner on public.roulette_credits(season_id,trainer_id,earned_at);

-- One immutable draw consumes exactly one credit and names its single grant.
create table public.roulette_draws (
 id uuid primary key,
 credit_id uuid not null unique references public.roulette_credits(id),
 season_id uuid not null,
 trainer_id uuid not null,
 idempotency_key uuid not null,
 configuration_id uuid not null references public.roulette_configurations(id),
 tier text not null check (tier in ('common','rare','epic','legendary')),
 reward jsonb not null check (jsonb_typeof(reward)='object'),
 tier_roll integer not null check (tier_roll between 0 and 9999),
 reward_roll integer not null check (reward_roll>=0),
 purchase_id uuid unique references public.purchases(id) deferrable initially deferred,
 coin_transaction_id uuid unique references public.coin_transactions(id) deferrable initially deferred,
 egg_reward_id uuid unique references public.badge_egg_rewards(id) deferrable initially deferred,
 created_at timestamptz not null default clock_timestamp(),
 unique (trainer_id,idempotency_key),
 foreign key (season_id,trainer_id) references public.season_players(season_id,trainer_id),
 check (num_nonnulls(purchase_id,coin_transaction_id,egg_reward_id)<=1)
);
create index roulette_draws_history on public.roulette_draws(season_id,trainer_id,created_at desc);

do $$ declare t text; begin
 foreach t in array array['roulette_configurations','roulette_settings','roulette_credits','roulette_draws'] loop
  execute format('alter table public.%I enable row level security',t);
  execute format('alter table public.%I force row level security',t);
  execute format('revoke all on public.%I from public,anon,authenticated,service_role',t);
 end loop;
end $$;

create function public.roulette_immutable() returns trigger
language plpgsql set search_path='' as $$
begin raise sqlstate 'PT409' using message='roulette_history_immutable'; end $$;
create trigger roulette_configuration_immutable before update or delete on public.roulette_configurations
 for each row execute function public.roulette_immutable();
create trigger roulette_credit_immutable before update or delete on public.roulette_credits
 for each row execute function public.roulette_immutable();
create trigger roulette_draw_immutable before update or delete on public.roulette_draws
 for each row execute function public.roulette_immutable();

insert into public.roulette_configurations(id,catalog)
 select (c->>'id')::uuid,c from (select public.roulette_approved_catalog() c) approved;
insert into public.roulette_settings(enabled,configuration_id,activated_at)
 select true,(public.roulette_approved_catalog()->>'id')::uuid,clock_timestamp();

-- ---------------------------------------------------------------------------
-- Pure selection rules (no randomness): which tier/reward a pair of rolls
-- names. A bonus credit skips the «spins» prize; its tier keeps its odds.
-- ---------------------------------------------------------------------------
create function public.roulette_tier_total(tier jsonb,allow_spins boolean) returns integer
language sql immutable set search_path='' as $$
 select coalesce(sum((r->>'weight')::integer),0)::integer from jsonb_array_elements(tier->'rewards') r
 where allow_spins or r#>>'{reference,namespace}' is distinct from 'spins'
$$;

create function public.roulette_tier_for(cfg jsonb,tier_roll integer) returns jsonb
language plpgsql immutable set search_path='' as $$
declare t jsonb; acc integer=0;
begin
 if tier_roll is null or tier_roll not between 0 and 9999 then
  raise sqlstate 'PT422' using message='roulette_invalid_entropy'; end if;
 for t in select value from jsonb_array_elements(cfg->'tiers') loop
  acc=acc+(t->>'weight')::integer;
  if tier_roll<acc then return t; end if;
 end loop;
 raise sqlstate 'PT422' using message='roulette_invalid_configuration';
end $$;

create function public.roulette_select(cfg jsonb,allow_spins boolean,tier_roll integer,reward_roll integer) returns jsonb
language plpgsql immutable set search_path='' as $$
declare t jsonb=public.roulette_tier_for(cfg,tier_roll); r jsonb; acc integer=0;
begin
 if reward_roll is null or reward_roll<0 or reward_roll>=public.roulette_tier_total(t,allow_spins) then
  raise sqlstate 'PT422' using message='roulette_invalid_entropy'; end if;
 for r in select value from jsonb_array_elements(t->'rewards') loop
  continue when not allow_spins and r#>>'{reference,namespace}'='spins';
  acc=acc+(r->>'weight')::integer;
  if reward_roll<acc then return jsonb_build_object('tier',t->>'tier','reward',r); end if;
 end loop;
 raise sqlstate 'PT422' using message='roulette_invalid_configuration';
end $$;

-- Uniform integer in [0,n): 32 bits of a version-4 UUID (pg_strong_random,
-- the server's cryptographic generator) with rejection sampling, so no value
-- is favoured — not the middle, not the extremes, not previous results.
create function public.roulette_random_below(n integer) returns integer
language plpgsql volatile set search_path='' as $$
declare bound bigint; v bigint;
begin
 if n is null or n<1 or n>1000000 then
  raise sqlstate 'PT422' using message='roulette_invalid_entropy'; end if;
 bound=4294967296-(4294967296%n);
 loop
  v=('x'||substr(gen_random_uuid()::text,1,8))::bit(32)::bigint;
  if v<bound then return (v%n)::integer; end if;
 end loop;
end $$;

create function public.roulette_is_uuid(v jsonb) returns boolean
language sql immutable set search_path='' as $$
 select coalesce(jsonb_typeof(v)='string'
  and v#>>'{}' ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',false)
$$;

-- ---------------------------------------------------------------------------
-- Credits.
-- ---------------------------------------------------------------------------
-- Start of a participant's 72-hour clock: activation, League start or joining,
-- whichever is later. The first spin is available at that instant.
create function public.roulette_clock_start(sid uuid,tid uuid) returns timestamptz
language sql stable security definer set search_path='' as $$
 select greatest(cfg.activated_at,s.started_at,p.joined_at)
 from public.roulette_settings cfg cross join public.seasons s
 join public.season_players p on p.season_id=s.id
 where cfg.singleton and s.id=sid and p.trainer_id=tid
$$;

-- Materializes the periodic credits already earned while the League and the
-- participant are active. Idempotent; no login, click or expiry changes them.
create function public.roulette_materialize(sid uuid,tid uuid) returns void
language plpgsql security definer set search_path='' as $$
declare start timestamptz; due bigint;
begin
 if not exists(select 1 from public.seasons s join public.season_players p on p.season_id=s.id
   where s.id=sid and s.status='active' and p.trainer_id=tid and p.status='active') then return; end if;
 start=public.roulette_clock_start(sid,tid);
 if start is null or clock_timestamp()<start then return; end if;
 due=floor(extract(epoch from clock_timestamp()-start)/259200)::bigint+1;
 insert into public.roulette_credits(season_id,trainer_id,kind,origin_key,earned_at)
  select sid,tid,'periodic',n::text,start+(n-1)*interval '72 hours' from generate_series(1,due) n
  on conflict (season_id,trainer_id,kind,origin_key) do nothing;
end $$;

-- Every official matchday close grants one spin to each active participant,
-- once per matchday: re-closing or correcting it never grants another.
create function public.roulette_matchday_credit() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if not exists(select 1 from public.roulette_settings where singleton) then return new; end if;
 insert into public.roulette_credits(season_id,trainer_id,kind,origin_key,earned_at)
  select new.season_id,p.trainer_id,'matchday',new.id::text,clock_timestamp()
  from public.season_players p join public.seasons s on s.id=p.season_id
  where p.season_id=new.season_id and p.status='active' and s.status='active'
  on conflict (season_id,trainer_id,kind,origin_key) do nothing;
 return new;
end $$;
create trigger roulette_matchday_credit after update of status on public.matchdays
 for each row when (new.status='closed' and old.status is distinct from 'closed')
 execute function public.roulette_matchday_credit();

-- ---------------------------------------------------------------------------
-- Rewards: coins, objects and eggs reuse their existing ledgers.
-- ---------------------------------------------------------------------------
alter table public.coin_transactions drop constraint coin_transactions_type_chk,
 add constraint coin_transactions_type_chk check (transaction_type in ('matchday_reward','purchase','penalty',
  'admin_adjustment','compensation','badge_reward','game_completion_reward','enrollment_credit','roulette_reward'));
create unique index coin_transactions_roulette_once on public.coin_transactions(reference_id)
 where transaction_type='roulette_reward';

-- «Vale Bayas»: a reward-only voucher (never sold) to choose any berry.
insert into public.shop_items(code,name,category,description,base_price,enabled,acquisition_mode,image_key,metadata)
 values ('bayas_ruleta','Vale Bayas','bayas',
  'Premio de la ruleta: elige una baya compatible con tu partida.',0,false,'reward_only','sitrus-berry',
  '{"roulette_only":true}'::jsonb);

-- A zero-price reward purchase is a roulette prize only when an immutable draw
-- names this exact purchase, owner, season and item. Metadata alone is never
-- authority: the draw rows cannot be written by any client role.
create function public.roulette_purchase_proven(p public.purchases) returns boolean
language sql stable security definer set search_path='' as $$
 select p.acquisition_type='reward' and p.quantity=1 and p.unit_price=0 and p.promotion_id is null
  and p.origin_redemption_id is null and p.origin_matchday_id is null
  and coalesce(exists(select 1 from public.roulette_draws d join public.shop_items i on i.id=p.shop_item_id
   where d.purchase_id=p.id and d.id::text=p.metadata->>'roulette_draw_id'
    and d.season_id=p.season_id and d.trainer_id=p.trainer_id
    and d.reward#>>'{reference,namespace}'='purchase' and d.reward#>>'{reference,key}'=i.code),false)
$$;
create function public.roulette_purchase_usable(p public.purchases) returns boolean
language sql stable security definer set search_path='' as $$
 select p.acquisition_type='paid' or public.roulette_purchase_proven(p)
$$;

alter table public.purchases drop constraint purchase_acquisition_chk,
 add constraint purchase_acquisition_chk check (
  (acquisition_type='paid' and unit_price>0 and origin_redemption_id is null
    and origin_matchday_id is null and origin_snapshot_revision is null)
  or (acquisition_type='reward' and unit_price=0 and quantity=1 and promotion_id is null
    and idempotency_key is null and balance_after is null and base_price_confirmed is null
    and ((origin_redemption_id is not null and origin_matchday_id is null and origin_snapshot_revision is null)
      or (origin_redemption_id is null and origin_matchday_id is not null and origin_snapshot_revision is not null
        and origin_snapshot_revision>0)
      or (origin_redemption_id is null and origin_matchday_id is null and origin_snapshot_revision is null
        and metadata ? 'roulette_draw_id'))));

-- 075's guard, unchanged, plus the roulette branch first.
create or replace function public.check_purchase_acquisition() returns trigger
language plpgsql security invoker set search_path='' as $$
declare v_item public.shop_items; v_origin public.redemptions;
begin
  select * into v_item from public.shop_items where id=new.shop_item_id for share;
  if new.acquisition_type='paid' and v_item.acquisition_mode<>'purchasable' then
    raise sqlstate 'PT409' using message='item_unavailable'; end if;
  if new.acquisition_type='reward' and new.origin_matchday_id is null and new.origin_redemption_id is null then
    if not public.roulette_purchase_proven(new) then
      raise sqlstate 'PT409' using message='invalid_reward_origin'; end if;
  elsif new.acquisition_type='reward' and new.origin_matchday_id is not null then
    if v_item.acquisition_mode<>'purchasable' or not exists (
      select 1 from public.matchday_snapshot_revisions r join public.season_players p
        on p.id=new.season_player_id and p.season_id=r.season_id
      where r.matchday_id=new.origin_matchday_id and r.revision=new.origin_snapshot_revision
        and r.season_id=new.season_id and p.trainer_id=new.trainer_id and (
          (v_item.code='robar_pokemon' and r.snapshot->>'last_b_player_id'=p.id::text)
          or (r.snapshot#>>'{inputs,config,scoring_mode}' in ('single_round_robin_v1','league_net_v1')
            and v_item.code in ('blindar_pokemon','robar_pokemon') and exists(
              select 1 from jsonb_array_elements(r.snapshot->'single_league_rewards') prize
              where prize->>'season_player_id'=p.id::text and prize->>'code'=v_item.code)))
    ) then raise sqlstate 'PT409' using message='invalid_reward_origin'; end if;
  elsif new.acquisition_type='reward' then
    select * into v_origin from public.redemptions where id=new.origin_redemption_id;
    if not found or v_item.code<>'robbery_shield_voucher' or v_item.acquisition_mode<>'reward_only'
      or v_origin.effect_code is distinct from 'steal' or v_origin.status<>'applied'
      or v_origin.season_id<>new.season_id or v_origin.trainer_id<>new.trainer_id
      or v_origin.season_player_id<>new.season_player_id or v_origin.gift_purchase_id is distinct from new.id then
      raise sqlstate 'PT409' using message='invalid_reward_origin'; end if;
  end if;
  return new;
end $$;

-- A proven roulette prize is used exactly like a paid purchase of the same
-- item. Patch only the one acquisition test in each existing command; the
-- rest of every function stays byte-identical.
create function pg_temp.roulette_patch(fn regprocedure,old text,new text) returns void
language plpgsql as $$
declare d text=pg_get_functiondef(fn); n integer;
begin
 n=(length(d)-length(replace(d,old,'')))/length(old);
 if n<>1 then raise exception '096 patch of %: expected one "%", found %',fn,old,n; end if;
 execute replace(d,old,new);
end $$;
select pg_temp.roulette_patch('public.api_reserve_item_delivery_v073(uuid,uuid,uuid,uuid,text,integer,text)',
 'v_purchase.acquisition_type<>''paid''','not public.roulette_purchase_usable(v_purchase)');
select pg_temp.roulette_patch('public.api_use_permission_item(uuid,uuid,uuid,uuid)',
 'v_purchase.acquisition_type<>''paid''','not public.roulette_purchase_usable(v_purchase)');
select pg_temp.roulette_patch('public.training_context(uuid,uuid)',
 'q.acquisition_type=''paid''','public.roulette_purchase_usable(q)');
select pg_temp.roulette_patch('public.api_training_operation(jsonb)',
 'p.acquisition_type<>''paid''','not public.roulette_purchase_usable(p)');

-- Roulette eggs share the badge egg ledger, operations, exclusions, native
-- generator and provenance. They have no badge milestone or earning save.
alter table public.badge_egg_rewards alter column threshold drop not null,
 alter column earned_save_file_id drop not null,
 alter column earned_identity_revision_id drop not null,
 add constraint badge_egg_reward_source_chk check (
  (threshold is null)=(earned_save_file_id is null) and (threshold is null)=(earned_identity_revision_id is null));

create function public.roulette_egg_requires_draw() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if new.threshold is null and not exists(select 1 from public.roulette_draws d
   where d.egg_reward_id=new.id and d.season_id=new.season_id and d.trainer_id=new.trainer_id
    and d.reward#>>'{reference,namespace}'='egg') then
  raise sqlstate 'PT409' using message='egg_reward_origin_required'; end if;
 return null;
end $$;
create constraint trigger roulette_egg_requires_draw after insert on public.badge_egg_rewards
 deferrable initially deferred for each row execute function public.roulette_egg_requires_draw();

create or replace function public.badge_egg_receipt(g public.badge_egg_rewards,o public.badge_egg_operations) returns jsonb
language sql stable security definer set search_path='' as $$
 select jsonb_build_object('reward_id',g.id,'season_id',g.season_id,'trainer_id',g.trainer_id,'threshold',g.threshold,
  'source',case when g.threshold is null then 'roulette' else 'badge' end,
  'status',case when o.status='COMPLETED' then 'COMPLETED' when o.status='RESERVED' then 'RESERVED' else 'PENDING' end,
  'operation_id',o.operation_id,'source_sha256',o.source_sha256,'identity_revision_id',o.identity_revision_id,
  'save_file_id',o.save_file_id,'spec',g.spec,'intent',o.intent,'output_sha256',o.output_sha256,
  'claim_released',coalesce(o.status='RELEASED',false),'created_at',g.created_at,'reserved_at',o.reserved_at,
  'completed_at',case when o.status='COMPLETED' then o.finished_at else null end,'blocked_reason',null);
$$;

-- The complete queue (badge and roulette eggs) for Launcher 0.26.24+; one
-- physical egg operation at a time per trainer, whatever its source.
alter function public.api_badge_egg_operation(jsonb) rename to api_reward_egg_operation;
select pg_temp.roulette_patch('public.api_reward_egg_operation(jsonb)',
 'order by q.threshold)','order by q.threshold nulls last,q.created_at,q.id)');

-- The original badge-only protocol of older Launchers: it never lists or
-- touches a roulette egg, so their «2/4/6/8 medallas» review stays exact.
create function public.api_badge_egg_operation(r jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare result jsonb;
begin
 if r->>'operation' in ('load','reserve','release','complete') and exists(select 1 from public.badge_egg_rewards
   where id=(r->>'reward_id')::uuid and threshold is null) then
  raise sqlstate 'PT404' using message='egg_reward_not_found'; end if;
 result=public.api_reward_egg_operation(r);
 if r->>'operation'='list' then
  result=jsonb_set(result,'{items}',coalesce((select jsonb_agg(x.value order by x.ordinality)
   from jsonb_array_elements(result->'items') with ordinality x where x.value->>'threshold' is not null),'[]'::jsonb));
 end if;
 return result;
end $$;

-- ---------------------------------------------------------------------------
-- Receipts and the single command used by the API.
-- ---------------------------------------------------------------------------
create function public.roulette_receipt(d public.roulette_draws) returns jsonb
language sql stable security definer set search_path='' as $$
 select jsonb_build_object('spin_id',d.id,'season_id',d.season_id,'trainer_id',d.trainer_id,
  'configuration_id',d.configuration_id,'credit_id',d.credit_id,'credit_kind',c.kind,'created_at',d.created_at,
  'reward',jsonb_build_object('id',d.reward->>'id','name',d.reward->>'name','tier',d.tier)
   ||case when d.reward ? 'icon' then jsonb_build_object('icon','/'||(d.reward->>'icon')) else '{}'::jsonb end,
  'delivery_status',case
   when d.coin_transaction_id is not null or d.reward#>>'{reference,namespace}'='spins' then 'delivered'
   when q.status='used' or e.completed_at is not null then 'delivered'
   when q.status in ('cancelled','refunded') then 'cancelled'
   else 'pending' end,
  'purchase_id',d.purchase_id,'egg_reward_id',d.egg_reward_id,
  'bonus_credits',case when d.reward#>>'{reference,namespace}'='spins' then (d.reward#>>'{reference,key}')::integer else 0 end,
  'coin_amount',case when d.reward#>>'{reference,namespace}'='coins' then (d.reward#>>'{reference,key}')::integer else 0 end)
 from public.roulette_credits c
 left join public.purchases q on q.id=d.purchase_id
 left join public.badge_egg_rewards e on e.id=d.egg_reward_id
 where c.id=d.credit_id
$$;

create function public.api_roulette(r jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare action text=r->>'operation'; tid uuid; sid uuid; k uuid; stamp timestamptz;
 cfg public.roulette_settings; cat jsonb; s public.seasons; p public.season_players;
 d public.roulette_draws; c public.roulette_credits; t jsonb; picked jsonb; ns text; ref text;
 tier_roll integer; reward_roll integer; did uuid; pid uuid; lid uuid; eid uuid; item uuid;
 clock_start timestamptz; next_at timestamptz; available bigint; by_kind jsonb; last_receipt jsonb;
begin
 if jsonb_typeof(r) is distinct from 'object' or action is null
  or action not in ('state','draw','recover','history')
  or exists(select 1 from jsonb_object_keys(r) x where x not in ('operation','season_id','trainer_id','idempotency_key'))
  or not public.roulette_is_uuid(r->'season_id') or not public.roulette_is_uuid(r->'trainer_id')
  or (action in ('draw','recover'))<>(r ? 'idempotency_key')
  or (r ? 'idempotency_key' and not public.roulette_is_uuid(r->'idempotency_key')) then
  raise sqlstate 'PT422' using message='roulette_invalid_request'; end if;
 tid=(r->>'trainer_id')::uuid; sid=(r->>'season_id')::uuid; k=(r->>'idempotency_key')::uuid;
 -- One trainer's requests serialize across tabs and devices.
 perform pg_advisory_xact_lock(hashtextextended('roulette:'||tid::text,0));
 if not exists(select 1 from public.trainers where id=tid and globally_enabled) then
  raise sqlstate 'PT403' using message='roulette_trainer_disabled'; end if;
 if action in ('draw','recover') then
  select * into d from public.roulette_draws where trainer_id=tid and idempotency_key=k;
  if d.id is not null then
   if d.season_id<>sid then raise sqlstate 'PT409' using message='roulette_idempotency_conflict'; end if;
   return jsonb_build_object('receipt',public.roulette_receipt(d));
  end if;
  if action='recover' then return jsonb_build_object('receipt',null); end if;
 end if;

 select * into cfg from public.roulette_settings where singleton;
 select * into s from public.seasons where id=sid for share;
 if action='draw' then
  select * into p from public.season_players where season_id=sid and trainer_id=tid for update;
 else
  select * into p from public.season_players where season_id=sid and trainer_id=tid;
 end if;
 if s.id is null or p.id is null or cfg.configuration_id is null then
  raise sqlstate 'PT404' using message='roulette_not_participant'; end if;
 perform public.roulette_materialize(sid,tid);
 stamp=clock_timestamp();

 if action='history' then
  return jsonb_build_object('items',coalesce((select jsonb_agg(public.roulette_receipt(x) order by x.created_at desc,x.id)
   from public.roulette_draws x where x.id in (select y.id from public.roulette_draws y
    where y.season_id=sid and y.trainer_id=tid order by y.created_at desc,y.id limit 100)),'[]'::jsonb));
 end if;

 if action='state' then
  select count(*),jsonb_build_object('periodic',count(*) filter (where kind='periodic'),
    'matchday',count(*) filter (where kind='matchday'),'bonus',count(*) filter (where kind='bonus'))
   into available,by_kind from public.roulette_credits x
   where x.season_id=sid and x.trainer_id=tid and not exists(select 1 from public.roulette_draws y where y.credit_id=x.id);
  select * into c from public.roulette_credits x where x.season_id=sid and x.trainer_id=tid
   and not exists(select 1 from public.roulette_draws y where y.credit_id=x.id)
   order by (x.kind='bonus') desc,x.earned_at,x.id limit 1;
  if s.status='active' and p.status='active' then
   clock_start=public.roulette_clock_start(sid,tid);
   next_at=clock_start+(floor(greatest(0,extract(epoch from stamp-clock_start))/259200)+1)*interval '72 hours';
  end if;
  select public.roulette_receipt(x) into last_receipt from public.roulette_draws x
   where x.season_id=sid and x.trainer_id=tid order by x.created_at desc,x.id limit 1;
  select x.catalog into cat from public.roulette_configurations x where x.id=cfg.configuration_id;
  return jsonb_build_object('enabled',cfg.enabled,
   'can_draw',cfg.enabled and s.status='active' and p.status='active',
   'configuration_id',cfg.configuration_id,'available_credits',available,'available_credits_by_kind',by_kind,
   'next_credit_kind',c.kind,'next_credit_at',next_at,'server_time',stamp,
   'catalog_definition',cat,'last_draw',last_receipt);
 end if;

 -- action='draw'
 if not cfg.enabled then raise sqlstate 'PT409' using message='roulette_disabled'; end if;
 if s.status<>'active' then raise sqlstate 'PT409' using message='roulette_season_unavailable'; end if;
 if p.status<>'active' then raise sqlstate 'PT403' using message='roulette_not_eligible'; end if;
 -- Extra spins first (the player just won them), then the oldest spin.
 select * into c from public.roulette_credits x where x.season_id=sid and x.trainer_id=tid
  and not exists(select 1 from public.roulette_draws y where y.credit_id=x.id)
  order by (x.kind='bonus') desc,x.earned_at,x.id limit 1;
 if c.id is null then raise sqlstate 'PT409' using message='roulette_no_credits'; end if;
 select x.catalog into cat from public.roulette_configurations x where x.id=cfg.configuration_id;
 tier_roll=public.roulette_random_below(10000);
 t=public.roulette_tier_for(cat,tier_roll);
 reward_roll=public.roulette_random_below(public.roulette_tier_total(t,c.kind<>'bonus'));
 picked=public.roulette_select(cat,c.kind<>'bonus',tier_roll,reward_roll);
 ns=picked#>>'{reward,reference,namespace}'; ref=picked#>>'{reward,reference,key}';
 did=gen_random_uuid();
 if ns='purchase' then
  select id into item from public.shop_items where code=ref;
  if item is null then raise sqlstate 'PT409' using message='roulette_reward_unavailable'; end if;
  pid=gen_random_uuid();
 elsif ns='coins' then lid=gen_random_uuid();
 elsif ns='egg' then eid=gen_random_uuid();
 elsif ns<>'spins' then raise sqlstate 'PT409' using message='roulette_reward_unavailable'; end if;
 insert into public.roulette_draws(id,credit_id,season_id,trainer_id,idempotency_key,configuration_id,tier,reward,
  tier_roll,reward_roll,purchase_id,coin_transaction_id,egg_reward_id,created_at)
  values(did,c.id,sid,tid,k,cfg.configuration_id,picked->>'tier',picked->'reward',tier_roll,reward_roll,
   pid,lid,eid,stamp) returning * into d;
 if ns='coins' then
  insert into public.coin_transactions(id,season_id,trainer_id,season_player_id,amount,transaction_type,
   reference_type,reference_id,metadata,created_by_trainer_id)
   values(lid,sid,tid,p.id,ref::integer,'roulette_reward','roulette_draw',did,
    jsonb_build_object('roulette_draw_id',did,'reward_id',picked#>>'{reward,id}'),tid);
 elsif ns='purchase' then
  insert into public.purchases(id,season_id,trainer_id,season_player_id,shop_item_id,quantity,unit_price,
   status,acquisition_type,metadata)
   values(pid,sid,tid,p.id,item,1,0,'pending','reward',
    jsonb_build_object('roulette_draw_id',did,'reward_id',picked#>>'{reward,id}'));
 elsif ns='egg' then
  insert into public.badge_egg_rewards(id,season_id,trainer_id) values(eid,sid,tid);
 else
  insert into public.roulette_credits(season_id,trainer_id,kind,origin_key,earned_at)
   select sid,tid,'bonus',did::text||':'||n,stamp from generate_series(1,ref::integer) n;
 end if;
 return jsonb_build_object('receipt',public.roulette_receipt(d));
end $$;

-- ---------------------------------------------------------------------------
-- Privileges: only the API's service role may call the two commands and the
-- purchase predicates that existing service-role commands now evaluate.
-- ---------------------------------------------------------------------------
revoke all on function public.roulette_approved_catalog(),public.roulette_immutable(),
 public.roulette_tier_total(jsonb,boolean),public.roulette_tier_for(jsonb,integer),
 public.roulette_select(jsonb,boolean,integer,integer),public.roulette_random_below(integer),
 public.roulette_is_uuid(jsonb),public.roulette_clock_start(uuid,uuid),public.roulette_materialize(uuid,uuid),
 public.roulette_matchday_credit(),public.roulette_egg_requires_draw(),
 public.roulette_receipt(public.roulette_draws),public.api_roulette(jsonb),public.api_badge_egg_operation(jsonb),
 public.roulette_purchase_proven(public.purchases),public.roulette_purchase_usable(public.purchases)
 from public,anon,authenticated,service_role;
grant execute on function public.api_roulette(jsonb),public.api_badge_egg_operation(jsonb),
 public.roulette_purchase_proven(public.purchases),public.roulette_purchase_usable(public.purchases)
 to service_role;

comment on function public.api_roulette(jsonb) is
 'League roulette: state, draw, recover and history for the authenticated trainer. The database draws the reward.';
comment on function public.api_reward_egg_operation(jsonb) is
 'Box 6 egg queue for badge and roulette eggs (Launcher 0.26.24+).';
comment on function public.api_badge_egg_operation(jsonb) is
 'Badge-only view of the egg queue for older Launchers; roulette eggs are not listed or touched.';

commit;
