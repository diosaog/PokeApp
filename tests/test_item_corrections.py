"""Server proof, owner scope, and no rewind for automatic delivery corrections."""

import base64
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.dependencies import ApiContainer
from app.api.main import create_app
from app.api.models import AuthenticatedPrincipal
from app.api.security import require_enabled_principal
from app.application.item_corrections import ItemCorrections
from app.repositories.supabase.season_admin import SeasonAdminRejected
from app.save_parser.writer import NativeWriteError
from app.repositories.supabase.save_audit import SupabaseSaveAuditRepository


class CorrectionServiceTests(unittest.TestCase):
    def setUp(self):
        self.sid, self.tid, self.cid, self.pid, self.op, self.head_id = [str(uuid4()) for _ in range(6)]
        self.source, self.output = b"original", b"verified corrected"
        self.row = dict(id=self.cid, purchase_id=self.pid, season_id=self.sid, trainer_id=self.tid,
            from_item="zoom_lens", to_item="wide_lens", game="Y", authorized_trainer_key="a"*64,
            status="RESERVED", operation_id=self.op, source_sha256=sha256(self.source).hexdigest(),
            output_sha256=None, cloud_source_sha256=sha256(self.source).hexdigest(), cloud_output_sha256=None,
            claimed_save_file_id=self.head_id)
        self.repo = Mock()
        self.repo.execute.side_effect = self.execute
        self.repo.current.return_value = dict(id=self.head_id, sha256=sha256(self.source).hexdigest())
        self.repo.read_source.return_value = self.source
        self.ingestion = Mock()
        self.ingestion.parser.version = "fixture/1"
        self.ingestion.parser.parse.return_value = Mock()
        self.ingestion.receive.return_value = SimpleNamespace(is_current=True)
        self.native = Mock()
        self.native.inventory.return_value = dict(game="Y", trainer_key="a"*64, items={
            "zoom_lens": {"count": 1}, "wide_lens": {"count": 0}})
        self.native.prepare.return_value = SimpleNamespace(output=self.output)
        self.native.verify.side_effect = self.verify
        self.service = ItemCorrections(self.repo, self.ingestion, self.native)

    def execute(self, operation, sid, tid, **values):
        self.assertEqual((self.sid, self.tid), (sid, tid))
        if operation in ("complete", "cloud"):
            self.row.update(values)
            if operation == "complete": self.row["status"] = "COMPLETED"
            else: self.row["cloud_output_sha256"] = values["output_sha256"]
        return deepcopy(self.row)

    def verify(self, source, output, intent, prepared):
        if output != self.output:
            raise NativeWriteError("UNEXPECTED_DIFF")

    def complete(self, output=None):
        return self.service.complete(self.sid, self.tid, self.cid, self.op, self.source,
                                     self.output if output is None else output)

    def test_native_proof_is_checked_before_normal_ingestion(self):
        with unittest.mock.patch("app.application.item_corrections.observation_digest", return_value="d"*64):
            result = self.complete()
        self.assertEqual("COMPLETED", result["status"])
        self.native.verify.assert_called_once()
        self.assertEqual(self.head_id, self.ingestion.receive.call_args.args[3])
        self.assertEqual(self.output, self.ingestion.receive.call_args.args[-1])
        self.repo.sync_personal.assert_called_once()

    def test_altered_native_output_never_changes_the_cloud_save(self):
        with self.assertRaises(NativeWriteError): self.complete(b"edited Pokemon")
        self.ingestion.receive.assert_not_called()

    def test_changed_game_or_trainer_never_prepares_or_registers(self):
        self.native.inventory.return_value["trainer_key"] = "b"*64
        with self.assertRaises(SeasonAdminRejected): self.complete()
        self.native.prepare.assert_not_called()
        self.ingestion.receive.assert_not_called()

    def test_a_more_recent_cloud_save_is_never_rewound(self):
        self.repo.current.return_value = dict(id=str(uuid4()), sha256="b"*64)
        with self.assertRaises(SeasonAdminRejected): self.complete()
        self.ingestion.receive.assert_not_called()

    def test_completed_replay_returns_receipt_without_touching_newer_progress(self):
        self.row.update(status="COMPLETED", output_sha256=sha256(self.output).hexdigest())
        self.repo.current.return_value = dict(id=str(uuid4()), sha256="c"*64)
        self.assertEqual("COMPLETED", self.complete()["status"])
        self.native.prepare.assert_not_called()
        self.ingestion.receive.assert_not_called()
        with self.assertRaises(SeasonAdminRejected): self.complete(b"another result")

    def test_wrong_operation_or_source_cannot_complete(self):
        self.row["operation_id"] = str(uuid4())
        with self.assertRaises(SeasonAdminRejected): self.complete()
        self.native.prepare.assert_not_called()

    def test_already_registered_output_is_not_uploaded_again(self):
        self.repo.current.return_value = dict(id=str(uuid4()), sha256=sha256(self.output).hexdigest())
        self.assertEqual("COMPLETED", self.complete()["status"])
        self.native.verify.assert_called_once()
        self.ingestion.receive.assert_not_called()

    def test_operator_cloud_repair_keeps_the_local_correction_pending(self):
        self.row.update(status="PENDING", operation_id=None, source_sha256=None)
        with unittest.mock.patch("app.application.item_corrections.observation_digest", return_value="d"*64):
            result = self.service.apply_cloud(self.sid, self.tid, self.cid)
        self.assertEqual("PENDING", result["status"])
        self.assertEqual(sha256(self.output).hexdigest(), result["cloud_output_sha256"])

    def test_operator_cloud_repair_requires_the_queued_exact_source(self):
        self.repo.current.return_value["sha256"] = "f"*64
        with self.assertRaises(SeasonAdminRejected):
            self.service.apply_cloud(self.sid, self.tid, self.cid)
        self.ingestion.receive.assert_not_called()

    def test_operator_recovers_exact_registered_result_after_lost_cloud_receipt(self):
        self.repo.current.return_value["sha256"] = sha256(self.output).hexdigest()
        result = self.service.apply_cloud(self.sid, self.tid, self.cid)
        self.assertEqual(sha256(self.output).hexdigest(), result["cloud_output_sha256"])
        self.ingestion.receive.assert_not_called()
        self.repo.sync_personal.assert_called_once()


