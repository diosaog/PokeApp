"""093 permissions/CAS/lifecycle checks on disposable loopback PostgreSQL.

validate(pg) uses synthetic rows inside one rollback-only transaction, including
on a restored backup. The standalone command also proves concurrent replacement
and upload-versus-finish serialization on a separate fresh database only.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from threading import Barrier, Event
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb


def connect(pg):
    return psycopg.connect(host="127.0.0.1", port=pg.port, user="supabase_admin", dbname=pg.database)


def scalar(conn, sql, args=()):
    return conn.execute(sql, args).fetchone()[0]


def seed(conn):
    names = ("sid", "other_sid", "admin", "a", "b", "reader", "pa", "pb", "config", "division", "day", "mid")
    v = dict(zip(names, (str(uuid4()) for _ in names)))
    # A backup can contain an active season; the fixture remains rollback-only.
    conn.execute("update public.seasons set status='draft' where status='active'")
    for who in ("admin", "a", "b", "reader"):
        conn.execute("insert into public.trainers(id,display_name,slug,is_admin) values(%s,%s,%s,%s)",
                     (v[who], "Replay " + who, "replay-093-"+v[who], who == "admin"))
    for sid in (v["sid"], v["other_sid"]):
        conn.execute("insert into public.seasons(id,name,status) values(%s,'093 replay fixture','draft')", (sid,))
    for player, trainer in (("pa", "a"), ("pb", "b")):
        conn.execute("insert into public.season_players(id,season_id,trainer_id) values(%s,%s,%s)",
                     (v[player], v["sid"], v[trainer]))
    conn.execute("""insert into public.season_config_versions(id,season_id,version_number,name,
        effective_from_matchday,total_matchdays,division_count,division_sizes)
        values(%s,%s,1,'093 config',1,2,1,'{"A":2}')""", (v["config"],v["sid"]))
    conn.execute("insert into public.divisions(id,season_id,code,name,tier_order) values(%s,%s,'A','093 League',1)",
                 (v["division"],v["sid"]))
    conn.execute("""insert into public.matchdays(id,season_id,number,status,season_config_version_id,closed_at)
        values(%s,%s,1,'closed',%s,now())""", (v["day"],v["sid"],v["config"]))
    conn.execute("""insert into public.matches(id,season_id,matchday_id,division_id,player_a_id,player_b_id,
        winner_id,status) values(%s,%s,%s,%s,%s,%s,%s,'completed')""",
        (v["mid"],v["sid"],v["day"],v["division"],v["pa"],v["pb"],v["pa"]))
    conn.execute("update public.seasons set status='active',started_at=now() where id=%s",(v["sid"],))
    return v


def request(v, *, actor="a", expected=0, operation=None, token=None):
    log="|player|p1|Iker|\n|player|p2|Samu|\n|start\n|turn|1\n|win|Samu\n"
    return dict(operation="put", season_id=v["sid"], match_id=v["mid"], actor_trainer_id=v[actor],
        filename="fixture.html", player_a="Iker", player_b="Samu", winner="Samu", turns=1,
        battle_log=log, watch_token=token or uuid4().hex+uuid4().hex,
        request_sha256=sha256(log.encode()).hexdigest(), expected_revision=expected,
        operation_key=operation or str(uuid4()))


def rpc(conn, body):
    with conn.transaction():
        conn.execute("set local role service_role")
        result=scalar(conn,"select public.api_match_replays(%s)",(Jsonb(body),))
        conn.execute("reset role")
        return result


def refused(conn, body, status, message):
    try:
        rpc(conn, body)
    except psycopg.Error as error:
        assert error.sqlstate==status and error.diag.message_primary==message, (
            error.sqlstate,error.diag.message_primary,status,message)
        return
    raise AssertionError("Expected replay refusal: "+message)


def facts(conn):
    return {table:scalar(conn,f"select md5(coalesce(string_agg(to_jsonb(t)::text,'|' order by to_jsonb(t)::text),'')) "
                              f"from public.{table} t") for table in (
        "matches","team_locks","coin_transactions","season_player_stats","matchday_snapshots",
        "matchday_snapshot_revisions","league_death_events","pokemon_entity_flags")}


def validate(pg):
    checks=[]
    with connect(pg) as conn:
        try:
            assert conn.info.host=="127.0.0.1"
            v=seed(conn)
            for role in ("anon","authenticated"):
                for privilege in ("SELECT","INSERT","UPDATE","DELETE","TRUNCATE","REFERENCES","TRIGGER"):
                    assert not scalar(conn,"select has_table_privilege(%s,'public.match_replays',%s)",(role,privilege))
                assert not scalar(conn,"select has_function_privilege(%s,'public.api_match_replays(jsonb)','EXECUTE')",(role,))
                with conn.transaction():
                    conn.execute("set local role "+role)
                    try:
                        with conn.transaction():
                            conn.execute("select * from public.match_replays")
                    except psycopg.errors.InsufficientPrivilege:
                        pass
                    else:
                        raise AssertionError("Browser table read succeeded")
                    conn.execute("reset role")
            assert scalar(conn,"select relrowsecurity and relforcerowsecurity from pg_class where oid='public.match_replays'::regclass")
            assert not scalar(conn,"select exists(select 1 from pg_policies where schemaname='public' and tablename='match_replays')")
            checks.append("RLS forced, no browser table/RPC privilege or permissive policy")

            body=request(v)
            refused(conn,body|{"actor_trainer_id":v["reader"]},"PT403","replay_contender_required")
            refused(conn,body|{"season_id":v["other_sid"]},"PT409","replay_season_closed")
            refused(conn,body|{"match_id":str(uuid4())},"PT404","replay_match_not_found")
            refused(conn,body|{"expected_revision":1},"PT409","replay_revision_conflict")
            conn.execute("update public.trainers set globally_enabled=false where id=%s",(v["a"],))
            refused(conn,body,"PT403","replay_reader_required")
            conn.execute("update public.trainers set globally_enabled=true where id=%s",(v["a"],))
            assert rpc(conn,body|{"operation":"access"})["can_edit"]
            checks.append("only enabled contenders/admin may upload; a closed matchday remains editable")

            before=facts(conn)
            first=rpc(conn,body)
            assert first["revision"]==1 and not first["replayed"]
            replayed=rpc(conn,body|{"watch_token":"f"*64})
            assert replayed["id"]==first["id"] and replayed["watch_token"]==first["watch_token"] and replayed["revision"]==1
            refused(conn,body|{"request_sha256":"b"*64},"PT409","replay_idempotency_conflict")
            listing=rpc(conn,body|{"operation":"list","actor_trainer_id":v["reader"]})["items"]
            assert len(listing)==1 and not listing[0]["can_edit"] and "battle_log" not in listing[0]
            assert "request_sha256" not in listing[0] and "operation_key" not in listing[0]
            watched=rpc(conn,{"operation":"watch","watch_token":first["watch_token"]})
            assert watched["winner"]=="Samu" and watched["battle_log"]==body["battle_log"]
            checks.append("unlisted viewer and authenticated metadata reads expose no upload body/command receipt")

            second_body=request(v,actor="b",expected=1)
            second=rpc(conn,second_body)
            assert second["id"]==first["id"] and second["revision"]==2 and second["watch_token"]!=first["watch_token"]
            refused(conn,{"operation":"watch","watch_token":first["watch_token"]},"PT404","replay_not_found")
            refused(conn,request(v,expected=1),"PT409","replay_revision_conflict")
            refused(conn,body,"PT409","replay_revision_conflict")
            third=rpc(conn,request(v,actor="admin",expected=2))
            assert third["revision"]==3
            assert facts(conn)==before
            checks.append("replacement rotates token; CAS/idempotent retry cannot overwrite a newer replay")
            checks.append("replay winner never changes official result, Team Locks, coins, stats or death history")

            # Missing/cross-season participant context must fail closed even if
            # foreign-key validation were lost. Fault injection is local only.
            with conn.transaction(force_rollback=True):
                conn.execute("set local session_replication_role=replica")
                conn.execute("update public.matches set player_b_id=%s where id=%s",(str(uuid4()),v["mid"]))
                conn.execute("set local session_replication_role=origin")
                refused(conn,body|{"operation":"access","actor_trainer_id":v["reader"]},"PT404","replay_match_not_found")
            with conn.transaction(force_rollback=True):
                conn.execute("update public.matches set status='void' where id=%s",(v["mid"],))
                refused(conn,body|{"operation":"access"},"PT409","replay_match_not_editable")
            with conn.transaction(force_rollback=True):
                conn.execute("update public.matchdays set status='cancelled' where id=%s",(v["day"],))
                refused(conn,body|{"operation":"access"},"PT409","replay_match_not_editable")
            checks.append("missing contender context, void matches and cancelled days refuse edits")

            with conn.transaction(force_rollback=True):
                conn.execute("delete from public.matches where id=%s",(v["mid"],))
                assert scalar(conn,"select count(*) from public.match_replays where match_id=%s",(v["mid"],))==1
                assert rpc(conn,{"operation":"watch","watch_token":third["watch_token"]})["battle_log"]
            checks.append("regenerating a match cannot cascade-delete season-long replay content")

            for terminal in ("finished","archived","discarded"):
                with conn.transaction(force_rollback=True):
                    before=facts(conn)
                    conn.execute("update public.seasons set status=%s,finished_at=now(),archived_at=now(),discarded_at=now() where id=%s",
                                 (terminal,v["sid"]))
                    assert scalar(conn,"select count(*) from public.match_replays where season_id=%s",(v["sid"],))==0
                    refused(conn,{"operation":"watch","watch_token":third["watch_token"]},"PT404","replay_not_found")
                    refused(conn,request(v,actor="admin",expected=3),"PT409","replay_season_closed")
                    assert facts(conn)==before
            checks.append("finish/archive/discard delete all replay content transactionally and preserve competitive facts")
        finally:
            conn.rollback()
    return {"status":"PASS","checks":checks}


def concurrency(pg):
    # Never commit fixtures in a restored/live-data copy.
    with connect(pg) as conn:
        assert scalar(conn,"select count(*) from public.seasons")==0
        v=seed(conn)
        conn.commit()
    barrier=Barrier(2)
    def replace_one():
        with connect(pg) as conn:
            barrier.wait(timeout=10)
            try:
                row=rpc(conn,request(v))
                conn.commit()
                return row["revision"]
            except psycopg.Error as error:
                conn.rollback()
                return error.diag.message_primary
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:replace_one(),range(2)))
    assert sorted(map(str,results))==["1","replay_revision_conflict"],results

    locked, finish_started, finish_done, release=Event(),Event(),Event(),Event()
    def upload_holds_season():
        with connect(pg) as conn:
            conn.execute("begin")
            rpc(conn,request(v,expected=1))
            locked.set()
            assert release.wait(10)
            conn.commit()
    def finish_waits():
        assert locked.wait(10)
        with connect(pg) as conn:
            finish_started.set()
            conn.execute("update public.seasons set status='finished',finished_at=now() where id=%s",(v["sid"],))
            conn.commit()
        finish_done.set()
    with ThreadPoolExecutor(max_workers=2) as pool:
        uploaded=pool.submit(upload_holds_season)
        finished=pool.submit(finish_waits)
        assert finish_started.wait(10)
        assert not finish_done.wait(0.25),"finish bypassed upload season lock"
        release.set()
        uploaded.result(timeout=15)
        finished.result(timeout=15)
    with connect(pg) as conn:
        assert scalar(conn,"select count(*) from public.match_replays")==0
        refused(conn,request(v),"PT409","replay_season_closed")
    return ["concurrent first uploads produce one revision and one CAS refusal",
            "finish waits for in-flight upload, then purges it; later uploads are refused"]


def main():
    from tools.phase30_release_audit import MIGRATIONS, SupabaseLikePG
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--pg-bin",type=Path,default=Path(os.environ["LOCALAPPDATA"])/"PokeAppDev/pg17/pgsql/bin")
    cli.add_argument("--port",type=int,default=54993)
    cli.add_argument("--output",type=Path)
    args=cli.parse_args()
    pg=SupabaseLikePG(args.pg_bin,args.port)
    try:
        pg.start()
        for path in MIGRATIONS:
            pg.sql(path.read_text("utf-8"))
        report=validate(pg)
        report["concurrency"]=concurrency(pg)
    finally:
        target=pg.root.resolve()
        assert target.parent==Path(tempfile.gettempdir()).resolve() and target.name.startswith("pokeapp-phase30-pg-")
        pg.stop(remove=True)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
