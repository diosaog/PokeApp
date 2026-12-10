from __future__ import annotations

import re
from pathlib import Path
import unittest

from tools.generate_supabase_v2_bootstrap import render_bootstrap


ROOT = Path(__file__).resolve().parents[1]
V2_DIR = ROOT / "supabase" / "v2"
MIGRATIONS_DIR = V2_DIR / "migrations"
BOOTSTRAP_SQL = V2_DIR / "bootstrap.sql"


def _migration_files() -> list[Path]:
    return sorted(MIGRATIONS_DIR.glob("*.sql"))


def _all_sql() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in _migration_files())


class SupabaseV2SchemaTests(unittest.TestCase):
    def test_shadow_destination_is_isolated_and_does_not_expose_credentials(self) -> None:
        sql = (MIGRATIONS_DIR / "042_v1_shadow_relational_destination.sql").read_text(encoding="utf-8").lower()
        tables = re.findall(r"create table v1_shadow\.([a-z_]+)", sql)
        protected = re.search(r"foreach t in array array\[([^]]+)\]", sql)
        self.assertIsNotNone(protected)
        self.assertEqual(set(tables), set(re.findall(r"'([a-z_]+)'", protected.group(1))))
        self.assertEqual(len(tables), 15)
        self.assertIn("revoke all on schema v1_shadow from public, anon, authenticated, service_role", sql)
        self.assertIn("enable row level security", sql)
        self.assertIn("force row level security", sql)
        self.assertIn("revoke all on v1_shadow.%i from public, anon, authenticated, service_role", sql)
        for forbidden in ("public.", "auth.", "create policy", "create function", "create trigger", "grant "):
            self.assertNotIn(forbidden, sql)

    def test_team_lock_rpc_contract_is_backend_only_and_atomic(self) -> None:
        sql = (MIGRATIONS_DIR / "019_team_lock_api.sql").read_text(encoding="utf-8").lower()
        signature = "public.api_upsert_team_lock(uuid, uuid, uuid, uuid, uuid, text, uuid, jsonb, jsonb, jsonb)"
        function = sql.split("as $$", 1)[1].split("$$;", 1)[0]
        for role in ("public", "anon", "authenticated"):
            self.assertIn(f"revoke all on function {signature} from {role}", sql)
        self.assertIn(f"grant execute on function {signature} to service_role", sql)
        self.assertIn("security invoker", sql)
        self.assertIn("set search_path = ''", sql)
        self.assertIn("returns setof public.team_locks", sql)
        self.assertIn("on conflict on constraint uq_team_locks_matchday_trainer do update", function)
        self.assertIn("on conflict (dedupe_key) where dedupe_key is not null and dedupe_key <> '' do nothing", function)
        self.assertLess(function.index("insert into public.team_locks"), function.index("insert into public.activity_events"))
        self.assertLess(function.index("insert into public.activity_events"), function.index("return next lock_row"))
        self.assertNotIn("exception when", function)
        self.assertNotIn("commit;", function)
        self.assertGreaterEqual(function.count("for share"), 6)
        for invariant in ("save_row.sha256 is distinct from p_save_sha256", "parsed_row.payload is distinct from p_parsed_payload",
                          "trainer_row.globally_enabled", "player_row.status <> 'active'", "matchday_row.status not in ('scheduled', 'open')",
                          "jsonb_array_length(p_private_team_snapshot) <> 6", "season_id = p_season_id and trainer_id = p_trainer_id"):
            self.assertIn(invariant, function)
        for forbidden in ("create policy", "alter view", "drop table", "public.saves", "public.settings", "http", "dblink"):
            self.assertNotIn(forbidden, sql)

    def test_team_lock_real_sql_fixtures_cover_permissions_and_rollback(self) -> None:
        fixtures = (ROOT / "tests/sql/team_lock_checks.sql").read_text(encoding="utf-8")
        for check in ("RPC grants are backend-only", "one logical lock", "replacement receipt", "replacement keeps first event",
                      "snapshot independence", "owner private read", "other trainer private denied", "admin private read",
                      "replacement rollback", "insert rollback", "no orphan event", "authenticated direct update denied"):
            self.assertIn(check, fixtures)
        runner = (ROOT / "tools/validate_supabase_v2_schema.py").read_text(encoding="utf-8")
        self.assertIn("ThreadPoolExecutor(max_workers=4)", runner)
        self.assertIn("concurrent unique lock", runner)
        self.assertIn("concurrent event dedupe", runner)

    def test_expected_migration_set_is_versioned_and_ordered(self) -> None:
        names = [path.name for path in _migration_files()]

        self.assertEqual(
            names,
            [
                "001_core.sql",
                "002_seasons.sql",
                "003_league.sql",
                "004_shop.sql",
                "005_saves.sql",
                "006_activity_hall.sql",
                "007_competitions.sql",
                "008_indexes.sql",
                "009_seed.sql",
                "010_security_helpers.sql",
                "011_rls_policies.sql",
                "012_security_views.sql",
                "013_storage_policies.sql",
                "014_security_invoker_hardening.sql",
                "015_public_trainers_visibility.sql",
                "016_public_team_locks_visibility.sql",
                "017_public_coin_balances_visibility.sql",
                "018_public_views_visibility.sql",
                "019_team_lock_api.sql",
                "020_current_matchday_store_ban_contract.sql",
                "021_normal_purchase_api.sql",
                "022_promotional_purchase_api.sql",
                "023_pokemon_identity.sql",
                "024_redemption_effect_boundary.sql",
                "025_robbery_voucher_and_redemption.sql",
                "026_season_admin_setup_api.sql",
                "027_competitive_matchdays.sql",
                "028_participant_status_admin.sql",
                "029_season_finalization_archive_hall.sql",
                "030_trials_sanctions_api.sql",
                "031_cup_engine_certification.sql",
                "032_cup_player_identity_index.sql",
                "033_league_general_read.sql",
                "034_participant_matchday_results.sql",
                "035_daily_sporting_ranking.sql",
                "036_observed_initial_divisions.sql",
                "037_league_championship.sql",
                "038_participant_wipe_revivals.sql",
                "039_shop_economy_alignment.sql",
                "040_observed_progress_read.sql",
                "041_final_product_alignment.sql",
                "042_v1_shadow_relational_destination.sql",
                "043_launcher_private_observations.sql",
                "044_trusted_save_registration.sql",
                "045_oras_save_registration.sql",
                "046_sun_moon_save_registration.sql",
                "047_ultra_sun_moon_save_registration.sql",
                "048_trusted_gen67_identity.sql",
                "049_native_progress_read.sql",
                "050_account_registration.sql",
                "051_account_profiles.sql",
                "052_account_administration.sql",
                "053_versioned_account_credentials.sql",
                "054_item_use_authorizations.sql",
                "055_native_identity_evidence_scope.sql",
                "056_item_use_verifier_transport.sql",
                "057_two_save_transfer_reservations.sql",
                "058_transfer_provenance_finalization.sql",
                "059_transfer_integration_reads.sql",
                "060_transfer_party_origin.sql",
                "061_transfer_authoritative_adjudication.sql",
                "062_admin_incident_center.sql",
                "063_single_league_structure.sql",
                "064_admin_robbery_cancellation.sql",
                "065_personal_saves.sql",
                "066_personal_saves_least_privilege.sql",
                "067_discord_announcements.sql",
                "068_precompetition_readiness.sql",
                "069_real_test_corrections.sql",
                "070_dead_box_and_live_league.sql",
                "071_preseason_shop.sql",
                "072_shop_item_delivery.sql",
                "073_single_day_league_rules.sql",
                "074_virtual_training.sql",
                "075_league_net_death_history.sql",
                "076_final_championship_tiebreak.sql",
                "077_false_death_event_corrections.sql",
                "078_team_lock_public_pastes.sql",
                "079_all_vs_all_first_matchday.sql",
                "080_mid_season_enrollment.sql",
                "081_automatic_observed_points.sql",
                "082_wipe_revival_deaths.sql",
                "083_team_lock_confirmation_announcements.sql",
                "084_save_audit_notices.sql",
                "085_robbery_revive_activation.sql",
                "086_matchday_head_to_head.sql",
                "087_retire_robbery_shield_voucher.sql",
                "088_revive_does_not_shield.sql",
                "089_matchday_reset_opening.sql",
                "090_dead_history_source_scope.sql",
                "091_shop_item_identity.sql",
                "092_item_delivery_corrections.sql",
                "093_match_replays.sql",
                "094_badge_egg_rewards.sql",
                "095_badge_egg_team_lock.sql",
                "096_accumulating_roulette.sql",
                "097_lifecycle_counts_backend_grant.sql",
                "098_death_history_confirmed_checkpoint.sql",
                "099_roulette_league_feed.sql",
            ],
        )
        for path in _migration_files():
            source = path.read_text(encoding="utf-8").strip().lower()
            self.assertNotIn("\ufeff", source, path)
            self.assertIn("begin;", source, path)
            self.assertTrue(source.endswith("commit;"), path)

    def test_tables_cover_greenfield_model_without_legacy_settings_blob(self) -> None:
        sql = _all_sql()
        tables = set(re.findall(r"create table public\.([a-z_]+)", sql))

        expected = {
            "activity_events",
            "app_settings",
            "coin_transactions",
            "cup_matches",
            "cup_participants",
            "cup_standings",
            "cups",
            "division_memberships",
            "divisions",
            "hall_of_fame_entries",
            "matchday_movements",
            "matchday_snapshots",
            "matchdays",
            "matches",
            "parsed_saves",
            "penalties",
            "pokemon_flags",
            "purchases",
            "redemptions",
            "save_files",
            "season_archive_snapshots",
            "season_config_versions",
            "season_player_stats",
            "season_players",
            "seasons",
            "shop_items",
            "shop_promotions",
            "team_locks",
            "trainers",
            "trainer_flags",
            "trial_cases",
            "trial_votes",
        }

        self.assertEqual(expected - tables, set())
        self.assertNotIn("create table public.settings", sql)
        self.assertNotIn("create table public.shop_discounts", sql)
        self.assertNotIn("create table public.saves", sql)

    def test_identity_and_season_scoping_are_explicit(self) -> None:
        sql = _all_sql().lower()

        self.assertIn("create extension if not exists pgcrypto", sql)
        self.assertGreaterEqual(sql.count("default gen_random_uuid()"), 25)
        self.assertNotRegex(sql, r'\b"user"\b')
        self.assertNotRegex(sql, r"\bjornada\s")
        self.assertNotRegex(sql, r"\btramo\s")

        season_scoped_tables = [
            "season_players",
            "season_config_versions",
            "divisions",
            "matchdays",
            "matches",
            "matchday_snapshots",
            "shop_promotions",
            "purchases",
            "redemptions",
            "coin_transactions",
            "save_files",
            "team_locks",
            "hall_of_fame_entries",
            "trainer_flags",
            "pokemon_flags",
            "penalties",
        ]
        for table in season_scoped_tables:
            pattern = rf"create table public\.{table} \((?P<body>.*?)\n\);"
            body = re.search(pattern, sql, flags=re.S)
            self.assertIsNotNone(body, table)
            self.assertIn("season_id uuid", body.group("body"), table)

    def test_critical_constraints_and_indexes_are_present(self) -> None:
        sql = _all_sql().lower()

        for token in [
            "uq_seasons_one_active",
            "uq_season_players_season_trainer",
            "uq_matchdays_season_number",
            "uq_matchday_snapshots",
            "uq_team_locks_matchday_trainer",
            "uq_shop_promotions_dedupe_key",
            "uq_activity_events_dedupe_key",
            "uq_hall_of_fame_season_competition",
            "stock_used <= stock_total",
            "winner_id is null or winner_id = player_a_id or winner_id = player_b_id",
            "total_price integer generated always as",
            "amount <> 0",
            "on delete restrict",
        ]:
            self.assertIn(token, sql)

    def test_privacy_ready_columns_and_no_plaintext_pin_seed(self) -> None:
        sql = _all_sql().lower()

        for token in [
            "is_admin boolean not null default false",
            "create or replace function public.current_auth_uid()",
            "create or replace function public.current_trainer_id()",
            "create or replace function public.is_current_user_admin()",
            "create policy trainers_self_admin_read",
            "create or replace view public.public_trainers",
            "create or replace view public.public_team_locks",
            "create or replace view public.current_team_locks",
            "create or replace view public.public_coin_balances",
            "security_invoker = true",
            "revoke all on function public.current_trainer_id() from anon",
            "raw_saves_select_own_or_admin",
            "bucket_id = 'raw-saves'",
            "auth_user_id uuid unique",
            "visibility text not null default 'public'",
            "private_team_snapshot jsonb",
            "storage_bucket text not null default 'raw-saves'",
            "storage_key text not null unique",
        ]:
            self.assertIn(token, sql)

        # An intent-kind literal named 'pin' is not a stored credential. Inspect
        # column declarations instead of rejecting comments or operation names.
        self.assertNotRegex(sql, r"(?m)^\s*(?:pin|pins|password|pepper|secret)\s+(?:text|varchar|char|jsonb|bytea|integer)\b")
        self.assertNotRegex(sql, r"add column\s+(?:pin|pins|password|pepper|secret)\b")
        self.assertIn("'chapa_dorada'", sql)
        self.assertIn('"promotion_blocked": true', sql)

    def test_storage_policies_are_policy_only_and_cloud_compatible(self) -> None:
        storage_sql = (V2_DIR / "migrations/013_storage_policies.sql").read_text(encoding="utf-8").lower()
        bootstrap = BOOTSTRAP_SQL.read_text(encoding="utf-8").lower()

        for token in [
            "drop policy if exists raw_saves_select_own_or_admin on storage.objects",
            "drop policy if exists raw_saves_insert_own_or_admin on storage.objects",
            "drop policy if exists raw_saves_update_own_or_admin on storage.objects",
            "drop policy if exists raw_saves_delete_own_or_admin on storage.objects",
            "create policy raw_saves_select_own_or_admin",
            "create policy raw_saves_insert_own_or_admin",
            "create policy raw_saves_update_own_or_admin",
            "create policy raw_saves_delete_own_or_admin",
            "to authenticated",
            "bucket_id = 'raw-saves'",
        ]:
            self.assertIn(token, storage_sql)
            self.assertIn(token, bootstrap)

        for token in [
            "alter table storage.objects enable row level security",
            "grant select, insert, update, delete on table storage.objects",
            "grant all privileges on table storage.objects",
            "revoke all on table storage.objects from anon",
        ]:
            self.assertNotIn(token, storage_sql)
            self.assertNotIn(token, bootstrap)

    def test_public_trainers_is_published_as_the_public_exception(self) -> None:
        bootstrap = BOOTSTRAP_SQL.read_text(encoding="utf-8").lower()

        self.assertIn("alter view public.public_trainers", bootstrap)
        self.assertIn("security_invoker = false", bootstrap)
        self.assertIn("security_barrier = true", bootstrap)
        self.assertNotIn("alter view public.public_trainers set (security_invoker = true", bootstrap)

    def test_public_team_locks_is_published_as_the_public_exception(self) -> None:
        bootstrap = BOOTSTRAP_SQL.read_text(encoding="utf-8").lower()

        self.assertIn("alter view public.public_team_locks", bootstrap)
        self.assertIn("security_invoker = false", bootstrap)
        self.assertIn("security_barrier = true", bootstrap)
        self.assertNotIn("alter view public.public_team_locks set (security_invoker = true", bootstrap)

    def test_public_coin_balances_is_published_as_the_public_exception(self) -> None:
        bootstrap = BOOTSTRAP_SQL.read_text(encoding="utf-8").lower()

        self.assertIn("alter view public.public_coin_balances", bootstrap)
        self.assertIn("security_invoker = false", bootstrap)
        self.assertIn("security_barrier = true", bootstrap)
        self.assertNotIn("alter view public.public_coin_balances set (security_invoker = true", bootstrap)

    def test_reset_dev_is_destructive_and_separate(self) -> None:
        reset = (V2_DIR / "reset_dev.sql").read_text(encoding="utf-8").lower()

        self.assertIn("destructive development reset", reset)
        self.assertIn("do not run this against production", reset)
        self.assertIn("drop table if exists public.team_locks", reset)
        self.assertIn("drop table if exists public.trainer_flags", reset)
        self.assertIn("drop table if exists public.pokemon_flags", reset)
        self.assertIn("drop table if exists public.trainers", reset)
        self.assertIn("drop function if exists public.current_auth_uid()", reset)
        self.assertIn("drop function if exists public.current_trainer_id()", reset)
        self.assertIn("drop function if exists public.is_current_user_admin()", reset)
        self.assertNotIn("drop schema public", reset)

    def test_bootstrap_is_generated_from_migrations_without_reset_sql(self) -> None:
        bootstrap = BOOTSTRAP_SQL.read_text(encoding="utf-8")
        lowered = bootstrap.lower()

        self.assertTrue(bootstrap.startswith("-- ONLY FOR EMPTY POKEAPP V2 DATABASE."))
        self.assertEqual(bootstrap, render_bootstrap())
        self.assertIn(
            "Source of truth: supabase/v2/migrations/001_core.sql through 099_roulette_league_feed.sql",
            bootstrap,
        )
        self.assertNotIn("drop table", lowered)
        self.assertNotIn("drop schema", lowered)
        self.assertNotIn("reset_dev.sql", lowered)

        last_position = -1
        for path in _migration_files():
            begin_marker = f"-- BEGIN {path.name}"
            end_marker = f"-- END {path.name}"
            begin_position = bootstrap.index(begin_marker)
            end_position = bootstrap.index(end_marker)

            self.assertGreater(begin_position, last_position, path.name)
            self.assertGreater(end_position, begin_position, path.name)
            self.assertIn(path.read_text(encoding="utf-8").strip(), bootstrap, path.name)
            last_position = end_position

    def test_security_layer_enables_rls_on_every_v2_table(self) -> None:
        security_sql = _all_sql().lower()
        tables = set(re.findall(r"create table public\.([a-z_]+)", security_sql))

        for table in sorted(tables):
            if table in ('badge_egg_rewards', 'badge_egg_operations', 'badge_egg_provenance'):
                self.assertIn(f'alter table public.{table} enable row level security', security_sql)
                self.assertIn(f'alter table public.{table} force row level security', security_sql)
                self.assertRegex(security_sql, rf'revoke all on [^;]*public\.{table}[^;]* from public,anon,authenticated,service_role')
                self.assertNotRegex(security_sql, rf'grant (select|insert|update|delete)[^;]* on public\.{table}\b')
                continue
            if table in ('item_use_transfers', 'item_use_transfer_legs', 'transfer_provenance', 'transfer_commit_permits'):
                self.assertIn(f'alter table public.{table} enable row level security', security_sql)
                self.assertIn(f'alter table public.{table} force row level security', security_sql)
                self.assertRegex(security_sql, rf'revoke all on [^;]*public\.{table}[^;]* from public,anon,authenticated,service_role,pokeapp_item_verifier')
                continue
            elif table.startswith('account_'):
                self.assertTrue(f'alter table public.{table} enable row level security' in security_sql,table)
                self.assertTrue(re.search(rf'revoke all on [^;]*public\.{table}[^;]* from public,\s*anon,\s*authenticated;',security_sql),table)
                continue
            if table == 'admin_incident_commands':
                # Phase 28: append-only audit, reachable only through its
                # security-definer commands (no direct grant, not even backend).
                self.assertIn('alter table public.admin_incident_commands enable row level security', security_sql)
                self.assertIn('alter table public.admin_incident_commands force row level security', security_sql)
                self.assertIn('revoke all on public.admin_incident_commands from public, anon, authenticated, service_role', security_sql)
                continue
            if table == 'trainer_personal_saves':
                # 065/066: «Mi PC» outside seasons; backend-only, no delete.
                self.assertIn('alter table public.trainer_personal_saves force row level security', security_sql)
                self.assertIn('revoke all on public.trainer_personal_saves from public, anon, authenticated', security_sql)
                self.assertIn('revoke all on public.trainer_personal_saves from service_role', security_sql)
                self.assertIn('grant select, insert, update on public.trainer_personal_saves to service_role', security_sql)
                continue
            if table == 'discord_announcements':
                # 067: outbox queued only by triggers; the API reads and closes rows.
                self.assertIn('alter table public.discord_announcements force row level security', security_sql)
                self.assertIn('revoke all on public.discord_announcements from public, anon, authenticated, service_role', security_sql)
                self.assertIn('grant select, update on public.discord_announcements to service_role', security_sql)
                continue
            if table == 'team_lock_confirmations':
                # 083: immutable per-confirmation record; backend-only, no update/delete grant.
                self.assertIn('alter table public.team_lock_confirmations force row level security', security_sql)
                self.assertIn('revoke all on public.team_lock_confirmations from public, anon, authenticated, service_role', security_sql)
                self.assertIn('grant select, insert on public.team_lock_confirmations to service_role', security_sql)
                continue
            if table in ('item_deliveries', 'training_operations', 'league_enrollments', 'item_delivery_corrections'):
                # 072: backend-only single use of a paid in-game object; no delete.
                self.assertIn(f'alter table public.{table} enable row level security', security_sql)
                self.assertIn(f'alter table public.{table} force row level security', security_sql)
                self.assertIn(f'revoke all on public.{table} from public,anon,authenticated,service_role', security_sql)
                self.assertIn(f'grant select,insert,update on public.{table} to service_role', security_sql)
                continue
            if table == 'launcher_observations':
                self.assertIn('alter table public.launcher_observations enable row level security', security_sql)
                self.assertIn('alter table public.launcher_observations force row level security', security_sql)
                self.assertIn('revoke all on public.launcher_observations from public,anon,authenticated,service_role', security_sql)
                self.assertIn('grant select,insert on public.launcher_observations to service_role', security_sql)
                continue
            if table == 'match_replays':
                self.assertIn('alter table public.match_replays enable row level security', security_sql)
                self.assertIn('alter table public.match_replays force row level security', security_sql)
                self.assertIn('revoke all on public.match_replays from public,anon,authenticated,service_role', security_sql)
                self.assertIn('grant select,insert,update,delete on public.match_replays to service_role', security_sql)
                continue
            if table in ('league_championship_resolutions', 'league_finalizations'):
                self.assertIn(f'alter table public.{table} enable row level security', security_sql)
                self.assertIn(f'revoke all on public.{table} from public,anon,authenticated', security_sql)
                self.assertIn(f'revoke update,truncate on public.{table} from service_role', security_sql)
                continue
            if table == 'initial_division_snapshots':
                self.assertIn('alter table public.initial_division_snapshots enable row level security', security_sql)
                self.assertIn('revoke all on public.initial_division_snapshots from public,anon,authenticated', security_sql)
                self.assertIn('revoke update,truncate on public.initial_division_snapshots from service_role', security_sql)
                continue
            if table == 'progress_reward_claims':
                self.assertIn('alter table public.progress_reward_claims enable row level security', security_sql)
                self.assertIn('revoke all on public.progress_reward_claims from public,anon,authenticated,service_role', security_sql)
                self.assertIn('grant select,insert,delete on public.progress_reward_claims to service_role', security_sql)
                continue
            if table in ('admin_operation_receipts', 'season_admin_state', 'matchday_snapshot_revisions', 'trial_case_counters', 'trial_case_revisions', 'season_reward_rule_revisions', 'matchday_start_evidence', 'team_lock_first_fixations'):
                self.assertIn(f'alter table public.{table} enable row level security', security_sql)
                continue
            if table == 'robbery_cycles':
                self.assertIn('alter table public.robbery_cycles enable row level security', security_sql)
                self.assertIn('revoke all on public.robbery_cycles from public,anon,authenticated', security_sql)
            elif table == 'item_use_verifications':
                self.assertIn("alter table public.item_use_verifications force row level security", security_sql)
                self.assertIn("grant select on public.item_use_verifications to service_role", security_sql)
            elif table == 'item_use_artifacts':
                self.assertIn('alter table public.item_use_artifacts force row level security', security_sql)
                self.assertIn('revoke all on public.item_use_artifacts from public,anon,authenticated,service_role,pokeapp_item_verifier', security_sql)
            elif table == 'item_use_authorizations':
                self.assertIn('alter table public.item_use_authorizations enable row level security', security_sql)
                self.assertIn('alter table public.item_use_authorizations force row level security', security_sql)
                self.assertIn('revoke all on public.item_use_authorizations from public,anon,authenticated,service_role', security_sql)
                self.assertIn('grant select,insert,update on public.item_use_authorizations to service_role', security_sql)
            else:
                self.assertIn(f"'{table}'", security_sql, table)

        # 075 adds the separately revoked death-history RLS group. 077 adds no table.
        self.assertEqual(security_sql.count("enable row level security"), 51)  # 094: three private reward/provenance tables; 096: one loop over the four roulette tables.
        self.assertIn("alter table public.%i enable row level security", security_sql)


if __name__ == "__main__":
    unittest.main()
