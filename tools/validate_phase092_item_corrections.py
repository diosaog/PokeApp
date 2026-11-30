"""Rollback-only RPC/privilege checks on the caller's disposable PostgreSQL.

Synthetic owners, purchases and heads only. Never connects to production.
"""

from tools.validate_phase21_native import PLAYER, SAVE, SEASON, TRAINER, sql as native_sql

ADMIN = "66666666-6666-6666-6666-666666666666"
OTHER = "77777777-7777-7777-7777-777777777777"
OTHER_PLAYER = "88888888-8888-8888-8888-888888888888"
PURCHASE = "09200000-0000-4000-8000-000000000001"
PURCHASE2 = "09200000-0000-4000-8000-000000000002"
CORRECTION = "09200000-0000-4000-8000-000000000003"
CORRECTION2 = "09200000-0000-4000-8000-000000000004"
OP = "09200000-0000-4000-8000-000000000005"
OP2 = "09200000-0000-4000-8000-000000000006"
SAVE2 = "09200000-0000-4000-8000-000000000007"
SAVE3 = "09200000-0000-4000-8000-000000000008"
A, B, C = "a" * 64, "b" * 64, "c" * 64


def validate(pg):
    seed = native_sql().split("select case when public.observed_native_progress")[0]
    seed = seed.replace("begin;", "begin; update public.seasons set status='draft' where status='active';")
    sql = f"""
insert into public.trainers(id,display_name,slug,is_admin) values
  ('{ADMIN}','Correction Admin','correction-admin',true),
  ('{OTHER}','Other Correction Owner','other-correction-owner',false);
insert into public.season_players(id,season_id,trainer_id,status)
 values ('{OTHER_PLAYER}','{SEASON}','{OTHER}','active');
insert into public.save_files(id,season_id,trainer_id,storage_key,original_filename,sha256,parser_status)
 values ('{SAVE2}','{SEASON}','{TRAINER}','fixture/correction/b','fixture.sav','{B}','parsed'),
        ('{SAVE3}','{SEASON}','{TRAINER}','fixture/correction/c','fixture.sav','{C}','parsed');
insert into public.purchases(id,season_id,trainer_id,season_player_id,shop_item_id,quantity,unit_price,status)
 select p::uuid,'{SEASON}','{TRAINER}','{PLAYER}',s.id,1,7,'used'
 from unnest(array['{PURCHASE}','{PURCHASE2}']) p cross join public.shop_items s where s.code='lupa';
insert into public.item_deliveries(purchase_id,season_id,trainer_id,operation_id,kind,item_code,game_item_id,game,
 status,source_sha256,output_sha256,finished_at)
 select id,'{SEASON}','{TRAINER}',gen_random_uuid(),'bag','zoom_lens',276,'X','DELIVERED',repeat('d',64),'{A}',now()
 from public.purchases where id in ('{PURCHASE}','{PURCHASE2}');

create function pg_temp.expect_correction(payload jsonb, expected_state text, expected_message text) returns void
 language plpgsql as $$ begin
  begin
    perform public.api_item_delivery_correction(payload);
  exception when others then
    assert sqlstate=expected_state and sqlerrm=expected_message,
      format('expected %s/%s got %s/%s',expected_state,expected_message,sqlstate,sqlerrm);
    return;
  end;
  raise exception 'expected correction refusal %',expected_message;
end $$;

set local role service_role;
do $$ declare
 base jsonb:=jsonb_build_object('season_id','{SEASON}','trainer_id','{TRAINER}','id','{CORRECTION}');
 queue jsonb; request jsonb; row jsonb; original jsonb; snapshot jsonb; key text; value jsonb;
begin
 queue:=base||jsonb_build_object('operation','queue','purchase_id','{PURCHASE}','actor_trainer_id','{ADMIN}',
  'reason','Correct the proven Lupa delivery','game','X','authorized_trainer_key',repeat('e',64),'cloud_source_sha256','{A}');
 snapshot:=jsonb_build_object('purchases',(select jsonb_agg(to_jsonb(p) order by p.id) from public.purchases p),
  'deliveries',(select jsonb_agg(to_jsonb(d) order by d.id) from public.item_deliveries d),
  'coins',(select coalesce(jsonb_agg(to_jsonb(c) order by c.id),'[]') from public.coin_transactions c));
 perform pg_temp.expect_correction(queue||jsonb_build_object('actor_trainer_id','{TRAINER}'),'PT403','correction_admin_required');
 perform pg_temp.expect_correction(queue||jsonb_build_object('trainer_id','{OTHER}'),'PT404','correction_purchase_not_found');
 perform pg_temp.expect_correction(queue-'cloud_source_sha256','PT409','correction_source_changed');
 perform pg_temp.expect_correction(queue||jsonb_build_object('game','Y'),'PT409','correction_source_changed');
 update public.trainers set globally_enabled=false where id='{TRAINER}';
 perform pg_temp.expect_correction(base||jsonb_build_object('operation','list'),'PT403','correction_owner_required');
 update public.trainers set globally_enabled=true where id='{TRAINER}';

 -- Only a used, paid quantity-one Lupa delivered as Telescopio is eligible.
 update public.purchases set status='pending' where id='{PURCHASE}';
 perform pg_temp.expect_correction(queue,'PT409','correction_purchase_ineligible');
 update public.purchases set status='used',quantity=2 where id='{PURCHASE}';
 perform pg_temp.expect_correction(queue,'PT409','correction_purchase_ineligible');
 update public.purchases set quantity=1 where id='{PURCHASE}';
 update public.item_deliveries set item_code='wide_lens',game_item_id=265 where purchase_id='{PURCHASE}';
 perform pg_temp.expect_correction(queue,'PT409','correction_purchase_ineligible');
 update public.item_deliveries set item_code='zoom_lens',game_item_id=276,status='RELEASED' where purchase_id='{PURCHASE}';
 perform pg_temp.expect_correction(queue,'PT409','correction_purchase_ineligible');
 update public.item_deliveries set status='DELIVERED' where purchase_id='{PURCHASE}';
 row:=public.api_item_delivery_correction(queue);
 assert row->>'status'='PENDING' and row->>'from_item'='zoom_lens' and row->>'to_item'='wide_lens','queued exact pair';
 assert public.api_item_delivery_correction(queue)=row,'queue idempotence';
 assert jsonb_array_length(public.api_item_delivery_correction(base||jsonb_build_object('operation','list'))->'items')=1,'owner sees correction';
 assert jsonb_array_length(public.api_item_delivery_correction(base||jsonb_build_object('operation','list','trainer_id','{OTHER}'))->'items')=0,'other owner list empty';
 perform pg_temp.expect_correction(base||jsonb_build_object('operation','load','trainer_id','{OTHER}'),'PT404','correction_not_found');

 request:=base||jsonb_build_object('operation','claim','operation_id','{OP}','source_sha256','{A}','game','X');
 -- Regression: NOT(false OR NULL) must never admit a stale unsynced source.
 update public.season_players set current_save_file_id='{SAVE3}' where id='{PLAYER}';
 perform pg_temp.expect_correction(request,'PT409','correction_source_not_synced');
 perform pg_temp.expect_correction(request||jsonb_build_object('source_sha256','{B}'),'PT409','correction_source_not_synced');
 update public.season_players set current_save_file_id='{SAVE}' where id='{PLAYER}';
 row:=public.api_item_delivery_correction(request);
 assert row->>'status'='RESERVED' and row->>'source_sha256'='{A}','claim current synced head';
 assert public.api_item_delivery_correction(request)=row,'claim idempotence';
 perform pg_temp.expect_correction(request||jsonb_build_object('operation_id','{OP2}'),'PT409','correction_in_progress');
 perform pg_temp.expect_correction(request||jsonb_build_object('source_sha256','{B}'),'PT409','correction_in_progress');
 perform pg_temp.expect_correction(request||jsonb_build_object('operation','release','operation_id','{OP2}'),'PT409','correction_idempotency_conflict');
 row:=public.api_item_delivery_correction(request||jsonb_build_object('operation','release'));
 assert row->>'status'='PENDING' and row->>'source_sha256' is null and row->>'operation_id' is null,'release unwritten correction';
 assert public.api_item_delivery_correction(request||jsonb_build_object('operation','release'))=row,'release idempotence';
 request:=request||jsonb_build_object('operation_id','{OP2}');
 perform public.api_item_delivery_correction(request);
 request:=request||jsonb_build_object('operation','complete','output_sha256','{B}');
 perform pg_temp.expect_correction(request,'PT409','correction_source_changed');
 perform pg_temp.expect_correction(request||jsonb_build_object('source_sha256','{C}'),'PT409','correction_idempotency_conflict');
 perform pg_temp.expect_correction(request-'output_sha256','PT422','correction_invalid_request');
 update public.season_players set current_save_file_id='{SAVE2}' where id='{PLAYER}';
 row:=public.api_item_delivery_correction(request);
 assert row->>'status'='COMPLETED' and row->>'output_sha256'='{B}','complete only ingested corrected head';
 assert public.api_item_delivery_correction(request)=row,'complete idempotence';
 perform pg_temp.expect_correction(request||jsonb_build_object('output_sha256','{C}'),'PT409','correction_idempotency_conflict');
 perform pg_temp.expect_correction(request-'output_sha256','PT422','correction_invalid_request');
 assert public.api_item_delivery_correction(request||jsonb_build_object('operation','release'))->>'status'='COMPLETED','complete cannot release';
 assert jsonb_array_length(public.api_item_delivery_correction(base||jsonb_build_object('operation','list'))->'items')=0,'complete leaves pending list';

 -- A cloud-corrected head admits exactly the retained old local hash as well.
 update public.season_players set current_save_file_id='{SAVE}' where id='{PLAYER}';
 base:=base||jsonb_build_object('id','{CORRECTION2}');
 queue:=queue||jsonb_build_object('id','{CORRECTION2}','purchase_id','{PURCHASE2}');
 perform public.api_item_delivery_correction(queue);
 request:=base||jsonb_build_object('operation','cloud','source_sha256','{A}','output_sha256','{B}');
 perform pg_temp.expect_correction(request,'PT409','correction_source_changed');
 update public.season_players set current_save_file_id=null where id='{PLAYER}';
 perform pg_temp.expect_correction(request,'PT409','correction_source_changed');
 update public.season_players set current_save_file_id='{SAVE2}' where id='{PLAYER}';
 perform pg_temp.expect_correction(request-'source_sha256','PT409','correction_source_changed');
 perform pg_temp.expect_correction(request-'output_sha256','PT422','correction_invalid_request');
 perform pg_temp.expect_correction(request||jsonb_build_object('output_sha256','{A}'),'PT422','correction_invalid_request');
 row:=public.api_item_delivery_correction(request);
 assert row->>'cloud_output_sha256'='{B}' and row->>'status'='PENDING' and row->>'cloud_applied_at' is not null,'cloud correction audited independently';
 assert public.api_item_delivery_correction(request)=row,'cloud marker idempotence';
 update public.season_players set current_save_file_id='{SAVE3}' where id='{PLAYER}';
 perform pg_temp.expect_correction(request||jsonb_build_object('output_sha256','{C}'),'PT409','correction_idempotency_conflict');
 update public.season_players set current_save_file_id='{SAVE2}' where id='{PLAYER}';
 request:=base||jsonb_build_object('operation','claim','operation_id','{OP}','source_sha256','{C}','game','X');
 perform pg_temp.expect_correction(request,'PT409','correction_source_not_synced');
 row:=public.api_item_delivery_correction(request||jsonb_build_object('source_sha256','{A}'));
 assert row->>'status'='RESERVED' and row->>'source_sha256'='{A}','old local source bound to exact cloud output';
 row:=public.api_item_delivery_correction(base||jsonb_build_object('operation','complete','operation_id','{OP}','source_sha256','{A}','output_sha256','{B}'));
 assert row->>'status'='COMPLETED','old local source completes against already corrected cloud';
 assert snapshot=jsonb_build_object('purchases',(select jsonb_agg(to_jsonb(p) order by p.id) from public.purchases p),
  'deliveries',(select jsonb_agg(to_jsonb(d) order by d.id) from public.item_deliveries d),
  'coins',(select coalesce(jsonb_agg(to_jsonb(c) order by c.id),'[]') from public.coin_transactions c)),
  'no purchase, historical receipt or coin row changed';
end $$;
reset role;

do $$ declare role_name text; privilege text; begin
 foreach role_name in array array['anon','authenticated'] loop
  foreach privilege in array array['SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER'] loop
   assert not has_table_privilege(role_name,'public.item_delivery_corrections',privilege),'no browser table privilege';
  end loop;
  assert not has_function_privilege(role_name,'public.api_item_delivery_correction(jsonb)','EXECUTE'),'no browser correction RPC';
 end loop;
 assert has_function_privilege('service_role','public.api_item_delivery_correction(jsonb)','EXECUTE'),'service RPC grant';
 assert not has_table_privilege('service_role','public.item_delivery_corrections','DELETE'),'no service delete';
 assert (select relrowsecurity and relforcerowsecurity from pg_class where oid='public.item_delivery_corrections'::regclass),'forced RLS';
 assert not exists(select 1 from pg_policies where schemaname='public' and tablename='item_delivery_corrections'),'no permissive browser policy';
end $$;
set local role authenticated;
do $$ begin
 begin perform 1 from public.item_delivery_corrections; raise exception 'browser read succeeded';
 exception when insufficient_privilege then null; end;
 begin perform public.api_item_delivery_correction('{{}}'::jsonb); raise exception 'browser RPC succeeded';
 exception when insufficient_privilege then null; end;
end $$;
reset role;
rollback;
"""
    pg.sql(seed + sql, user="supabase_admin")
    return {
        "status": "PASS",
        "checks": [
            "admin-only queue; enabled owner and exact delivered paid Lupa eligibility",
            "owner-isolated list/load; no browser table/RPC privileges; forced RLS",
            "queue, claim, release, cloud marker and completion idempotence",
            "claim current synced hash or exact old hash bound to audited cloud output",
            "stale source with NULL cloud output rejected; missing head/hash rejected",
            "CAS completion only after corrected output becomes current ingested head",
            "competing attempt/source, conflicting completion and invalid output refused",
            "purchases, historical delivery receipts and coins remain identical",
            "all synthetic rows and operational mutations rolled back",
        ],
    }
