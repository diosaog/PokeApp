"""One server-authorized replacement of a mistakenly delivered Shop object.

Automatic does not bypass the ordinary writer: verified independent backup,
closed emulator, exact current bytes, paired permit, native readback and a
durable journal still own every physical step. A written correction is only
completed; it is never released or repeated after a lost response/restart.
"""

import base64
import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from app.launcher.backend import BackendError
from app.launcher.write_engine import PairedApplyPermit, WriteIntent
from app.launcher.write_files import WriteSafetyError

KIND = "correct_item_delivery"
SETTLED = ("COMPLETED", "RELEASED")
NOTICE = "PokeApp está terminando de corregir un objeto entregado por error. Mantén el emulador cerrado; la copia original se conserva."


class CorrectionRemote:
    def __init__(self, session, season_id):
        self.session, self.sid = session, str(UUID(season_id))

    def _path(self, correction_id=None, step=""):
        base = f"/v1/launcher/seasons/{self.sid}/item-corrections"
        return base if correction_id is None else f"{base}/{UUID(correction_id)}{step}"

    def list(self):
        return self.session.request("GET", self._path())

    def claim(self, correction_id, operation_id, source_sha256, game):
        return self.session.request("PUT", self._path(correction_id, "/claim"), body={
            "operation_id": operation_id, "source_sha256": source_sha256, "game": game})

    def release(self, correction_id, operation_id):
        return self.session.request("PUT", self._path(correction_id, "/release"), body={
            "operation_id": operation_id})

    def complete(self, correction_id, operation_id, source, output):
        return self.session.request("PUT", self._path(correction_id, "/complete"), body={
            "operation_id": operation_id,
            "source_base64": base64.b64encode(source).decode("ascii"),
            "output_base64": base64.b64encode(output).decode("ascii")})


