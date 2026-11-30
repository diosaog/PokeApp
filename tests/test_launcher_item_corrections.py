"""Automatic repair on the real Windows journal/backup/write controller.

Synthetic fixed-byte saves and an in-memory claim service isolate replay,
closed-emulator deferral, account binding and interrupted filesystem handoffs.
"""

import base64
import json
import os
import stat
import tempfile
import threading
import unittest
from hashlib import sha256
from pathlib import Path
from queue import Queue
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

from app.launcher.backend import BackendError
from app.launcher.item_corrections import KIND, CorrectionRemote, LauncherItemCorrections
from app.launcher.runtime import LauncherRuntime
from app.launcher.save_activity import SaveActivityGate
from app.launcher.write_control import LocalWriteController
from app.launcher.write_engine import LocalWriteEngine, PreparedNative
from app.launcher.write_files import WindowsWriteFiles, WriteSafetyError

KEY = sha256(b"correction fixture trainer").hexdigest()
HEADER = b"POKEAPP-CORRECTION-FIXTURE"


def saved(old=2, new=3, progress=41):
    return HEADER + bytes((old, new, progress)) + b"preserved unrelated bytes" + b"\0" * 32


class Native:
    def inventory(self, source, items):
        assert source.startswith(HEADER)
        counts = dict(zip(("zoom_lens", "wide_lens"), source[len(HEADER):]))
        return dict(game="Y", trainer_key=KEY, source_sha256=sha256(source).hexdigest(),
            items={name: dict(count=counts[name], max=255, addable=255-counts[name]) for name in items})

    def validate_original(self, source, intent):
        assert source.startswith(HEADER) and intent.game == "Y" and intent.trainer_key == KEY

    def prepare(self, source, intent):
        change = intent.mutation
        assert change["kind"] == KIND
        assert (change["from_item"], change["to_item"]) == ("zoom_lens", "wide_lens")
        counts = source[len(HEADER):len(HEADER)+2]
        assert tuple(counts) == (change["expected_from_count"], change["expected_to_count"])
        assert counts[0] > 0 and counts[1] < 255
        output = source[:len(HEADER)] + bytes((counts[0]-1, counts[1]+1)) + source[len(HEADER)+2:]
        return PreparedNative(output, "Y", KEY, sha256(source).hexdigest(), sha256(output).hexdigest(),
            dict(change, preserved_unrelated=True), {"fixture_writer": True})

    def verify(self, source, output, intent, prepared):
        assert self.prepare(source, intent).output == output


class Server:
    def __init__(self):
        self.sid, self.tid, self.cid, self.purchase = (str(uuid4()) for _ in range(4))
        self.status, self.operation, self.source_hash, self.output_hash = "PENDING", None, None, None
        self.calls, self.failed = [], None
        self.authorized_key = KEY

    def listed(self):
        return dict(id=self.cid, purchase_id=self.purchase, from_item="zoom_lens", to_item="wide_lens",
            game="Y", authorized_trainer_key=self.authorized_key, status=self.status)

    def receipt(self):
        return dict(id=self.cid, purchase_id=self.purchase, status=self.status, operation_id=self.operation,
            source_sha256=self.source_hash, output_sha256=self.output_hash)

    def claim(self, cid, operation, source, game):
        self.calls.append("claim")
        assert cid == self.cid and game == "Y"
        if self.failed == "claim":
            self.failed = None
            raise BackendError("OBSERVATION_REJECTED", status=409, detail="CORRECTION_SOURCE_NOT_SYNCED")
        if self.status == "RESERVED" and self.operation != operation:
            raise BackendError("OBSERVATION_REJECTED", status=409, detail="CORRECTION_CLAIMED")
        assert self.status in ("PENDING", "RESERVED")
        self.status, self.operation, self.source_hash = "RESERVED", operation, source
        return self.receipt()

    def release(self, cid, operation):
        self.calls.append("release")
        assert self.status != "COMPLETED"
        if self.status == "RESERVED":
            assert operation == self.operation
        self.status, self.operation = "PENDING", None
        return self.receipt()

    def complete(self, cid, operation, source, output):
        self.calls.append("complete")
        if self.failed == "complete-before":
            self.failed = None
            raise BackendError("BACKEND_UNAVAILABLE")
        assert cid == self.cid and operation == self.operation
        assert sha256(source).hexdigest() == self.source_hash
        assert output == source[:len(HEADER)] + bytes((source[len(HEADER)]-1, source[len(HEADER)+1]+1)) + source[len(HEADER)+2:]
        digest = sha256(output).hexdigest()
        assert self.output_hash in (None, digest)
        self.status, self.output_hash = "COMPLETED", digest
        if self.failed == "complete-after":
            self.failed = None
            raise BackendError("BACKEND_UNAVAILABLE")
        return self.receipt()