class CorrectionApiTests(unittest.TestCase):
    def setUp(self):
        self.sid, self.tid, self.cid, self.op = [str(uuid4()) for _ in range(4)]
        self.service = Mock()
        self.service.listing.return_value = {"items": [dict(id=self.cid, status="PENDING", reason="PRIVATE", cloud_source_sha256="PRIVATE")]}
        app = create_app(container=ApiContainer(item_correction_service=self.service))
        app.dependency_overrides[require_enabled_principal] = lambda: AuthenticatedPrincipal(
            trainer_id=self.tid, display_name="Owner", is_admin=False, globally_enabled=True)
        self.client = TestClient(app)
        self.path = f"/v1/launcher/seasons/{self.sid}/item-corrections"

    def test_list_uses_authenticated_owner_and_drops_private_operator_fields(self):
        response = self.client.get(self.path)
        self.assertEqual(200, response.status_code)
        self.service.listing.assert_called_once_with(self.sid, self.tid)
        self.assertNotIn("PRIVATE", response.text)

    def test_client_cannot_choose_another_trainer_or_queue_a_correction(self):
        response = self.client.put(self.path+f"/{self.cid}/claim", json={
            "operation_id": self.op, "source_sha256": "a"*64, "game": "Y", "trainer_id": str(uuid4())})
        self.assertEqual(422, response.status_code)
        self.assertEqual(405, self.client.post(self.path, json={}).status_code)
        self.service.claim.assert_not_called()

    def test_completion_requires_actual_valid_base64_proof(self):
        response = self.client.put(self.path+f"/{self.cid}/complete", json={
            "operation_id": self.op, "source_base64": "not base64", "output_base64": "also not base64"})
        self.assertEqual(422, response.status_code)
        self.service.complete.assert_not_called()

    def test_completion_passes_actual_bytes_and_authenticated_identity(self):
        self.service.complete.return_value = dict(id=self.cid, status="COMPLETED")
        response = self.client.put(self.path+f"/{self.cid}/complete", json={
            "operation_id": self.op, "source_base64": base64.b64encode(b"source").decode(),
            "output_base64": base64.b64encode(b"output").decode()})
        self.assertEqual(200, response.status_code)
        self.service.complete.assert_called_once_with(self.sid, self.tid, self.cid, self.op, b"source", b"output")


class CorrectionAuditTests(unittest.TestCase):
    def test_queued_purchase_proven_repair_credits_one_lupa_without_an_extra_purchase(self):
        from test_save_audit import compare, payload, bag, EARLY, MIDDLE, LATE

        cid = str(uuid4())
        client = Mock()
        client.rpc.return_value.execute.return_value.data = {"operations": {"deliveries": []}}
        client.table.return_value.select.return_value.eq.return_value.eq.return_value.execute.return_value.data = [
            dict(id=cid, created_at=MIDDLE, cloud_applied_at=None, completed_at=None)]
        context = SupabaseSaveAuditRepository(client).context(str(uuid4()), str(uuid4()), str(uuid4()))
        result = compare(payload(), payload(), context["operations"], before_bag=bag(i276=1), after_bag=bag(i265=1))
        self.assertEqual([], result["notices"])
        self.assertEqual([cid], result["credited_deliveries"])


if __name__ == "__main__": unittest.main()
