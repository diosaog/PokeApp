"""099 acceptance: the League roulette feed (Ruleta › Historial).

`validate(pg)` runs on a disposable loopback PG17 with migrations 001-099 and
rolls every fixture back. `restored_verify(pg)` runs on the restored
production copy after 099 and only reads (each call in a rolled-back
transaction). No production connection or credential is used by this module.

Proves: the feed is exactly the season's newest 300 draws, newest first, with
the trainer's name and the public reward only; every participant (paused or
retired too) reads the same list; outsiders, disabled trainers, malformed
requests and browser roles are refused; the function is read-only.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import socket
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from tools.phase30_release_audit import SupabaseLikePG

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 300
ITEM_KEYS = {"spin_id", "season_id", "trainer_id", "display_name", "credit_kind", "created_at", "reward"}
REWARD_KEYS = {"id", "name", "tier", "icon"}
PRIVATE = ("reference", "tier_roll", "reward_roll", "purchase_id", "coin_transaction_id", "egg_reward_id",
           "idempotency_key", "credit_id", "delivery_status", "configuration_id")


class Refused(AssertionError):
    pass


def _connect(pg):
    return psycopg.connect(host="127.0.0.1", port=pg.port, dbname=pg.database, user="supabase_admin", autocommit=True)


def call(conn, body, role="service_role", fn="api_roulette_feed"):
    """One call as `role` inside a rolled-back transaction."""
    with conn.transaction(force_rollback=True):
        conn.execute(f"set local role {role}")
        return conn.execute(f"select public.{fn}(%s)", (Jsonb(body),)).fetchone()[0]


def refusal(conn, body, role="service_role"):
    try:
        call(conn, body, role)
    except psycopg.Error as error:
        return error.sqlstate, error.diag.message_primary
    return None


def expected_ids(conn, sid):
    return [str(row[0]) for row in conn.execute(
        "select id from public.roulette_draws where season_id=%s order by created_at desc,id limit %s",
        (sid, LIMIT))]


def shape_problems(conn, sid, items):
    """Every row: the right season, draw, trainer name and public reward only."""
    problems = []
    if [item["spin_id"] for item in items] != expected_ids(conn, sid):
        problems.append(f"feed of {sid} is not its newest {LIMIT} draws, newest first")
    rows = {str(r[0]): r[1:] for r in conn.execute(
        """select d.id,d.trainer_id::text,t.display_name,c.kind,d.tier,d.reward->>'id',d.reward->>'name'
           from public.roulette_draws d join public.trainers t on t.id=d.trainer_id
           join public.roulette_credits c on c.id=d.credit_id where d.season_id=%s""", (sid,))}
    for item in items:
        if set(item) != ITEM_KEYS or not set(item["reward"]) <= REWARD_KEYS:
            problems.append(f"unexpected fields in {item.get('spin_id')}: {sorted(item)} {sorted(item['reward'])}")
            continue
        if any(key in json.dumps(item) for key in PRIVATE):
            problems.append(f"private field in {item['spin_id']}")
        row = rows.get(item["spin_id"])
        if item["season_id"] != sid or row is None or (
                item["trainer_id"], item["display_name"], item["credit_kind"], item["reward"]["tier"],
                item["reward"]["id"], item["reward"]["name"]) != row:
            problems.append(f"row {item['spin_id']} does not match its draw")
    return problems


def acl(conn):
    return conn.execute(
        """select has_function_privilege('anon',p.oid,'execute'),has_function_privilege('authenticated',p.oid,'execute'),
           has_function_privilege('service_role',p.oid,'execute'),has_function_privilege('public',p.oid,'execute'),
           p.prosecdef,p.provolatile
           from pg_proc p join pg_namespace n on n.oid=p.pronamespace
           where n.nspname='public' and p.proname='api_roulette_feed'""").fetchall()


ACL = [(False, False, True, False, True, "s")]


def counts(conn):
    return conn.execute("select (select count(*) from public.roulette_credits),(select count(*) from public.roulette_draws),"
                        "(select count(*) from public.purchases),(select count(*) from public.coin_transactions),"
                        "(select count(*) from public.badge_egg_rewards)").fetchone()


def _seed(sid, other, a, b, outsider, disabled, retired):
    trainers = ",".join(f"('{tid}','{name}','099-{tid}',{enabled})" for tid, name, enabled in (
        (a, "Ana 099", "true"), (b, "Bea 099", "true"), (outsider, "Fuera 099", "true"),
        (disabled, "Apagado 099", "false"), (retired, "Retirado 099", "true")))
    return f"""
