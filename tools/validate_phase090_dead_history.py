"""090 dead-history source scope and conservative recovery, on disposable PostgreSQL.

Reproduce the 089 failure with an unrelated, unbound living Pokemon, then
apply 090 and exercise its source guards and unchanged-chain recovery. The
075 seed supplies the real death ledger and frozen-snapshot contracts. No
remote configuration, production transport or real save is read here.

``validate(pg)`` rolls every synthetic case back. ``rehearsal_rows(pg)`` and
``verify_rehearsal(pg, before)`` check a local restored database: only the four
documented history fields may change, and each repair must be reproducible
from the old history by the guarded helper in a rollback-only savepoint.

    python -m tools.validate_phase090_dead_history --port 54890
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
from uuid import uuid4

from psycopg.types.json import Jsonb

from tools.validate_phase075_deaths import seed
from tools.validate_phase079_all_vs_all import connect, value


SOURCE = "public.league_death_source"
REVISION_SOURCE = "public.league_death_revision_source"
RECOVER = "public.league_death_recover_unchanged_source"
UNAVAILABLE = "death_history_source_unavailable"
HISTORY_CHANGES = {"blocking_reason", "last_identity_revision_id", "revision", "updated_at"}
PROTECTED_TABLES = (
    "league_death_events", "league_death_resolutions", "matchday_death_snapshots",
    "season_player_stats", "season_players", "save_files", "parsed_saves",
    "pokemon_entities", "pokemon_identity_revisions", "pokemon_observations",
    "redemptions", "purchases", "pokemon_entity_flags",
)


def _service(conn, sql, args=()):
    conn.execute("set local role service_role")
    try:
        return value(conn, sql, args)
    finally:
        conn.execute("reset role")


def _history(conn, pid):
    return value(conn, "select to_jsonb(h) from public.league_death_history h where season_player_id=%s", (pid,))


def _fingerprints(conn, tables=PROTECTED_TABLES):
    return {table: value(conn, f"select md5(coalesce(string_agg(row_to_json(t)::text,'|'"
                        f" order by row_to_json(t)::text),'')) from public.{table} t")
            for table in tables}


def _evidence(number):
    return {"schema_version": 2, "format": 6, "pid": 1000 + number,
            "encryption_constant": 2000 + number, "fixture": number}


def _seed(conn):
    assert conn.info.host == "127.0.0.1" and not conn.autocommit
    # A restored rehearsal can already have a live season; this remains local
    # and inside the caller's rollback-only transaction.
    conn.execute("update public.seasons set status='draft' where status='active'")
    sql, v = seed()
    sql = sql.replace("begin;", "", 1)
    sql = sql.replace("'075 death fixture'", f"'090 death fixture {v['tid'][:8]}'")
    for variable in ("n", "idx", "slot"):
        sql = sql.replace(f"jsonb_build_object('fixture',{variable})",
                          "jsonb_build_object('schema_version',2,'format',6,"
                          f"'pid',1000+{variable},'encryption_constant',2000+{variable},'fixture',{variable})")
    conn.execute(sql)
    return v


def _head(conn, v):
    return value(conn, "select to_jsonb(r) from public.pokemon_identity_revisions r"
                 " where season_id=%s and trainer_id=%s order by revision_number desc limit 1",
                 (v["sid"], v["tid"]))


def _payload(conn, revision):
    return value(conn, "select payload from public.parsed_saves where id=%s", (revision["parsed_save_id"],))


def _write_payload(conn, revision, payload):
    conn.execute("update public.parsed_saves set payload=%s where id=%s",
                 (Jsonb(payload), revision["parsed_save_id"]))


def _ambiguous(conn, v, revision, *, box=1, slot=20, candidates=(), evidence=None):
    evidence = evidence or _evidence(90000 + slot)
    payload = _payload(conn, revision)
    target = next(b for b in payload["boxes"] if b["box_number"] == box)
    target["slots"][slot - 1]["pokemon"] = {
        "species": "Foreign fixture", "nickname": "", "identity_evidence": evidence,
    }
    _write_payload(conn, revision, payload)
    existing = value(conn, "select count(*) from public.pokemon_observations"
                     " where revision_id=%s and source='box' and box_number=%s and slot_number=%s",
                     (revision["id"], box, slot))
    if existing:
        conn.execute("update public.pokemon_observations set pokemon_entity_id=null,outcome='AMBIGUOUS',"
                     "candidate_entity_ids=%s::uuid[],evidence=%s where revision_id=%s"
                     " and source='box' and box_number=%s and slot_number=%s",
                     (list(candidates), Jsonb(evidence), revision["id"], box, slot))
    else:
        conn.execute("insert into public.pokemon_observations(revision_id,season_id,trainer_id,save_file_id,"
                     "source,box_number,slot_number,outcome,candidate_entity_ids,evidence,candidate_key,observation_signature)"
                     " values(%s,%s,%s,%s,'box',%s,%s,'AMBIGUOUS',%s::uuid[],%s,repeat('a',64),repeat('b',64))",
                     (revision["id"], v["sid"], v["tid"], revision["save_file_id"], box, slot,
                      list(candidates), Jsonb(evidence)))


def _observe(conn, v, dead=(1, 2), *, mutate=None, track=True):
    # Build the complete synthetic accepted revision before exercising the
    # tracker, exactly as api_register_save does atomically in production.
    conn.execute("alter table public.season_players disable trigger league_track_current_save")
    try:
        save_id = value(conn, "select pg_temp.observe(%s::integer[])", (list(dead),))
        revision = _head(conn, v)
        instant = value(conn, "select greatest(clock_timestamp(),coalesce((select max(uploaded_at)"
                        " from public.save_files where season_id=%s and trainer_id=%s and id<>%s),"
                        "'-infinity'::timestamptz)+interval '1 microsecond')", (v["sid"], v["tid"], save_id))
        conn.execute("update public.save_files set uploaded_at=%s where id=%s", (instant, save_id))
        conn.execute("update public.parsed_saves set parsed_at=%s where id=%s", (instant, revision["parsed_save_id"]))
        conn.execute("update public.pokemon_identity_revisions set created_at=%s where id=%s", (instant, revision["id"]))
        conn.execute("update public.pokemon_observations set created_at=%s where revision_id=%s", (instant, revision["id"]))
        revision = _head(conn, v)
        if mutate:
            mutate(conn, v, revision)
    finally:
        conn.execute("alter table public.season_players enable trigger league_track_current_save")
    if track:
        _service(conn, "select public.league_track_deaths(%s)", (v["pid"],))
    return revision


def _baseline(conn):
    v = _seed(conn)
    _observe(conn, v)
    totals = _service(conn, "select public.league_death_totals(%s)", (v["pid"],))
    assert totals["known"] and totals["actual_deaths"] == 2, totals
    conn.execute("insert into public.matchday_start_evidence(matchday_id) values(%s) on conflict do nothing", (v["day1"],))
    _service(conn, "select public.league_freeze_death_segment(%s,%s,%s)", (v["sid"], v["day1"], v["tid"]))
    assert value(conn, "select count(*) from public.matchday_death_snapshots where season_player_id=%s", (v["pid"],)) == 1
    return v


@contextmanager
def _case(pg):
    with connect(pg) as conn:
        try:
            yield conn, _baseline(conn)
        finally:
            conn.rollback()


def _legacy_window(conn, v, count=3, *, dead=(1, 2), mutate=None):
    anchor = _history(conn, v["pid"])
    for _ in range(count):
        revision = _observe(conn, v, dead, mutate=mutate or _ambiguous, track=False)
    conn.execute("update public.league_death_history set blocking_reason=%s where season_player_id=%s",
                 (UNAVAILABLE, v["pid"]))
    assert _history(conn, v["pid"])["last_identity_revision_id"] == anchor["last_identity_revision_id"]
    return anchor, revision


def _source(conn, v, revision=None):
    if revision:
        return _service(conn, f"select {REVISION_SOURCE}(%s,%s)", (v["pid"], revision["id"]))
    return _service(conn, f"select {SOURCE}(%s)", (v["pid"],))


def _recovery_refused(conn, v):
    before = _history(conn, v["pid"])
    fingerprint = _fingerprints(conn)
    assert _service(conn, f"select {RECOVER}(%s)", (v["pid"],)) is False
    assert _history(conn, v["pid"]) == before, "refused recovery changed history"
    assert _fingerprints(conn) == fingerprint, "refused recovery changed protected records"


def reproduce(pg):
    """089: one unrelated first-sight living Pokemon makes the whole NET unknown."""
    with _case(pg) as (conn, v):
        before = _fingerprints(conn, ("league_death_events", "matchday_death_snapshots", "season_player_stats"))
        anchor = _history(conn, v["pid"])
        _observe(conn, v, mutate=_ambiguous)
        result = _service(conn, "select public.league_death_totals(%s)", (v["pid"],))
        assert not result["known"] and result["blocking_reason"] == UNAVAILABLE, result
        assert _history(conn, v["pid"])["last_identity_revision_id"] == anchor["last_identity_revision_id"]
        assert _fingerprints(conn, tuple(before)) == before
        return "089 reproduced: foreign living Pokemon in Box 1 blocks a complete unchanged Box 7 and NET"


def _stage_migration_recovery(pg):
    with connect(pg) as conn:
        v = _baseline(conn)
        for _ in range(3):
            _observe(conn, v, mutate=_ambiguous)
        assert _history(conn, v["pid"])["blocking_reason"] == UNAVAILABLE
        conn.commit()
    return v


def _source_cases(pg):
    checks = []
    with _case(pg) as (conn, v):
        _observe(conn, v, mutate=_ambiguous)
        result = _service(conn, "select public.league_death_totals(%s)", (v["pid"],))
        assert result["known"] and result["actual_deaths"] == 2 and result["occupied"] == 2, result
        checks.append("unrelated first-sight ambiguity outside Box 7 keeps two observed deaths and known NET")

    def candidates(conn, v, revision):
        _ambiguous(conn, v, revision, candidates=(v["entities"][0],))

    def inside(conn, v, revision):
        _ambiguous(conn, v, revision, box=7, slot=1)

    def partial(conn, v, revision):
        payload = _payload(conn, revision)
        next(b for b in payload["boxes"] if b["box_number"] == 7)["slots"].pop()
        _write_payload(conn, revision, payload)

    def bad_hash(conn, v, revision):
        payload = _payload(conn, revision)
        payload["source_hash"] = "f" * 64
        _write_payload(conn, revision, payload)

    def wrong_evidence(conn, v, revision):
        conn.execute("update public.pokemon_observations set evidence=%s where revision_id=%s and box_number=7 and slot_number=1",
                     (Jsonb(_evidence(999)), revision["id"]))

    guards = [("ambiguous dead-box Pokemon", inside), ("living ambiguity with candidate entities", candidates),
              ("partial dead box", partial), ("mismatched source hash", bad_hash),
              ("dead-slot evidence mismatch", wrong_evidence)]
    for attribute in ("pid", "encryption_constant"):
        def collision(conn, v, revision, attribute=attribute):
            evidence = _evidence(90020)
            evidence[attribute] = _evidence(1)[attribute]
            _ambiguous(conn, v, revision, evidence=evidence)
        guards.append((f"living ambiguity colliding with dead history by {attribute}", collision))
    for label, mutate in guards:
        with _case(pg) as (conn, v):
            _observe(conn, v, mutate=mutate)
            assert _source(conn, v)["valid"] is False, label
            totals = _service(conn, "select public.league_death_totals(%s)", (v["pid"],))
            assert not totals["known"] and totals["blocking_reason"] == UNAVAILABLE, (label, totals)
            checks.append(f"still blocked: {label}")

    with _case(pg) as (conn, v):
        other = _seed(conn)
        foreign = _observe(conn, other)
        assert _source(conn, v, foreign)["valid"] is False
        checks.append("revision-source helper rejects a foreign trainer's revision")
    return checks


def _recovery_cases(pg):
    checks = []
    with _case(pg) as (conn, v):
        protected = _fingerprints(conn, ("league_death_events", "league_death_resolutions", "matchday_death_snapshots", "season_player_stats"))
        anchor, current = _legacy_window(conn, v)
        before = _history(conn, v["pid"])
        _service(conn, "select public.league_track_deaths(%s)", (v["pid"],))
        after = _history(conn, v["pid"])
        assert after["blocking_reason"] is None and after["last_identity_revision_id"] == current["id"], after
        assert after["revision"] == anchor["revision"] + 1
        assert {k: x for k, x in before.items() if k not in HISTORY_CHANGES} == {
            k: x for k, x in after.items() if k not in HISTORY_CHANGES}
        assert _fingerprints(conn, tuple(protected)) == protected
        totals = _service(conn, "select public.league_death_totals(%s)", (v["pid"],))
        assert totals["known"] and totals["actual_deaths"] == 2 and totals["death_penalty_tenths"] == 2, totals
        unchanged = deepcopy(after)
        _service(conn, "select public.league_track_deaths(%s)", (v["pid"],))
        assert _history(conn, v["pid"]) == unchanged
        assert _service(conn, f"select {RECOVER}(%s)", (v["pid"],)) is False
        checks.append("three consecutive identical dead sets recover via tracker once; counts, events, stats and frozen snapshot unchanged")

    with _case(pg) as (conn, v):
        _legacy_window(conn, v, dead=(1, 2, 3))
        _recovery_refused(conn, v)
        checks.append("recovery refuses a changed dead set")

    with _case(pg) as (conn, v):
        _legacy_window(conn, v)
        current = _head(conn, v)
        payload = _payload(conn, current)
        slots = next(b for b in payload["boxes"] if b["box_number"] == 7)["slots"]
        slots[0]["pokemon"], slots[1]["pokemon"] = slots[1]["pokemon"], slots[0]["pokemon"]
        _write_payload(conn, current, payload)
        for before_slot, after_slot in ((1, 30), (2, 1), (30, 2)):
            conn.execute("update public.pokemon_observations set slot_number=%s where revision_id=%s"
                         " and source='box' and box_number=7 and slot_number=%s",
                         (after_slot, current["id"], before_slot))
        assert _source(conn, v)["valid"]
        _recovery_refused(conn, v)
        checks.append("recovery compares exact entity/slot tuples, not just the dead-box count")

    with _case(pg) as (conn, v):
        _legacy_window(conn, v)
        current = _head(conn, v)
        evidence = _evidence(1) | {"fixture_guard": "changed"}
        payload = _payload(conn, current)
        next(b for b in payload["boxes"] if b["box_number"] == 7)["slots"][0]["pokemon"]["identity_evidence"] = evidence
        _write_payload(conn, current, payload)
        conn.execute("update public.pokemon_observations set evidence=%s where revision_id=%s and box_number=7 and slot_number=1",
                     (Jsonb(evidence), current["id"]))
        assert _source(conn, v)["valid"]
        _recovery_refused(conn, v)
        checks.append("recovery refuses changed dead evidence even with the same entity and occupied slot")

    with _case(pg) as (conn, v):
        anchor, current = _legacy_window(conn, v)
        conn.execute("update public.pokemon_identity_revisions set predecessor_id=%s where id=%s",
                     (anchor["last_identity_revision_id"], current["id"]))
        _recovery_refused(conn, v)
        checks.append("recovery refuses a predecessor gap across otherwise identical sources")

    for defect in ("unrelated ambiguity", "partial box"):
        with _case(pg) as (conn, v):
            def skipped_defect(conn, v, revision):
                if defect == "unrelated ambiguity":
                    _ambiguous(conn, v, revision)
                else:
                    payload = _payload(conn, revision)
                    next(b for b in payload["boxes"] if b["box_number"] == 7)["slots"].pop()
                    _write_payload(conn, revision, payload)
            _observe(conn, v, dead=(1, 2, 3), mutate=skipped_defect, track=False)
            unsafe_anchor = _observe(conn, v, dead=(1, 2, 3), track=False)
            # 077 advanced this pointer after a valid source while retaining
            # the blocker, so that source's new death was never recorded.
            conn.execute("update public.league_death_history set blocking_reason=%s,last_identity_revision_id=%s,"
                         "revision=revision+1 where season_player_id=%s",
                         (UNAVAILABLE, unsafe_anchor["id"], v["pid"]))
            _observe(conn, v, dead=(1, 2, 3), mutate=_ambiguous, track=False)
            assert _source(conn, v)["valid"]
            assert value(conn, "select count(*) from public.league_death_events where season_player_id=%s", (v["pid"],)) == 2
            _recovery_refused(conn, v)
            checks.append(f"recovery refuses an old tracker anchor advanced past an omitted death and {defect}")

    with _case(pg) as (conn, v):
        _legacy_window(conn, v)
        conn.execute("update public.pokemon_identity_revisions set capture_stream_id=%s where id=%s",
                     (str(uuid4()), _head(conn, v)["id"]))
        _recovery_refused(conn, v)
        checks.append("recovery refuses a changed capture stream")

    with _case(pg) as (conn, v):
        _legacy_window(conn, v)
        middle = conn.execute("select id,parsed_save_id from public.pokemon_identity_revisions where season_id=%s"
                              " order by revision_number offset 1 limit 1", (v["sid"],)).fetchone()
        payload = value(conn, "select payload from public.parsed_saves where id=%s", (middle[1],))
        next(b for b in payload["boxes"] if b["box_number"] == 7)["slots"].pop()
        conn.execute("update public.parsed_saves set payload=%s where id=%s", (Jsonb(payload), middle[1]))
        _recovery_refused(conn, v)
        checks.append("recovery checks every intermediate source, including incomplete boxes")

    with _case(pg) as (conn, v):
        _legacy_window(conn, v)
        conn.execute("update public.league_death_history set last_identity_revision_id=null where season_player_id=%s", (v["pid"],))
        _recovery_refused(conn, v)
        checks.append("recovery refuses a missing previously accepted anchor")

    with _case(pg) as (conn, v):
        _legacy_window(conn, v)
        conn.execute("alter table public.season_players disable trigger league_track_current_save")
        conn.execute("update public.season_players set dead_box_number=8 where id=%s", (v["pid"],))
        conn.execute("alter table public.season_players enable trigger league_track_current_save")
        _recovery_refused(conn, v)
        _service(conn, "select public.league_track_deaths(%s)", (v["pid"],))
        assert _history(conn, v["pid"])["blocking_reason"] == "death_history_dead_box_changed"
        checks.append("changed-box reconciliation keeps priority over transient source recovery")

    for reason in ("death_history_observation_gap", "death_history_dead_box_changed", "death_history_inconsistent"):
        with _case(pg) as (conn, v):
            conn.execute("update public.league_death_history set blocking_reason=%s where season_player_id=%s", (reason, v["pid"]))
            def incomplete(conn, v, revision):
                payload = _payload(conn, revision)
                next(b for b in payload["boxes"] if b["box_number"] == 7)["slots"].pop()
                _write_payload(conn, revision, payload)
            _observe(conn, v, mutate=incomplete)
            assert _history(conn, v["pid"])["blocking_reason"] == reason
    checks.append("temporary source errors never overwrite an earlier gap, changed-box or inconsistency blocker")

    with _case(pg) as (conn, v):
        _legacy_window(conn, v)
        # A synthetic verified native receipt exercises the existing real
        # redemption RPC; the helper must not cross that revival boundary.
        _service(conn, "select pg_temp.normal_revive(%s)", (v["entities"][0],))
        conn.execute("update public.redemptions set redeemed_at=clock_timestamp() where season_player_id=%s", (v["pid"],))
        _recovery_refused(conn, v)
        checks.append("recovery refuses a normal revival in the uncertain window")

    with _case(pg) as (conn, v):
        _legacy_window(conn, v)
        conn.execute("update public.league_death_history set revived_entities=%s where season_player_id=%s",
                     (Jsonb({v["entities"][0]: {"token": "correction:fixture", "after_revision_number": 2}}), v["pid"]))
        _recovery_refused(conn, v)
        checks.append("recovery refuses a correction/rearm token in the uncertain window")

    with _case(pg) as (conn, v):
        anchor, current = _legacy_window(conn, v)
        conn.execute("insert into public.league_death_resolutions(season_player_id,actor_trainer_id,source_save_id,"
                     "source_sha256,identity_revision_id,history_revision,before_state,confirmed_counts,reason,evidence,confirmed_at)"
                     " select %s,%s,r.save_file_id,s.sha256,r.id,%s,'{}','{}','Fixture correction','Synthetic fixture',clock_timestamp()"
                     " from public.pokemon_identity_revisions r join public.save_files s on s.id=r.save_file_id where r.id=%s",
                     (v["pid"], v["tid"], anchor["revision"], current["id"]))
        _recovery_refused(conn, v)
        checks.append("recovery refuses an audited resolution in the uncertain window")

    with _case(pg) as (conn, v):
        _legacy_window(conn, v)
        current = _head(conn, v)
        observation = value(conn, "select id from public.pokemon_observations where revision_id=%s and box_number=7 and slot_number=1",
                            (current["id"],))
        conn.execute("insert into public.league_death_events(season_player_id,pokemon_entity_id,identity_revision_id,observation_id,"
                     "source_save_id,source_sha256,dead_box_number,cycle_key,matchday_id,phase,observed_at)"
                     " select %s,%s,r.id,%s,r.save_file_id,s.sha256,7,'fixture-later-cycle',%s,'progression',r.created_at"
                     " from public.pokemon_identity_revisions r join public.save_files s on s.id=r.save_file_id where r.id=%s",
                     (v["pid"], v["entities"][0], observation, v["day1"], current["id"]))
        _recovery_refused(conn, v)
        checks.append("recovery refuses a recorded death/cycle after the anchor")
    return checks


def validate(pg):
    """Synthetic regression checks on a local cluster with 090; always rolled back."""
    checks = _source_cases(pg) + _recovery_cases(pg)
    with connect(pg) as conn:
        try:
            for role in ("anon", "authenticated"):
                for signature in ("public.league_death_revision_source(uuid,uuid)",
                                  "public.league_death_recover_unchanged_source(uuid)"):
                    assert not value(conn, "select has_function_privilege(%s,%s,'execute')", (role, signature))
            assert value(conn, "select has_function_privilege('service_role',%s,'execute')",
                         ("public.league_death_recover_unchanged_source(uuid)",))
            checks.append("source/recovery helpers stay inaccessible to browser roles")
        finally:
            conn.rollback()
    return checks


def rehearsal_rows(pg):
    """Capture history and protected fingerprints on a loopback restored copy."""
    with connect(pg) as conn:
        try:
            histories = {row[0]["season_player_id"]: row[0] for row in conn.execute(
                "select to_jsonb(h) from public.league_death_history h order by season_player_id").fetchall()}
            active = [str(row[0]) for row in conn.execute("select p.id from public.season_players p join public.seasons s"
                      " on s.id=p.season_id where s.status in ('draft','active') and p.status='active'").fetchall()]
            return {"histories": histories, "active_players": active, "protected": _fingerprints(conn)}
        finally:
            conn.rollback()


def verify_rehearsal(pg, before):
    """Only guarded repairs of the four history fields may persist after 090."""
    problems, repaired = [], []
    with connect(pg) as conn:
        try:
            histories = {row[0]["season_player_id"]: row[0] for row in conn.execute(
                "select to_jsonb(h) from public.league_death_history h order by season_player_id").fetchall()}
            if set(histories) != set(before["histories"]):
                problems.append("history rows added or removed")
            if _fingerprints(conn) != before["protected"]:
                problems.append("protected source, ledger, counter, purchase or frozen-snapshot rows changed")
            for pid, old in before["histories"].items():
                if pid not in histories:
                    continue
                current = histories[pid]
                expected = old
                recovered = False
                if pid in before["active_players"] and old["blocking_reason"] == UNAVAILABLE:
                    with conn.transaction(force_rollback=True):
                        conn.execute("update public.league_death_history set blocking_reason=%s,last_identity_revision_id=%s,"
                                     "revision=%s,updated_at=%s where season_player_id=%s",
                                     (old["blocking_reason"], old["last_identity_revision_id"], old["revision"], old["updated_at"], pid))
                        recovered = _service(conn, f"select {RECOVER}(%s)", (pid,))
                        expected = _history(conn, pid)
                if recovered:
                    if {k: x for k, x in current.items() if k != "updated_at"} != {
                            k: x for k, x in expected.items() if k != "updated_at"}:
                        problems.append(f"guarded recovery result differs for {pid}")
                    if datetime.fromisoformat(current["updated_at"]) < datetime.fromisoformat(old["updated_at"]):
                        problems.append(f"recovery timestamp moved backwards for {pid}")
                    if {k: x for k, x in old.items() if k not in HISTORY_CHANGES} != {
                            k: x for k, x in current.items() if k not in HISTORY_CHANGES}:
                        problems.append(f"protected history columns changed for {pid}")
                    if current["revision"] != old["revision"] + 1 or current["blocking_reason"] is not None:
                        problems.append(f"recovery did not advance once and clear its own blocker for {pid}")
                    repaired.append(pid)
                elif current != old:
                    problems.append(f"ineligible history changed for {pid}")
            return {"repaired_histories": len(repaired), "repaired_players": repaired, "problems": problems}
        finally:
            conn.rollback()


def main():
    from tools.phase30_release_audit import MIGRATIONS, SupabaseLikePG

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, default=Path(os.environ["LOCALAPPDATA"]) / "PokeAppDev/pg17/pgsql/bin")
    parser.add_argument("--port", type=int, default=54890)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    pg = SupabaseLikePG(args.pg_bin, args.port)
    try:
        pg.start()
        for migration in MIGRATIONS:
            if int(migration.name[:3]) <= 89:
                pg.sql(migration.read_text(encoding="utf-8"))
        before_defect = reproduce(pg)
        _stage_migration_recovery(pg)
        before = rehearsal_rows(pg)
        migration = next(m for m in MIGRATIONS if m.name.startswith("090_"))
        pg.sql(migration.read_text(encoding="utf-8"))
        rehearsal = verify_rehearsal(pg, before)
        assert rehearsal["repaired_histories"] == 1 and not rehearsal["problems"], rehearsal
        report = {"result": "PASS", "defect_reproduced_on_089": before_defect,
                  "migration_recovery": rehearsal, "checks": validate(pg), "production_modified": False}
        if args.output:
            args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
    finally:
        pg.stop(remove=True)


if __name__ == "__main__":
    main()
