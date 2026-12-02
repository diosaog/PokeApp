"""Closed-save badge rewards: current progress, durable exactly-once handoff.

Synthetic bytes use the real Windows file identity, backup and write journal.
No account, emulator, actual game save or live service is used.
"""

import os
from pathlib import Path
import stat
import tempfile
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from app.launcher.backend import BackendError
from app.launcher.badge_eggs import (
    BadgeEggRemote, RewardEggRemote, KIND, LauncherBadgeEggs, QuietClosedSave, pending_badge_eggs,
    qualified_emulator_path,
)
from app.launcher.save_activity import SaveActivityGate
from app.launcher.write_control import LocalWriteController
from app.launcher.write_engine import LocalWriteEngine, PreparedNative, WriteIntent
from app.launcher.write_files import WindowsWriteFiles, WriteSafetyError
from app.launcher.journal import LocalReceipt
from app.launcher.runtime import LauncherRuntime, save_identity
from app.save_parser.models import SaveFingerprint
try:
    from tests.phase9_fixtures import observed
except ModuleNotFoundError:  # unittest discovery also puts tests/ on sys.path
    from phase9_fixtures import observed

KEY = sha256(b"badge egg fixture trainer").hexdigest()
HEADER = b"POKEAPP-BADGE-EGG-FIXTURE"
OFFSET = len(HEADER) + 2


def saved(*, progress=41, slots=None, game="Y"):
    return HEADER + bytes((0 if game == "Y" else 1, progress)) + bytes(slots or [0] * 30) + b"untouched team/bag/boxes" + b"\0" * 32


class Native:
    def egg_reward_capacity(self, source):
        assert source.startswith(HEADER)
        slots = source[OFFSET:OFFSET + 30]
        return dict(game="Y" if source[len(HEADER)] == 0 else "X", trainer_key=KEY,
            source_sha256=sha256(source).hexdigest(), box_index=5,
            slot_index=slots.index(0) if 0 in slots else None, can_insert=0 in slots)

    def validate_original(self, source, intent):
        read = self.egg_reward_capacity(source)
        assert (read["game"], read["trainer_key"], read["source_sha256"]) == (intent.game, intent.trainer_key, intent.expected_sha256)

    def prepare(self, source, intent):
        self.validate_original(source, intent)
        assert intent.mutation["kind"] == KIND
        read = self.egg_reward_capacity(source)
        if not read["can_insert"]:
            raise WriteSafetyError("EGG_REWARD_BOX_FULL")
        position = OFFSET + read["slot_index"]
        output = source[:position] + bytes((42,)) + source[position + 1:]
        return PreparedNative(output, intent.game, KEY, sha256(source).hexdigest(),
            sha256(output).hexdigest(), dict(intent.mutation, box_index=5, slot_index=read["slot_index"]),
            {"fixture_writer": True})

    def verify(self, source, output, intent, prepared):
        assert self.prepare(source, intent).output == output


