"""Apply the pending, rehearsed production migrations once each, in order.

THIS WRITES TO PRODUCTION. Run it only inside the release window the owner has
authorized explicitly, after a fresh verified backup (tools.phase30_backup_rehearsal
capture + rehearse on that same archive).

``--dry-run`` (the default) is read-only: it runs every pre-flight check and
prints the plan. ``--apply`` additionally requires ``--owner-authorized`` and
the rehearsed backup manifest, and then, for each file:

1. re-reads the migration history and refuses if this name is already there;
2. writes an intent file (name + SHA-256) to the private folder, refusing if an
   earlier intent exists without a result (an unknown outcome is reconciled by
   hand, never retried blindly);
3. applies the file through the Management API migrations endpoint, the same
   path 050-053 used (each file is its own transaction);
4. requires exactly one new history record, writes the result file, and stops
   at the first error.

Rollback is fix-forward. Restoring the backup is only for data loss.
Run: python -m tools.phase30_apply_migrations --dir <private dir> [--apply --owner-authorized --backup <manifest>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tools.phase30_release_audit import DEPLOYED, PENDING
from tools.production_readonly import SUPABASE_REF, _supabase, query, supabase_get

EXPECTED_SHA256 = {
    '099_roulette_league_feed.sql': 'f65e02dcef28e5884b752f973efa26508bd140a3d84abe26a8339820d2b6b898',
    '098_death_history_confirmed_checkpoint.sql': 'a17e8244a9ed2440f7f6c952a246d767a3e734cc78f95d6f17c091e2d24e7522',
    '097_lifecycle_counts_backend_grant.sql': '0f8475182248e87b866dc38f65cb68602722b897c853ee7cf09c5a7ec74735f2',
    '096_accumulating_roulette.sql': 'c08d6f4062d23302d4b96532762a6f357ef212071af80cfd550cd3094e4c0951',
    '095_badge_egg_team_lock.sql': '4d8f4c1a3a03fa14ea76433a9f03a76785a4bd1348648e3951643b0c13a2f425',
    '094_badge_egg_rewards.sql': '0776fe0fde23d274ee59872988670019e13cb59d9f8ba7fd47e11633042d7b06',
    '093_match_replays.sql': 'aa9bf536648e650016adc40ff240c64e9537b0614cd0b52de09608679273357c',
    '092_item_delivery_corrections.sql': 'dab8d8d6313ed0f69232a08406b8ecd13aec31a7d041551b494ebf3d57007f94',
    '091_shop_item_identity.sql': '4739419960d6d42be8e32534121de9cddbb8adf3905dd73918024aa58c7ca7c9',
    '090_dead_history_source_scope.sql': '0d8145dd21d84597176393d4deabed970ca24daa21d888655c664e781196f7fe',
    '089_matchday_reset_opening.sql': '8794af0325c9877ac7a99f60f07664276e8070603e94b03034b2abba3d3c2de9',
    '088_revive_does_not_shield.sql': '0a2b371c903d1761e7b79b1206209fc48193978a1b3162e992f56b23efdeecd7',
    '087_retire_robbery_shield_voucher.sql': 'ed9eded5d9a760dd1bc9a3d74ba5a5e8d5968633bab3f27bd5930e7e2e853867',
    '086_matchday_head_to_head.sql': '992e7ee2409f914074c670722dc2ee5f48208193584c111039c925dd63f44924',
    '085_robbery_revive_activation.sql': '5ac48808b01984f457b58f48bf082e35581a86b77ae9e218a9b57a2c9a242ff6',
    '084_save_audit_notices.sql': '0fc5359ce80ee0d0c590a9b94eadd540925f418b0827dc235e1a373bf87ef23c',
    '083_team_lock_confirmation_announcements.sql': '3ef757446a4c0f0f2e9b6bdb0439122c264b810ece9ece8e8ef7ce6ec3bed74c',
    '082_wipe_revival_deaths.sql': 'b4b4ecfbb0afd25ece14a9356e3992b0fa0119d34179f1182b48c284672dfc47',
    '081_automatic_observed_points.sql': '06f9c9911a3c375d67f793e5189ef7d3dc772bc01dd8cb348e9bcad3fba0d7c0',
    '080_mid_season_enrollment.sql': '297b48f306242b00ae8fd361e8bbdcd11bdc3fe0ff3e5dfb93b87c936caae5b5',
    '079_all_vs_all_first_matchday.sql': 'ce57e6b75906f6418b9b1181b20087f90a6dfcf6f266349943b658b72e70d145',
    '078_team_lock_public_pastes.sql': '1dc36e4ffd0196796a3045c125abb689a71ee1763bf80c76d3cf56d30227f2d9',
    '077_false_death_event_corrections.sql': 'b906bd0658b8ff38cba201e07ca5d9bd35fe87b72b3ba1dbf4a40236dda8e168',
    '076_final_championship_tiebreak.sql': 'b153e3a44c34929ec9910cce6862e1c0a1626ccecd48dbcde29d615af6f112fb',
    '075_league_net_death_history.sql': 'ea43eb035a1ea1e082ca342db2988960b59ce1c5056bf3f56ae35d9ba432d167',
    '074_virtual_training.sql': '2398c53bfcbded60a90da4ffe6e91c39b83d403ff5b69d2f94e8ab5079dc606b',
    '073_single_day_league_rules.sql': 'c43b1b91914f5e4dde43a20bf427d185407b7c0b35945df1328b8d04ee798432',
    '072_shop_item_delivery.sql': '7535336d24f976dd1a71cceaf46ea3dee4d28fd732abafa91dbb592be02613ee',
    '071_preseason_shop.sql': '82dfc27bc6a4dbed245f8e79a4c514eed7457a9cc65d691c771badc7280ad621',
    '070_dead_box_and_live_league.sql': '826ccd09a6828717e4f1a8b99643651e782e1971cd38d66d6a5707b1b7e89d3b',
    '069_real_test_corrections.sql': 'c5ddb335ce4683f35c8b83911a86762520122d46f144c6eafe93315579754803',
    '068_precompetition_readiness.sql': 'e582c4a973581003b194eb157370521b37f6a002189491f564b7710d7afcad69',
    '067_discord_announcements.sql': '63300555a3b927765a5984ceb7353d2229656b8a529f306e8704ca20a0a462e2',
    "054_item_use_authorizations.sql": "f6e4c775bee8f79f4f8c487b266eef318d611c3f5810eeb7c14249c7aa1f11c9",
    "055_native_identity_evidence_scope.sql": "f1fae278caa2832619713d74b6da03055ede5870ca7b902c85d34427b9e3fc83",
    "056_item_use_verifier_transport.sql": "7b5d9619562e09828dee3313fe514eb99a8ffb71eab3457a4d4b2514fe965e38",
    "057_two_save_transfer_reservations.sql": "ae1061aeae62ce8250877d2dd036e21fa22a4fb461d2892379536658eaa92066",
    "058_transfer_provenance_finalization.sql": "82ae34ee566e02d18c4a0d498a6e51a63dae438e48dbd31c834626a90f576037",
    "059_transfer_integration_reads.sql": "7ad33a22672e226ad03436c9c577512d705d472eb82f67e4b75bc09bffdcaa05",
    "060_transfer_party_origin.sql": "624a59d67e77720bfb862e8efda19f6cbabc530e2169485268206b06160441c4",
    "061_transfer_authoritative_adjudication.sql": "332ff8a2e54e102d744405fcf3b76ff2c5097596eb2dd484e4ebd9fe7bef4482",
    "062_admin_incident_center.sql": "7abd350f7d99247bc82912fce2c53bc636a1745571265332dbd767fce41497ad",
    "063_single_league_structure.sql": "621e43f2c44cc4b232f4a40c787ae84c4a36ad63ab2279778967cffc33576e1c",
    "064_admin_robbery_cancellation.sql": "80407837fce1d205b90757c19e4148419d3fab52e24de6d47952c43afad21b2e",
    "065_personal_saves.sql": "11b02406d1b8eabd688d51bb8c51886cc462c3c5115cdb9b1e685b7b0e417ec9",
    "066_personal_saves_least_privilege.sql": "23529af177f86c7541326e76ee2bbd1b48fbcff8f275f504f970a5ff0a0c81d0",
}
BACKUP_MAX_AGE = timedelta(hours=2)


def history() -> list[str]:
    return [
        r["name"]
        for r in query(
            "select name from supabase_migrations.schema_migrations order by version"
        )
    ]


def preflight(args) -> dict:
    """Read-only: what production looks like and whether the window may open."""
    problems = []
    files = {m.name: hashlib.sha256(m.read_bytes()).hexdigest() for m in PENDING}
    if any(EXPECTED_SHA256.get(name) != digest for name, digest in files.items()):
        problems.append("pending files differ from the rehearsed bytes")
    project = supabase_get("")
    if project["status"] != "ACTIVE_HEALTHY":
        problems.append("project not ACTIVE_HEALTHY")
    names = history()
    # 001-009 were applied before the history table existed.
    missing = sorted(
        m.stem for m in DEPLOYED if int(m.name[:3]) >= 10 and m.stem not in names
    )
    applied = sorted(m.stem for m in PENDING if m.stem in names)
    if missing:
        problems.append(f"history lacks {missing}")
    # A pending purchase is owned, unused inventory, not an in-flight payment.
    # Preserve it (including purchases in discarded seasons); never force a
    # refund to clear a release gate. Block actual competitive/write operations.
    busy = query(
        """select (select count(*) from public.seasons where status='active') as active_seasons,
        (select count(*) from public.matchdays where status='open') as open_matchdays,
        (select count(*) from public.purchases where status='pending') as pending_purchases,
        (select count(*) from public.item_use_authorizations a where a.status<>'APPLIED_VERIFIED'
          and not exists(select 1 from public.item_use_transfers x where x.authorization_id=a.id
            and (x.terminal='CANCELLED' or x.adjudicated_at is not null))) as open_physical_authorizations,
        (select count(*) from public.item_use_transfer_legs where not released) as unsettled_transfer_legs"""
    )[0]
    has_deliveries = query("select to_regclass('public.item_deliveries') is not null as present")[0]["present"]
    busy["reserved_deliveries"] = (
        query("select count(*) as n from public.item_deliveries where status='RESERVED'")[0]["n"]
        if has_deliveries else 0
    )
    busy_message = "an open matchday or reserved delivery: wait for it to finish"
    if busy["reserved_deliveries"]:
        problems.append(busy_message)
    open_days = []
    if busy["open_matchdays"]:
        open_days = query(
            "select id::text as id, opened_at::text as opened_at from public.matchdays where status='open' order by 1"
        )
    in_flight = []
    if busy["open_physical_authorizations"] or busy["unsettled_transfer_legs"]:
        in_flight = query(
            """select a.id::text as id, a.created_at::text as created_at from public.item_use_authorizations a
            where a.id in (select authorization_id from public.item_use_transfer_legs where not released)
              or (a.status<>'APPLIED_VERIFIED' and not exists(select 1 from public.item_use_transfers x
                where x.authorization_id=a.id and (x.terminal='CANCELLED' or x.adjudicated_at is not null)))
            order by 1"""
        )
    backup = None
    manifest = None
    if args.backup:
        manifest = json.loads(Path(args.backup).read_text(encoding="utf-8"))
        rehearsal = json.loads(
            (Path(args.backup).parent / "rehearsal.json").read_text(encoding="utf-8")
        )
        age = datetime.now(UTC) - datetime.fromisoformat(manifest["captured_at"])
        backup = {
            "archive": manifest["archive"],
            "sha256": manifest["sha256"],
            "age_minutes": int(age.total_seconds() // 60),
        }
        if age > BACKUP_MAX_AGE:
            problems.append("backup older than 2 hours: capture and rehearse again")
        if (
            rehearsal.get("archive") != manifest["archive"]
            or rehearsal.get("result") != "PASS"
            or rehearsal.get("archive_sha256") != manifest["sha256"]
        ):
            problems.append("the rehearsal did not pass on this same archive")
        archive = Path(args.backup).parent / manifest["archive"]
        if not archive.exists() or hashlib.sha256(archive.read_bytes()).hexdigest() != manifest["sha256"]:
            problems.append("backup archive is missing or changed")
        if rehearsal.get("pending_sha256") != files:
            problems.append("pending migration bytes differ from this rehearsal")
        if any(m.name.startswith("090_") for m in PENDING):
            repaired = rehearsal.get("phase090_dead_history_repair")
            if not isinstance(repaired, dict) or repaired.get("problems") != []:
                problems.append("090 exact death-history repair verification did not pass")
            if not rehearsal.get("phase090_dead_history_source_scope"):
                problems.append("090 focused death-history regression checks did not run")
        if any(m.name.startswith("091_") for m in PENDING):
            catalog_fix = rehearsal.get("phase091_shop_identity")
            if not isinstance(catalog_fix, dict) or catalog_fix.get("problems") != []:
                problems.append("091 exact catalog-only verification did not pass")
        if any(m.name.startswith("092_") for m in PENDING):
            corrections = rehearsal.get("phase092_item_corrections")
            if not isinstance(corrections, dict) or corrections.get("status") != "PASS":
                problems.append("092 focused item-correction RPC verification did not pass")
        if any(m.name.startswith("093_") for m in PENDING):
            replays = rehearsal.get("phase093_match_replays")
            if not isinstance(replays, dict) or replays.get("status") != "PASS":
                problems.append("093 focused replay permissions/retention verification did not pass")
        if any(m.name.startswith("094_") for m in PENDING):
            eggs = rehearsal.get("phase094_badge_eggs")
            if not isinstance(eggs, dict) or eggs.get("status") != "PASS":
                problems.append("094 focused badge egg claim/provenance verification did not pass")
        if any(m.name.startswith("095_") for m in PENDING):
            eggs = rehearsal.get("phase095_badge_egg_team_lock")
            if not isinstance(eggs, dict) or eggs.get("status") != "PASS":
                problems.append("095 frozen-team and physical-operation verification did not pass")
        if any(m.name.startswith("096_") for m in PENDING):
            roulette = rehearsal.get("phase096_roulette")
            if not isinstance(roulette, dict) or roulette.get("status") != "PASS":
                problems.append("096 credits, draw, reward paths and closing bonus verification did not pass")
            restored = rehearsal.get("phase096_restored")
            if not isinstance(restored, dict) or restored.get("problems") != []:
                problems.append("096 real-copy verification (older Launcher egg lists, catalogue, spins) did not pass")
        if any(m.name.startswith("097_") for m in PENDING):
            grant = rehearsal.get("phase097_lifecycle_grant")
            if not isinstance(grant, dict) or grant.get("status") != "PASS":
                problems.append("097 real-copy verification (season setup and cancellation preview as service_role) did not pass")
        if any(m.name.startswith("098_") for m in PENDING):
            checkpoint = rehearsal.get("phase098_death_checkpoint")
            if not isinstance(checkpoint, dict) or checkpoint.get("status") != "PASS":
                problems.append("098 real-copy verification (confirmed death histories, one-confirmation path) did not pass")
        if any(m.name.startswith("099_") for m in PENDING):
            feed = rehearsal.get("phase099_roulette_feed")
            if not isinstance(feed, dict) or feed.get("status") != "PASS":
                problems.append("099 real-copy verification (League roulette feed, refusals, ACL) did not pass")
        for migration in PENDING:
            committed = subprocess.run(
                ["git", "show", f"HEAD:supabase/v2/migrations/{migration.name}"],
                capture_output=True, check=False,
            )
            if committed.returncode or committed.stdout != migration.read_bytes():
                problems.append(f"{migration.name} is not the committed source")
    elif args.apply:
        problems.append("no rehearsed backup manifest given")
    if in_flight:
        # An operation named explicitly that already existed in the rehearsed
        # backup was part of the proven state; anything else still blocks.
        named = set(getattr(args, "in_flight_ok", None) or [])
        captured = datetime.fromisoformat(manifest["captured_at"]) if manifest else None
        accepted = [
            op for op in in_flight
            if op["id"] in named and captured is not None
            and datetime.fromisoformat(op["created_at"]) < captured
        ]
        busy["accepted_in_flight"] = [op["id"] for op in accepted]
        if len(accepted) != len(in_flight):
            problems.append("an unsettled physical operation: wait for its journal to settle")
    if open_days:
        # 089 («Cancelar jornada») exists to undo a matchday opened by mistake,
        # so it may ship while that matchday is open: only a matchday named
        # explicitly that was already open in the rehearsed backup (whose
        # rehearsal reset and reopened it) is accepted; anything else blocks.
        named = set(getattr(args, "open_matchday_ok", None) or [])
        captured = datetime.fromisoformat(manifest["captured_at"]) if manifest else None
        accepted = [
            day for day in open_days
            if day["id"] in named and captured is not None and day["opened_at"]
            and datetime.fromisoformat(day["opened_at"]) < captured
        ]
        busy["accepted_open_matchdays"] = [day["id"] for day in accepted]
        if len(accepted) != len(open_days) and busy_message not in problems:
            problems.append(busy_message)
    return {
        "project": SUPABASE_REF,
        "history_records": len(names),
        "already_applied": applied,
        "to_apply": [m.name for m in PENDING if m.stem not in names],
        "activity": busy,
        "backup": backup,
        "problems": problems,
    }


def apply(args, plan: dict) -> list[dict]:
    out = Path(args.dir)
    results = []
    for migration in PENDING:
        if migration.name not in plan["to_apply"]:
            continue
        before = history()
        if migration.stem in before:
            raise SystemExit(
                f"{migration.stem} already recorded: reconcile, do not reapply"
            )
        intent = out / f"{migration.name[:3]}-migration-intent.json"
        result = out / f"{migration.name[:3]}-migration-result.json"
        if intent.exists() and not result.exists():
            raise SystemExit(
                f"earlier attempt of {migration.name} has no result: reconcile by hand"
            )
        sql = migration.read_text(encoding="utf-8")
        intent.write_text(json.dumps({"name": migration.stem, "sha256": hashlib.sha256(sql.encode()).hexdigest(),
                                      "at": datetime.now(UTC).isoformat()}), encoding="utf-8")  # fmt: skip
        _supabase(
            "POST",
            f"/v1/projects/{SUPABASE_REF}/database/migrations",
            {"name": migration.stem, "query": sql},
        )
        after = query(
            "select version, name from supabase_migrations.schema_migrations order by version"
        )
        added = [r for r in after if r["name"] == migration.stem]
        if len(added) != 1 or len(after) != len(before) + 1:
            raise SystemExit(
                f"{migration.stem}: history did not gain exactly one record"
            )
        result.write_text(json.dumps(added), encoding="utf-8")
        results.append(added[0])
        print(migration.stem, added[0]["version"], "applied once", flush=True)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dir", type=Path, required=True, help="owner-only private folder"
    )
    parser.add_argument("--backup", type=Path, help="manifest of the rehearsed backup")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--owner-authorized", action="store_true")
    parser.add_argument(
        "--in-flight-ok", action="append", default=[],
        help="authorization id of an unsettled physical operation already in the rehearsed backup",
    )
    parser.add_argument(
        "--open-matchday-ok", action="append", default=[],
        help="id of a matchday that was already open in the rehearsed backup",
    )
    args = parser.parse_args()
    plan = preflight(args)
    print(json.dumps(plan, indent=2, default=str))
    if not args.apply:
        return
    if not args.owner_authorized:
        raise SystemExit(
            "--apply needs the owner's explicit authorization (--owner-authorized)"
        )
    if plan["problems"]:
        raise SystemExit("pre-flight problems: " + "; ".join(plan["problems"]))
    apply(args, plan)


if __name__ == "__main__":
    main()
