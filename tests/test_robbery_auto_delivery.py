"""Owner rule 2026-11-17: a decided robbery needs no request and no button.

Each Launcher fulfils its own side by itself, through the same safe path as
the manual button. These tests pin when it does and when it waits.
"""

import os
import stat
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from test_launcher_stability import SEASON, TRAINER, Harness

from app.launcher.runtime import AUTO_TRANSFER_HOLD_SECONDS, save_identity
from app.launcher.backend import BackendError
from app.launcher.save_activity import SaveActivityGate
from app.launcher.transfer import EngineeringTransfer, LauncherTransfers
from app.launcher.write_control import LocalWriteController
from app.launcher.write_engine import WriteIntent
from app.launcher.write_files import WriteSafetyError
from tests.test_phase22_write_engine import SOURCE, engine_at
from tests.test_phase22_write_engine import TRAINER as SAVE_TRAINER

AID = "f" * 8 + "-ffff-4fff-8fff-" + "f" * 12


class AutoDeliveryTests(Harness):
    def setup(self, obligation="DONOR_PHYSICAL_PENDING", *, link=None, running=False):
        runtime = self.runtime()
        selected = self.ready(runtime)
        runtime.receipt = replace(runtime.receipt,
            observation=runtime.receipt.observation.model_copy(update={"game": "X", "generation": 6}))
        identity = save_identity(runtime.receipt)
        trainer = identity["trainer"]
        trainer_key = sha256("\0".join(("X", trainer["name"], str(trainer["tid"]), str(trainer["sid"]),
            str(trainer["gender"]), str(trainer["language"]))).encode()).hexdigest()
        engine = Mock()
        engine.allows.return_value = True
        engine.native.inventory.side_effect = lambda data: dict(game="X", trainer_key=trainer_key,
            source_sha256=sha256(data).hexdigest(), items={})

        class Files:
            read_path = staticmethod(lambda path: Path(path).read_bytes())

            @staticmethod
            def assert_closed(confirmed):
                if running:
                    raise WriteSafetyError("EMULATOR_RUNNING")

        engine.files = Files()
        runtime.writes = Mock(engine=engine, state=Mock(return_value={}))
        runtime.writes.selected.return_value = str(selected)
        runtime.writes._operation = lambda **kwargs: runtime.save_activity.writing(**kwargs)
        runtime.session = Mock(
            _principal=Mock(trainer_id=TRAINER),
            _tokens=Mock(expires_at=time.time() + 3600),
        )
        runtime._patch(
            cloud={
                "data": {
                    "season": {"id": SEASON},
                    "season_link": link or {"status": "BOUND", "identity": identity},
                    "transfers": [
                        {
                            "authorization_id": AID,
                            "side": "source" if obligation.startswith("DONOR") else "destination",
                            "status": "COMPETITIVELY_ADJUDICATED",
                            "obligation": obligation,
                            "mandatory": obligation.startswith("DONOR"),
                        }
                    ],
                }
            }
        )
        server_link = link or {"status": "BOUND", "identity": identity}

        def request(method, path, **kwargs):
            self.assertEqual("GET", method)
            if path == "/v1/read/seasons":
                return {"items": [{"id": SEASON, "status": "active"}]}
            if path == f"/v1/seasons/{SEASON}/saves/context":
                return {"save_identity": server_link.get("identity")}
            if path == f"/v1/launcher/seasons/{SEASON}/transfers":
                return {"transfer_enabled": True, "items": [{"authorization_id": AID,
                    "side": "source" if obligation.startswith("DONOR") else "destination",
                    "status": "COMPETITIVELY_ADJUDICATED", "obligation": obligation}]}
            raise AssertionError(path)

        runtime.session.request.side_effect = request
        return runtime

    def run_step(self, runtime, result=None, error=None, bound=()):
        def fake(name, args, **kwargs):
            calls.append((name, dict(args)))
            runtime._patch(transfer_result=result or {"status": "DONOR_VERIFIED"}, write_error=error)

        calls = []
        runtime.writes.open_transfers = Mock(return_value=list(bound))
        with patch.object(runtime, "_transfer_step", side_effect=fake):
            runtime._auto_transfer_step()
        return calls

    def test_a_side_applied_here_only_asks_for_its_proof(self):
        # 2026-11-18: a verified robbery left four trainers paused for good.
        runtime = self.setup()
        calls = self.run_step(
            runtime, bound=[{"authorization_id": AID, "applied": True}]
        )
        self.assertEqual(calls, [("transfer_refresh", {"authorization_id": AID})])
        self.assertIsNone(runtime.state()["write_error"])

    def test_a_bound_side_not_applied_yet_is_fulfilled(self):
        runtime = self.setup()
        calls = self.run_step(
            runtime, bound=[{"authorization_id": AID, "applied": False}]
        )
        self.assertEqual([name for name, _ in calls], ["transfer_fulfil"])

    def test_asking_for_a_proof_that_cannot_match_is_not_repeated_in_a_loop(self):
        runtime = self.setup()
        bound = [{"authorization_id": AID, "applied": True}]
        self.run_step(runtime, {"status": "RECOVERY_REQUIRED"}, bound=bound)
        runtime._next_auto_transfer = 0
        self.assertEqual(self.run_step(runtime, bound=bound), [])

    def test_victim_removal_runs_by_itself_with_the_emulator_closed(self):
        runtime = self.setup()
        calls = self.run_step(runtime)
        self.assertEqual(
            calls,
            [("transfer_fulfil", {"authorization_id": AID, "closed_emulator_confirmed": True})],
        )
        self.assertIsNone(runtime.state()["transfer_auto"])

    def test_robber_receives_by_itself(self):
        runtime = self.setup("RECIPIENT_PHYSICAL_PENDING")
        self.assertEqual(len(self.run_step(runtime, {"status": "RECIPIENT_VERIFIED"})), 1)

    def test_an_open_emulator_only_postpones_and_says_so(self):
        runtime = self.setup(running=True)
        self.assertEqual(self.run_step(runtime), [])
        self.assertEqual(runtime.state()["transfer_auto"], "EMULATOR_OPEN")
        self.assertIsNone(runtime.state()["write_error"])

    def test_another_selected_game_never_receives_the_robbery(self):
        runtime = self.setup(link={"status": "BOUND", "identity": {"game": "SN", "trainer": {}}})
        self.assertEqual(self.run_step(runtime), [])
        self.assertEqual(runtime.state()["transfer_auto"], "WRONG_SAVE")

    def test_restart_without_a_cached_receipt_resumes_an_unapplied_binding(self):
        runtime = self.setup()
        runtime.receipt = None
        runtime.save_activity.recovery_required = True
        original = Path(runtime.writes.selected()).read_bytes()
        calls = self.run_step(runtime, bound=[{"authorization_id": AID, "applied": False}])
        self.assertEqual([name for name, _ in calls], ["transfer_fulfil"])
        self.assertNotEqual(runtime.state()["transfer_auto"], "WRONG_SAVE")
        self.assertEqual(original, Path(runtime.writes.selected()).read_bytes())
        self.assertIsNone(runtime.receipt)  # metadata is never a fabricated save receipt

    def test_missing_cloud_cache_recovers_own_obligation_while_reads_are_paused(self):
        runtime = self.setup()
        runtime._patch(cloud=None)
        runtime.receipt = None
        runtime.save_activity.recovery_required = True
        self.assertEqual([name for name, _ in self.run_step(runtime)], ["transfer_fulfil"])
        paths = [call.args[1] for call in runtime.session.request.call_args_list]
        self.assertEqual(paths, ["/v1/read/seasons", f"/v1/seasons/{SEASON}/saves/context",
            f"/v1/launcher/seasons/{SEASON}/transfers"])
        summary = runtime.state()["cloud"]["data"]
        self.assertTrue(summary["mandatory_sync"])
        self.assertNotIn("intent", summary["transfers"][0])
        self.assertTrue(runtime.save_activity.recovery_required)

    def test_applied_side_can_query_its_proof_without_cloud_cache_or_receipt(self):
        runtime = self.setup()
        runtime._patch(cloud=None)
        runtime.receipt = None
        runtime.save_activity.recovery_required = True
        calls = self.run_step(runtime, bound=[{"authorization_id": AID, "applied": True}])
        self.assertEqual(calls, [("transfer_refresh", {"authorization_id": AID})])
        runtime.writes.engine.native.inventory.assert_not_called()

    def test_current_native_identity_overrides_a_stale_matching_cached_receipt(self):
        for field, value in (("game", "Y"), ("trainer_key", "0" * 64)):
            with self.subTest(field=field):
                runtime = self.setup()
                native = runtime.writes.engine.native
                before = native.inventory.side_effect

                def changed(data):
                    result = before(data)
                    result[field] = value
                    return result

                native.inventory.side_effect = changed
                runtime.save_activity.recovery_required = True
                self.assertEqual(self.run_step(runtime), [])
                self.assertEqual(runtime.state()["transfer_auto"], "WRONG_SAVE")
                self.assertTrue(runtime.save_activity.recovery_required)

    def test_control_failure_never_uses_a_stale_cached_plan_for_an_automatic_write(self):
        runtime = self.setup()
        runtime.session.request.side_effect = BackendError("BACKEND_UNAVAILABLE")
        self.assertEqual(self.run_step(runtime), [])
        runtime.writes.engine.native.inventory.assert_not_called()
        self.assertNotIn(AID, runtime._auto_transfer_hold)

    def test_shutdown_during_control_read_never_starts_an_automatic_delivery(self):
        runtime = self.setup()
        request = runtime.session.request.side_effect

        def stopping(method, path, **kwargs):
            result = request(method, path, **kwargs)
            if path.endswith("/transfers"):
                runtime.stop.set()
            return result

        runtime.session.request.side_effect = stopping
        self.assertEqual(self.run_step(runtime), [])
        runtime.writes.engine.native.inventory.assert_not_called()

    def test_shutdown_during_current_identity_read_never_starts_a_delivery(self):
        runtime = self.setup()
        native = runtime.writes.engine.native
        read = native.inventory.side_effect

        def stopping(data):
            runtime.stop.set()
            return read(data)

        native.inventory.side_effect = stopping
        self.assertEqual(self.run_step(runtime), [])

    def test_shutdown_during_the_final_runtime_identity_gate_refuses_fulfil(self):
        runtime = self.setup()
        context = runtime._transfer_control()
        native = runtime.writes.engine.native
        read = native.inventory.side_effect

        def stopping(data):
            runtime.stop.set()
            return read(data)

        native.inventory.side_effect = stopping
        with patch("app.launcher.transfer.LauncherTransfers") as transfers:
            runtime._transfer_step("transfer_fulfil", {"authorization_id": AID}, context=context)
        transfers.assert_not_called()
        self.assertIsNone(runtime.state()["transfer_result"])

    def test_shutdown_during_fulfil_assignments_does_not_read_or_prepare_the_file(self):
        runtime = self.setup()
        remote = Mock(sid=SEASON, tid=TRAINER)

        def assignments():
            runtime.stop.set()
            return {"items": [{"authorization_id": AID, "side": "source",
                "obligation": "DONOR_PHYSICAL_PENDING"}]}

        remote.assignments.side_effect = assignments
        flow = LauncherTransfers(runtime.writes, remote, stopping=runtime.stop.is_set)
        with self.assertRaisesRegex(WriteSafetyError, "TRANSFER_STOPPING"):
            flow.fulfil(AID, closed_emulator_confirmed=True)
        runtime.writes.engine.enroll.assert_not_called()
        runtime.writes.engine.prepare.assert_not_called()

    def test_changing_accounts_during_control_read_prevents_delivery(self):
        runtime = self.setup()
        request = runtime.session.request.side_effect

        def changed(method, path, **kwargs):
            result = request(method, path, **kwargs)
            if path.endswith("/transfers"):
                runtime.session._principal = Mock(trainer_id=str(uuid4()))
            return result

        runtime.session.request.side_effect = changed
        self.assertEqual(self.run_step(runtime), [])
        runtime.writes.engine.native.inventory.assert_not_called()

    def test_current_identity_is_read_only_under_the_exclusive_recovery_lease(self):
        runtime = self.setup()
        runtime.receipt = None
        runtime.save_activity.recovery_required = True
        native = runtime.writes.engine.native
        read = native.inventory.side_effect

        def inspect(data):
            self.assertTrue(runtime.save_activity._writer)
            self.assertTrue(runtime.save_activity.recovery_required)
            return read(data)

        native.inventory.side_effect = inspect
        self.assertEqual(len(self.run_step(runtime)), 1)
        self.assertFalse(runtime.save_activity._writer)

    def test_real_runtime_fulfil_gate_uses_native_identity_when_receipt_is_missing(self):
        runtime = self.setup()
        runtime.receipt = None
        runtime.save_activity.recovery_required = True
        context = runtime._transfer_control()
        with patch("app.launcher.transfer.LauncherTransfers") as transfers:
            transfers.return_value.fulfil.return_value = {
                "status": "DONOR_PHYSICAL_PENDING", "completed": False}
            runtime._transfer_step("transfer_fulfil", {"authorization_id": AID}, context=context)
        transfers.return_value.fulfil.assert_called_once_with(AID, closed_emulator_confirmed=True)
        remote = transfers.call_args.args[1]
        self.assertEqual((remote.sid, remote.tid), (SEASON, TRAINER))
        self.assertFalse(runtime.state()["transfer_result"]["completed"])
        self.assertTrue(runtime.save_activity.recovery_required)

    def test_real_runtime_gate_refuses_a_foreign_context_before_native_or_transfer_calls(self):
        runtime = self.setup()
        context = runtime._transfer_control()
        context["_trainer_id"] = str(uuid4())
        with patch("app.launcher.transfer.LauncherTransfers") as transfers:
            runtime._transfer_step("transfer_fulfil", {"authorization_id": AID}, context=context)
        transfers.assert_not_called()
        runtime.writes.engine.native.inventory.assert_not_called()

    def test_settled_or_assisted_sides_are_never_applied(self):
        for obligation in ("DONOR_VERIFIED", "RECIPIENT_VERIFIED", "DONOR_BLOCKED_UNCERTAIN",
                           "DONOR_RECOVERY_REQUIRED", "RECIPIENT_RECOVERY_REQUIRED"):
            with self.subTest(obligation=obligation):
                self.assertEqual(self.run_step(self.setup(obligation)), [])

    def test_a_side_needing_assistance_is_not_retried_in_a_loop(self):
        runtime = self.setup()
        self.assertEqual(len(self.run_step(runtime, {"status": "RECOVERY_REQUIRED"})), 1)
        self.assertGreater(runtime._auto_transfer_hold[AID], time.monotonic() + AUTO_TRANSFER_HOLD_SECONDS - 5)
        runtime._next_auto_transfer = 0
        self.assertEqual(self.run_step(runtime), [])

    def test_a_busy_read_is_retried_soon_without_an_error(self):
        runtime = self.setup()
        busy = "Hay una lectura o sincronización en curso. Espera y vuelve a intentarlo."
        self.assertEqual(len(self.run_step(runtime, {}, busy)), 1)
        self.assertNotIn(AID, runtime._auto_transfer_hold)
        self.assertIsNone(runtime.state()["write_error"])

    def test_it_waits_for_its_turn_and_for_queued_writes(self):
        runtime = self.setup()
        self.assertEqual(len(self.run_step(runtime)), 1)
        self.assertEqual(self.run_step(runtime), [])  # 30 s cadence
        runtime._next_auto_transfer = 0
        runtime.write_commands.put_nowait(("quick_inventory", {}))
        self.assertEqual(self.run_step(runtime), [])

    def test_an_expired_session_waits_for_the_cloud_loop_to_renew_it(self):
        runtime = self.setup()
        runtime.session._tokens.expires_at = time.time() - 10
        bound = [{"authorization_id": AID, "applied": True}]
        self.assertEqual(self.run_step(runtime, bound=bound), [])
        runtime.session._tokens.expires_at = time.time() + 3600
        runtime._next_auto_transfer = 0
        self.assertEqual(len(self.run_step(runtime, bound=bound)), 1)

    def test_a_paused_save_still_renews_the_session(self):
        runtime = self.setup()
        runtime.session._tokens.expires_at = time.time() + 10
        runtime.tokens = Mock()
        runtime._keep_session()
        runtime.session.principal.assert_called_once_with(min_validity=600)
        runtime.tokens.save.assert_called_once()
        runtime._keep_session()  # at most one attempt every 30 s
        runtime.session.principal.assert_called_once()
        runtime.session._tokens.expires_at = time.time() + 3600
        runtime._next_session_keep = 0
        runtime._keep_session()  # a valid token is left alone
        runtime.session.principal.assert_called_once()

    def test_a_launcher_without_transfer_writes_does_nothing(self):
        runtime = self.setup()
        runtime.writes.engine.allows.return_value = False
        self.assertEqual(self.run_step(runtime), [])