class Server:
    def __init__(self, source):
        self.sid, self.tid, self.rid, self.revision = (str(uuid4()) for _ in range(4))
        self.current, self.claimed_source = source, None
        self.status, self.operation = "PENDING", None
        self.intent, self.output_hash = None, None
        self.released, self.calls = set(), []
        self.fail, self.before_claim, self.after_claim = None, lambda: None, lambda: None
        self.seed = "a" * 64

    def listing(self):
        return dict(season_id=self.sid, trainer_id=self.tid,
            source_sha256=sha256(self.current).hexdigest(), identity_revision_id=self.revision,
            items=[dict(reward_id=self.rid, threshold=2, status=self.status)])

    def list(self):
        self.calls.append("list")
        return self.listing()

    def receipt(self, *, operation=None, released=False):
        return dict(reward_id=self.rid, season_id=self.sid, trainer_id=self.tid,
            threshold=2, status="PENDING" if released else self.status,
            operation_id=operation or self.operation, source_sha256=self.intent.expected_sha256 if self.intent else None,
            identity_revision_id=self.revision, intent=self.intent.to_payload() if self.intent else None,
            output_sha256=self.output_hash, claim_released=released)

    def claim(self, rid, operation, source, revision):
        self.calls.append("claim")
        self.before_claim()
        assert rid == self.rid and revision == self.revision
        if self.fail == "claim-before":
            self.fail = None
            raise BackendError("BACKEND_UNAVAILABLE")
        if source != sha256(self.current).hexdigest():
            raise BackendError("SAVE_REJECTED", status=409, detail="EGG_SOURCE_NOT_SYNCED")
        if self.status == "RESERVED" and operation != self.operation:
            raise BackendError("SAVE_REJECTED", status=409, detail="EGG_CLAIMED")
        self.status, self.operation, self.claimed_source = "RESERVED", operation, self.current
        self.intent = WriteIntent.create(game="Y", trainer_key=KEY, expected_sha256=source, mutation={
            "kind": KIND, "reward_id": rid, "species_id": 1,
            "egg_seed": self.seed, "awarded_on": "2026-12-01"})
        self.after_claim()
        if self.fail == "claim-after":
            self.fail = None
            raise BackendError("BACKEND_UNAVAILABLE")
        return self.receipt()

    def get(self, rid, operation):
        self.calls.append("get")
        assert rid == self.rid
        if operation in self.released:
            return self.receipt(operation=operation, released=True)
        if operation != self.operation:
            raise BackendError("SAVE_REJECTED", status=404)
        return self.receipt()

    def release(self, rid, operation):
        self.calls.append("release")
        assert rid == self.rid and operation == self.operation and self.status != "COMPLETED"
        self.released.add(operation)
        self.status = "PENDING"
        return self.receipt(operation=operation, released=True)

    def complete(self, rid, operation, output):
        self.calls.append("complete")
        assert rid == self.rid and operation == self.operation
        if self.fail == "complete-before":
            self.fail = None
            raise BackendError("BACKEND_UNAVAILABLE")
        prepared = Native().prepare(self.claimed_source, self.intent)
        assert output == prepared.output
        assert self.output_hash in (None, prepared.output_hash)
        self.status, self.output_hash, self.current = "COMPLETED", prepared.output_hash, output
        if self.fail == "complete-after":
            self.fail = None
            raise BackendError("BACKEND_UNAVAILABLE")
        return self.receipt()