insert into public.trainers(id,display_name,slug,globally_enabled) values {trainers};
insert into public.seasons(id,name,status,started_at,created_by_trainer_id)
 values('{sid}','099 Liga','active',now()-interval '1000 days','{a}'),
       ('{other}','099 otra','draft',now()-interval '1000 days','{a}');
insert into public.season_players(season_id,trainer_id,status,joined_at) values
 ('{sid}','{a}','active',now()-interval '1000 days'),('{sid}','{b}','active',now()-interval '1000 days'),
 ('{sid}','{disabled}','active',now()-interval '1000 days'),('{sid}','{retired}','retired',now()-interval '1000 days'),
 ('{other}','{outsider}','active',now()-interval '1000 days');
insert into public.season_player_stats(season_player_id,season_id,trainer_id)
 select id,season_id,trainer_id from public.season_players where season_id in ('{sid}','{other}');
update public.roulette_settings set activated_at=now()-interval '1000 days';
"""


def _validate(pg):
    sid, other, a, b, outsider, disabled, retired = (str(uuid4()) for _ in range(7))
    checks, report = [], {}
    with _connect(pg) as conn:
        assert acl(conn) == ACL, acl(conn)
        checks.append("only service_role may execute; security definer; stable")
        with conn.transaction(force_rollback=True):
            conn.execute(_seed(sid, other, a, b, outsider, disabled, retired))
            empty = call(conn, dict(season_id=sid, trainer_id=a))
            assert empty == {"items": []}, empty
            checks.append("a season without draws reads an empty list")

            def draw(tid):
                with conn.transaction():
                    conn.execute("set local role service_role")
                    receipt = conn.execute("select public.api_roulette(%s)", (Jsonb(dict(
                        operation="draw", season_id=sid, trainer_id=tid, idempotency_key=str(uuid4()))),)).fetchone()[0]
                conn.execute("reset role")
                return receipt["receipt"]

            for tid in (a, b) * 3:
                draw(tid)
            feed = call(conn, dict(season_id=sid, trainer_id=a))["items"]
            assert len(feed) == 6 and {i["trainer_id"] for i in feed} == {a, b}, feed
            problems = shape_problems(conn, sid, feed)
            assert not problems, problems
            assert {i["display_name"] for i in feed} == {"Ana 099", "Bea 099"}
            history = call(conn, dict(operation="history", season_id=sid, trainer_id=a), fn="api_roulette")["items"]
            mine = [i for i in feed if i["trainer_id"] == a]
            assert [i["spin_id"] for i in mine] == [h["spin_id"] for h in history]
            assert [i["reward"] for i in mine] == [h["reward"] for h in history]
            assert [i["credit_kind"] for i in mine] == [h["credit_kind"] for h in history]
            checks.append("both trainers' prizes, newest first, with names; each one's rows equal its own history")

            for reader in (b, retired):
                assert call(conn, dict(season_id=sid, trainer_id=reader))["items"] == feed
            checks.append("every participant, a retired one too, reads the same list")

            before = counts(conn)
            assert call(conn, dict(season_id=other, trainer_id=outsider)) == {"items": []}
            assert counts(conn) == before
            checks.append("another season's draws never appear; reading writes nothing")

            refusals = {
                "outsider": (dict(season_id=sid, trainer_id=outsider), ("PT404", "roulette_not_participant")),
                "unknown season": (dict(season_id=str(uuid4()), trainer_id=a), ("PT404", "roulette_not_participant")),
                "disabled trainer": (dict(season_id=sid, trainer_id=disabled), ("PT403", "roulette_trainer_disabled")),
                "extra key": (dict(season_id=sid, trainer_id=a, operation="history"), ("PT422", "roulette_invalid_request")),
                "missing trainer": (dict(season_id=sid), ("PT422", "roulette_invalid_request")),
                "not a uuid": (dict(season_id=sid, trainer_id="Ana"), ("PT422", "roulette_invalid_request")),
            }
            for label, (body, expected) in refusals.items():
                got = refusal(conn, body)
                if got != expected:
                    raise Refused(f"{label}: expected {expected}, got {got}")
            for role in ("anon", "authenticated"):
                got = refusal(conn, dict(season_id=sid, trainer_id=a), role)
                if not got or got[0] != "42501":
                    raise Refused(f"{role} was not denied: {got}")
            checks.append("outsiders, unknown seasons, disabled trainers, malformed requests and browsers are refused")

            for _ in range(LIMIT - 6 + 5):
                draw(a)
            total = conn.execute("select count(*) from public.roulette_draws where season_id=%s", (sid,)).fetchone()[0]
            feed = call(conn, dict(season_id=sid, trainer_id=b))["items"]
            assert total == LIMIT + 5 and len(feed) == LIMIT, (total, len(feed))
            problems = shape_problems(conn, sid, feed)
            assert not problems, problems
            report["draws_in_fixture"] = total
            checks.append(f"{total} draws: the newest {LIMIT}, newest first")
        assert conn.execute("select count(*) from public.trainers where id=%s", (a,)).fetchone()[0] == 0
    return {"status": "PASS", "checks": checks, **report, "scope": "disposable cluster, fixture rolled back"}


def validate(pg):
    return _validate(pg)


def restored_verify(pg):
    """On the restored production copy after 099: each season's feed equals its
    draws for every enabled participant; refusals and ACL hold; nothing written."""
    problems, seasons = [], {}
    with _connect(pg) as conn:
        if acl(conn) != ACL:
            problems.append({"acl": acl(conn), "expected": ACL})
        before = counts(conn)
        players = conn.execute("""select p.season_id::text,p.trainer_id::text from public.season_players p
            join public.trainers t on t.id=p.trainer_id where t.globally_enabled order by 1,2""").fetchall()
        for sid, tid in players:
            try:
                items = call(conn, dict(season_id=sid, trainer_id=tid))["items"]
            except psycopg.Error as error:
                problems.append(f"feed refused for participant {tid} of {sid}: {error.diag.message_primary}")
                continue
            if sid not in seasons:
                seasons[sid] = items
                problems += shape_problems(conn, sid, items)
            elif items != seasons[sid]:
                problems.append(f"participant {tid} of {sid} reads a different list")
        outsider = conn.execute("""select s.id::text,t.id::text from public.seasons s cross join public.trainers t
            where t.globally_enabled and not exists(select 1 from public.season_players p
            where p.season_id=s.id and p.trainer_id=t.id) limit 1""").fetchone()
        if outsider:
            got = refusal(conn, dict(season_id=outsider[0], trainer_id=outsider[1]))
            if got != ("PT404", "roulette_not_participant"):
                problems.append(f"an outsider was not refused: {got}")
        if players:
            sid, tid = players[0]
            for role in ("anon", "authenticated"):
                got = refusal(conn, dict(season_id=sid, trainer_id=tid), role)
                if not got or got[0] != "42501":
                    problems.append(f"{role} was not denied: {got}")
            if refusal(conn, dict(season_id=sid, trainer_id=tid, extra=1)) != ("PT422", "roulette_invalid_request"):
                problems.append("a malformed request was not refused")
        if counts(conn) != before:
            problems.append("reading the feed changed roulette, purchase, coin or egg rows")
    return {"status": "PASS" if not problems else "FAIL", "problems": problems,
            "participants_checked": len(players), "outsider_checked": bool(outsider),
            "seasons": {sid: len(items) for sid, items in seasons.items()},
            "scope": "restored production copy, every call rolled back"}


def _isolated(bin_path, port):
    pg = SupabaseLikePG(bin_path, port)
    pg.start()
    for path in sorted((ROOT / "supabase/v2/migrations").glob("*.sql")):
        if int(path.name[:3]) <= 99:
            pg.sql(path.read_text(encoding="utf-8"))
    return pg


def free_port():
    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        return available.getsockname()[1]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=0, help="loopback port (default: any free port)")
    cli.add_argument("--pg-bin", type=Path, default=Path(os.environ.get("LOCALAPPDATA", "")) / "PokeAppDev/pg17/pgsql/bin")
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    pg = _isolated(args.pg_bin, args.port or free_port())
    try:
        report = validate(pg)
    finally:
        pg.stop(remove=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
