"""Disposable snapshots only: refused uploads regain proof solely by readback.

This reproduces a conditional local dead end, not the diagnosed state of any
real player's Launcher. No live service or actual game save is used.
"""
from copy import deepcopy
from dataclasses import replace
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from app.launcher.backend import BackendError
from app.launcher.badge_eggs import QuietClosedSave
from app.launcher.runtime import save_identity
from app.launcher.trusted_sync import recover_blocked_readback
from app.launcher.write_files import WindowsWriteFiles
from tests.test_launcher_badge_eggs import BadgeEggRuntimeTests, SEASON, TRAINER


class BadgeEggReceiptRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.runtime, self.selected = BadgeEggRuntimeTests.setup_runtime(self)
        self.runtime.writes.state.return_value = {}
        self.runtime.receipt = replace(self.runtime.receipt,
            observation=self.runtime.receipt.observation.model_copy(update={"game": "Y", "generation": 6}))
        self.runtime._patch(cloud={"data": {"season": {"id": SEASON},
            "season_link": {"status": "BOUND", "identity": save_identity(self.runtime.receipt)}}})
        self.store, self.origin = self.runtime.store, self.runtime.client.origin
        self.digest = self.runtime.receipt.fingerprint.sha256
        self.store.enqueue_raw(self.origin, TRAINER, SEASON, self.runtime.receipt, self.selected.read_bytes())
        row = self.store.pending(self.origin, TRAINER)
        self.store.update(row, prepared=1, expected="original-cas-kept")
        self.store.block(row)
        self.row = self.store.blocked_receipt_candidate(self.origin, TRAINER, SEASON, self.digest)
        self.good = dict(status="registered", save_id="accepted-fixture-save", trainer_id=TRAINER,
            season_id=SEASON, sha256=self.digest, observation_digest=self.row["digest"],
            parser_version=self.runtime.receipt.parser_version, is_current=True)
        self.pc = dict(status="ready", save={"id": self.good["save_id"]})
        self.session = self.runtime.session
        self.session.request.side_effect = self.answer

    def answer(self, method, path, **kwargs):
        self.assertEqual("GET", method)
        return deepcopy(self.good if "/receipt?" in path else self.pc)

    def state(self):
        with self.store.journal.connection() as db:
            return dict(db.execute("SELECT * FROM trusted_save_outbox").fetchone())

    def recover(self, still_current=lambda: True, **overrides):
        return recover_blocked_readback(self.session, self.store, self.row,
            selected_hash=overrides.get("selected_hash", self.digest),
            parser_version=self.runtime.receipt.parser_version, still_current=still_current)

    def test_exact_current_server_receipt_recovers_local_proof_without_rearming_upload(self):
        before = self.state()
        receipt = self.recover()
        self.assertEqual(self.good["save_id"], receipt.save_id)
        self.assertEqual(2, self.session.request.call_count)
        self.session.upload.assert_not_called()
        after = self.state()
        self.assertEqual((1, 1, None), (after["blocked"], after["verified"], after["raw"]))
        for field in ("expected", "prepared", "attempts", "id", "digest"):
            self.assertEqual(before[field], after[field])
        self.assertIsNone(self.store.pending(self.origin, TRAINER))
        self.assertEqual(receipt, self.store.receipt(self.origin, TRAINER, SEASON, self.digest))

    def test_missing_noncurrent_forbidden_mismatched_and_pending_readbacks_stay_blocked(self):
        original, original_pc = deepcopy(self.good), deepcopy(self.pc)
        cases = [
            ("missing", None, None),
            ("noncurrent", {**original, "is_current": False}, None),
            ("wrong trainer", {**original, "trainer_id": "other"}, None),
            ("wrong season", {**original, "season_id": "other"}, None),
            ("wrong hash", {**original, "sha256": "0" * 64}, None),
            ("wrong digest", {**original, "observation_digest": "0" * 64}, None),
            ("wrong parser", {**original, "parser_version": "old-parser"}, None),
            ("private observation", {"trust": "client_observed"}, None),
            ("wrong PC", original, {"status": "ready", "save": {"id": "other"}}),
            ("pending PC", original, {"status": "pending", "save": {"id": original["save_id"]}}),
            ("forbidden", BackendError("FORBIDDEN", status=403), None),
        ]
        for label, raw, pc in cases:
            with self.subTest(label=label):
                before = self.state()
                self.good, self.pc = raw, original_pc if pc is None else pc
                def answer(method, path, **kwargs):
                    if "/receipt?" in path and isinstance(raw, Exception):
                        raise raw
                    return deepcopy(raw if "/receipt?" in path else self.pc)
                self.session.request.side_effect = answer
                try:
                    self.assertIsNone(self.recover())
                except (BackendError, ValueError):
                    pass
                self.assertEqual(before, self.state())
                self.session.upload.assert_not_called()

    def test_context_change_after_either_read_never_retains_proof(self):
        for checks, calls in (([True, False], 1), ([True, True, False], 2)):
            with self.subTest(checks=checks):
                before = self.state()
                self.session.request.reset_mock()
                self.assertIsNone(self.recover(still_current=Mock(side_effect=checks)))
                self.assertEqual(calls, self.session.request.call_count)
                self.assertEqual(before, self.state())

    def test_unselected_hash_or_unproven_context_never_requests_a_receipt(self):
        self.assertIsNone(self.recover(selected_hash="0" * 64))
        self.assertIsNone(self.recover(still_current=lambda: False))
        self.session.request.assert_not_called()
        self.session.upload.assert_not_called()

    def run_runtime(self, during_read=None):
        runtime = self.runtime
        self.processes = []
        quiet = QuietClosedSave(WindowsWriteFiles(process_names=lambda: self.processes), lambda: str(self.selected))
        flow = Mock(quiet=quiet, poll=Mock(return_value={"status": "NEEDS_SYNC"}))
        if during_read:
            def answer(method, path, **kwargs):
                response = self.answer(method, path, **kwargs)
                during_read(path)
                return response
            self.session.request.side_effect = answer
        with patch("app.launcher.runtime.pending_badge_eggs", return_value=[]), \
             patch("app.launcher.runtime.qualified_emulator_path", return_value=True), \
             patch("app.launcher.discovery.discover_emulator_saves", return_value=([], {})), \
             patch("app.launcher.runtime.LauncherBadgeEggs", return_value=flow):
            outcome = runtime._badge_egg_delivery_step()
        self.session.upload.assert_not_called()
        return outcome, quiet

    def test_runtime_recovers_proof_then_restarts_closed_save_quiet_window(self):
        outcome, quiet = self.run_runtime()
        self.assertEqual("SYNCING", outcome["status"])
        self.assertIsNotNone(self.store.receipt(self.origin, TRAINER, SEASON, self.digest))
        self.assertIsNone(quiet._witness)
        self.runtime._enqueue_local.assert_called_once()
        self.assertEqual(2, self.session.request.call_count)

    def test_runtime_rejects_account_binding_selection_or_file_change_between_reads(self):
        def mutate(kind):
            if kind == "principal":
                self.session._principal = SimpleNamespace(trainer_id=TRAINER)
            elif kind == "season":
                self.runtime.value["cloud"]["data"]["season"]["id"] = "other"
            elif kind == "identity":
                self.runtime.value["cloud"]["data"]["season_link"]["identity"] = {"game": "other"}
            elif kind == "mandatory":
                self.runtime.value["cloud"]["data"]["mandatory_sync"] = True
            elif kind == "selection":
                self.runtime.core.config = self.runtime.core.config.model_copy(update={"selected_save": "other"})
            elif kind == "emulator":
                self.processes.append("azahar.exe")
            elif kind == "resave":
                current = self.selected.stat()
                os.utime(self.selected, ns=(current.st_atime_ns, current.st_mtime_ns + 1000000))
            else:
                self.selected.write_bytes(b"newer disposable fixture bytes")
        initial = self.state()
        principal = self.session._principal
        config, cloud, source = self.runtime.core.config, deepcopy(self.runtime.value["cloud"]), self.selected.read_bytes()
        for stage in ("receipt", "pc"):
            for kind in ("principal", "season", "identity", "mandatory", "selection", "file", "resave", "emulator"):
                with self.subTest(stage=stage, kind=kind):
                    self.runtime._next_badge_eggs = 0
                    self.runtime._badge_egg_flows.clear()
                    self.session._principal, self.runtime.core.config = principal, config
                    self.runtime._patch(cloud=deepcopy(cloud))
                    self.selected.write_bytes(source)
                    self.run_runtime(during_read=lambda path: mutate(kind)
                        if (("/receipt?" in path) == (stage == "receipt")) else None)
                    self.assertEqual(initial, self.state())
                    self.assertIsNone(self.store.receipt(self.origin, TRAINER, SEASON, self.digest))


if __name__ == "__main__":
    unittest.main()