@unittest.skipUnless(os.name == "nt", "real Windows identity/namespace boundary")
class BadgeEggCoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pokeapp-badge-eggs-")
        self.root = Path(self.temp.name)
        (self.root / "emulator").mkdir()
        self.target = self.root / "emulator/main"
        self.target.write_bytes(saved())
        self.selection = str(self.target)
        self.processes, self.now = [], 0.0
        self.engine = LocalWriteEngine(self.root / "profile", Native(), files=WindowsWriteFiles(process_names=lambda: self.processes))
        self.invalidated = Mock()
        self.controller = LocalWriteController(SaveActivityGate(), lambda: self.selection, self.engine, on_verified=self.invalidated)
        self.server = Server(saved())
        self.stopping = False
        self.context = True
        self.owner = self.server.tid
        self.flow = self.new_flow()

    def new_flow(self):
        return LauncherBadgeEggs(self.controller, self.server, trainer_id=self.server.tid,
            clock=lambda: self.now, stop=lambda: self.stopping, context_check=lambda: self.context,
            recovery_context_check=lambda: self.owner == self.server.tid)

    def tearDown(self):
        for path in self.root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                path.chmod(stat.S_IREAD | stat.S_IWRITE)
        self.temp.cleanup()

    def poll(self, canonical=None):
        return self.flow.poll(game="Y", trainer_key=KEY, canonical_receipt=canonical or (
            lambda digest: digest == sha256(self.server.current).hexdigest()))

    def mature(self):
        self.assertEqual("QUIET_WAIT", self.poll()["status"])
        self.now += 5
        return self.poll()

    def test_quiet_window_then_one_egg_preserves_current_progress_and_backup(self):
        self.assertEqual("COMPLETED", self.mature()["status"])
        expected = saved(slots=[42] + [0] * 29)
        self.assertEqual(expected, self.target.read_bytes())
        record = self.flow.records()[0]
        self.assertNotEqual(record["operation_id"], record["engine_operation_id"])
        self.assertEqual(saved(), self.engine._backup_bytes(self.engine._load(record["engine_operation_id"])))
        self.assertFalse(self.controller.gate.recovery_required)
        self.assertEqual("QUIET_WAIT", self.poll()["status"])
        self.now += 5
        self.assertEqual("IDLE", self.poll()["status"])
        self.assertEqual(1, self.server.calls.count("claim"))
        self.assertEqual(expected, self.target.read_bytes())

    def test_open_emulator_and_process_enumeration_uncertainty_never_claim(self):
        for name in ("lime-qt.exe", "azahar.exe", "citra-qt.exe"):
            self.processes[:] = [name]
            self.now += 20
            self.assertEqual("QUIET_WAIT", self.poll()["status"])
        self.processes.clear()
        self.assertEqual("QUIET_WAIT", self.poll()["status"])
        self.now += 4.99
        self.assertEqual("QUIET_WAIT", self.poll()["status"])
        self.assertFalse(self.controller.gate.recovery_required)
        self.assertEqual([], self.server.calls)
        with patch.object(self.engine.files, "process_names", side_effect=OSError("unavailable")):
            self.now += 5
            self.assertEqual("QUIET_WAIT", self.poll()["status"])
        self.assertEqual(saved(), self.target.read_bytes())

    def test_most_recent_stable_resave_requires_its_own_canonical_receipt(self):
        self.assertEqual("QUIET_WAIT", self.poll()["status"])
        self.now = 4
        current = saved(progress=89)
        self.target.write_bytes(current)
        self.assertEqual("QUIET_WAIT", self.poll()["status"])
        self.now = 8.99
        self.assertEqual("QUIET_WAIT", self.poll()["status"])
        self.now = 9
        self.assertEqual("NEEDS_SYNC", self.poll()["status"])
        self.assertEqual([], self.server.calls)
        self.assertEqual(current, self.target.read_bytes())
        self.server.current = current  # ordinary trusted sync, not a local cloud restore
        self.assertEqual("COMPLETED", self.poll()["status"])
        self.assertEqual(saved(progress=89, slots=[42] + [0] * 29), self.target.read_bytes())

    def test_old_cached_receipt_does_not_override_fresh_server_source(self):
        self.poll()
        self.now += 5
        self.server.current = saved(progress=90)
        # A previously current immutable receipt may still say is_current=True.
        # The fresh server listing must agree with the actual closed file too.
        self.assertEqual("NEEDS_SYNC", self.poll(canonical=lambda digest: True)["status"])
        self.assertEqual(0, self.server.calls.count("claim"))
        self.assertEqual(saved(), self.target.read_bytes())
        self.assertFalse(self.controller.gate.recovery_required)

    def test_blocked_old_reward_does_not_starve_a_later_eligible_threshold(self):
        listing = self.server.listing
        def with_blocked():
            data = listing()
            data["items"].insert(0, dict(reward_id=str(uuid4()), threshold=2,
                status="PENDING", blocked_reason="SPECIES_NO_LONGER_ELIGIBLE"))
            return data
        with patch.object(self.server, "listing", side_effect=with_blocked):
            self.assertEqual("COMPLETED", self.mature()["status"])
        self.assertEqual(self.server.rid, self.flow.records()[0]["reward_id"])

    def test_replaced_same_bytes_or_metadata_only_touch_restarts_quiet_window(self):
        self.poll()
        replacement = self.target.with_name("new-main")
        replacement.write_bytes(saved())
        os.replace(replacement, self.target)
        self.now = 5
        self.assertEqual("QUIET_WAIT", self.poll()["status"])
        self.now = 9
        before = self.target.stat()
        os.utime(self.target, ns=(before.st_atime_ns, before.st_mtime_ns + 10000000))
        self.assertEqual("QUIET_WAIT", self.poll()["status"])
        self.now = 13.99
        self.assertEqual("QUIET_WAIT", self.poll()["status"])
        self.assertEqual([], self.server.calls)

    def test_other_game_full_box6_or_unqualified_context_never_claims_or_pauses(self):
        for source in (saved(game="X"), saved(slots=[9] * 30)):
            self.target.write_bytes(source)
            self.server.current = source
            self.flow.quiet.reset()
            self.poll()
            self.now += 5
            if source[len(HEADER)] == 1:
                with self.assertRaises(WriteSafetyError):
                    self.poll()
            else:
                self.assertEqual("BOX_FULL", self.poll()["status"])
            self.assertEqual(source, self.target.read_bytes())
            self.assertFalse(self.controller.gate.recovery_required)
        self.context = False
        with self.assertRaises(WriteSafetyError):
            self.poll()
        self.assertEqual(0, self.server.calls.count("claim"))

    def test_save_changes_or_emulator_reopens_during_claim_never_overwrite(self):
        for change in ("resave", "replace", "reopen", "selection", "stop"):
            with self.subTest(change=change):
                self.flow.quiet.reset()
                self.server.current = self.target.read_bytes()
                self.poll()
                self.now += 5
                original_selection = self.selection
                def after_claim():
                    if change == "resave": self.target.write_bytes(saved(progress=92))
                    elif change == "replace":
                        replacement = self.target.with_name("new-main")
                        replacement.write_bytes(saved(progress=93))
                        os.replace(replacement, self.target)
                    elif change == "reopen": self.processes.append("lime-qt.exe")
                    elif change == "selection": self.selection = str(self.root / "other")
                    else: self.stopping = True
                self.server.after_claim = after_claim
                before = self.target.read_bytes()
                with self.assertRaises(WriteSafetyError): self.poll()
                self.assertEqual("RESERVED" if change == "stop" else "PENDING", self.server.status)
                self.assertEqual(saved(progress=92 if change == "resave" else 93) if change in ("resave", "replace") else before,
                    self.target.read_bytes())
                self.assertEqual(change == "stop", self.controller.gate.recovery_required)
                self.selection, self.stopping = original_selection, False
                self.processes.clear()
                self.server.after_claim = lambda: None
                if change == "stop":
                    self.assertEqual([], self.flow.settle()["waiting"])
                    self.assertEqual("PENDING", self.server.status)
                    self.assertFalse(self.controller.gate.recovery_required)

    def test_resave_after_staging_abandons_only_journal_and_retries_current_bytes(self):
        self.poll()
        self.now += 5
        original_prepare = self.engine.prepare
        def mutate(*args, **kwargs):
            result = original_prepare(*args, **kwargs)
            # The engine's deny-write handle protected staging itself. Emulate
            # a real later game save after that handle has been released.
            self.target.write_bytes(saved(progress=98))
            return result
        with patch.object(self.engine, "prepare", side_effect=mutate):
            with self.assertRaises(WriteSafetyError): self.poll()
        self.assertEqual(saved(progress=98), self.target.read_bytes())
        self.assertEqual("PENDING", self.server.status)
        self.assertFalse(self.controller.gate.recovery_required)
        self.server.current = self.target.read_bytes()
        self.assertEqual("COMPLETED", self.mature()["status"])
        self.assertEqual(saved(progress=98, slots=[42] + [0] * 29), self.target.read_bytes())

    def test_lost_claim_reply_before_or_after_commit_releases_without_writing(self):
        for failure in ("claim-before", "claim-after"):
            self.flow.quiet.reset()
            self.poll()
            self.now += 5
            self.server.fail = failure
            with self.assertRaises(BackendError): self.poll()
            self.assertTrue(pending_badge_eggs(self.engine))
            self.flow = self.new_flow()  # process restart with durable nonce
            self.assertEqual([], self.flow.settle()["waiting"])
            self.assertEqual(saved(), self.target.read_bytes())
            self.assertFalse(self.controller.gate.recovery_required)
        self.assertEqual("COMPLETED", self.mature()["status"])
        self.assertEqual(1, self.target.read_bytes()[OFFSET:OFFSET + 30].count(42))

    def test_lost_completion_reply_never_delivers_twice_after_restart_or_progress(self):
        for failure in ("complete-before", "complete-after"):
            with self.subTest(failure=failure):
                self.server.fail = failure
                self.assertEqual("WRITTEN", self.mature()["status"])
                output = self.target.read_bytes()
                progressed = output[:len(HEADER) + 1] + bytes((99,)) + output[len(HEADER) + 2:]
                self.target.write_bytes(progressed)
                self.flow = self.new_flow()
                result = self.flow.settle()
                self.assertEqual([self.server.rid], result["completed"])
                self.assertEqual(progressed, self.target.read_bytes())
                self.assertEqual("COMPLETED", self.server.status)
                self.assertFalse(self.controller.gate.recovery_required)
                self.assertEqual(1, progressed[OFFSET:OFFSET + 30].count(42))
                # Reset only the synthetic grant/fixture for the next failure.
                self.target.write_bytes(saved())
                self.server = Server(saved())
                self.owner = self.server.tid
                self.flow = self.new_flow()

    def test_interruption_after_publish_recovers_exact_same_native_operation(self):
        self.poll()
        self.now += 5
        def interrupt(point):
            if point == "after_publish": raise OSError("simulated power interruption")
        self.engine.fault_hook = interrupt
        with self.assertRaises(WriteSafetyError): self.poll()
        self.assertTrue(pending_badge_eggs(self.engine))
        self.engine.fault_hook = lambda point: None
        self.flow = self.new_flow()
        self.assertEqual([self.server.rid], self.flow.settle()["completed"])
        self.assertEqual(saved(slots=[42] + [0] * 29), self.target.read_bytes())
        self.assertEqual(1, self.server.calls.count("claim"))

    def test_interruption_before_park_releases_proven_original_and_retries_same_draw_once(self):
        self.poll()
        self.now += 5
        def interrupt(point):
            if point == "before_park": raise OSError("simulated power interruption")
        self.engine.fault_hook = interrupt
        with self.assertRaises(WriteSafetyError): self.poll()
        record = self.flow.records()[0]
        self.assertTrue(self.engine._load(record["engine_operation_id"])["commit_started"])
        self.assertEqual(saved(), self.target.read_bytes())
        self.engine.fault_hook = lambda point: None
        self.flow = self.new_flow()
        self.assertEqual([], self.flow.settle()["waiting"])
        local = self.engine._load(record["engine_operation_id"])
        self.assertEqual(("REJECTED", "INTERRUPTED_WITH_ORIGINAL_PRESERVED"), (local["status"], local["error"]))
        self.assertEqual("PENDING", self.server.status)
        self.assertFalse(self.controller.gate.recovery_required)
        self.assertEqual("COMPLETED", self.mature()["status"])
        final = next(r for r in self.flow.records() if r["state"] == "COMPLETED")
        self.assertEqual(record["engine_operation_id"], final["engine_operation_id"])
        self.assertNotEqual(record["operation_id"], final["operation_id"])
        self.assertEqual("a" * 64, final["intent"]["mutation"]["egg_seed"])
        self.assertEqual(saved(slots=[42] + [0] * 29), self.target.read_bytes())

    def test_reopened_emulator_after_staging_retries_without_changing_draw_or_source(self):
        self.poll()
        self.now += 5
        original_prepare = self.engine.prepare
        def reopen(*args, **kwargs):
            result = original_prepare(*args, **kwargs)
            self.processes.append("borked3ds.exe")
            return result
        with patch.object(self.engine, "prepare", side_effect=reopen):
            with self.assertRaises(WriteSafetyError): self.poll()
        record = self.flow.records()[0]
        self.assertEqual("PENDING", self.server.status)
        self.assertEqual(saved(), self.target.read_bytes())
        self.processes.clear()
        self.assertEqual("COMPLETED", self.mature()["status"])
        completed = next(r for r in self.flow.records() if r["state"] == "COMPLETED")
        self.assertEqual(record["engine_operation_id"], completed["engine_operation_id"])
        self.assertEqual(1, self.target.read_bytes()[OFFSET:OFFSET + 30].count(42))

    def test_account_switch_during_claim_lookup_cannot_release_another_owners_nonce(self):
        self.server.fail = "claim-after"
        self.poll()
        self.now += 5
        with self.assertRaises(BackendError): self.poll()
        original = self.flow.records()[0]
        self.flow = self.new_flow()
        def switch_and_hide(*args):
            self.owner = str(uuid4())
            raise BackendError("SAVE_REJECTED", status=404)
        with patch.object(self.server, "get", side_effect=switch_and_hide):
            self.assertEqual([self.server.rid], self.flow.settle()["waiting"])
        self.assertEqual("RESERVED", self.server.status)
        self.assertEqual("CLAIMING", self.flow.records()[0]["state"])
        self.assertTrue(self.controller.gate.recovery_required)
        self.assertEqual(original["operation_id"], pending_badge_eggs(self.engine)[0]["operation_id"])
        self.owner = self.server.tid
        self.assertEqual([], self.flow.settle()["waiting"])
        self.assertEqual("PENDING", self.server.status)
        self.assertFalse(self.controller.gate.recovery_required)

    def test_account_switch_after_completion_response_keeps_original_proof_pending(self):
        self.poll()
        self.now += 5
        original_complete = self.server.complete
        def complete_and_switch(*args):
            result = original_complete(*args)
            self.owner = str(uuid4())
            return result
        with patch.object(self.server, "complete", side_effect=complete_and_switch):
            with self.assertRaises(WriteSafetyError): self.poll()
        self.assertEqual("COMPLETED", self.server.status)
        self.assertEqual("WRITTEN", self.flow.records()[0]["state"])
        self.assertTrue(self.controller.gate.recovery_required)
        self.assertEqual([self.server.rid], self.flow.settle()["waiting"])
        self.owner = self.server.tid
        self.assertEqual([self.server.rid], self.flow.settle()["completed"])
        self.assertEqual(1, self.target.read_bytes()[OFFSET:OFFSET + 30].count(42))


