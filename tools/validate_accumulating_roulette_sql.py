"""096 acceptance on disposable loopback PG17; every fixture rolls back.

Proves the approved catalog, the exact weighted selection, the uniform
server generator, 72-hour accumulation, the one-per-matchday close bonus,
idempotent immutable draws, every reward path (coins, reward purchases used
like paid ones, Box 6 egg queue, non-recursive bonus spins), forgery and
privilege refusals, and that older Launchers' badge-only egg view is exact.
No production connection or credential is used by this module.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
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
from app.domain.roulette import DEFAULT_CATALOG
from app.domain.shop_item_uses import BAG_ITEMS, use_of
from tools.phase30_release_audit import SupabaseLikePG
from tools.validate_phase074_training import literal, validate as training_fixture

ROOT = Path(__file__).resolve().parents[1]
TIER_SHARE = {"common": 0.50, "rare": 0.35, "epic": 0.12, "legendary": 0.03}


class Refused(AssertionError):
    pass


def call(conn, fn, body, role="service_role"):
    try:
        with conn.transaction():
            conn.execute(f"set local role {role}")
            return conn.execute(f"select public.{fn}(%s)", (Jsonb(body),)).fetchone()[0]
    finally:
        conn.execute("reset role")


def refused(conn, fn, body, sqlstate, message, role="service_role"):
    try:
        call(conn, fn, body, role)
    except psycopg.Error as error:
        if error.sqlstate != sqlstate or error.diag.message_primary != message:
            raise Refused(f"{fn} expected {sqlstate} {message}, got {error.sqlstate} "
                          f"{error.diag.message_primary}") from None
    else:
        raise Refused(f"{fn} accepted, expected {sqlstate} {message}")


def statement_refused(conn, sql, values, check):
    try:
        with conn.transaction():
            conn.execute(sql, values)
            conn.execute("set constraints all immediate")
    except psycopg.Error as error:
        if not check(error):
            raise Refused(f"wrong refusal {error.sqlstate} {error.diag.message_primary}") from None
    else:
        raise Refused("statement accepted: " + sql[:80])


def scalar(conn, sql, values=()):
    return conn.execute(sql, values).fetchone()[0]


def selection_boundaries(conn):
    """Every interval edge of every reward maps to that reward, both kinds."""
    checked = 0
    for allow in (True, False):
        tier_start = 0
        for tier in DEFAULT_CATALOG.tiers:
            rewards = [r for r in tier.rewards if allow or r.reference.namespace != "spins"]
            reward_start = 0
            for reward in rewards:
                for tier_roll in (tier_start, tier_start + tier.weight - 1):
                    for reward_roll in (reward_start, reward_start + reward.weight - 1):
                        picked = scalar(conn, "select public.roulette_select(public.roulette_approved_catalog(),%s,%s,%s)",
                                        (allow, tier_roll, reward_roll))
                        assert picked["tier"] == str(tier.tier) and picked["reward"]["id"] == reward.id, (
                            allow, tier_roll, reward_roll, picked)
                        checked += 1
                reward_start += reward.weight
            total = scalar(conn, "select public.roulette_tier_total(t,%s) from jsonb_array_elements("
                                 "public.roulette_approved_catalog()->'tiers') t where t->>'tier'=%s",
                           (allow, str(tier.tier)))
            assert total == reward_start, (tier.tier, allow, total, reward_start)
            for bad in (-1, total):
                try:
                    with conn.transaction():
                        conn.execute("select public.roulette_select(public.roulette_approved_catalog(),%s,%s,%s)",
                                     (allow, tier_start, bad))
                except psycopg.Error as error:
                    assert error.diag.message_primary == "roulette_invalid_entropy"
                else:
                    raise Refused("out-of-range reward roll accepted")
            tier_start += tier.weight
        for bad in (-1, 10000):
            try:
                with conn.transaction():
                    conn.execute("select public.roulette_select(public.roulette_approved_catalog(),%s,%s,0)", (allow, bad))
            except psycopg.Error as error:
                assert error.diag.message_primary == "roulette_invalid_entropy"
            else:
                raise Refused("out-of-range tier roll accepted")
    return checked


def generator(conn):
    """Range, refusals and a chi-square goodness of fit of the server generator."""
    sample = Counter(row[0] for row in conn.execute(
        "select public.roulette_random_below(7) from generate_series(1,70000)").fetchall())
    assert set(sample) == set(range(7)), sample
    chi7 = sum((count - 10000) ** 2 / 10000 for count in sample.values())
    assert chi7 < 22.46, chi7  # df=6, p=0.001
    low, high = conn.execute("select min(v),max(v) from (select public.roulette_random_below(10000) v "
                             "from generate_series(1,40000)) x").fetchone()
    assert 0 <= low < 50 and 9950 <= high <= 9999, (low, high)
    assert scalar(conn, "select bool_and(public.roulette_random_below(1)=0) from generate_series(1,100)")
    for bad in (0, -1, None, 1000001):
        try:
            with conn.transaction():
                conn.execute("select public.roulette_random_below(%s::integer)", (bad,))
        except psycopg.Error as error:
            assert error.diag.message_primary == "roulette_invalid_entropy"
        else:
            raise Refused("invalid generator range accepted")
    return round(chi7, 2)


def synthetic_prize(conn, sid, tid, pid, reward_id):
    """A draw for one specific catalog reward, written exactly as api_roulette
    writes it (as owner), to test each use path deterministically."""
    tier, reward = next((str(t.tier), r) for t in DEFAULT_CATALOG.tiers for r in t.rewards if r.id == reward_id)
    credit, draw, grant = str(uuid4()), str(uuid4()), str(uuid4())
    namespace, key = reward.reference.namespace, reward.reference.key
    conn.execute("insert into public.roulette_credits(id,season_id,trainer_id,kind,origin_key,earned_at) "
                 "values(%s,%s,%s,'matchday',%s,now())", (credit, sid, tid, "synthetic-" + credit))
    conn.execute("""insert into public.roulette_draws(id,credit_id,season_id,trainer_id,idempotency_key,configuration_id,
        tier,reward,tier_roll,reward_roll,purchase_id,egg_reward_id) values(%s,%s,%s,%s,%s,%s,%s,%s,0,0,%s,%s)""",
        (draw, credit, sid, tid, str(uuid4()), DEFAULT_CATALOG.id, tier, Jsonb(reward.payload()),
         grant if namespace == "purchase" else None, grant if namespace == "egg" else None))
    if namespace == "purchase":
        conn.execute("""insert into public.purchases(id,season_id,trainer_id,season_player_id,shop_item_id,quantity,
            unit_price,status,acquisition_type,metadata) select %s,%s,%s,%s,i.id,1,0,'pending','reward',%s
            from public.shop_items i where i.code=%s""",
            (grant, sid, tid, pid, Jsonb({"roulette_draw_id": draw, "reward_id": reward_id}), key))
    elif namespace == "egg":
        conn.execute("insert into public.badge_egg_rewards(id,season_id,trainer_id) values(%s,%s,%s)", (grant, sid, tid))
    return draw, grant


def egg_round_trip(conn, sid, tid, gid):
    """Reserve and verify-complete a roulette egg through the shared queue."""
    sys.path.insert(0, str(ROOT / "tests"))
    from test_phase074_training import VERSION, observation

    base = dict(season_id=sid, trainer_id=tid, reward_id=gid)
    context = call(conn, "api_reward_egg_operation", dict(operation="context", **base))
    pool = eligible_pool("Y", [*context["history_species"], *(d["spec"]["species_id"] for d in context["prior_draws"])])
    spec = dict(schema_version=1, catalog_version=CATALOG_VERSION, pool_hash=pool_hash("Y", pool),
                species_id=pool[0], egg_seed="2" * 64, awarded_on="2026-12-02")
    mutation = dict(kind="grant_badge_egg", reward_id=gid, **{k: spec[k] for k in ("species_id", "egg_seed", "awarded_on")})
    reserve = dict(operation="reserve", **base, operation_id=str(uuid4()), source_sha256=context["save"]["sha256"],
                   save_file_id=context["save"]["id"], identity_revision_id=context["revision"]["id"],
                   context_hash=context["context_hash"], spec=spec, eligible_pool=list(pool),
                   intent=dict(game="Y", trainer_key="d" * 64, expected_sha256=context["save"]["sha256"], mutation=mutation))
    refused(conn, "api_badge_egg_operation", reserve, "PT404", "egg_reward_not_found")
    claimed = call(conn, "api_reward_egg_operation", reserve)
    assert claimed["status"] == "RESERVED" and claimed["source"] == "roulette" and claimed["threshold"] is None
    source = observation()
    evidence = replace(source.party[0].identity, pid=22345678, encryption_constant=97654321,
                       egg_location=60002, egg_date=spec["awarded_on"], met_location=0, met_level=1, met_date=None)
    egg = source.party[0].model_copy(update=dict(species_id=spec["species_id"], level=1, ability_id=54, form=0,
                                                 is_egg=True, identity=evidence, item_id=0))
    boxes = tuple(box.model_copy(update={"slots": (egg, *box.slots[1:])}) if box.number == 6 else box
                  for box in source.boxes)
    registration = badge_egg_registration(sid, tid, source.model_copy(update={"boxes": boxes}), VERSION,
                                          context["save"]["id"], "c" * 64, context["registration"], gid, spec)
    complete = dict(operation="complete", **base, operation_id=reserve["operation_id"], output_sha256="c" * 64,
                    registration=registration, result={"synthetic_sql_proof": True})
    done = call(conn, "api_reward_egg_operation", complete)
    assert done["status"] == "COMPLETED" and call(conn, "api_reward_egg_operation", complete) == done
    return spec["species_id"]


def _validate(pg):
    fixture = training_fixture(None, capture_only=True)
    sid, oldsid, tid, pid = (fixture[k] for k in ("season_id", "purchase_season_id", "trainer_id", "season_player_id"))
    initial = deepcopy(fixture["initial_register"])
    initial["payload"]["native_progress"]["badge_flags"] = [True] * 8
    initial["identity_plan"]["parsed_payload"]["native_progress"]["badge_flags"] = [True] * 8
    seed = fixture["seed_sql"].replace(literal(fixture["initial_register"]), literal(initial))
    assert seed != fixture["seed_sql"], "fixture seed changed shape"
    checks, report = [], {}
    scope = dict(season_id=sid, trainer_id=tid)
    with psycopg.connect(host="127.0.0.1", port=pg.port, dbname=pg.database,
                         user="supabase_admin", autocommit=True) as conn:
        tables = ("trainers", "seasons", "purchases", "coin_transactions", "badge_egg_rewards",
                  "roulette_credits", "roulette_draws", "item_deliveries")
        initial_counts = {t: scalar(conn, "select count(*) from public." + t) for t in tables}

        catalog = scalar(conn, "select public.roulette_approved_catalog()")
        assert catalog == DEFAULT_CATALOG.payload()
        assert conn.execute("select enabled,configuration_id::text,(select catalog from public.roulette_configurations "
                            "where id=s.configuration_id) from public.roulette_settings s").fetchone() == (
            True, DEFAULT_CATALOG.id, catalog)
        checks.append("SQL catalog, stored configuration and Python mirror are identical; roulette enabled")
        report["boundaries_checked"] = selection_boundaries(conn)
        checks.append(f"{report['boundaries_checked']} interval edges map exactly; out-of-range rolls refused")
        report["generator_chi_square_df6"] = generator(conn)
        checks.append("server generator: full range, uniform (chi-square), invalid ranges refused")

        with conn.transaction(force_rollback=True):
            conn.execute(seed)
            # --- first spin at activation; 72-hour clock -------------------------
            state = call(conn, "api_roulette", dict(operation="state", **scope))
            assert state["enabled"] and state["can_draw"] and state["available_credits"] == 1, state
            assert state["available_credits_by_kind"] == dict(periodic=1, matchday=0, bonus=0)
            assert state["next_credit_kind"] == "periodic" and state["catalog_definition"] == catalog
            start = scalar(conn, "select public.roulette_clock_start(%s,%s)", (sid, tid))
            assert scalar(conn, "select %s::timestamptz=%s::timestamptz+interval '72 hours'",
                          (state["next_credit_at"], start))
            assert call(conn, "api_roulette", dict(operation="history", **scope)) == {"items": []}
            checks.append("first spin is available at activation; next one exactly 72 hours later")

            k1, k2 = str(uuid4()), str(uuid4())
            first = call(conn, "api_roulette", dict(operation="draw", idempotency_key=k1, **scope))["receipt"]
            assert first["credit_kind"] == "periodic" and first["season_id"] == sid
            assert call(conn, "api_roulette", dict(operation="draw", idempotency_key=k1, **scope))["receipt"] == first
            assert call(conn, "api_roulette", dict(operation="recover", idempotency_key=k1, **scope))["receipt"] == first
            assert call(conn, "api_roulette", dict(operation="recover", idempotency_key=k2, **scope)) == {"receipt": None}
            refused(conn, "api_roulette", dict(operation="draw", idempotency_key=k2, **scope), "PT409", "roulette_no_credits")
            assert call(conn, "api_roulette", dict(operation="recover", idempotency_key=k2, **scope)) == {"receipt": None}
            assert scalar(conn, "select count(*) from public.roulette_draws where trainer_id=%s", (tid,)) == 1
            history = call(conn, "api_roulette", dict(operation="history", **scope))["items"]
            assert history == [first]
            assert call(conn, "api_roulette", dict(operation="state", **scope))["last_draw"] == first
            checks.append("draw replay/recovery return the same immutable receipt; no credit means no draw")

            conn.execute("update public.roulette_settings set activated_at=activated_at-interval '10 days'")
            conn.execute("update public.seasons set started_at=started_at-interval '10 days' where id=%s", (sid,))
            conn.execute("update public.season_players set joined_at=joined_at-interval '10 days' where id=%s", (pid,))
            state = call(conn, "api_roulette", dict(operation="state", **scope))
            assert state["available_credits_by_kind"] == dict(periodic=3, matchday=0, bonus=0), state
            assert scalar(conn, "select count(*) from public.roulette_credits where trainer_id=%s and kind='periodic'",
                          (tid,)) == 4
            assert call(conn, "api_roulette", dict(operation="state", **scope))["available_credits"] == 3
            checks.append("ten days accumulate exactly four periodic spins (one consumed), idempotently")

            # --- matchday close bonus ---------------------------------------------
            version_id, matchday_id = str(uuid4()), str(uuid4())
            conn.execute("""insert into public.season_config_versions(id,season_id,version_number,name,
                effective_from_matchday,total_matchdays,division_count,created_by_trainer_id)
                values(%s,%s,1,'096 fixture',1,2,1,%s)""", (version_id, sid, tid))
            conn.execute("""insert into public.matchdays(id,season_id,number,status,season_config_version_id)
                values(%s,%s,1,'open',%s)""", (matchday_id, sid, version_id))
            conn.execute("update public.matchdays set status='closed',closed_at=now() where id=%s", (matchday_id,))
            assert scalar(conn, "select count(*) from public.roulette_credits where kind='matchday' "
                                "and origin_key=%s and trainer_id=%s", (matchday_id, tid)) == 1
            conn.execute("update public.matchdays set status='open',closed_at=null where id=%s", (matchday_id,))
            conn.execute("update public.matchdays set status='closed',closed_at=now() where id=%s", (matchday_id,))
            assert scalar(conn, "select count(*) from public.roulette_credits where kind='matchday' "
                                "and origin_key=%s", (matchday_id,)) == 1
            state = call(conn, "api_roulette", dict(operation="state", **scope))
            assert state["available_credits_by_kind"] == dict(periodic=3, matchday=1, bonus=0)
            checks.append("closing a matchday grants one spin per active participant, never twice")

            # --- many real draws: every grant path and the published odds ---------
            conn.execute("""insert into public.roulette_credits(season_id,trainer_id,kind,origin_key,earned_at)
                select %s,%s,'matchday','bulk-'||n,now()-interval '1 day' from generate_series(1,1500) n""", (sid, tid))
            balance_before = scalar(conn, "select sum(amount) from public.coin_transactions where season_player_id=%s", (pid,))
            receipts, pending_bonus, after_spin = [], 0, []
            while True:
                try:
                    receipt = call(conn, "api_roulette", dict(operation="draw", idempotency_key=str(uuid4()), **scope))["receipt"]
                except psycopg.Error as error:
                    assert error.diag.message_primary == "roulette_no_credits", error.diag.message_primary
                    break
                if pending_bonus:
                    assert receipt["credit_kind"] == "bonus", "bonus spins are used first"
                    pending_bonus -= 1
                    after_spin.append(receipt)
                pending_bonus += receipt["bonus_credits"]
                receipts.append(receipt)
            assert len(receipts) == 1504 + 2 * sum(r["bonus_credits"] > 0 for r in receipts), len(receipts)
            kinds = Counter(r["reward"]["id"].split(".")[0] for r in receipts if r["credit_kind"] != "bonus")
            regular = sum(kinds.values())
            chi = sum((kinds[t] - regular * share) ** 2 / (regular * share) for t, share in TIER_SHARE.items())
            assert chi < 16.27, (kinds, chi)  # df=3, p=0.001
            report["draws"] = len(receipts)
            report["tier_counts_regular"] = dict(kinds)
            report["tier_chi_square_df3"] = round(chi, 2)
            assert not any(r["reward"]["id"] == "epic.extra-spins" for r in receipts if r["credit_kind"] == "bonus")
            assert all(r["credit_kind"] == "bonus" for r in after_spin)
            namespaces = Counter()
            for r in receipts:
                row = conn.execute("select reward->'reference',purchase_id::text,coin_transaction_id::text,egg_reward_id::text "
                                   "from public.roulette_draws where id=%s", (r["spin_id"],)).fetchone()
                reference, purchase, coin, egg = row
                namespaces[reference["namespace"]] += 1
                if reference["namespace"] == "coins":
                    assert r["coin_amount"] == int(reference["key"]) and r["delivery_status"] == "delivered" and coin
                    assert conn.execute("select amount,transaction_type,reference_id::text from public.coin_transactions "
                                        "where id=%s", (coin,)).fetchone() == (int(reference["key"]), "roulette_reward", r["spin_id"])
                elif reference["namespace"] == "purchase":
                    assert r["purchase_id"] == purchase and r["delivery_status"] == "pending"
                    assert conn.execute("""select i.code,p.status,p.acquisition_type,p.unit_price,p.metadata->>'roulette_draw_id',
                        public.roulette_purchase_proven(p) from public.purchases p join public.shop_items i on i.id=p.shop_item_id
                        where p.id=%s""", (purchase,)).fetchone() == (reference["key"], "pending", "reward", 0, r["spin_id"], True)
                elif reference["namespace"] == "egg":
                    assert r["egg_reward_id"] == egg and r["delivery_status"] == "pending"
                    assert conn.execute("select threshold,earned_save_file_id,spec from public.badge_egg_rewards where id=%s",
                                        (egg,)).fetchone() == (None, None, None)
                else:
                    assert r["bonus_credits"] == 2 and r["delivery_status"] == "delivered"
                    assert scalar(conn, "select count(*) from public.roulette_credits where kind='bonus' "
                                        "and origin_key like %s", (r["spin_id"] + ":%",)) == 2
            assert set(namespaces) == {"coins", "purchase", "egg", "spins"}, namespaces
            report["grant_namespaces"] = dict(namespaces)
            coins = sum(r["coin_amount"] for r in receipts)
            assert scalar(conn, "select sum(amount) from public.coin_transactions where season_player_id=%s", (pid,)) == balance_before + coins
            assert scalar(conn, "select count(*) from public.roulette_draws where trainer_id=%s", (tid,)) == len(receipts) + 1
            checks.append(f"{len(receipts)} draws: odds within chi-square bounds; coins, purchases, eggs and bonus "
                          "spins granted once each; bonus spins first and never recursive")
            state = call(conn, "api_roulette", dict(operation="state", **scope))
            assert state["available_credits"] == 0 and state["next_credit_kind"] is None and state["can_draw"]

            # --- forgery and immutability ---------------------------------------
            some_draw = receipts[0]["spin_id"]
            item_id = scalar(conn, "select id from public.shop_items where code='lupa'")
            def forged(metadata):
                return ("""insert into public.purchases(id,season_id,trainer_id,season_player_id,shop_item_id,quantity,
                    unit_price,status,acquisition_type,metadata) values(gen_random_uuid(),%s,%s,%s,%s,1,0,'pending','reward',%s)""",
                    (sid, tid, pid, item_id, Jsonb(metadata)))
            # The acquisition guard (before the CHECK) or the CHECK itself refuses it.
            statement_refused(conn, *forged({}), lambda e: e.sqlstate == "23514"
                              or e.diag.message_primary == "invalid_reward_origin")
            statement_refused(conn, *forged({"roulette_draw_id": some_draw}),
                              lambda e: e.diag.message_primary == "invalid_reward_origin")
            statement_refused(conn, *forged({"roulette_draw_id": str(uuid4())}),
                              lambda e: e.diag.message_primary == "invalid_reward_origin")
            for sql in ("update public.roulette_draws set tier='legendary' where id=%s",
                        "delete from public.roulette_draws where id=%s"):
                statement_refused(conn, sql, (some_draw,), lambda e: e.diag.message_primary == "roulette_history_immutable")
            statement_refused(conn, "update public.roulette_credits set kind='bonus' where trainer_id=%s", (tid,),
                              lambda e: e.diag.message_primary == "roulette_history_immutable")
            statement_refused(conn, "insert into public.badge_egg_rewards(id,season_id,trainer_id) values(gen_random_uuid(),%s,%s)",
                              (sid, tid), lambda e: e.diag.message_primary == "egg_reward_origin_required")
            statement_refused(conn, "insert into public.badge_egg_rewards(id,season_id,trainer_id,earned_save_file_id) "
                              "select gen_random_uuid(),%s,%s,current_save_file_id from public.season_players where id=%s",
                              (sid, tid, pid), lambda e: e.sqlstate == "23514")
            checks.append("forged reward purchases/eggs, draw edits and credit edits are refused")

            # --- each use path, deterministic ------------------------------------
            _, lupa = synthetic_prize(conn, sid, tid, pid, "rare.wide-lens")
            op = str(uuid4())
            with conn.transaction():
                conn.execute("set local role service_role")
                delivery = scalar(conn, "select public.api_reserve_item_delivery(%s,%s,%s,%s,'wide_lens',265,'Y')",
                                  (sid, tid, lupa, op))
            conn.execute("reset role")
            assert delivery["status"] == "RESERVED", delivery
            with conn.transaction():
                conn.execute("set local role service_role")
                conn.execute("select public.api_release_item_delivery(%s,%s,%s)", (sid, tid, op))
            conn.execute("reset role")
            _, berries = synthetic_prize(conn, sid, tid, pid, "common.berry-voucher")
            choice = use_of("bayas_ruleta")
            assert choice["mode"] == "choice" and {BAG_ITEMS[c][0] for c in choice["items"]} == {
                *range(149, 213), 686, 687, 688}, "Vale Bayas offers every Gen 6 berry"
            with conn.transaction():
                conn.execute("set local role service_role")
                reserved = scalar(conn, "select public.api_reserve_item_delivery(%s,%s,%s,%s,'leppa_berry',%s::integer,'Y')",
                                  (sid, tid, berries, str(uuid4()), BAG_ITEMS["leppa_berry"][0]))
            conn.execute("reset role")
            assert reserved["status"] == "RESERVED" and reserved["item_code"] == "leppa_berry"
            conn.execute("update public.item_deliveries set status='RELEASED',finished_at=now() where purchase_id=%s", (berries,))
            capture_draw, capture = synthetic_prize(conn, sid, tid, pid, "epic.extra-capture")
            with conn.transaction():
                conn.execute("set local role service_role")
                used = scalar(conn, "select public.api_use_permission_item(%s,%s,%s,%s)", (sid, tid, capture, str(uuid4())))
            conn.execute("reset role")
            assert used["status"] == "USED" and scalar(conn, "select status from public.purchases where id=%s", (capture,)) == "used"
            assert scalar(conn, "select public.roulette_receipt(d)->>'delivery_status' from public.roulette_draws d "
                                "where id=%s", (capture_draw,)) == "delivered"
            _, mint = synthetic_prize(conn, sid, tid, pid, "legendary.mint")
            _, cap = synthetic_prize(conn, sid, tid, pid, "legendary.silver-cap")
            context = call(conn, "api_training_operation", dict(operation="context", **scope))
            offered = {p["purchase_id"] for p in context["purchases"]}
            assert {mint, cap} <= offered, context["purchases"]
            checks.append("roulette Lupa and Vale Bayas (Baya Zanama) reserve bag delivery; Captura Extra is usable; "
                          "Menta and Chapa Plateada are offered to virtual training exactly like paid ones")

            # --- the shared Box 6 egg queue --------------------------------------
            _, egg = synthetic_prize(conn, sid, tid, pid, "epic.egg")
            full = call(conn, "api_reward_egg_operation", dict(operation="list", **scope))["items"]
            legacy = call(conn, "api_badge_egg_operation", dict(operation="list", **scope))["items"]
            assert [i["threshold"] for i in legacy] == [2, 4, 6, 8] and all(i["source"] == "badge" for i in legacy)
            assert [i["threshold"] for i in full[:4]] == [2, 4, 6, 8] and full[:4] == legacy
            assert {i["reward_id"] for i in full[4:]} == {
                *(r["egg_reward_id"] for r in receipts if r["egg_reward_id"]), egg}
            assert all(i["source"] == "roulette" and i["threshold"] is None for i in full[4:])
            refused(conn, "api_badge_egg_operation", dict(operation="load", reward_id=egg, **scope), "PT404", "egg_reward_not_found")
            assert call(conn, "api_reward_egg_operation", dict(operation="load", reward_id=egg, **scope))["status"] == "PENDING"
            report["egg_species_drawn"] = egg_round_trip(conn, sid, tid, egg)
            assert scalar(conn, "select public.roulette_receipt(d)->>'delivery_status' from public.roulette_draws d "
                                "where egg_reward_id=%s", (egg,)) == "delivered"
            checks.append("roulette eggs join the shared Box 6 queue (reserve/verify/complete); older Launchers' "
                          "badge-only list and lookups are unchanged and cannot touch them")

            # --- eligibility and request validation ------------------------------
            conn.execute("insert into public.roulette_credits(season_id,trainer_id,kind,origin_key,earned_at) "
                         "values(%s,%s,'matchday','gate',now())", (sid, tid))
            gates = [
                ("update public.seasons set status='finished',finished_at=now() where id=%s", (sid,), "PT409", "roulette_season_unavailable"),
                ("update public.season_players set status='retired',status_effective_matchday_number=2,"
                 "status_reason='096 fixture',status_changed_by_trainer_id=trainer_id,left_at=now() where id=%s",
                 (pid,), "PT403", "roulette_not_eligible"),
                ("update public.trainers set globally_enabled=false where id=%s", (tid,), "PT403", "roulette_trainer_disabled"),
                ("update public.roulette_settings set enabled=false", (), "PT409", "roulette_disabled"),
            ]
            for sql, values, sqlstate, message in gates:
                with conn.transaction(force_rollback=True):
                    conn.execute(sql, values)
                    refused(conn, "api_roulette", dict(operation="draw", idempotency_key=str(uuid4()), **scope), sqlstate, message)
                    if message != "roulette_trainer_disabled":
                        assert call(conn, "api_roulette", dict(operation="state", **scope))["can_draw"] is False
            refused(conn, "api_roulette", dict(operation="state", season_id=str(uuid4()), trainer_id=tid),
                    "PT404", "roulette_not_participant")
            refused(conn, "api_roulette", dict(operation="draw", idempotency_key=k1, season_id=oldsid, trainer_id=tid),
                    "PT409", "roulette_idempotency_conflict")
            refused(conn, "api_roulette", dict(operation="draw", idempotency_key=str(uuid4()), season_id=oldsid, trainer_id=tid),
                    "PT409", "roulette_season_unavailable")
            for bad in (dict(operation="draw", **scope), dict(operation="state", idempotency_key=k1, **scope),
                        dict(operation="state", reward="legendary.leftovers", **scope),
                        dict(operation="steal", **scope), dict(operation="state", season_id="x", trainer_id=tid)):
                refused(conn, "api_roulette", bad, "PT422", "roulette_invalid_request")
            checks.append("finished League, inactive participant, disabled trainer or switch, foreign season, "
                          "reused key and malformed commands are refused")

            # --- privileges ---------------------------------------------------------
            for role in ("anon", "authenticated"):
                for fn in ("public.api_roulette(jsonb)", "public.api_reward_egg_operation(jsonb)",
                           "public.api_badge_egg_operation(jsonb)", "public.roulette_random_below(integer)"):
                    assert not scalar(conn, "select has_function_privilege(%s,%s,'EXECUTE')", (role, fn)), (role, fn)
            for fn in ("public.api_roulette(jsonb)", "public.api_reward_egg_operation(jsonb)", "public.api_badge_egg_operation(jsonb)"):
                assert scalar(conn, "select has_function_privilege('service_role',%s,'EXECUTE')", (fn,)), fn
            for fn in ("public.roulette_random_below(integer)", "public.roulette_materialize(uuid,uuid)",
                       "public.roulette_select(jsonb,boolean,integer,integer)"):
                assert not scalar(conn, "select has_function_privilege('service_role',%s,'EXECUTE')", (fn,)), fn
            for table in ("roulette_settings", "roulette_configurations", "roulette_credits", "roulette_draws"):
                for role in ("anon", "authenticated", "service_role"):
                    assert not scalar(conn, "select has_table_privilege(%s,%s,'SELECT')", (role, "public." + table)), (role, table)
                assert scalar(conn, "select relrowsecurity and relforcerowsecurity from pg_class where oid=%s::regclass",
                              ("public." + table,))
            assert not scalar(conn, "select enabled from public.shop_items where code='bayas_ruleta'")
            assert not scalar(conn, "select count(*) from public.public_shop_items where code='bayas_ruleta'")
            checks.append("commands are service-role only; private helpers and tables are unreachable; "
                          "Vale Bayas is never sold in the shop")
        after = {t: scalar(conn, "select count(*) from public." + t) for t in tables}
        assert after == initial_counts, (initial_counts, after)
        checks.append("all fixture rows roll back; caller data remains untouched")
    return {"status": "PASS", "checks": checks, "production_writes": 0, **report}


def concurrency(pg):
    """Committed fixture in a disposable cluster: parallel devices never
    double-spend a credit and the same key always yields the same draw."""
    fixture = training_fixture(None, capture_only=True)
    sid, tid = fixture["season_id"], fixture["trainer_id"]
    with psycopg.connect(host="127.0.0.1", port=pg.port, dbname=pg.database, user="supabase_admin", autocommit=True) as conn:
        with conn.transaction():
            conn.execute(fixture["seed_sql"])
            conn.execute("""insert into public.roulette_credits(season_id,trainer_id,kind,origin_key,earned_at)
                select %s,%s,'matchday','parallel-'||n,now()-interval '1 day' from generate_series(1,60) n""", (sid, tid))

    def spin(key):
        with psycopg.connect(host="127.0.0.1", port=pg.port, dbname=pg.database, user="supabase_admin", autocommit=True) as conn:
            try:
                return call(conn, "api_roulette", dict(operation="draw", idempotency_key=key, season_id=sid, trainer_id=tid))["receipt"]
            except psycopg.Error as error:
                return error.diag.message_primary

    keys = [str(uuid4()) for _ in range(45)]
    same = str(uuid4())
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(spin, keys + [same] * 6))
    receipts, repeated = results[:45], results[45:]
    assert all(isinstance(r, dict) for r in results), [r for r in results if not isinstance(r, dict)]
    with psycopg.connect(host="127.0.0.1", port=pg.port, dbname=pg.database, user="supabase_admin", autocommit=True) as conn:
        draws = scalar(conn, "select count(*) from public.roulette_draws where trainer_id=%s", (tid,))
        credits = scalar(conn, "select count(distinct credit_id) from public.roulette_draws where trainer_id=%s", (tid,))
    assert len({r["credit_id"] for r in receipts} | {repeated[0]["credit_id"]}) == 46
    assert all(r == repeated[0] for r in repeated), repeated
    assert draws == credits == 46, (draws, credits)
    return {"parallel_requests": 51, "distinct_keys": 46, "draws": draws, "same_key_requests": 6, "same_key_draws": 1}


def validate(pg):
    return _validate(pg)


VOUCHER = {"code": "bayas_ruleta", "name": "Vale Bayas", "category": "bayas", "base_price": 0, "enabled": False,
           "acquisition_mode": "reward_only", "image_key": "sitrus-berry", "metadata": {"roulette_only": True},
           "description": "Premio de la ruleta: elige una baya compatible con tu partida."}


def _connect(pg):
    return psycopg.connect(host="127.0.0.1", port=pg.port, dbname=pg.database, user="supabase_admin", autocommit=True)


def _as_service(conn, fn, body):
    try:
        with conn.transaction(force_rollback=True):
            conn.execute("set local role service_role")
            return conn.execute(f"select public.{fn}(%s)", (Jsonb(body),)).fetchone()[0]
    except psycopg.Error as error:
        return {"error": error.diag.message_primary}


def restored_before(pg):
    """On the restored production copy, before 096: the badge-only egg list
    every real participant's Launcher reads today, and the shop catalogue."""
    with _connect(pg) as conn:
        players = conn.execute("""select p.season_id::text,p.trainer_id::text from public.season_players p
            join public.seasons s on s.id=p.season_id join public.trainers t on t.id=p.trainer_id
            where s.status='active' and p.status='active' and t.globally_enabled order by 1,2""").fetchall()
        eggs = {f"{sid}:{tid}": _as_service(conn, "api_badge_egg_operation",
                                            dict(operation="list", season_id=sid, trainer_id=tid))
                for sid, tid in players}
        shop = [row[0] for row in conn.execute("select to_jsonb(t) from public.shop_items t order by code")]
    return {"players": players, "egg_lists": eggs, "shop_items": shop}


