"""Phase 30: verified logical backup and the pending migration rehearsal.

``capture``  opens ONE read-only REPEATABLE READ transaction on production,
             exports its snapshot, runs pg_dump on that snapshot and, in the same
             transaction, records per-table count+hash and the catalog. The dump
             and the fingerprints therefore describe exactly the same instant.
             The connection comes from the Supabase CLI (``db dump --dry-run``:
             its short-lived platform login role); the password stays in memory.
``rehearse`` restores the dump into a disposable Supabase-shaped loopback
             cluster, proves the restore exact (rows and catalog), then applies
             pending migrations one by one as non-superuser ``postgres``, as the
             platform would, and proves rows, reads, privileges and the final
             schema.

Nothing is written to production. Backups go to an owner-only folder outside the
repository; the repository only receives the sanitized summary.

Run: python -m tools.phase30_backup_rehearsal capture|rehearse --pg-bin <dir> --dir <private dir>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import shutil
import subprocess
import threading
from datetime import UTC, datetime
from pathlib import Path

from tools.phase30_release_audit import (
    CATALOG,
    DEPLOYED,
    MIGRATIONS,
    PENDING,
    WINDOW,
    SupabaseLikePG,
    catalog_local,
    compare,
)
from tools.production_readonly import SUPABASE_REF

ROOT = Path(__file__).resolve().parents[1]
DUMPED_SCHEMAS = ["public", "auth", "storage", "v1_shadow", "supabase_migrations"]
# Live credentials of signed-in sessions: never copied. Restoring them would be
# wrong anyway; after a restore people sign in again.
EPHEMERAL = [
    "auth.sessions",
    "auth.refresh_tokens",
    "auth.mfa_amr_claims",
    "auth.mfa_challenges",
    "auth.one_time_tokens",
    "auth.flow_state",
]
TABLES = """select n.nspname||'.'||c.relname from pg_class c join pg_namespace n on n.oid=c.relnamespace
 where c.relkind in ('r','p') and n.nspname in ({schemas}) order by 1"""


def fingerprint_sql(table: str) -> str:
    quoted = ".".join(f'"{p}"' for p in table.split("."))
    return (
        f"select '{table}', count(*), coalesce(md5(string_agg(t::text, E'\\n' order by t::text)), '-') "
        f"from {quoted} t"
    )


def connection_env() -> dict[str, str]:
    """PG* variables for a short-lived platform login, kept in memory only."""
    result = subprocess.run(
        [shutil.which("npx.cmd"), "--yes", "supabase@2.122.0", "db", "dump",
         "--linked", "--project-ref", SUPABASE_REF, "--dry-run"],
        cwd=ROOT, capture_output=True, text=True, timeout=180, check=False,
    )  # fmt: skip
    if result.returncode:
        raise SystemExit("Supabase CLI could not prepare the read-only connection")
    env = {}
    for line in result.stdout.splitlines():
        if line.startswith("export PG"):
            parts = shlex.split(line)
            key, value = parts[1].split("=", 1)
            if key in ("PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE"):
                env[key] = value
    if not {"PGHOST", "PGUSER", "PGPASSWORD"} <= set(env):
        raise SystemExit("Supabase CLI returned no usable connection")
    return env


def capture(args) -> dict:
    import psycopg

    out = args.dir
    dump = out / f"pre-release-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.dump"
    assert not dump.exists(), "a retained backup is never overwritten"
    env = connection_env()
    connection = psycopg.connect(
        host=env["PGHOST"],
        port=int(env.get("PGPORT", "5432")),
        user=env["PGUSER"],
        password=env["PGPASSWORD"],
        dbname=env.get("PGDATABASE", "postgres"),
        sslmode="require",
        connect_timeout=20,
        options="-c default_transaction_read_only=on",
        autocommit=True,  # the explicit BEGIN below opens the only transaction
    )
    try:
        connection.execute("set role postgres")
        connection.execute("begin isolation level repeatable read read only")
        snapshot = connection.execute("select pg_export_snapshot()").fetchone()[0]
        child_env = {
            k: v
            for k, v in __import__("os").environ.items()
            if not k.upper().startswith(("PG", "SUPABASE"))
        }
        child_env.update(env, PGSSLMODE="require", PGCONNECT_TIMEOUT="20")
        command = [str(args.pg_bin / "pg_dump.exe"), "-Fc", "--role=postgres",
                   f"--snapshot={snapshot}", "--file", str(dump)]  # fmt: skip
        command += [f"--schema={s}" for s in DUMPED_SCHEMAS]
        command += [f"--exclude-table-data={t}" for t in EPHEMERAL]
        # The snapshot lives while this transaction is open: dump concurrently.
        outcome = {}
        worker = threading.Thread(
            target=lambda: outcome.update(
                result=subprocess.run(
                    command,
                    env=child_env,
                    capture_output=True,
                    timeout=600,
                    check=False,
                )
            )
        )
        worker.start()
        schemas = ",".join(f"'{s}'" for s in DUMPED_SCHEMAS)
        tables = [
            r[0] for r in connection.execute(TABLES.format(schemas=schemas)).fetchall()
        ]
        counted = [t for t in tables if t not in EPHEMERAL]
        rows = {}
        for table in counted:
            name, count, digest = connection.execute(fingerprint_sql(table)).fetchone()
            rows[name] = f"{count}:{digest}"
        production_catalog = {
            name: sorted(r[0] for r in connection.execute(sql).fetchall())
            for name, sql in CATALOG.items()
        }
        history = [
            r[0]
            for r in connection.execute(
                "select name from supabase_migrations.schema_migrations order by version"
            ).fetchall()
        ]
        worker.join()
        result = outcome["result"]
        if result.returncode:
            (out / "pg-dump-private-error.log").write_bytes(result.stderr)
            raise SystemExit("pg_dump failed; see the private error log")
        connection.execute("rollback")
    finally:
        connection.close()
    listing = subprocess.run(
        [str(args.pg_bin / "pg_restore.exe"), "--list", str(dump)],
        capture_output=True,
        check=True,
    ).stdout
    dump.with_suffix(".toc.txt").write_bytes(listing)
    digest = hashlib.sha256(dump.read_bytes()).hexdigest()
    manifest = {
        "captured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "archive": dump.name,
        "bytes": dump.stat().st_size,
        "sha256": digest,
        "schemas": DUMPED_SCHEMAS,
        "excluded_data": EPHEMERAL,
        "table_data_entries": listing.count(b"TABLE DATA"),
        "tables_fingerprinted": len(rows),
        "migration_history": history,
        "fingerprints": rows,
        "catalog": production_catalog,
    }
    dump.with_suffix(".manifest.json").write_text(
        json.dumps(manifest, indent=1), encoding="utf-8"
    )
    return {k: v for k, v in manifest.items() if k not in ("fingerprints", "catalog")}


ROUND_TRIP = [
    "owner-only ACL: explicit {owner}=<all>/{owner} after revokes equals the NULL default pg_restore leaves",
    "CHECK text: an IN list is stored as nested ORs; dump text re-parses flat. Compared without parentheses",
    "USAGE on schema public for PUBLIC is a built-in default pg_dump omits; the restore procedure re-grants it",
]


def equivalent(catalog: dict[str, list[str]]) -> dict[str, list[str]]:
    """Fold only the pg_dump round-trip representations listed in ROUND_TRIP."""

    def fold(line: str) -> str:
        line = re.sub(r" acl=(\w+)=arwdDxtm/\1$", " acl=-", line)
        line = re.sub(r" acl=(\w+)=UC/\1$", " acl=-", line)
        if line.startswith("con "):
            head, _, definition = line.partition(" CHECK ")
            if definition:
                line = head + " CHECK " + re.sub(r"[()\s]", "", definition)
        return line

    return {name: sorted(fold(x) for x in lines) for name, lines in catalog.items()}


def local_fingerprints(pg: SupabaseLikePG, tables: list[str]) -> dict[str, str]:
    result = {}
    for chunk in range(0, len(tables), 30):
        sql = " union all ".join(fingerprint_sql(t) for t in tables[chunk : chunk + 30])
        for line in pg.lines(sql, "supabase_admin"):
            name, count, digest = line.split("|")
            result[name] = f"{count}:{digest}"
    return result


def reads(pg: SupabaseLikePG) -> dict[str, str]:
    """API reads as service_role, each inside a rolled-back transaction."""
    seasons = pg.lines("select id from public.seasons order by id", "supabase_admin")
    trainers = pg.lines("select id from public.trainers order by id", "supabase_admin")
    views = pg.lines(
        "select n.nspname||'.'||c.relname from pg_class c join pg_namespace n on n.oid=c.relnamespace"
        " where n.nspname='public' and c.relkind='v' order by 1",
        "supabase_admin",
    )
    calls = {
        f"view {v}": f"select md5(coalesce(string_agg(t::text,E'\\n' order by t::text),'-'))||':'||count(*) from {v} t"
        for v in views
    }
    # The League read is compared in two parts: the official rows without the
    # live figures 069/070 add (always identical), and the live figures of the
    # active season (070: one total and the participant's dead box).
    # 075 adds explicit historical/NET facts and provisional matchday rows.
    # Their correctness is checked by actual-RPC 075 fixtures below; the
    # unchanged fields and every existing table fingerprint must still match.
    added = ("array['provisional_matchday_number','provisional_dead_count','provisional_points_reduction',"
             "'provisional_points','official_points','dead_box_number','normal_wins','total_penalties',"
             "'historical_deaths','historical_deaths_status','historical_deaths_source','points_provisional']")
    live = "array['total_points','dead_count','dead_count_source','dead_count_observed_at']"
    for s in seasons:
        calls[f"league_general_read {s}"] = (
            f"select md5((select jsonb_set(r-'scoring_contract'-'matchday_scores','{{rows}}',coalesce((select jsonb_agg(x-{added}-{live}"
            f" order by x->>'season_player_id') from jsonb_array_elements(r->'rows') x),'[]'::jsonb))"
            f" from (select public.league_general_read('{s}') r) q)::text)"
        )
        calls[f"league_live {s}"] = (
            f"select md5((select coalesce(jsonb_agg(jsonb_build_object('p',x->'season_player_id','t',"
            f"coalesce(x->'official_points',x->'total_points'),'d',x->'dead_count') order by x->>'season_player_id'),'[]')"
            f" from jsonb_array_elements(public.league_general_read('{s}')->'rows') x)::text)"
        )
        calls[f"initial_assignment_observations {s}"] = (
            f"select md5(public.initial_assignment_observations('{s}')::text)"
        )
        calls[f"api_resolve_current_matchday {s}"] = (
            f"select md5(public.api_resolve_current_matchday('{s}')::text)"
        )
        for t in trainers:
            calls[f"observed_progress_read {s} {t}"] = (
                f"select md5(public.observed_progress_read('{s}','{t}')::text)"
            )
    result = {}
    for label, sql in calls.items():
        run = pg.sql(
            f"begin; set local role service_role; {sql}; rollback;",
            "postgres",
            ok=False,
        )
        # A business refusal (e.g. no current matchday in a draft) is a result too.
        first = next(
            (x for x in run.err.splitlines() if x.startswith(("ERROR", "psql:"))),
            run.err,
        )
        result[label] = (
            run.out.strip() if not run.returncode else "ERROR " + first[:200]
        )
    return result


def privileges(pg: SupabaseLikePG) -> list[str]:
    """Every privilege anon/authenticated hold on public objects, as text."""
    return sorted(
        pg.lines(
            """select r.rolname||' '||p.privilege_type||' '||c.relname
            from pg_class c join pg_namespace n on n.oid=c.relnamespace
            cross join pg_roles r cross join (values ('SELECT'),('INSERT'),('UPDATE'),('DELETE')) p(privilege_type)
            where n.nspname='public' and c.relkind in ('r','v','m','p') and r.rolname in ('anon','authenticated')
            and has_table_privilege(r.oid,c.oid,p.privilege_type)
            union all
            select r.rolname||' EXECUTE '||f.oid::regprocedure::text from pg_proc f join pg_namespace n on n.oid=f.pronamespace
            cross join pg_roles r where n.nspname='public' and r.rolname in ('anon','authenticated')
            and has_function_privilege(r.oid,f.oid,'EXECUTE')""",
            "supabase_admin",
        )
    )


def rehearse(args) -> dict:
    dump = args.dump
    manifest = json.loads(
        dump.with_suffix(".manifest.json").read_text(encoding="utf-8")
    )
    assert hashlib.sha256(dump.read_bytes()).hexdigest() == manifest["sha256"], (
        "archive changed"
    )
    report = {"archive": dump.name, "archive_sha256": manifest["sha256"], "checks": []}
    pending_hashes = {m.name: hashlib.sha256(m.read_bytes()).hexdigest() for m in PENDING}

    def ok(condition, label, detail=None):
        report["checks"].append(
            {
                "check": label,
                "pass": bool(condition),
                **({"detail": detail} if detail else {}),
            }
        )
        print("PASS" if condition else "FAIL", label, flush=True)
        if not condition:
            if args.output:
                args.output.write_text(
                    json.dumps(report, indent=2, default=str), encoding="utf-8"
                )
            raise SystemExit(f"FAIL {label}")

    pg = SupabaseLikePG(args.pg_bin, args.port, args.dir)
    try:
        pg.start(storage_mock=False)
        # Roles are cluster-wide, outside the archive: the ones production's
        # grants name since 056, created as 056 creates them (no login here).
        pg.sql(
            "create role pokeapp_item_verifier nologin nosuperuser nocreatedb nocreaterole noinherit nobypassrls;",
            "supabase_admin",
        )
        # The archive recreates public with production's owner, ACL and defaults.
        pg.sql("drop schema public cascade;", "supabase_admin")
        restore = pg.run(
            "pg_restore",
            ["-h", "127.0.0.1", "-p", str(pg.port), "-U", "supabase_admin", "-d", pg.database,
             "--exit-on-error", str(dump)],
            ok=False,
        )  # fmt: skip
        ok(not restore.returncode, "backup restores into an isolated cluster with owners and grants",
           restore.stderr.decode("utf-8", "replace")[-1500:] if restore.returncode else None)  # fmt: skip
        pg.sql(
            "grant usage on schema public to public;", "supabase_admin"
        )  # ROUND_TRIP[2]
        tables = sorted(manifest["fingerprints"])
        restored = local_fingerprints(pg, tables)
        different = [
            t for t in tables if restored.get(t) != manifest["fingerprints"][t]
        ]
        ok(
            not different,
            f"restored rows identical to production: {len(tables)} tables (count + hash)",
            different,
        )
        catalog = catalog_local(pg)
        diff = compare(equivalent(manifest["catalog"]), equivalent(catalog))
        report["round_trip_equivalences"] = ROUND_TRIP
        drift = {
            k: v
            for k, v in diff.items()
            if v["only_production"] or v["only_repository"]
        }
        ok(
            not drift,
            "restored catalog identical to production (objects, definitions, owners, ACLs)",
            drift,
        )
        history = pg.lines(
            "select name from supabase_migrations.schema_migrations order by version",
            "supabase_admin",
        )
        ok(history == manifest["migration_history"] and not any(m.stem in history for m in PENDING),
           f"migration history restored: {WINDOW} not recorded")  # fmt: skip

        reads_before, privileges_before = reads(pg), privileges(pg)
        broken = {
            k: v
            for k, v in reads_before.items()
            if v.startswith("ERROR")
            and ("permission denied" in v or "does not exist" in v)
        }
        report["reads_refused_by_rule"] = {
            k: v for k, v in reads_before.items() if v.startswith("ERROR")
        }
        ok(
            not broken,
            f"{len(reads_before)} API reads run on the restored copy (no privilege or missing-object error)",
            broken,
        )
        public_tables = [
            t for t in tables if t.startswith(("public.", "v1_shadow.", "storage."))
        ]
        rows_before = local_fingerprints(pg, public_tables)
        # 078 adds columns to the outbox: its existing rows are compared
        # without them (they only receive their null/zero defaults).
        added_078 = ("public_paste_url", "public_paste_revision", "public_paste_attempt_revision",
                     "public_paste_attempts", "public_paste_error")
        outbox_sql = ("select count(*)||':'||coalesce(md5(string_agg((to_jsonb(t) - array["
                      + ",".join(f"'{c}'" for c in added_078)
                      + "])::text, E'\\n' order by t.id::text)), '-') from public.discord_announcements t")
        outbox_before = pg.lines(outbox_sql, "supabase_admin")
        # 086 re-ranks closed jornadas on purpose: every row of its tables is
        # hashed first so that exactly the expected rows may change.
        from tools import rehearsal_086

        before_086 = (rehearsal_086.row_hashes(pg)
                      if any(m.name[:3] in ("086", "087") for m in PENDING) else None)

        # 088 unshields revive-only Pokémon on purpose: those flag rows only.
        from tools import validate_phase088_revive_shield as rehearsal_088

        before_088 = (rehearsal_088.rehearsal_rows(pg)
                      if any(m.name[:3] == "088" for m in PENDING) else None)

        # 090 clears false source blockers only. Capture every history row so
        # the verifier can allow exactly the eligible rows and four fields;
        # deaths, evidence, certificates and ledgers remain byte-identical.
        before_090 = None
        if any(m.name[:3] == "090" for m in PENDING):
            from tools import validate_phase090_dead_history as rehearsal_090

            before_090 = rehearsal_090.rehearsal_rows(pg)

        before_091 = None
        if any(m.name[:3] == "091" for m in PENDING):
            from tools import validate_phase091_shop_identity as rehearsal_091

            before_091 = rehearsal_091.rows(pg)

        # 096 adds exactly one reward-only catalog row; every real participant's
        # badge-only egg list (older Launchers) must read identically afterwards.
        before_096 = None
        if any(m.name[:3] == "096" for m in PENDING):
            from tools import validate_accumulating_roulette_sql as rehearsal_096

            before_096 = rehearsal_096.restored_before(pg)

        # 097 restores service_role's EXECUTE on lifecycle_physical_counts:
        # record the real admin reads failing first, then require them to answer.
        before_097 = None
        if any(m.name[:3] == "097" for m in PENDING):
            from tools import validate_phase097_lifecycle_grant as rehearsal_097

            before_097 = rehearsal_097.restored_before(pg)

        # 098 moves confirmed death histories to their confirmed save: record the
        # footprint, every participant's totals and League rows first.
        before_098 = None
        if any(m.name[:3] == "098" for m in PENDING):
            from tools import validate_phase098_death_checkpoint as rehearsal_098

            before_098 = rehearsal_098.restored_before(pg)

        report["applied"] = {}
        # Production's supautils.policy_grants lets postgres manage policies on
        # storage.objects (read from pg_settings). Vanilla PostgreSQL has no
        # supautils: emulate exactly that, only while the migration with a
        # storage policy runs, then take it back.
        storage_policy = "create policy item_artifacts_no_browser on storage.objects"
        report["supautils_emulation"] = (
            "postgres temporarily member of supabase_storage_admin while 056 runs"
        )
        for migration in PENDING:
            migration_bytes = migration.read_bytes()
            ok(hashlib.sha256(migration_bytes).hexdigest() == pending_hashes[migration.name],
               f"{migration.name} still matches the bytes frozen at rehearsal start")
            text = migration_bytes.decode("utf-8")
            emulate = storage_policy in text
            if emulate:
                pg.sql("grant supabase_storage_admin to postgres;", "supabase_admin")
            run = pg.sql(text, "postgres", ok=False)
            if emulate:
                pg.sql("revoke supabase_storage_admin from postgres;", "supabase_admin")
            report["applied"][migration.name] = (
                "applied" if not run.returncode else run.err[-600:]
            )
            ok(
                not run.returncode,
                f"{migration.name} applies once as non-superuser postgres",
            )
            pg.sql(
                "insert into supabase_migrations.schema_migrations(version,name,statements) "
                f"values ('{datetime.now(UTC):%Y%m%d%H%M%S}{migration.name[:3]}','{migration.stem}','{{}}');",
                "supabase_admin",
            )
            if migration.name.startswith("072_"):
                from tools.validate_phase070_pg import validate as validate_070
                from tools.validate_phase072_delivery import validate as validate_072

                report["phase070"] = validate_070(pg)
                report["phase072"] = validate_072(pg)
            if migration.name.startswith("073_"):
                from tools.validate_phase073_league import validate as validate_073

                report["phase073"] = validate_073(pg)
            if migration.name.startswith("074_"):
                from tools.validate_phase074_training import validate as validate_074

                report["phase074"] = validate_074(pg)
            if migration.name.startswith("075_"):
                from tools.validate_phase075_deaths import validate as validate_deaths
                from tools.validate_phase075_league import validate as validate_league, validate_two_divisions, validate_legacy
                from tools.validate_phase075_guards import validate as validate_guards

                report["phase075_deaths"] = validate_deaths(pg)
                report["phase075_league"] = validate_league(pg)
                report["phase075_divisions"] = validate_two_divisions(pg)
                report["phase075_legacy"] = validate_legacy(pg)
                report["phase075_guards"] = validate_guards(pg)
            if migration.name.startswith("076_"):
                from tools.validate_phase076_championship import validate as validate_title
                from tools.validate_phase075_league import validate as validate_league, validate_legacy
                from tools.validate_phase075_guards import validate as validate_guards

                report["phase076_championship"] = validate_title(pg)
                report["phase075_unchanged_scoring"] = validate_league(pg)
                report["phase075_legacy"] = validate_legacy(pg)
                report["phase075_unchanged_guards"] = validate_guards(pg)
            if migration.name.startswith("077_"):
                from tools.validate_false_death_corrections import validate as validate_corrections

                report["phase077_false_death_corrections"] = validate_corrections(pg)
            if migration.name.startswith("078_"):
                from tools.validate_phase078_public_pastes import validate as validate_pastes

                report["phase078_public_pastes"] = validate_pastes(pg)
            if migration.name.startswith("079_"):
                from tools.validate_phase079_all_vs_all import validate as validate_all_vs_all
                from tools.validate_phase079_all_vs_all import validate_restored
                from tools.validate_player_matchdays import validate as validate_player_days

                report["phase079_all_vs_all"] = validate_all_vs_all(pg)
                report["phase079_player_matchdays"] = validate_player_days(pg)
                # The restored season itself, in a rolled-back transaction.
                report["phase079_restored_season"] = validate_restored(pg)
            if migration.name.startswith("080_"):
                from tools.validate_phase080_enrollment import validate as validate_enrollment, validate_boundaries
                from tools.validate_phase079_all_vs_all import validate as validate_all_vs_all
                from tools.validate_player_matchdays import validate as validate_player_days

                report["phase080_enrollment"] = validate_enrollment(pg)
                report["phase080_boundaries"] = validate_boundaries(pg)
                report["phase080_existing_all_vs_all"] = validate_all_vs_all(pg)
                report["phase080_existing_player_matchdays"] = validate_player_days(pg)
            if migration.name.startswith("081_"):
                from tools.validate_phase081_observed_points import validate as validate_observed_points

                report["phase081_observed_points"] = validate_observed_points(pg)
            if migration.name.startswith("082_"):
                from tools.validate_phase082_wipe_deaths import validate as validate_wipe_deaths

                report["phase082_wipe_deaths"] = validate_wipe_deaths(pg)
            if migration.name.startswith("083_"):
                from tools.validate_phase083_team_lock_announcements import validate as validate_announcements
                from tools.validate_phase082_wipe_deaths import validate as validate_wipe_deaths

                report["phase083_team_lock_announcements"] = validate_announcements(pg)
                report["phase083_wipe_deaths_unchanged"] = validate_wipe_deaths(pg)
            if migration.name.startswith("084_"):
                from tools.validate_phase084_save_audit import validate as validate_save_audit

                report["phase084_save_audit"] = validate_save_audit(pg)
            if migration.name.startswith("086_"):
                from tools.validate_phase086_h2h_tiebreak import validate as validate_h2h

                report["phase086_h2h"] = validate_h2h(pg)
            if migration.name.startswith("087_"):
                from tools.validate_phase086_h2h_tiebreak import validate_087

                report["phase087_voucher"] = validate_087(pg)
            if migration.name.startswith("089_"):
                from tools.validate_phase089_matchday_reset import validate as validate_reset
                from tools.validate_phase089_matchday_reset import validate_restored as validate_reset_restored

                report["phase089_matchday_reset"] = validate_reset(pg)
                # The restored current matchday itself, reset and reopened, rolled back.
                report["phase089_restored_matchday"] = validate_reset_restored(pg)
                ok(not report["phase089_restored_matchday"].startswith("FAIL"),
                   "089 resets and reopens the restored current matchday (rolled back)")
            if migration.name.startswith("090_"):
                report["phase090_dead_history_source_scope"] = rehearsal_090.validate(pg)
            if migration.name.startswith("092_"):
                from tools.validate_phase092_item_corrections import validate as validate_corrections_092

                report["phase092_item_corrections"] = validate_corrections_092(pg)
                ok(report["phase092_item_corrections"]["status"] == "PASS",
                   "092 owner isolation, eligible queue, bound CAS/recovery and browser denial (rolled back)")
            if migration.name.startswith("093_"):
                from tools.validate_phase093_match_replays import validate as validate_replays_093

                report["phase093_match_replays"] = validate_replays_093(pg)
                ok(report["phase093_match_replays"]["status"] == "PASS",
                   "093 replay permissions, revision recovery and season-only retention (rolled back)")
            if migration.name.startswith("094_"):
                from tools.validate_badge_eggs_sql import validate_rehearsal as validate_eggs_094

                report["phase094_badge_eggs"] = validate_eggs_094(pg)
                ok(report["phase094_badge_eggs"]["status"] == "PASS",
                   "094 immutable claims, atomic provenance and natural hatch identity (rolled back)")
            if migration.name.startswith("095_"):
                from tools.validate_badge_egg_team_lock_sql import validate_rehearsal as validate_eggs_095

                report["phase095_badge_egg_team_lock"] = validate_eggs_095(pg)
                ok(report["phase095_badge_egg_team_lock"]["status"] == "PASS",
                   "095 delivers with a frozen team, preserves that team and all physical write guards")
            if migration.name.startswith("096_"):
                report["phase096_roulette"] = rehearsal_096.validate_rehearsal(pg)
                ok(report["phase096_roulette"]["status"] == "PASS",
                   "096 accumulating credits, immutable draws, every reward path and duplicate-free closing bonuses")
                report["phase096_restored"] = rehearsal_096.restored_verify(pg, before_096)
                ok(not report["phase096_restored"]["problems"],
                   "096 on the real copy: identical older-Launcher egg lists, only «Vale Bayas» added, "
                   "every participant can read and spin (rolled back)", report["phase096_restored"]["problems"])
            if migration.name.startswith("097_"):
                report["phase097_lifecycle_grant"] = rehearsal_097.restored_verify(pg, before_097)
                ok(report["phase097_lifecycle_grant"]["status"] == "PASS",
                   "097 on the real copy: season setup and cancellation preview answer as service_role; "
                   "browsers and the private predecessor keep their ACL (rolled back)",
                   report["phase097_lifecycle_grant"]["problems"])
            if migration.name.startswith("099_"):
                from tools.validate_phase099_roulette_feed import restored_verify as validate_feed_099

                report["phase099_roulette_feed"] = validate_feed_099(pg)
                ok(report["phase099_roulette_feed"]["status"] == "PASS",
                   "099 on the real copy: every season's feed equals its draws, newest first, for each participant; "
                   "outsiders, disabled trainers and browsers are refused; nothing written",
                   report["phase099_roulette_feed"]["problems"])
            if migration.name.startswith("098_"):
                report["phase098_death_checkpoint"] = rehearsal_098.restored_verify(pg, before_098)
                ok(report["phase098_death_checkpoint"]["status"] == "PASS",
                   "098 on the real copy: confirmed histories are known and stay known after tracking; one "
                   "confirmation of a source-error blocker suffices; a refusal leaves no trace (rolled back)",
                   report["phase098_death_checkpoint"]["problems"])
        if before_086 is not None:
            # After the whole window: only the expected rows of 086/087 changed.
            rerank = rehearsal_086.verify(pg, before_086)
            report["phase086_rerank"] = rerank
            ok(not rerank["problems"],
               "086/087 change only re-ranked jornadas, their prizes, announcements and retired vouchers",
               rerank["problems"])

        if before_088 is not None:
            unshield = rehearsal_088.verify_rehearsal(pg, before_088)
            report["phase088_revive_shield"] = unshield
            ok(not unshield["problems"],
               "088 only turns revive-only BLINDADO flags off", unshield["problems"])

        if before_090 is not None:
            repaired = rehearsal_090.verify_rehearsal(pg, before_090)
            report["phase090_dead_history_repair"] = repaired
            ok(not repaired["problems"],
               "090 changes only four source-state fields of exactly the eligible histories",
               repaired["problems"])

        if before_091 is not None:
            catalog_fix = rehearsal_091.verify(before_091, rehearsal_091.rows(pg))
            report["phase091_shop_identity"] = catalog_fix
            ok(not catalog_fix["problems"],
               "091 changes only image, effect and timestamp of exactly Lupa, Ziuela and Atania",
               catalog_fix["problems"])

        rows_after = local_fingerprints(pg, public_tables)
        reranked = bool(report.get("phase086_rerank", {}).get("reranked"))
        retired = bool(report.get("phase086_rerank", {}).get("retired_vouchers"))
        expected_086 = set(rehearsal_086.TABLES) if reranked else set()
        if retired:
            expected_086.add("public.purchases")
        if report.get("phase088_revive_shield", {}).get("unshielded_revived"):
            expected_086.add("public.pokemon_entity_flags")
        if report.get("phase090_dead_history_repair", {}).get("repaired_histories"):
            # The exact row/column verifier above must pass before allowing
            # this table's whole-row fingerprint to differ.
            expected_086.add("public.league_death_history")
        if before_091 is not None:
            expected_086.add("public.shop_items")
        if before_096 is not None and not report.get("phase096_restored", {}).get("problems", ["missing"]):
            # Verified above: one new reward-only row, every existing row identical.
            expected_086.add("public.shop_items")
        checkpoint_098 = report.get("phase098_death_checkpoint", {})
        if before_098 is not None and checkpoint_098.get("status") == "PASS" and checkpoint_098.get("footprint"):
            # Verified above row by row: only the footprint histories, only checkpoint/revision/updated_at.
            expected_086.add("public.league_death_history")
        if reranked:
            # New «Jornada corregida» rows are verified above; old rows must not move.
            outbox_sql += (" where t.id::text not in (select x.id::text from public.discord_announcements x"
                           " where x.kind='matchday_corrected' and x.event_key in (select 'matchday:'||r.matchday_id||':'||r.revision"
                           " from public.matchday_snapshot_revisions r where r.snapshot->'correction'->>'kind'='h2h_tiebreak_rule'))")
        # 072 adds the private item_deliveries table, its commands and the
        # purchase_refund ledger type: no existing row and no read changes.
        outbox_after = pg.lines(outbox_sql, "supabase_admin")
        ok(outbox_before == outbox_after,
           "discord_announcements rows identical apart from the new 078 columns", [outbox_before, outbox_after])
        changed = [t for t in public_tables if rows_before[t] != rows_after[t]
                   and t != "public.discord_announcements" and t not in expected_086]
        ok(
            not changed,
            f"{len(public_tables)} tables: rows outside verified intentional changes stay byte-identical",
            changed,
        )
        reads_after = reads(pg)
        # Only views over the re-ranked rows may read differently after 086.
        allowed_reads = rehearsal_086.dependent_views(pg) if reranked or retired else set()
        if before_091 is not None or before_096 is not None:
            from tools import validate_phase091_shop_identity as catalog_views

            allowed_reads |= catalog_views.dependent_views(pg)
        if before_098 is not None and checkpoint_098.get("status") == "PASS" and checkpoint_098.get("footprint"):
            # Verified above: League rows changed only for the footprint participants.
            footprint_seasons = pg.lines(
                "select distinct season_id from public.season_players where id = any(array["
                + ",".join(f"'{pid}'::uuid" for pid in checkpoint_098["footprint"]) + "])",
                "supabase_admin",
            )
            allowed_reads |= {f"{read} {sid}" for sid in footprint_seasons
                              for read in ("league_general_read", "league_live")}
        report["phase086_changed_reads"] = sorted(
            k for k in reads_before if reads_before[k] != reads_after.get(k) and k in allowed_reads)
        unexplained = {
            k: [reads_before[k], reads_after.get(k)]
            for k in reads_before
            if reads_before[k] != reads_after.get(k) and k not in allowed_reads
        }
        ok(
            not unexplained,
            f"{len(reads_before)} API reads return identical results after {WINDOW}",
            unexplained,
        )
        privileges_after = privileges(pg)
        lost = sorted(set(privileges_before) - set(privileges_after))
        gained = sorted(set(privileges_after) - set(privileges_before))
        ok(not lost, "no browser privilege removed from existing objects", lost)
        ok(
            not gained,
            "no new privilege for anon/authenticated (tables, views or functions)",
            gained,
        )
        new_tables = pg.lines(
            """select c.relname||' rls='||c.relrowsecurity||' force='||c.relforcerowsecurity
            from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='r'
            and c.relname in ('item_use_authorizations','item_use_verifications','item_use_artifacts','item_use_transfers',
            'item_use_transfer_legs','transfer_provenance','transfer_commit_permits','admin_incident_commands','discord_announcements',
            'item_deliveries','item_delivery_corrections','match_replays',
            'badge_egg_rewards','badge_egg_operations','badge_egg_provenance') order by 1""",
            "supabase_admin",
        )
        expected_private = 15 if any(m.name.startswith("094_") for m in MIGRATIONS) else 12
        ok(len(new_tables) == expected_private and all(t.endswith("rls=true force=true") for t in new_tables),
           f"{expected_private} private operational tables exist and force RLS", new_tables)  # fmt: skip
        verifier = pg.lines(
            "select rolcanlogin::text||rolsuper::text||rolbypassrls::text from pg_roles where rolname='pokeapp_item_verifier'",
            "supabase_admin",
        )
        ok(
            verifier == ["falsefalsefalse"],
            "verifier role created without login, superuser or RLS bypass",
        )
        ok(local_fingerprints(pg, public_tables) == rows_after, "focused fixtures rolled back exactly")
        upgraded = catalog_local(pg)
    finally:
        pg.stop(remove=True)

    fresh = SupabaseLikePG(args.pg_bin, args.port + 1, args.dir)
    try:
        fresh.start(storage_mock=True)
        for migration in MIGRATIONS:
            fresh.sql(migration.read_text(encoding="utf-8"))
        bootstrap = catalog_local(fresh)
    finally:
        fresh.stop(remove=True)
    diff = compare(equivalent(upgraded), equivalent(bootstrap))
    drift = {
        k: v for k, v in diff.items() if v["only_production"] or v["only_repository"]
    }
    # Storage policies come from the real storage schema on one side and the
    # policy-only mock on the other; compare our policies, not the platform's.
    ok(
        not drift,
        f"upgraded copy equals a fresh 001-{MIGRATIONS[-1].name[:3]} build (Supabase-shaped)",
        drift,
    )
    ok(pending_hashes == {m.name: hashlib.sha256(m.read_bytes()).hexdigest() for m in PENDING},
       "pending migration bytes unchanged throughout the rehearsal")
    report["result"] = "PASS"
    report["deployed_before"] = len(DEPLOYED)
    report["pending"] = [m.name for m in PENDING]
    report["pending_sha256"] = pending_hashes
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["capture", "rehearse"])
    parser.add_argument("--pg-bin", type=Path, required=True)
    parser.add_argument(
        "--dir", type=Path, required=True, help="owner-only private folder"
    )
    parser.add_argument("--dump", type=Path)
    parser.add_argument("--port", type=int, default=55540)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = capture(args) if args.command == "capture" else rehearse(args)
    text = json.dumps(report, indent=2, default=str)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text[:3000])


if __name__ == "__main__":
    main()