class BadgeEggBoundaryTests(unittest.TestCase):
    def test_only_discovered_current_sdmc_path_qualifies_and_never_switches(self):
        target = Path("C:/fixture/sdmc/Nintendo 3DS/" + "0" * 32 + "/" + "1" * 32 + "/title/00040000/00055e00/data/00000001/main")
        own = dict(path=str(target), game="Y", modified=200)
        self.assertTrue(qualified_emulator_path(str(target), "Y", [own]))
        self.assertFalse(qualified_emulator_path(str(target), "X", [own]))
        self.assertFalse(qualified_emulator_path("C:/Downloads/main", "Y", [own]))
        for modified in (200, 201, None):
            other = dict(path="C:/other/main", game="Y", modified=modified)
            self.assertFalse(qualified_emulator_path(str(target), "Y", [own, other]))
        self.assertTrue(qualified_emulator_path(str(target), "Y", [own, dict(path="C:/other/main", game="Y", modified=199)]))

    def test_remote_uses_only_own_nonce_bound_endpoints_and_output_bytes(self):
        session = Mock()
        sid, rid, operation, revision = (str(uuid4()) for _ in range(4))
        remote = BadgeEggRemote(session, sid)
        remote.claim(rid, operation, "a" * 64, revision)
        self.assertEqual({"operation_id": operation, "source_sha256": "a" * 64, "identity_revision_id": revision},
            session.request.call_args.kwargs["body"])
        remote.complete(rid, operation, b"verified output")
        session.upload.assert_called_once_with(f"/v1/launcher/seasons/{sid}/badge-eggs/{rid}/complete?operation_id={operation}", b"verified output")
        self.assertNotIn("species", str(session.request.call_args))

    def test_shared_queue_recovers_original_badge_and_roulette_operation_ids(self):
        session = Mock()
        sid, rid, operation = (str(uuid4()) for _ in range(3))
        remote = RewardEggRemote(session, sid)
        remote.get(rid, operation)
        session.request.assert_called_once_with("GET", f"/v1/launcher/seasons/{sid}/reward-eggs/{rid}?operation_id={operation}")
        remote.complete(rid, operation, b"verified output")
        session.upload.assert_called_once_with(f"/v1/launcher/seasons/{sid}/reward-eggs/{rid}/complete?operation_id={operation}", b"verified output")