@unittest.skipUnless(os.name == "nt", "real Windows filesystem boundary")
class AutomaticCorrectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pokeapp-auto-correction-")
        self.root = Path(self.temp.name)
        (self.root / "emulator").mkdir()
        self.target = self.root / "emulator/main"
        self.target.write_bytes(saved())
        self.processes = []
        self.engine = LocalWriteEngine(self.root / "profile", Native(),
            files=WindowsWriteFiles(process_names=lambda: self.processes))
        self.verified = Mock()
        self.controller = LocalWriteController(SaveActivityGate(), lambda: str(self.target), self.engine,
            on_verified=self.verified)
        self.server = Server()
        self.flow = LauncherItemCorrections(self.controller, self.server, trainer_id=self.server.tid)

    def tearDown(self):
        for path in self.root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                path.chmod(stat.S_IWRITE | stat.S_IREAD)
        self.temp.cleanup()

    def test_corrects_exactly_one_preserves_progress_and_backups_without_confirmation(self):
        stale_listing = self.server.listed()
        self.assertEqual("COMPLETED", self.flow.apply(stale_listing)["status"])
        self.assertEqual(saved(old=1, new=4), self.target.read_bytes())
        record = self.flow.records()[0]
        local = self.engine._load(record["operation_id"])
        self.assertEqual(saved(), self.engine._backup_bytes(local))
        self.assertEqual("COMPLETED", self.flow.apply(stale_listing)["status"])
        self.assertEqual(saved(old=1, new=4), self.target.read_bytes())
        self.assertEqual(["claim", "complete"], self.server.calls)
        self.verified.assert_called_once()
        self.assertFalse(self.controller.gate.recovery_required)

    def test_open_emulator_defers_without_claim_or_pause_then_runs_after_close(self):
        self.processes.append("Lime3DS.exe")
        with self.assertRaises(WriteSafetyError) as caught:
            self.flow.apply(self.server.listed())
        self.assertEqual("EMULATOR_RUNNING", caught.exception.code)
        self.assertEqual([], self.server.calls)
        self.assertFalse(self.controller.gate.recovery_required)
        self.assertEqual(saved(), self.target.read_bytes())
        self.processes.clear()
        self.assertEqual("COMPLETED", self.flow.apply(self.server.listed())["status"])

    def test_wrong_trainer_or_game_never_claims_or_changes(self):
        for field, value in (("authorized_trainer_key", "a"*64), ("game", "X")):
            listing = self.server.listed()
            listing[field] = value
            with self.subTest(field=field), self.assertRaises(WriteSafetyError):
                self.flow.apply(listing)
        self.assertEqual([], self.server.calls)
        self.assertEqual(saved(), self.target.read_bytes())

    def test_absent_wrong_object_or_full_destination_never_claims(self):
        for source in (saved(old=0), saved(new=255)):
            self.target.write_bytes(source)
            with self.assertRaises(WriteSafetyError):
                self.flow.apply(self.server.listed())
            self.assertEqual(source, self.target.read_bytes())
        self.assertEqual([], self.server.calls)

    def test_full_bag_reuses_the_slot_freed_by_the_wrong_object(self):
        self.target.write_bytes(saved(old=1, new=0))
        inventory = self.engine.native.inventory
        def full_bag(source, items):
            read = inventory(source, items)
            read["items"]["wide_lens"]["addable"] = 0
            return read
        with patch.object(self.engine.native, "inventory", side_effect=full_bag):
            self.assertEqual("COMPLETED", self.flow.apply(self.server.listed())["status"])
        self.assertEqual(saved(old=0, new=1), self.target.read_bytes())

    def test_transient_preparation_failure_can_retry_with_a_fresh_attempt(self):
        def interrupt(point):
            if point == "backup_verified":
                raise OSError("temporary preparation fault")
        self.engine.fault_hook = interrupt
        with self.assertRaises(WriteSafetyError):
            self.flow.apply(self.server.listed())
        first = self.flow.records()[0]["operation_id"]
        self.assertEqual("REJECTED", self.engine.status(first).status)
        self.assertEqual("PENDING", self.server.status)
        self.assertFalse(self.controller.gate.recovery_required)
        self.engine.fault_hook = lambda point: None
        self.assertEqual("COMPLETED", self.flow.apply(self.server.listed())["status"])
        second = next(r["operation_id"] for r in self.flow.records() if r["state"] == "COMPLETED")
        self.assertNotEqual(first, second)
        self.assertEqual(saved(old=1, new=4), self.target.read_bytes())

    def test_unsynced_progress_rejection_keeps_sync_available(self):
        self.server.failed = "claim"
        with self.assertRaises(BackendError):
            self.flow.apply(self.server.listed())
        self.assertFalse(self.controller.gate.recovery_required)
        self.assertEqual(saved(), self.target.read_bytes())
        self.target.write_bytes(saved(progress=42))
        self.assertEqual("COMPLETED", self.flow.apply(self.server.listed())["status"])
        self.assertEqual(saved(old=1, new=4, progress=42), self.target.read_bytes())

    def test_lost_completion_before_or_after_server_commit_never_writes_twice(self):
        for failure in ("complete-before", "complete-after"):
            with self.subTest(failure=failure):
                # Each subcase has its own durable physical operation and server.
                self.server = Server()
                self.flow = LauncherItemCorrections(self.controller, self.server, trainer_id=self.server.tid)
                self.server.failed = failure
                before = self.target.read_bytes()
                self.assertEqual("WRITTEN", self.flow.apply(self.server.listed())["status"])
                after = self.target.read_bytes()
                self.assertNotEqual(before, after)
                self.assertTrue(self.controller.gate.recovery_required)
                restarted = LauncherItemCorrections(self.controller, self.server, trainer_id=self.server.tid)
                self.assertEqual([self.server.cid], restarted.settle()["completed"])
                self.assertEqual(after, self.target.read_bytes())
                self.assertFalse(self.controller.gate.recovery_required)
                self.assertEqual(1, self.server.calls.count("claim"))

    def test_crash_after_publish_recovers_same_write_and_proof(self):
        def interrupt(point):
            if point == "after_publish":
                raise OSError("synthetic interruption")
        self.engine.fault_hook = interrupt
        with self.assertRaises(WriteSafetyError):
            self.flow.apply(self.server.listed())
        self.assertEqual("RESERVED", self.server.status)
        self.engine.fault_hook = lambda point: None
        settled = self.flow.settle()
        self.assertEqual([self.server.cid], settled["completed"])
        self.assertEqual(saved(old=1, new=4), self.target.read_bytes())
        self.assertNotIn("release", self.server.calls)

    def test_prepared_operation_survives_restart_and_waits_for_emulator_close(self):
        with patch.object(self.engine, "confirm", side_effect=WriteSafetyError("EMULATOR_RUNNING")):
            with self.assertRaises(WriteSafetyError):
                self.flow.apply(self.server.listed())
        record = self.flow.pending()[0]
        self.assertEqual("AWAITING_CONFIRMATION", self.engine.status(record["operation_id"]).status)
        self.processes.append("citra.exe")
        self.assertEqual([self.server.cid], self.flow.settle()["waiting"])
        self.assertEqual(saved(), self.target.read_bytes())
        self.processes.clear()
        self.assertEqual([self.server.cid], self.flow.settle()["completed"])
        self.assertEqual(saved(old=1, new=4), self.target.read_bytes())

    def test_generic_confirmation_cannot_apply_prepared_repair(self):
        with patch.object(self.engine, "confirm", side_effect=WriteSafetyError("EMULATOR_RUNNING")):
            with self.assertRaises(WriteSafetyError):
                self.flow.apply(self.server.listed())
        record = self.flow.pending()[0]
        self.assertFalse(self.controller.state()["can_confirm"])
        with self.assertRaises(WriteSafetyError):
            self.engine.confirm(record["operation_id"], closed_emulator_confirmed=True)
        self.assertEqual(saved(), self.target.read_bytes())

    def test_another_account_never_finishes_the_original_accounts_repair(self):
        self.server.failed = "complete-before"
        self.flow.apply(self.server.listed())
        before = list(self.server.calls)
        other = LauncherItemCorrections(self.controller, self.server, trainer_id=str(uuid4()))
        self.assertEqual({"waiting": [], "completed": []}, other.settle())
        self.assertEqual(before, self.server.calls)