class LauncherItemCorrections:
    def __init__(self, controller, remote, *, trainer_id):
        self.controller, self.remote, self.engine = controller, remote, controller.engine
        self.sid, self.tid = remote.sid, str(UUID(trainer_id))
        if self.engine is None or not self.engine.allows(KIND):
            raise WriteSafetyError("ITEM_CORRECTION_DISABLED")
        with self.engine._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS correction_bindings (id TEXT PRIMARY KEY,record TEXT NOT NULL)")

    def records(self):
        with self.engine._db() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT record FROM correction_bindings")]

    def pending(self):
        return [r for r in self.records() if r["state"] not in SETTLED
                and r["season_id"] == self.sid and r["trainer_id"] == self.tid]

    def _state(self, record, state):
        record.update(state=state, updated_at=datetime.now(UTC).isoformat())
        with self.engine._db() as db:
            db.execute("INSERT INTO correction_bindings(id,record) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET record=excluded.record",
                       (record["operation_id"], json.dumps(record, sort_keys=True, separators=(",", ":"))))
        self._gate()

    def _gate(self):
        self.controller.gate.recovery_required = (
            any(r["state"] not in SETTLED for r in self.records())
            or any(r.status in ("PREPARED", "RECOVERY_REQUIRED") for r in self.engine.pending())
            or self.controller._transfer_notice() is not None)

    @staticmethod
    def _receipt(data, record, status, *, operation=True):
        if (not isinstance(data, dict) or data.get("id") != record["correction_id"]
            or data.get("purchase_id") != record["purchase_id"] or data.get("status") != status
            or (operation and data.get("operation_id") != record["operation_id"])):
            raise WriteSafetyError("ITEM_CORRECTION_RECEIPT_MISMATCH")

    def _local(self, record):
        try:
            return self.engine._load(record["operation_id"])
        except WriteSafetyError as error:
            if error.code == "WRITE_OPERATION_NOT_FOUND":
                return None
            raise

    def _release(self, record):
        data = self.remote.release(record["correction_id"], record["operation_id"])
        self._receipt(data, record, "PENDING", operation=False)
        self._state(record, "RELEASED")

    def _abandon(self, record):
        local = self._local(record)
        if local and local.get("commit_started"):
            raise WriteSafetyError("ITEM_CORRECTION_RECOVERY_REQUIRED")
        if local and local["status"] == "AWAITING_CONFIRMATION":
            self.engine.cancel_paired_prepared(record["operation_id"],
                paired_permit=PairedApplyPermit(record["operation_id"]))
        self._release(record)

    def _complete(self, record):
        local = self._local(record)
        if not local or local["status"] != "APPLIED_VERIFIED":
            raise WriteSafetyError("ITEM_CORRECTION_RECOVERY_REQUIRED")
        intent = WriteIntent.create(**record["intent"])
        source = self.engine._backup_bytes(local)
        prepared = self.engine.native.prepare(source, intent)
        if prepared.output_hash != local["output_hash"]:
            raise WriteSafetyError("ITEM_CORRECTION_RECOVERY_REQUIRED")
        self.engine.native.verify(source, prepared.output, intent, prepared)
        receipt = self.remote.complete(record["correction_id"], record["operation_id"], source, prepared.output)
        self._receipt(receipt, record, "COMPLETED")
        if (receipt.get("source_sha256") != intent.expected_sha256
            or receipt.get("output_sha256") != prepared.output_hash):
            raise WriteSafetyError("ITEM_CORRECTION_RECEIPT_MISMATCH")
        self._state(record, "COMPLETED")
        return receipt

    def settle(self):
        with self.controller._operation(recovery=True):
            return self._settle()

    def _settle(self):
        waiting, completed = [], []
        for record in self.pending():
            try:
                local = self._local(record)
                if local and local["status"] in ("PREPARED", "RECOVERY_REQUIRED"):
                    # Read/reconcile only: never replace or restore automatically.
                    self.controller._record(self.engine.reconcile(record["operation_id"]))
                    local = self._local(record)
                status = local["status"] if local else None
                if status == "APPLIED_VERIFIED":
                    self._complete(record)
                    completed.append(record["correction_id"])
                elif status in (None, "REJECTED", "RESTORED_VERIFIED"):
                    self._release(record)
                elif status == "AWAITING_CONFIRMATION" and not local.get("commit_started"):
                    # The server claim and exact staged intent survive restart.
                    # Resume that same authorized change, never construct another.
                    if not self.controller.selected() or str(Path(self.controller.selected()).absolute()) != record["path"]:
                        waiting.append(record["correction_id"])
                        continue
                    self.engine.files.assert_closed(True)
                    intent = WriteIntent.create(**record["intent"])
                    claimed = self.remote.claim(record["correction_id"], record["operation_id"],
                        intent.expected_sha256, intent.game)
                    self._receipt(claimed, record, "RESERVED")
                    applied = self.engine.confirm(record["operation_id"], closed_emulator_confirmed=True,
                        paired_permit=PairedApplyPermit(record["operation_id"]))
                    self.controller._record(applied)
                    if applied.status != "APPLIED_VERIFIED" or applied.current_matches_receipt is not True:
                        raise WriteSafetyError("ITEM_CORRECTION_RECOVERY_REQUIRED")
                    self._complete(record)
                    completed.append(record["correction_id"])
                else:
                    waiting.append(record["correction_id"])
            except (BackendError, WriteSafetyError):
                waiting.append(record["correction_id"])
        self._gate()
        return {"waiting": waiting, "completed": completed}

    def apply(self, correction):
        # This release has exactly one authorized identity replacement. A server
        # row cannot turn this automatic flow into a general inventory editor.
        if (correction.get("from_item"), correction.get("to_item")) != ("zoom_lens", "wide_lens"):
            raise WriteSafetyError("ITEM_CORRECTION_UNSUPPORTED")
        cid, purchase = str(UUID(correction["id"])), str(UUID(correction["purchase_id"]))
        with self.controller._operation(recovery=True):
            self._settle()
            if any(r["correction_id"] == cid and r["state"] == "COMPLETED" for r in self.records()
                   if r["season_id"] == self.sid and r["trainer_id"] == self.tid):
                return {"status": "COMPLETED", "id": cid}
            if (any(r["state"] not in SETTLED for r in self.records())
                or self.engine.pending() or self.controller._transfer_notice() is not None):
                raise WriteSafetyError("ITEM_CORRECTION_RECOVERY_REQUIRED")
            if correction.get("status") != "PENDING":
                return {"status": correction.get("status"), "id": cid}
            if not self.controller.selected():
                raise WriteSafetyError("NO_SELECTED_WRITE_TARGET")
            self.engine.files.assert_closed(True)
            path = Path(self.controller.selected())
            source = self.engine.files.read_path(path)
            read = self.engine.native.inventory(source, ("zoom_lens", "wide_lens"))
            if (read["source_sha256"] != sha256(source).hexdigest()
                or read["game"] != correction.get("game")
                or read["trainer_key"] != correction.get("authorized_trainer_key")):
                raise WriteSafetyError("ITEM_CORRECTION_OTHER_SAVE")
            old, new = read["items"]["zoom_lens"], read["items"]["wide_lens"]
            if old["count"] < 1:
                raise WriteSafetyError("ITEM_CORRECTION_OBJECT_MISSING")
            if new["max"] == 0 or new["count"] >= new["max"]:
                raise WriteSafetyError("INVENTORY_FULL")
            intent = WriteIntent.create(game=read["game"], trainer_key=read["trainer_key"],
                expected_sha256=read["source_sha256"], mutation={
                    "kind": KIND, "from_item": "zoom_lens", "to_item": "wide_lens",
                    "expected_from_count": old["count"], "expected_to_count": new["count"],
                    "purchase_id": purchase, "correction_id": cid, "attempt": str(uuid4())})
            record = dict(correction_id=cid, purchase_id=purchase, operation_id=intent.operation_id,
                season_id=self.sid, trainer_id=self.tid, path=str(path.absolute()),
                intent=intent.to_payload(), created_at=datetime.now(UTC).isoformat())
            self._state(record, "CLAIMING")
            try:
                reserved = self.remote.claim(cid, intent.operation_id, intent.expected_sha256, intent.game)
            except BackendError as error:
                if error.status in (403, 404, 409, 422):
                    self._state(record, "RELEASED")
                raise
            self._receipt(reserved, record, "RESERVED")
            if reserved.get("source_sha256") != intent.expected_sha256:
                raise WriteSafetyError("ITEM_CORRECTION_RECEIPT_MISMATCH")
            self._state(record, "RESERVED")
            try:
                prepared = self.engine.prepare(self.engine.enroll(path), intent, closed_emulator_confirmed=True)
                if prepared.status != "AWAITING_CONFIRMATION":
                    raise WriteSafetyError(prepared.error or "NATIVE_VERIFICATION_FAILED")
                applied = self.engine.confirm(intent.operation_id, closed_emulator_confirmed=True,
                    paired_permit=PairedApplyPermit(intent.operation_id))
            except Exception:
                local = self._local(record)
                if not local or local["status"] == "REJECTED":
                    self._abandon(record)
                raise
            self.controller._record(applied)
            if applied.status == "REJECTED":
                self._release(record)
                raise WriteSafetyError(applied.error or "NATIVE_VERIFICATION_FAILED")
            if applied.status != "APPLIED_VERIFIED" or applied.current_matches_receipt is not True:
                raise WriteSafetyError("ITEM_CORRECTION_RECOVERY_REQUIRED")
            self._state(record, "WRITTEN")
            try:
                self._complete(record)
                status = "COMPLETED"
            except BackendError:
                status = "WRITTEN"
            return {"status": status, "id": cid, "game": intent.game}