SEASON = "22222222-2222-4222-8222-222222222222"
TRAINER = "11111111-1111-4111-8111-111111111111"


class BadgeEggRuntimeTests(unittest.TestCase):
    def setup_runtime(self):
        temporary = tempfile.TemporaryDirectory(prefix="pokeapp-badge-runtime-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        runtime = LauncherRuntime(self.root / "profile", Mock(),
            client=Mock(origin="https://badge-fixture.invalid"), token_store=Mock(), start=False)
        selected = self.root / "main"
        selected.write_bytes(b"runtime fixture bytes")
        runtime.receipt = LocalReceipt("fixture", 1,
            SaveFingerprint(sha256=sha256(selected.read_bytes()).hexdigest(), size=selected.stat().st_size),
            "pokeapp-reader/3;pkhex/24.11.11", observed())
        runtime._patch(selected_save=str(selected), local_status="READY", principal={"trainer_id": TRAINER},
            cloud_sync=True)
        runtime.core.config = runtime.core.config.model_copy(update={"selected_save": str(selected)})
        runtime._session_usable = Mock(return_value=True)
        runtime.session = Mock(_principal=SimpleNamespace(trainer_id=TRAINER))
        runtime.writes = Mock(engine=Mock())
        runtime.writes.engine.allows.return_value = True
        identity = save_identity(runtime.receipt)
        runtime._patch(cloud={"data": {"season": {"id": SEASON},
            "season_link": {"status": "BOUND", "identity": identity}}})
        runtime._enqueue_local = Mock()
        return runtime, selected

    def test_runtime_requires_current_local_hash_and_receipt_before_claiming(self):
        runtime, selected = self.setup_runtime()
        current_hash = sha256(selected.read_bytes()).hexdigest()
        accepted = SimpleNamespace(is_current=True, sha256=current_hash, season_id=SEASON, trainer_id=TRAINER)
        runtime.store.receipt = Mock(return_value=accepted)
        flow = Mock()
        checked = []
        def poll(**kwargs):
            checked.append(kwargs["canonical_receipt"](current_hash))
            return {"status": "NEEDS_SYNC"}
        flow.poll.side_effect = poll
        with patch("app.launcher.runtime.pending_badge_eggs", return_value=[]), \
             patch("app.launcher.runtime.LauncherBadgeEggs", return_value=flow):
            runtime._auto_badge_egg_step()
            self.assertEqual([True], checked)
            runtime._enqueue_local.assert_called_once()
            self.assertTrue(runtime._cloud_wake.is_set())
            # A local resave makes the cached parse/receipt ineligible. Only
            # the ordinary parser+official upload may make it eligible again.
            selected.write_bytes(b"new most recent local progress")
            new_hash = sha256(selected.read_bytes()).hexdigest()
            self.assertFalse(flow.poll.call_args.kwargs["canonical_receipt"](new_hash))
            accepted.is_current = False
            self.assertFalse(flow.poll.call_args.kwargs["canonical_receipt"](current_hash))
        self.assertIsNone(runtime.value["write_error"])
        self.assertIsNone(runtime.value["error"])
        self.assertNotIn("badge_egg_result", runtime.value)

    def test_offline_or_queued_write_resets_closing_window_and_never_asks_for_input(self):
        runtime, _selected = self.setup_runtime()
        flow = Mock()
        runtime._badge_egg_flows = {"old": flow}
        runtime._session_usable.return_value = False
        runtime._auto_badge_egg_step()
        flow.quiet.reset.assert_called_once()
        runtime._session_usable.return_value = True
        runtime._next_badge_eggs = 0
        runtime.write_commands.put(("existing write", {}))
        runtime._auto_badge_egg_step()
        self.assertEqual(2, flow.quiet.reset.call_count)
        runtime.session.request.assert_not_called()
        self.assertIsNone(runtime.value["write_error"])

    def test_runtime_qualifies_fresh_discovered_path_and_stops_on_selection_or_update(self):
        runtime, original = self.setup_runtime()
        selected = self.root / "sdmc/Nintendo 3DS" / ("0" * 32) / ("1" * 32) / "title/00040000/00055e00/data/00000001/main"
        selected.parent.mkdir(parents=True)
        selected.write_bytes(original.read_bytes())
        runtime.receipt = replace(runtime.receipt,
            observation=runtime.receipt.observation.model_copy(update={"game": "Y", "generation": 6}))
        runtime.core.config = runtime.core.config.model_copy(update={"selected_save": str(selected)})
        runtime._patch(cloud={"data": {"season": {"id": SEASON},
            "season_link": {"status": "BOUND", "identity": save_identity(runtime.receipt)}}})
        flow = Mock()
        flow.poll.return_value = {"status": "QUIET_WAIT"}
        found = [dict(path=str(selected), game="Y", modified=200)]
        with patch("app.launcher.runtime.pending_badge_eggs", return_value=[]), \
             patch("app.launcher.runtime.LauncherBadgeEggs", return_value=flow) as factory, \
             patch("app.launcher.discovery.discover_emulator_saves", return_value=(found, {})):
            runtime._auto_badge_egg_step()
            check = factory.call_args.kwargs["context_check"]
            self.assertTrue(check())
            found.append(dict(path="C:/competing/main", game="Y", modified=201))
            self.assertFalse(check())
            found.pop()
            runtime.stop.set()
            self.assertFalse(check())
            runtime.stop.clear()
            recover = factory.call_args.kwargs["recovery_context_check"]
            self.assertTrue(recover())
            runtime.session._principal = SimpleNamespace(trainer_id=TRAINER)
            # Even a new session for the same trainer invalidates the in-flight
            # principal snapshot, preventing an account-switch ABA race.
            self.assertFalse(recover())
            self.assertFalse(check())
            runtime.core.config = runtime.core.config.model_copy(update={"selected_save": str(original)})
            self.assertFalse(check())


if __name__ == "__main__":
    unittest.main()