class RuntimeCorrectionTests(unittest.TestCase):
    def test_remote_proof_contains_exact_original_and_verified_output_bytes(self):
        session = Mock()
        sid, cid, operation = (str(uuid4()) for _ in range(3))
        remote = CorrectionRemote(session, sid)
        remote.complete(cid, operation, b"original", b"verified output")
        method, path = session.request.call_args.args
        body = session.request.call_args.kwargs["body"]
        self.assertEqual("PUT", method)
        self.assertEqual(f"/v1/launcher/seasons/{sid}/item-corrections/{cid}/complete", path)
        self.assertEqual(operation, body["operation_id"])
        self.assertEqual(b"original", base64.b64decode(body["source_base64"]))
        self.assertEqual(b"verified output", base64.b64decode(body["output_base64"]))

    def runtime(self):
        runtime = LauncherRuntime.__new__(LauncherRuntime)
        runtime._next_item_correction = 0
        runtime.write_commands = Queue()
        runtime.writes = SimpleNamespace(engine=MagicMock())
        runtime._session_usable = lambda: True
        runtime.lock = threading.RLock()
        runtime.value = {"cloud": {"data": {"season": {"id": str(uuid4())},
            "season_link": {"status": "BOUND", "identity": {"fixture": "bound"}}}}}
        runtime.session = SimpleNamespace(_principal=SimpleNamespace(trainer_id=str(uuid4())))
        runtime.receipt = object()
        runtime._patch = Mock()
        runtime._load_local = Mock()
        runtime._cloud_wake = threading.Event()
        runtime.next_cloud_refresh = 9999
        return runtime

    def test_pending_row_is_processed_automatically_and_refreshes_sync(self):
        runtime = self.runtime()
        flow = Mock()
        flow.settle.return_value = {"completed": [], "waiting": []}
        flow.remote.list.return_value = {"items": [{"id": "repair", "status": "PENDING"}]}
        flow.apply.return_value = {"status": "COMPLETED"}
        with patch("app.launcher.runtime.LauncherItemCorrections", return_value=flow), \
             patch("app.launcher.runtime.save_identity", return_value={"fixture": "bound"}):
            runtime._auto_item_correction_step()
        flow.apply.assert_called_once()
        runtime._load_local.assert_called_once()
        self.assertEqual(0, runtime.next_cloud_refresh)
        self.assertTrue(runtime._cloud_wake.is_set())

    def test_unbound_selection_never_applies_and_unsynced_source_wakes_normal_sync(self):
        runtime = self.runtime()
        flow = Mock()
        flow.settle.return_value = {"completed": [], "waiting": []}
        flow.remote.list.return_value = {"items": [{"id": "repair", "status": "PENDING"}]}
        with patch("app.launcher.runtime.LauncherItemCorrections", return_value=flow), \
             patch("app.launcher.runtime.save_identity", return_value={"fixture": "other"}):
            runtime._auto_item_correction_step()
        flow.apply.assert_not_called()
        runtime._next_item_correction = 0
        flow.apply.side_effect = BackendError("OBSERVATION_REJECTED", status=409, detail="CORRECTION_SOURCE_NOT_SYNCED")
        with patch("app.launcher.runtime.LauncherItemCorrections", return_value=flow), \
             patch("app.launcher.runtime.save_identity", return_value={"fixture": "bound"}):
            runtime._auto_item_correction_step()
        self.assertTrue(runtime._cloud_wake.is_set())

    def test_written_repair_recovers_without_cloud_cache_after_login(self):
        runtime = self.runtime()
        runtime.value = {"cloud": None}
        sid = str(uuid4())
        record = dict(season_id=sid, trainer_id=runtime.session._principal.trainer_id, state="WRITTEN")
        db = runtime.writes.engine._db.return_value.__enter__.return_value
        db.execute.return_value = MagicMock()
        db.execute.return_value.__iter__.return_value = [(json.dumps(record),)]
        flow = Mock()
        flow.settle.return_value = {"completed": ["repair"], "waiting": []}
        with patch("app.launcher.runtime.LauncherItemCorrections", return_value=flow):
            runtime._auto_item_correction_step()
        flow.settle.assert_called_once()
        flow.remote.list.assert_not_called()
        runtime._load_local.assert_called_once()
        self.assertTrue(runtime._cloud_wake.is_set())


if __name__ == "__main__":
    unittest.main()