@unittest.skipUnless(os.name == "nt", "requires Windows filesystem")
class ProvenSideReleasesThePauseTests(unittest.TestCase):
    """Real disposable files and journal: once PokeApp proves a side, the
    pause ends, also after the trainer played on (2026-11-18 incident)."""

    def setUp(self):
        from tests.test_phase24_transfer import Repository

        self.tmp = tempfile.TemporaryDirectory(prefix="pokeapp-proven-side-")
        self.root = Path(self.tmp.name)
        self.target = self.root / "main"
        self.target.write_bytes(SOURCE)
        self.aid, self.tid, self.sid = (str(uuid4()) for _ in range(3))
        self.intent = WriteIntent.create(
            game="X",
            trainer_key=SAVE_TRAINER,
            expected_sha256=sha256(SOURCE).hexdigest(),
            mutation={"kind": "transfer_remove", "pair_id": self.aid},
        )
        self.repo = Repository(self.aid)
        self.bridge = self.restart()
        self.bridge.bind(self.aid, "source", self.intent)
        self.bridge.prepare(self.aid, closed_emulator_confirmed=True)
        self.bridge.apply(self.aid, closed_emulator_confirmed=True)
        self.output = self.target.read_bytes()
        self.assertNotEqual(SOURCE, self.output)

    def tearDown(self):
        for p in self.root.rglob("*"):
            if p.is_file() and not p.is_symlink():
                p.chmod(stat.S_IREAD | stat.S_IWRITE)
        self.tmp.cleanup()

    def restart(self):
        controller = LocalWriteController(
            SaveActivityGate(), lambda: str(self.target), engine_at(self.root)
        )
        return EngineeringTransfer(
            controller, self.repo, season_id=self.sid, trainer_id=self.tid
        )

    def prove(self, result):
        self.repo.state.update(
            status="COMPETITIVELY_ADJUDICATED",
            obligation="DONOR_VERIFIED",
            result_sha256=sha256(result).hexdigest(),
            verified=True,
            accepted_save_id=str(uuid4()),
        )

    def test_waiting_for_the_proof_keeps_the_pause_and_is_listed_as_applied(self):
        self.assertTrue(self.bridge.controller.gate.recovery_required)
        self.assertEqual(
            [{"authorization_id": self.aid, "applied": True}],
            self.bridge.controller.open_transfers(),
        )

    def test_a_proven_side_ends_the_pause_even_after_playing_on(self):
        self.target.write_bytes(b"PLAYED" + self.output[6:])  # saved again later
        self.prove(self.output)
        self.assertEqual("DONOR_VERIFIED", self.bridge.state(self.aid)["status"])
        self.assertFalse(self.bridge.controller.gate.recovery_required)
        self.assertEqual([], self.bridge.controller.open_transfers())
        # A restarted Launcher stays free: the settled binding is history.
        fresh = self.restart()
        self.assertFalse(fresh.controller.gate.recovery_required)
        self.assertIsNone(fresh.controller._transfer_notice())
        self.assertEqual(b"PLAYED", self.target.read_bytes()[:6])  # nothing rewritten

    def test_a_proof_of_another_result_keeps_the_pause(self):
        self.prove(b"another result")
        self.assertEqual("RECOVERY_REQUIRED", self.bridge.state(self.aid)["status"])
        self.assertTrue(self.bridge.controller.gate.recovery_required)
        self.assertTrue(self.restart().controller.gate.recovery_required)