def restored_verify(pg, before):
    """After 096 on the same copy: older Launchers read exactly the same egg
    lists, the catalogue only gains «Vale Bayas», and every real participant
    can read and spin (each spin rolled back, so the copy stays untouched)."""
    problems, spins = [], {}
    strip = lambda value: ({**value, "items": [{k: v for k, v in item.items() if k != "source"}
                                               for item in value["items"]]}
                           if isinstance(value, dict) and "items" in value else value)
    with _connect(pg) as conn:
        for (sid, tid) in before["players"]:
            key = f"{sid}:{tid}"
            after = _as_service(conn, "api_badge_egg_operation", dict(operation="list", season_id=sid, trainer_id=tid))
            if strip(after) != before["egg_lists"][key]:
                problems.append(f"badge-only egg list changed for {key}")
            state = _as_service(conn, "api_roulette", dict(operation="state", season_id=sid, trainer_id=tid))
            if (not isinstance(state, dict) or state.get("error") or state["available_credits"] != 1
                    or state["available_credits_by_kind"] != dict(periodic=1, matchday=0, bonus=0)
                    or not state["enabled"] or state["catalog_definition"] != DEFAULT_CATALOG.payload()):
                problems.append(f"roulette state for {key}: {state if not isinstance(state, dict) else state.get('error')}")
                continue
            draw = _as_service(conn, "api_roulette", dict(operation="draw", season_id=sid, trainer_id=tid,
                                                          idempotency_key=str(uuid4())))
            if not isinstance(draw, dict) or draw.get("error") or draw["receipt"]["season_id"] != sid:
                problems.append(f"roulette draw for {key}: {draw.get('error') if isinstance(draw, dict) else draw}")
            else:
                spins[key] = draw["receipt"]["reward"]["tier"]
        shop = [row[0] for row in conn.execute("select to_jsonb(t) from public.shop_items t order by code")]
        old = {row["code"]: row for row in before["shop_items"]}
        new = {row["code"]: row for row in shop}
        if set(new) - set(old) != {"bayas_ruleta"} or set(old) - set(new):
            problems.append("catalogue products other than bayas_ruleta added or removed")
        if any(new[code] != row for code, row in old.items() if code in new):
            problems.append("an existing catalogue product changed")
        added = new.get("bayas_ruleta", {})
        if {k: added.get(k) for k in VOUCHER} != VOUCHER:
            problems.append("bayas_ruleta row differs from the reviewed voucher")
        for table in ("roulette_settings", "roulette_configurations", "roulette_credits", "roulette_draws"):
            secure = conn.execute("""select c.relrowsecurity and c.relforcerowsecurity
                and not has_table_privilege('anon',c.oid,'SELECT') and not has_table_privilege('authenticated',c.oid,'SELECT')
                and not has_table_privilege('service_role',c.oid,'SELECT') from pg_class c where c.oid=%s::regclass""",
                ("public." + table,)).fetchone()[0]
            if not secure:
                problems.append(f"{table} is not private")
        counts = conn.execute("select (select count(*) from public.roulette_credits),(select count(*) from public.roulette_draws),"
                              "(select count(*) from public.roulette_settings where enabled)").fetchone()
        if counts != (0, 0, 1):
            problems.append(f"roulette rows after the rolled-back checks: {counts}")
    return {"participants": len(before["players"]), "rolled_back_spins": spins,
            "shop_items_added": ["bayas_ruleta"], "problems": problems}


def _isolated(bin_path, port):
    pg = SupabaseLikePG(bin_path, port)
    pg.start()
    for path in sorted((ROOT / "supabase/v2/migrations").glob("*.sql")):
        if int(path.name[:3]) <= 96:
            pg.sql(path.read_text(encoding="utf-8"))
    return pg


def free_port():
    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        return available.getsockname()[1]


def validate_rehearsal(pg):
    """Use a separate cluster so the restored production copy stays untouched."""
    isolated = _isolated(pg.bin, free_port())
    try:
        result = validate(isolated)
        result["concurrency"] = concurrency(isolated)
        return result | {"restored_copy_fixture_writes": 0, "scope": "separate disposable loopback cluster"}
    finally:
        isolated.stop(remove=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=0, help="loopback port (default: any free port)")
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    pg = _isolated(Path(os.environ["LOCALAPPDATA"]) / "PokeAppDev/pg17/pgsql/bin", args.port or free_port())
    try:
        report = validate(pg)
        report["concurrency"] = concurrency(pg)
    finally:
        pg.stop(remove=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
