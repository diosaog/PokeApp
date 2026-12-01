"""095 acceptance on disposable loopback PG17; all fixtures roll back.

Reproduce the 094 team-lock refusal, then prove a frozen team does not prevent
an independently verified Box 6 gift. Existing physical-operation and identity
guards remain active. This module has no production connection or credentials.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
import socket
import sys
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from app.application.badge_eggs import pool_hash
from app.application.save_ingestion import badge_egg_registration
from app.domain.badge_eggs import CATALOG_VERSION, eligible_pool
from tools.phase30_release_audit import SupabaseLikePG
from tools.validate_phase074_training import literal, validate as training_fixture

ROOT = Path(__file__).resolve().parents[1]


def rpc(conn, body):
    try:
        with conn.transaction():
            conn.execute("set local role service_role")
            return conn.execute("select public.api_badge_egg_operation(%s)", (Jsonb(body),)).fetchone()[0]
    finally:
        conn.execute("reset role")


def refused(conn, body, reason):
    try:
        rpc(conn, body)
    except psycopg.Error as error:
        assert error.sqlstate == "PT409" and error.diag.message_primary == reason, (
            error.sqlstate, error.diag.message_primary, reason)
    else:
        raise AssertionError("Expected " + reason)


def _validate(pg, *, reproduce_094=False):
    sys.path.insert(0, str(ROOT / "tests"))
    from test_phase074_training import VERSION, observation

    fixture = training_fixture(None, capture_only=True)
    sid, tid, pid, purchase = (fixture[key] for key in (
        "season_id", "trainer_id", "season_player_id", "purchase_id"))
    initial = deepcopy(fixture["initial_register"])
    initial["payload"]["native_progress"]["badge_flags"] = [True] * 8
    initial["identity_plan"]["parsed_payload"]["native_progress"]["badge_flags"] = [True] * 8
    seed = fixture["seed_sql"].replace(literal(fixture["initial_register"]), literal(initial))
    version_id, matchday_id, lock_id = (str(uuid4()) for _ in range(3))
    checks = []
    with psycopg.connect(host="127.0.0.1", port=pg.port, dbname=pg.database,
                         user="supabase_admin", autocommit=True) as conn:
        initial_tables = {table: conn.execute("select count(*) from public." + table).fetchone()[0]
                          for table in ("trainers", "seasons", "team_locks", "badge_egg_rewards", "badge_egg_operations")}
        with conn.transaction(force_rollback=True):
            conn.execute(seed)
            conn.execute("""insert into public.season_config_versions(id,season_id,version_number,name,
                effective_from_matchday,total_matchdays,division_count,created_by_trainer_id)
                values(%s,%s,1,'095 fixture',1,2,1,%s)""", (version_id, sid, tid))
            conn.execute("""insert into public.matchdays(id,season_id,number,status,season_config_version_id)
                values(%s,%s,2,'scheduled',%s)""", (matchday_id, sid, version_id))
            conn.execute("update public.seasons set current_matchday_id=%s where id=%s", (matchday_id, sid))
            conn.execute("""insert into public.team_locks(id,season_id,matchday_id,trainer_id,season_player_id,
                save_file_id,save_sha256,public_team_snapshot,private_team_snapshot)
                values(%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (
                    lock_id, sid, matchday_id, tid, pid, initial["save_id"], initial["sha256"],
                    Jsonb([{"species": "Frozen fixture", "level": 44}]), Jsonb([{"private": "unchanged"}])) )
            frozen = conn.execute("select to_jsonb(l) from public.team_locks l where id=%s", (lock_id,)).fetchone()[0]
            fixation = conn.execute("select to_jsonb(f) from public.team_lock_first_fixations f where lock_id=%s", (lock_id,)).fetchone()[0]
            scope = dict(season_id=sid, trainer_id=tid)
            listed = rpc(conn, dict(operation="list", **scope))
            gid = listed["items"][0]["reward_id"]
            base = dict(**scope, reward_id=gid)
            context = rpc(conn, dict(operation="context", **base))
            pool = eligible_pool("Y", context["history_species"])
            spec = dict(schema_version=1, catalog_version=CATALOG_VERSION, pool_hash=pool_hash("Y", pool),
                        species_id=pool[0], egg_seed="1"*64, awarded_on="2026-12-01")
            mutation = dict(kind="grant_badge_egg", reward_id=gid,
                            **{key: spec[key] for key in ("species_id", "egg_seed", "awarded_on")})
            intent = dict(game="Y", trainer_key="d"*64, expected_sha256=context["save"]["sha256"], mutation=mutation)
            reserve = dict(operation="reserve", **base, operation_id=str(uuid4()),
                source_sha256=context["save"]["sha256"], save_file_id=context["save"]["id"],
                identity_revision_id=context["revision"]["id"], context_hash=context["context_hash"],
                spec=spec, eligible_pool=list(pool), intent=intent)
            if reproduce_094:
                refused(conn, reserve, "training_competitive_lock")
                checks.append("094 reproduces a badge grant refusal solely because a current frozen team exists")
            else:
                # The virtual training rule remains unchanged: IV/nature
                # edits of a locked team's members still require its guard.
                try:
                    with conn.transaction():
                        conn.execute("select public.training_assert_available(%s,%s)", (sid, tid))
                except psycopg.Error as error:
                    assert error.diag.message_primary == "training_competitive_lock"
                else:
                    raise AssertionError("Virtual training lost its competitive lock")
                checks.append("virtual training still rejects edits under the same frozen team lock")

                head_id, entity_id = context["revision"]["id"], fixture["pokemon_entity_id"]
                authorization_sql = """insert into public.item_use_authorizations(id,operation_id,idempotency_key,
                    purchase_id,season_id,trainer_id,target_pokemon_entity_id,save_file_id,save_sha256,
                    identity_revision_id,effect_code,status) values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"""
                def authorization(aid, effect="revive", status="PREPARED"):
                    conn.execute(authorization_sql, (aid, str(aid), str(aid), purchase, sid, tid, entity_id,
                        initial["save_id"], initial["sha256"], head_id, effect, status))

                scenarios = [
                    ("bag delivery", "training_save_busy", lambda: conn.execute("""insert into public.item_deliveries
                        (purchase_id,season_id,trainer_id,operation_id,kind,item_code,game_item_id,game,status)
                        values(%s,%s,%s,%s,'bag','rare_candy',50,'Y','RESERVED')""", (purchase,sid,tid,str(uuid4())))),
                    ("revive authorization", "training_save_busy", lambda: authorization(str(uuid4()))),
                    ("virtual training", "egg_reward_save_busy", lambda: conn.execute("""insert into public.training_operations
                        (operation_id,purchase_id,purchase_season_id,season_id,trainer_id,pokemon_entity_id,
                        save_file_id,identity_revision_id,request_hash,intent,status)
                        values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'RESERVED')""", (
                            str(uuid4()),purchase,fixture["purchase_season_id"],sid,tid,entity_id,
                            initial["save_id"],head_id,"e"*64,Jsonb({"kind":"fixture"})))),
                    ("item correction", "egg_reward_save_busy", lambda: conn.execute("""insert into public.item_delivery_corrections
                        (purchase_id,season_id,trainer_id,actor_trainer_id,reason,from_item,to_item,game,
                        authorized_trainer_key,status,operation_id,source_sha256,cloud_source_sha256)
                        values(%s,%s,%s,%s,'095 fixture','zoom_lens','wide_lens','Y',%s,'RESERVED',%s,%s,%s)""", (
                            purchase,sid,tid,tid,"d"*64,str(uuid4()),"a"*64,"a"*64))),
                    ("dead Box 6", "egg_reward_box6_is_dead_box", lambda: conn.execute(
                        "update public.season_players set dead_box_number=6 where id=%s", (pid,))),
                ]
                for label, reason, setup in scenarios:
                    with conn.transaction(force_rollback=True):
                        setup()
                        refused(conn, reserve, reason)
                    checks.append(label + " still blocks a badge grant")
                with conn.transaction(force_rollback=True):
                    aid = str(uuid4())
                    authorization(aid, "steal", "APPLIED_VERIFIED")
                    conn.execute("insert into public.item_use_transfers(authorization_id,donor_id,plans,adjudicated_at) values(%s,%s,'{}',now())", (aid,tid))
                    conn.execute("""insert into public.item_use_transfer_legs(authorization_id,side,season_id,trainer_id,
                        save_file_id,identity_revision_id,source_sha256,obligation)
                        values(%s,'source',%s,%s,%s,%s,%s,'PHYSICAL_PENDING')""", (
                            aid,sid,tid,initial["save_id"],head_id,initial["sha256"]))
                    refused(conn, reserve, "training_save_busy")
                checks.append("adjudicated but physically unsettled transfer still blocks a badge grant")

                claimed = rpc(conn, reserve)
                assert claimed["status"] == "RESERVED" and claimed["spec"] == spec
                assert rpc(conn, reserve) == claimed
                checks.append("existing current Team Lock permits one immutable/idempotent badge reservation")
                # The race guard remains: a new lock/write cannot replace a
                # competitive snapshot while an egg owns the physical source.
                for statement, values in (("update public.team_locks set metadata=metadata||'{\"race\":true}' where id=%s", (lock_id,)),
                    ("update public.season_players set dead_box_number=6 where id=%s", (pid,))):
                    try:
                        with conn.transaction():
                            conn.execute(statement, values)
                    except psycopg.Error as error:
                        assert error.diag.message_primary == "egg_reward_save_busy"
                    else:
                        raise AssertionError("Competing write bypassed reserved egg")
                checks.append("reserved egg still excludes competing Team Lock updates and source-context changes")

                source = observation()
                evidence = replace(source.party[0].identity, pid=12345678, encryption_constant=87654321,
                    egg_location=60002, egg_date=spec["awarded_on"], met_location=0, met_level=1, met_date=None)
                egg = source.party[0].model_copy(update=dict(species_id=spec["species_id"],level=1,
                    ability_id=54,form=0,is_egg=True,identity=evidence,item_id=0))
                boxes = tuple(box.model_copy(update={"slots":(egg,*box.slots[1:])}) if box.number==6 else box for box in source.boxes)
                output = source.model_copy(update={"boxes":boxes})
                registration = badge_egg_registration(sid,tid,output,VERSION,context["save"]["id"],"b"*64,
                    context["registration"],gid,spec)
                complete = dict(operation="complete",**base,operation_id=reserve["operation_id"],
                    output_sha256="b"*64,registration=registration,result={"synthetic_sql_proof":True})
                result = rpc(conn,complete)
                assert result["status"]=="COMPLETED" and rpc(conn,complete)==result
                assert conn.execute("select to_jsonb(l) from public.team_locks l where id=%s",(lock_id,)).fetchone()[0]==frozen
                assert conn.execute("select to_jsonb(f) from public.team_lock_first_fixations f where lock_id=%s",(lock_id,)).fetchone()[0]==fixation
                checks.append("verified gift completion preserves the entire frozen Team Lock and first-fixation record")
                for role in ("anon","authenticated","service_role"):
                    assert not conn.execute("select has_function_privilege(%s,'public.badge_egg_assert_available(uuid,uuid)','EXECUTE')",(role,)).fetchone()[0]
                checks.append("private guard remains uncallable by browser and direct service RPC")
        assert all(conn.execute("select count(*) from public."+table).fetchone()[0]==count
                   for table,count in initial_tables.items())
        checks.append("all fixture rows roll back; caller data remains untouched")
    return {"status":"PASS","checks":checks,"production_writes":0}


