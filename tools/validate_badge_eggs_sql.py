"""094 on disposable loopback PG17: claims, provenance and atomic ingestion.

Synthetic parsed observations prove SQL authority; native-byte correctness is
verified separately by the native fixture matrix. No production connection.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import socket
from threading import Barrier
from uuid import uuid4
from unittest.mock import patch
from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

from tools.phase30_release_audit import SupabaseLikePG
from tools.validate_phase074_training import validate as training_fixture, literal
from app.application.save_ingestion import badge_egg_registration, registration_request
from app.domain.badge_eggs import CATALOG_VERSION, eligible_pool
from app.application.badge_eggs import pool_hash
from app.application.badge_eggs import BadgeEggRewards
from app.application.training import VirtualTraining
from app.repositories.supabase.season_admin import SeasonAdminRejected
from app.save_parser.adapter import PkhexProcessParser
from app.save_parser.writer import PkhexProcessWriter
from app.save_parser.write_models import WriteIntent

ROOT = Path(__file__).resolve().parents[1]


def connection(pg):
    return psycopg.connect(host="127.0.0.1", port=pg.port, dbname=pg.database, user="supabase_admin", autocommit=True)


def rpc(conn, body):
    with conn.transaction():
        conn.execute("set local role service_role")
        return conn.execute("select public.api_badge_egg_operation(%s)", (Jsonb(body),)).fetchone()[0]


def refused(conn, body, reason):
    try:
        rpc(conn, body)
    except psycopg.Error as error:
        assert error.diag.message_primary == reason, (error.sqlstate, error.diag.message_primary, reason)
    else:
        raise AssertionError("Expected " + reason)


def validate(pg):
    sys.path.insert(0, str(ROOT / "tests"))
    from test_phase074_training import observation, VERSION
    fixture = training_fixture(None, capture_only=True)
    sid, tid = fixture["season_id"], fixture["trainer_id"]
    initial = deepcopy(fixture["initial_register"])
    initial["payload"]["native_progress"]["badge_flags"] = [True] * 8
    initial["identity_plan"]["parsed_payload"]["native_progress"]["badge_flags"] = [True] * 8
    seed = fixture["seed_sql"].replace(literal(fixture["initial_register"]), literal(initial))
    checks = []
    with connection(pg) as conn:
        conn.execute(seed)
        scope = dict(season_id=sid, trainer_id=tid)
        listed = rpc(conn, dict(operation="list", **scope))
        assert [x["threshold"] for x in listed["items"]] == [2, 4, 6, 8]
        assert all(x["status"] == "PENDING" for x in listed["items"])
        for _ in range(2):
            conn.execute("select public.settle_observed_badge_eggs(%s,%s)", (sid, tid))
        assert conn.execute("select count(*) from public.badge_egg_rewards where season_id=%s", (sid,)).fetchone()[0] == 4
        checks.append("all attained 2/4/6/8 qualify once; repeat settlement creates nothing")
        gid = listed["items"][0]["reward_id"]
        base = dict(**scope, reward_id=gid)
        ctx = rpc(conn, dict(operation="context", **base))
        pool = eligible_pool("Y", ctx["history_species"])
        spec = dict(schema_version=1, catalog_version=CATALOG_VERSION, pool_hash=pool_hash("Y", pool),
            species_id=pool[0], egg_seed="1" * 64, awarded_on="2026-12-01")
        intent = dict(game="Y", trainer_key="d" * 64, expected_sha256=ctx["save"]["sha256"], mutation={
            "kind": "grant_badge_egg", "reward_id": gid, **{k: spec[k] for k in ("species_id", "egg_seed", "awarded_on")}})
        reserve = dict(operation="reserve", **base, operation_id=str(uuid4()), source_sha256=ctx["save"]["sha256"],
            save_file_id=ctx["save"]["id"], identity_revision_id=ctx["revision"]["id"], context_hash=ctx["context_hash"],
            spec=spec, eligible_pool=list(pool), intent=intent)
        refused(conn, reserve | {"source_sha256": "0" * 64}, "egg_reward_source_changed")
        refused(conn, reserve | {"context_hash": "0" * 64}, "egg_reward_draw_context_changed")
        first = rpc(conn, reserve)
        assert first["status"] == "RESERVED" and rpc(conn, reserve) == first
        refused(conn, reserve | {"source_sha256": "0" * 64}, "egg_reward_idempotency_conflict")
        refused(conn, reserve | {"operation_id": str(uuid4())}, "egg_reward_claimed")
        assert conn.execute("select public.lifecycle_physical_open(%s)", (sid,)).fetchone()[0]
        for statement, values in (("update public.season_players set dead_box_number=6 where season_id=%s and trainer_id=%s", (sid, tid)),
            ("update public.seasons set status='draft' where id=%s", (sid,))):
            try:
                with conn.transaction():
                    conn.execute(statement, values)
            except psycopg.Error as error:
                assert error.diag.message_primary == "egg_reward_save_busy"
            else:
                raise AssertionError("Reserved egg context changed")
        refused(conn, dict(operation="reserve", **scope, reward_id=listed["items"][1]["reward_id"],
            operation_id=str(uuid4())), "egg_reward_claimed")
        released = rpc(conn, dict(operation="release", **base, operation_id=reserve["operation_id"]))
        assert released["status"] == "PENDING" and released["claim_released"] and released["spec"] == spec
        assert rpc(conn, dict(operation="load", **base, operation_id=reserve["operation_id"])) == released
        conn.execute("update public.season_players set dead_box_number=6 where season_id=%s and trainer_id=%s", (sid, tid))
        refused(conn, reserve | {"operation_id": str(uuid4())}, "egg_reward_box6_is_dead_box")
        conn.execute("update public.season_players set dead_box_number=7 where season_id=%s and trainer_id=%s", (sid, tid))
        changed = deepcopy(spec); changed["egg_seed"] = "2" * 64
        refused(conn, reserve | {"operation_id": str(uuid4()), "spec": changed}, "egg_reward_draw_immutable")
        checks.append("exact head/context CAS; replay, foreign nonce, lifecycle and immutable released draw")

        # Two real sessions, same grant and distinct device nonces: one wins.
        barrier = Barrier(2)
        def claim():
            body = reserve | {"operation_id": str(uuid4())}
            with connection(pg) as other:
                barrier.wait(timeout=10)
                try:
                    return rpc(other, body)
                except psycopg.Error as error:
                    return {"error": error.diag.message_primary}
        with ThreadPoolExecutor(2) as workers:
            results = list(workers.map(lambda _: claim(), range(2)))
        winner = next(x for x in results if x.get("status") == "RESERVED")
        assert sum(x.get("status") == "RESERVED" for x in results) == 1
        assert next(x for x in results if "error" in x)["error"] == "egg_reward_claimed"
        checks.append("concurrent devices produce exactly one live claim")

        # Independently prepared synthetic parsed egg: SQL additionally checks
        # provenance, exact original source and canonical identity registration.
        source = observation()
        p = source.party[0]
        evidence = replace(p.identity, pid=12345678, encryption_constant=87654321,
            egg_location=60002, egg_date=spec["awarded_on"], met_location=0, met_level=1, met_date=None)
        egg = p.model_copy(update=dict(species_id=spec["species_id"], level=1, ability_id=54, form=0, is_egg=True,
            identity=evidence, item_id=0))
        boxes = tuple(box.model_copy(update={"slots": (egg, *box.slots[1:])}) if box.number == 6 else box for box in source.boxes)
        assert any(box.number == 6 for box in boxes), "fixture needs Box6"
        output = source.model_copy(update={"boxes": boxes})
        registration = badge_egg_registration(sid, tid, output, VERSION, ctx["save"]["id"], "b" * 64,
            ctx["registration"], gid, spec)
        complete = dict(operation="complete", **base, operation_id=winner["operation_id"], output_sha256="b" * 64,
            registration=registration, result={"synthetic_sql_proof": True})
        protected = lambda: conn.execute("select md5(coalesce(string_agg(to_jsonb(t)::text,'|' order by to_jsonb(t)::text),'')) from public.coin_transactions t").fetchone()[0]
        economy = protected()
        before = conn.execute("select current_save_file_id from public.season_players where season_id=%s and trainer_id=%s", (sid, tid)).fetchone()[0]
        with conn.transaction(force_rollback=True):
            result = rpc(conn, complete)
            assert result["status"] == "COMPLETED"
        assert conn.execute("select current_save_file_id from public.season_players where season_id=%s and trainer_id=%s", (sid, tid)).fetchone()[0] == before
        assert rpc(conn, dict(operation="load", **base))["status"] == "RESERVED"
        result = rpc(conn, complete)
        assert result["status"] == "COMPLETED" and rpc(conn, complete) == result
        assert protected() == economy
        refused(conn, complete | {"output_sha256": "c" * 64}, "egg_reward_idempotency_conflict")
        context = rpc(conn, dict(operation="context", **scope, reward_id=listed["items"][1]["reward_id"]))
        assert spec["species_id"] in context["history_species"]
        assert any(p["reward_id"] == gid for p in context["prior_draws"])
        assert conn.execute("select count(*) from public.badge_egg_provenance where reward_id=%s", (gid,)).fetchone()[0] == 1
        assert conn.execute("select count(*) from public.pokemon_observations where save_file_id=%s and source='box' and box_number=6 and outcome='NEW'", (registration["save_id"],)).fetchone()[0] == 1
        checks.append("completion+provenance+identity+source promotion atomic; rollback/replay preserve economy/history")
        for role in ("anon", "authenticated", "service_role"):
            for table in ("badge_egg_rewards", "badge_egg_operations", "badge_egg_provenance"):
                assert not conn.execute("select has_table_privilege(%s,%s,'SELECT,INSERT,UPDATE,DELETE')", (role, "public."+table)).fetchone()[0]
            if role != "service_role":
                assert not conn.execute("select has_function_privilege(%s,'public.api_badge_egg_operation(jsonb)','EXECUTE')", (role,)).fetchone()[0]
        checks.append("all tables RLS/private; only private service RPC is callable")
    return {"status": "PASS", "checks": checks, "production_writes": 0}


def validate_native(pg, native_path, fixtures):
    """Real server service + native generation/verification + SQL provenance.

    The entitlement UUID and RNG are pinned only in this isolated fixture to
    reproduce the separately inspected golden native output byte for byte.
    """
    source = (fixtures / "source").read_bytes()
    expected = (fixtures / "expected").read_bytes()
    hatched = (fixtures / "expected-hatched").read_bytes()
    mutation = json.loads((fixtures / "request.json").read_text("utf-8"))["intent"]["mutation"]
    parser, native = PkhexProcessParser(native_path), PkhexProcessWriter(native_path)
    observed = parser.parse(source)
    assert observed.game == "Y" and sum(observed.native_progress.badge_flags) == 2
    sid, tid, pid, operation = (str(uuid4()) for _ in range(4))
    gid = mutation["reward_id"]
    initial = registration_request(sid, tid, sha256(source).hexdigest(), None, observed, parser.version,
        {"head": None, "entities": []})
    with connection(pg) as conn:
        conn.execute("update public.seasons set status='draft' where status='active'")
        conn.execute("insert into public.trainers(id,display_name,slug) values(%s,'094 native fixture',%s)", (tid, "native-egg-"+tid))
        conn.execute("insert into public.seasons(id,name,status,started_at,created_by_trainer_id) values(%s,'094 native fixture','active',now(),%s)", (sid, tid))
        conn.execute("insert into public.season_players(id,season_id,trainer_id,status,dead_box_number) values(%s,%s,%s,'active',7)", (pid, sid, tid))

        def register(request):
            with conn.transaction():
                conn.execute("set local role service_role")
                return conn.execute("select public.api_register_save(%s)", (Jsonb(request | {"operation": "register"}),)).fetchone()[0]

        register(initial)
        # Replace only this new synthetic entitlement with the golden fixture's
        # predetermined UUID. No earned draw, receipt or real reward is changed.
        conn.execute("delete from public.badge_egg_rewards where season_id=%s and trainer_id=%s", (sid, tid))
        conn.execute("insert into public.badge_egg_rewards(id,season_id,trainer_id,threshold,earned_save_file_id,earned_identity_revision_id)"
            " select %s,%s,%s,2,%s,id from public.pokemon_identity_revisions where save_file_id=%s",
            (gid, sid, tid, initial["save_id"], initial["save_id"]))

        class Repository:
            blobs = {initial["storage_key"]: source}

            def execute(self, action, season, trainer, **values):
                try:
                    return rpc(conn, dict(operation=action, season_id=season, trainer_id=trainer, **values))
                except psycopg.Error as error:
                    code = error.diag.message_primary
                    if error.sqlstate in ("PT403", "PT404", "PT409", "PT422"):
                        raise SeasonAdminRejected(code.upper(), int(error.sqlstate[2:])) from None
                    raise

            def read_source(self, saved):
                raw = self.blobs[saved["storage_key"]]
                assert sha256(raw).hexdigest() == saved["sha256"]
                return raw

            def store_raw(self, key, data, digest):
                assert sha256(data).hexdigest() == digest and self.blobs.setdefault(key, data) == data

        service = BadgeEggRewards(Repository(), parser, native)
        listed = service.listing(sid, tid)
        context = rpc(conn, dict(operation="context", season_id=sid, trainer_id=tid, reward_id=gid))
        pool = eligible_pool("Y", context["history_species"])
        assert mutation["species_id"] in pool
        with (patch("app.application.badge_eggs.secrets.randbelow", return_value=pool.index(mutation["species_id"])),
              patch("app.application.badge_eggs.secrets.token_hex", return_value=mutation["egg_seed"]),
              patch("app.application.badge_eggs.datetime") as clock):
            clock.now.return_value = datetime.fromisoformat(mutation["awarded_on"]+"T00:00:00+00:00")
            receipt = service.claim(sid, tid, gid, dict(operation_id=operation,
                source_sha256=listed["source_sha256"], identity_revision_id=listed["identity_revision_id"]))
        prepared = native.prepare(source, WriteIntent.create(**receipt["intent"]))
        assert prepared.output == expected
        completed = service.complete(sid, tid, gid, operation, expected)
        assert completed["status"] == "COMPLETED" and service.complete(sid, tid, gid, operation, expected) == completed
        entity_id = conn.execute("select pokemon_entity_id from public.badge_egg_provenance where reward_id=%s", (gid,)).fetchone()[0]
        assert conn.execute("select initial_evidence->>'is_egg' from public.pokemon_entities where id=%s", (entity_id,)).fetchone()[0] == "true"

        context = rpc(conn, dict(operation="context", season_id=sid, trainer_id=tid, reward_id=gid))["registration"]
        hatch_observed = parser.parse(hatched)
        hatch_request = registration_request(sid, tid, sha256(hatched).hexdigest(), completed["save_file_id"], hatch_observed,
            parser.version, context)
        # Receipt's source ID is the original; current context now points at the
        # independently verified inserted-egg result, the required next CAS.
        hatch_request["expected_save_id"] = context["head"]["save_file_id"]
        register(hatch_request)
        evidence = conn.execute("select initial_evidence from public.pokemon_entities where id=%s", (entity_id,)).fetchone()[0]
        assert evidence["is_egg"] is False and evidence["met_level"] == 1 and evidence["met_location"] > 0
        assert conn.execute("select pokemon_entity_id from public.pokemon_observations where save_file_id=%s and source='box' and box_number=6 and slot_number=2", (hatch_request["save_id"],)).fetchone()[0] == entity_id
        # A later real native operation uses the same shared registration path
        # as the API/verifier worker, with the proven hatched individual present.
        inventory = native.inventory(hatched)
        item = next(k for k, v in inventory["items"].items() if v["addable"] > 0)
        quick_intent = WriteIntent.create(game="Y", trainer_key=inventory["trainer_key"], expected_sha256=sha256(hatched).hexdigest(),
            mutation=dict(kind="add_item", item=item, quantity=1, expected_count=inventory["items"][item]["count"]))
        quick = native.prepare(hatched, quick_intent)
        native.verify(hatched, quick.output, quick_intent, quick)
        context = rpc(conn, dict(operation="context", season_id=sid, trainer_id=tid, reward_id=gid))["registration"]
        follow = registration_request(sid, tid, quick.output_hash, hatch_request["save_id"], parser.parse(quick.output), parser.version, context)
        register(follow)
        Repository.blobs[follow["storage_key"]] = quick.output
        assert conn.execute("select initial_evidence from public.pokemon_entities where id=%s", (entity_id,)).fetchone()[0] == evidence
        # Training changes an immutable-identity IV by an explicitly authorized
        # receipt. Its registration must also carry the current egg provenance.
        purchase, training_operation = str(uuid4()), str(uuid4())
        conn.execute("insert into public.coin_transactions(season_id,trainer_id,season_player_id,amount,transaction_type) values(%s,%s,%s,100,'admin_adjustment')", (sid, tid, pid))
        conn.execute("insert into public.purchases(id,season_id,trainer_id,season_player_id,shop_item_id,quantity,unit_price,acquisition_type,status)"
            " select %s,%s,%s,%s,id,1,6,'paid','pending' from public.shop_items where code='chapa_plateada'", (purchase, sid, tid, pid))

        class TrainingRepository(Repository):
            def execute(self, action, season, trainer, **values):
                try:
                    with conn.transaction():
                        conn.execute("set local role service_role")
                        return conn.execute("select public.api_training_operation(%s)", (Jsonb(dict(operation=action,
                            season_id=season, trainer_id=trainer, **values)),)).fetchone()[0]
                except psycopg.Error as error:
                    if error.sqlstate in ("PT403", "PT404", "PT409", "PT422"):
                        raise SeasonAdminRejected(error.diag.message_primary.upper(), int(error.sqlstate[2:])) from None
                    raise

        training = VirtualTraining(TrainingRepository(), parser, native)
        gift = next(p for loc, p in parser.parse(quick.output).occupied() if loc.source == "box" and loc.box_number == 6 and loc.slot_number == 2)
        stat_index = next(i for i, iv in enumerate(gift.ivs) if iv < 31)
        stat = ("hp", "atk", "defense", "spa", "spd", "spe")[stat_index]
        reserved = training.reserve(sid, tid, training_operation, dict(purchase_id=purchase,
            pokemon_entity_id=str(entity_id), source_sha256=quick.output_hash,
            change=dict(kind="iv", stat=stat, nature_id=None)))
        trained = native.prepare(quick.output, WriteIntent.create(**reserved["intent"]))
        assert training.complete(sid, tid, training_operation, trained.output)["status"] == "APPLIED"
        trained_evidence = conn.execute("select initial_evidence from public.pokemon_entities where id=%s", (entity_id,)).fetchone()[0]
        assert trained_evidence["ivs"][stat_index] == 31
        assert {k:v for k,v in trained_evidence.items() if k != "ivs"} == {k:v for k,v in evidence.items() if k != "ivs"}
        assert conn.execute("select count(*) from public.badge_egg_provenance where reward_id=%s", (gid,)).fetchone()[0] == 1
        # Altered hatch origin and clones must never gain this proven entity.
        hatch_observed = parser.parse(trained.output)
        gift = next(p for loc, p in hatch_observed.occupied() if loc.source == "box" and loc.box_number == 6 and loc.slot_number == 2)
        altered = gift.model_copy(update={"identity": replace(gift.identity, met_location=gift.identity.met_location+1)})
        for clone in (False, True):
            boxes = tuple(box.model_copy(update={"slots": tuple(
                (gift if clone and i == 3 else altered if not clone and i == 1 else p)
                for i, p in enumerate(box.slots))}) if box.number == 6 else box for box in hatch_observed.boxes)
            changed = hatch_observed.model_copy(update={"boxes": boxes})
            current_context = rpc(conn, dict(operation="context", season_id=sid, trainer_id=tid, reward_id=gid))["registration"]
            plan = registration_request(sid, tid, ("e" if clone else "f")*64, current_context["head"]["save_file_id"],
                changed, parser.version, current_context)
            binding = next(b for b in plan["identity_plan"]["bindings"] if b["source"] == "box" and b["box_number"] == 6 and b["slot_number"] == 2)
            assert binding["outcome"] == "AMBIGUOUS" and binding["pokemon_entity_id"] is None
        assert sha256((fixtures / "source").read_bytes()).hexdigest() == sha256(source).hexdigest()
    return ["real native source→server draw→exact golden egg bytes→atomic completion",
            "real pinned natural hatch preserves entity UUID and freezes hatch origin",
            "later native write/shared API-worker registration retains proven hatched identity",
            "real authorized IV training preserves proven hatched identity and immutable birth provenance",
            "altered hatch origin and duplicate individuals remain ambiguous"]


def validate_rehearsal(pg):
    """Keep every restored-copy row untouched; concurrency needs committed
    fixtures, so exercise them in a separate disposable loopback cluster.
    The caller independently checks the real-copy migration/backfill hashes.
    """
    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        port = available.getsockname()[1]
    isolated = SupabaseLikePG(pg.bin, port)
    try:
        isolated.start()
        for path in sorted((ROOT / "supabase/v2/migrations").glob("*.sql")):
            if int(path.name[:3]) <= 94:
                isolated.sql(path.read_text("utf-8"))
        report = validate(isolated)
        return report | {"scope": "separate disposable loopback cluster", "restored_copy_fixture_writes": 0}
    finally:
        isolated.stop(remove=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=55195)
    cli.add_argument("--output", type=Path)
    cli.add_argument("--native", type=Path)
    cli.add_argument("--native-fixtures", type=Path)
    args = cli.parse_args()
    pg = SupabaseLikePG(Path(os.environ["LOCALAPPDATA"]) / "PokeAppDev/pg17/pgsql/bin", args.port)
    try:
        pg.start()
        for path in sorted((ROOT / "supabase/v2/migrations").glob("*.sql")):
            if int(path.name[:3]) <= 94:
                pg.sql(path.read_text("utf-8"))
        report = validate(pg)
        if args.native or args.native_fixtures:
            if not args.native or not args.native_fixtures:
                raise ValueError("Both native executable and golden fixture directory are required")
            report["checks"].extend(validate_native(pg, args.native, args.native_fixtures))
    finally:
        pg.stop(remove=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
