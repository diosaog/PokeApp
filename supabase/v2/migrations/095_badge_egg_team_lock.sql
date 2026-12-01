-- Badge gifts add a new individual to empty Box 6 storage. They do not train
-- or replace any member of a frozen competitive team. Keep physical-operation
-- exclusion, but do not inherit virtual training's competitive-team lock.
begin;

create or replace function public.badge_egg_assert_available(sid uuid,tid uuid) returns void
language plpgsql security definer set search_path='' as $$
begin
 -- Same physical exclusions as training_assert_available. That function also
 -- forbids a current team lock, which remains correct for IV/nature training.
 if exists(select 1 from public.item_deliveries where season_id=sid and trainer_id=tid and status='RESERVED')
  or exists(select 1 from public.item_use_transfer_legs where season_id=sid and trainer_id=tid and not released)
  or exists(select 1 from public.item_use_authorizations a where a.season_id=sid and a.trainer_id=tid
   and a.status<>'APPLIED_VERIFIED' and not exists(select 1 from public.item_use_transfers x
    where x.authorization_id=a.id and x.terminal='CANCELLED')) then
  raise sqlstate 'PT409' using message='training_save_busy'; end if;
 if exists(select 1 from public.season_players where season_id=sid and trainer_id=tid and dead_box_number=6) then
  raise sqlstate 'PT409' using message='egg_reward_box6_is_dead_box'; end if;
 if exists(select 1 from public.training_operations where season_id=sid and trainer_id=tid and status='RESERVED')
  or exists(select 1 from public.item_delivery_corrections where season_id=sid and trainer_id=tid and status='RESERVED') then
  raise sqlstate 'PT409' using message='egg_reward_save_busy'; end if;
end $$;

revoke all on function public.badge_egg_assert_available(uuid,uuid) from public,anon,authenticated,service_role;
comment on function public.badge_egg_assert_available(uuid,uuid) is
 'Private badge delivery guard: frozen team locks remain untouched and do not block empty-Box-6 gifts; every competing physical operation still blocks.';

commit;