def validate(pg):
    return _validate(pg)


def validate_rehearsal(pg):
    """Use a separate cluster so the restored production copy stays untouched."""
    with socket.socket() as available:
        available.bind(("127.0.0.1",0))
        port=available.getsockname()[1]
    isolated=SupabaseLikePG(pg.bin,port)
    try:
        isolated.start()
        for path in sorted((ROOT/"supabase/v2/migrations").glob("*.sql")):
            if int(path.name[:3])<=94:
                isolated.sql(path.read_text(encoding="utf-8"))
        before=_validate(isolated,reproduce_094=True)
        isolated.sql((ROOT/"supabase/v2/migrations/095_badge_egg_team_lock.sql").read_text(encoding="utf-8"))
        result=validate(isolated)
        return result|{"before_095":before,"restored_copy_fixture_writes":0,
                       "scope":"separate disposable loopback cluster"}
    finally:
        isolated.stop(remove=True)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port",type=int,default=55196)
    cli.add_argument("--output",type=Path)
    args=cli.parse_args()
    pg=SupabaseLikePG(Path(os.environ["LOCALAPPDATA"])/"PokeAppDev/pg17/pgsql/bin",args.port)
    try:
        pg.start()
        for path in sorted((ROOT/"supabase/v2/migrations").glob("*.sql")):
            if int(path.name[:3])<=94:
                pg.sql(path.read_text(encoding="utf-8"))
        before=_validate(pg,reproduce_094=True)
        pg.sql((ROOT/"supabase/v2/migrations/095_badge_egg_team_lock.sql").read_text(encoding="utf-8"))
        report=validate(pg)|{"before_095":before}
    finally:
        pg.stop(remove=True)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
