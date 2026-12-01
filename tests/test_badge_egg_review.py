"""An explicit review reports proof and wakes the existing safe grant flow."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from app.launcher.badge_egg_review import review_view, error_outcome
from app.launcher.backend import BackendError
from app.launcher.write_files import WriteSafetyError
from tests import test_launcher_badge_eggs as runtime_fixtures

SEASON, TRAINER = runtime_fixtures.SEASON, runtime_fixtures.TRAINER


def listing(completed=False):
    return {"season_id": SEASON, "trainer_id": TRAINER, "items": [
        {"threshold": threshold, "status": "COMPLETED" if completed else "PENDING",
         "completed_at": "2026-12-01T22:00:00Z" if completed else None,
         "spec": {"species_id": 443, "egg_seed": "PRIVATE-DRAW"}}
        for threshold in (2, 4)]}


class BadgeEggReviewTests(unittest.TestCase):
    def setup_runtime(self):
        runtime, selected = runtime_fixtures.BadgeEggRuntimeTests.setup_runtime(self)
        runtime.writes.engine.files = SimpleNamespace(assert_closed=Mock())
        runtime.writes.state.return_value = {}
        return runtime, selected

    def test_only_completed_proof_counts_and_no_draw_is_exposed(self):
        result = review_view(listing(), "CHECKING")
        self.assertEqual((0, 2), (result["delivered"], result["earned"]))
        self.assertNotIn("PRIVATE-DRAW", str(result))
        self.assertNotIn("species_id", str(result))
        self.assertEqual("ALL_DELIVERED", review_view(listing(True), "CHECKING")["status"])
        self.assertIsNone(review_view(None, "CONNECTING")["checked_at"])
        self.assertEqual("NO_REWARDS", review_view({"items": []}, "CHECKING")["status"])
        for reason in ("SESSION_REJECTED", "LOGIN_REQUIRED"):
            self.assertEqual("LOGIN_REQUIRED", error_outcome(BackendError(reason))["status"])
        self.assertNotIn("PRIVATE", str(error_outcome(BackendError("PRIVATE RAW ERROR"))))

    def test_command_is_data_free_queued_and_never_accepts_force_or_species(self):
        runtime, _ = self.setup_runtime()
        for args in ({"force": True}, {"species_id": 443}, {"closed_emulator_confirmed": True}):
            with self.assertRaises(ValueError):
                runtime.command("badge_eggs_review", args)
        self.assertTrue(runtime.write_commands.empty())
        self.assertEqual({"status": "QUEUED"}, runtime.command("badge_eggs_review"))
        self.assertEqual("CHECKING", runtime.value["badge_eggs"]["status"])
        self.assertEqual({"status": "BUSY"}, runtime.command("badge_eggs_review"))

    def test_already_delivered_review_reads_only_and_never_invokes_another_grant(self):
        runtime, _ = self.setup_runtime()
        runtime._transfer_control = Mock(return_value={"season": {"id": SEASON}})
        remote = Mock(list=Mock(return_value=listing(True)))
        with patch("app.launcher.runtime.BadgeEggRemote", return_value=remote), \
             patch.object(runtime, "_auto_badge_egg_step") as deliver:
            runtime._badge_egg_review_step()
            runtime._badge_egg_review_step()
        self.assertEqual(2, remote.list.call_count)
        deliver.assert_not_called()
        self.assertEqual(("ALL_DELIVERED", 2), (runtime.value["badge_eggs"]["status"], runtime.value["badge_eggs"]["delivered"]))

    def test_missing_current_receipt_requests_normal_sync_and_never_claims(self):
        runtime, _ = self.setup_runtime()
        runtime.receipt = None
        runtime._transfer_control = Mock(return_value={"season": {"id": SEASON}})
        remote = Mock(list=Mock(return_value=listing()))
        with patch("app.launcher.runtime.BadgeEggRemote", return_value=remote), \
             patch("app.launcher.runtime.pending_badge_eggs", return_value=[]):
            runtime._badge_egg_review_step()
        self.assertEqual("SYNCING", runtime.value["badge_eggs"]["status"])
        self.assertEqual(0, runtime.value["badge_eggs"]["delivered"])
        runtime._enqueue_local.assert_called()
        remote.claim.assert_not_called()

    def test_open_emulator_still_blocks_even_after_explicit_review(self):
        runtime, _ = self.setup_runtime()
        runtime._transfer_control = Mock(return_value={"season": {"id": SEASON}})
        runtime.writes.engine.files.assert_closed.side_effect = WriteSafetyError("EMULATOR_RUNNING")
        remote, flow = Mock(list=Mock(return_value=listing())), Mock()
        with patch("app.launcher.runtime.BadgeEggRemote", return_value=remote), \
             patch("app.launcher.runtime.pending_badge_eggs", return_value=[]), \
             patch("app.launcher.runtime.LauncherBadgeEggs", return_value=flow):
            runtime._badge_egg_review_step()
        flow.poll.assert_not_called()
        remote.claim.assert_not_called()
        self.assertEqual("EMULATOR_OPEN", runtime.value["badge_eggs"]["status"])
        self.assertTrue(runtime.value["badge_eggs"]["checked_at"])

    def test_manual_review_keeps_quiet_wait_and_does_not_confirm_a_write(self):
        runtime, _ = self.setup_runtime()
        runtime._transfer_control = Mock(return_value={"season": {"id": SEASON}})
        remote = Mock(list=Mock(return_value=listing()))
        flow = Mock(poll=Mock(return_value={"status": "QUIET_WAIT"}))
        with patch("app.launcher.runtime.BadgeEggRemote", return_value=remote), \
             patch("app.launcher.runtime.pending_badge_eggs", return_value=[]), \
             patch("app.launcher.runtime.qualified_emulator_path", return_value=True), \
             patch("app.launcher.discovery.discover_emulator_saves", return_value=([], {})), \
             patch("app.launcher.runtime.LauncherBadgeEggs", return_value=flow):
            runtime._badge_egg_review_step()
        self.assertEqual("WAITING_STABLE", runtime.value["badge_eggs"]["status"])
        runtime.writes.engine.confirm.assert_not_called()
        remote.claim.assert_not_called()

    def test_refusal_shows_actual_safe_reason_and_never_marks_reward_delivered(self):
        runtime, _ = self.setup_runtime()
        runtime._transfer_control = Mock(return_value={"season": {"id": SEASON}})
        remote = Mock(list=Mock(return_value=listing()))
        flow = Mock(poll=Mock(side_effect=BackendError("SAVE_REJECTED", status=409, detail="EGG_REWARD_COMPETITIVE_LOCK")))
        with patch("app.launcher.runtime.BadgeEggRemote", return_value=remote), \
             patch("app.launcher.runtime.pending_badge_eggs", return_value=[]), \
             patch("app.launcher.runtime.qualified_emulator_path", return_value=True), \
             patch("app.launcher.discovery.discover_emulator_saves", return_value=([], {})), \
             patch("app.launcher.runtime.LauncherBadgeEggs", return_value=flow):
            runtime._badge_egg_review_step()
        self.assertEqual(("BLOCKED", 0), (runtime.value["badge_eggs"]["status"], runtime.value["badge_eggs"]["delivered"]))
        self.assertIsNone(runtime.value["write_error"])
        self.assertEqual("BOX_FULL", error_outcome(BackendError("SAVE_REJECTED", detail="EGG_REWARD_BOX_FULL"))["status"])

    def test_account_changed_during_listing_discards_old_status_without_waking_grant(self):
        runtime, _ = self.setup_runtime()
        runtime._transfer_control = Mock(return_value={"season": {"id": SEASON}})
        def switch_account():
            runtime.session._principal = SimpleNamespace(trainer_id="other")
            return listing()
        with patch("app.launcher.runtime.BadgeEggRemote", return_value=Mock(list=switch_account)), \
             patch.object(runtime, "_auto_badge_egg_step") as deliver:
            runtime._badge_egg_review_step()
        self.assertIsNone(runtime.value["badge_eggs"])
        deliver.assert_not_called()

    def test_completed_ledger_still_refreshes_current_local_progress(self):
        runtime, _ = self.setup_runtime()
        runtime._transfer_control = Mock(return_value={"season": {"id": SEASON}})
        remote = Mock(list=Mock(return_value=listing(True)))
        with patch("app.launcher.runtime.BadgeEggRemote", return_value=remote):
            runtime._badge_egg_review_step()
        runtime._enqueue_local.assert_called_once()
        self.assertTrue(runtime._cloud_wake.is_set())
        self.assertIn("última partida sincronizada", runtime.value["badge_eggs"]["message"])
        remote.claim.assert_not_called()

    def test_expired_review_never_leaks_into_another_account_state(self):
        runtime, _ = self.setup_runtime()
        runtime._badge_egg_review_principal = runtime.session._principal
        runtime._badge_egg_review_until = 1  # already expired
        runtime._patch(badge_eggs=review_view(listing(True), "CHECKING"))
        runtime.session._principal = SimpleNamespace(trainer_id="other")
        self.assertIsNone(runtime.state()["badge_eggs"])


if __name__ == "__main__":
    unittest.main()