@unittest.skipUnless(os.name == "nt", "requires Windows filesystem")
class ShutdownTransferJournalTests(unittest.TestCase):
    def setUp(self):
        from tests.test_phase24_transfer import Repository

        self.tmp = tempfile.TemporaryDirectory(prefix="pokeapp-stop-robbery-")
        self.root = Path(self.tmp.name)
        self.target = self.root / "main"
        self.target.write_bytes(SOURCE)
        self.aid, self.tid, self.sid = (str(uuid4()) for _ in range(3))
        self.stop = threading.Event()
        self.repo = Repository(self.aid)
        self.intent = WriteIntent.create(game="X", trainer_key=SAVE_TRAINER,
            expected_sha256=sha256(SOURCE).hexdigest(), mutation={"kind": "transfer_remove", "pair_id": self.aid})
        self.bridge = self.restart()
        self.bridge.bind(self.aid, "source", self.intent)
        self.bridge.prepare(self.aid, closed_emulator_confirmed=True)

    def restart(self):
        controller = LocalWriteController(SaveActivityGate(), lambda: str(self.target), engine_at(self.root))
        return EngineeringTransfer(controller, self.repo, season_id=self.sid, trainer_id=self.tid,
            stopping=self.stop.is_set)

    def tearDown(self):
        for path in self.root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                path.chmod(stat.S_IREAD | stat.S_IWRITE)
        self.tmp.cleanup()

    def test_shutdown_after_server_begin_keeps_original_and_resumes_once_after_restart(self):
        leg = self.repo.leg

        def stopping(request):
            result = leg(request)
            if request["operation"] == "begin":
                self.stop.set()
            return result

        self.repo.leg = stopping
        with self.assertRaisesRegex(WriteSafetyError, "TRANSFER_STOPPING"):
            self.bridge.apply(self.aid, closed_emulator_confirmed=True)
        self.assertTrue(self.repo.state["apply_started"])
        self.assertEqual(SOURCE, self.target.read_bytes())
        self.assertEqual("AWAITING_CONFIRMATION", self.bridge.engine._load(self.intent.operation_id)["status"])
        self.stop.clear()
        self.repo.leg = leg
        restarted = self.restart()
        result = restarted.apply(self.aid, closed_emulator_confirmed=True)
        output = self.target.read_bytes()
        self.assertNotEqual(SOURCE, output)
        self.assertFalse(result["completed"])
        restarted.apply(self.aid, closed_emulator_confirmed=True)
        self.assertEqual(output, self.target.read_bytes())

    def test_shutdown_after_native_confirm_starts_finishes_the_local_journal(self):
        confirm = self.bridge.engine.confirm

        def stopping(*args, **kwargs):
            self.stop.set()
            return confirm(*args, **kwargs)

        with patch.object(self.bridge.engine, "confirm", side_effect=stopping):
            result = self.bridge.apply(self.aid, closed_emulator_confirmed=True)
        self.assertEqual("APPLIED_VERIFIED", self.bridge.engine._load(self.intent.operation_id)["status"])
        self.assertNotEqual(SOURCE, self.target.read_bytes())
        self.assertFalse(result["completed"])


if __name__ == "__main__":
    unittest.main()
