"""One audited replacement in both the accepted cloud save and the Launcher.

Only a server-queued correction for a proven wrong purchase authorizes a swap.
Completion proves actual source/output bytes independently with the native
writer, and uses the ordinary save ingestion CAS. Original saves and receipts
are retained. Claim/replay never rewinds newer progress.
"""

from hashlib import sha256
from threading import BoundedSemaphore

from app.repositories.supabase.season_admin import SeasonAdminRejected
from app.save_parser.registration import observation_digest
from app.save_parser.write_models import WriteIntent


def refuse(code):
    raise SeasonAdminRejected(code, 409)


class ItemCorrections:
    def __init__(self, repository, ingestion, native):
        self.repo, self.ingestion, self.native = repository, ingestion, native
        self.slots = BoundedSemaphore(2)

    def listing(self, sid, tid):
        return self.repo.execute("list", sid, tid)

    def claim(self, sid, tid, cid, body):
        return self.repo.execute("claim", sid, tid, id=cid, **body)

    def release(self, sid, tid, cid, operation_id):
        return self.repo.execute("release", sid, tid, id=cid, operation_id=operation_id)

    def _prepare(self, row, source):
        if (row["from_item"], row["to_item"]) != ("zoom_lens", "wide_lens"):
            refuse("CORRECTION_INVALID_PAIR")
        read = self.native.inventory(source, (row["from_item"], row["to_item"]))
        if (read["game"], read["trainer_key"]) != (row["game"], row["authorized_trainer_key"]):
            refuse("CORRECTION_WRONG_SAVE")
        mutation = dict(kind="correct_item_delivery", from_item=row["from_item"], to_item=row["to_item"],
            expected_from_count=read["items"][row["from_item"]]["count"],
            expected_to_count=read["items"][row["to_item"]]["count"],
            purchase_id=row["purchase_id"], correction_id=row["id"])
        intent = WriteIntent.create(expected_sha256=sha256(source).hexdigest(), game=read["game"],
                                    trainer_key=read["trainer_key"], mutation=mutation)
        return intent, self.native.prepare(source, intent)

    def _register(self, row, source, output, expected_id):
        sid, tid = row["season_id"], row["trainer_id"]
        observed = self.ingestion.parser.parse(output)
        digest = sha256(output).hexdigest()
        registration = self.ingestion.receive(sid, tid, digest, expected_id,
            observation_digest(observed, self.ingestion.parser.version), output)
        if not registration.is_current:
            refuse("CORRECTION_SOURCE_CHANGED")
        self.repo.sync_personal(tid, sha256(source).hexdigest(), digest, self.ingestion.parser.version, observed)

    def apply_cloud(self, sid, tid, cid):
        """Operator-only entry point; no API route exposes queue/cloud operations."""
        row = self.repo.execute("load", sid, tid, id=cid)
        head = self.repo.current(sid, tid)
        if row["cloud_output_sha256"]:
            return row
        original = dict(head, sha256=row["cloud_source_sha256"],
            storage_key=f"trusted/{tid}/{sid}/{row['cloud_source_sha256']}.sav")
        source = self.repo.read_source(original)
        _, prepared = self._prepare(row, source)
        output_hash = sha256(prepared.output).hexdigest()
        if head["sha256"] == row["cloud_source_sha256"]:
            self._register(row, source, prepared.output, head["id"])
        elif head["sha256"] == output_hash:
            # Registration may have succeeded before its response/cloud-journal
            # update was lost. Recover the exact proven result, never rewind.
            observed = self.ingestion.parser.parse(prepared.output)
            self.repo.sync_personal(tid, row["cloud_source_sha256"], output_hash,
                                    self.ingestion.parser.version, observed)
        else:
            refuse("CORRECTION_SOURCE_CHANGED")
        return self.repo.execute("cloud", sid, tid, id=cid, source_sha256=row["cloud_source_sha256"],
                                 output_sha256=output_hash)

    def complete(self, sid, tid, cid, operation_id, source, output):
        if not self.slots.acquire(blocking=False):
            raise SeasonAdminRejected("CORRECTION_VERIFIER_BUSY", 429)
        try:
            row = self.repo.execute("load", sid, tid, id=cid)
            source_hash, output_hash = sha256(source).hexdigest(), sha256(output).hexdigest()
            if row["operation_id"] != operation_id or row["source_sha256"] != source_hash:
                refuse("CORRECTION_IDEMPOTENCY_CONFLICT")
            if row["status"] == "COMPLETED":
                if row["output_sha256"] != output_hash:
                    refuse("CORRECTION_IDEMPOTENCY_CONFLICT")
                return row
            if row["status"] != "RESERVED":
                refuse("CORRECTION_NOT_RESERVED")
            intent, prepared = self._prepare(row, source)
            self.native.verify(source, output, intent, prepared)
            head = self.repo.current(sid, tid)
            if head["id"] != row["claimed_save_file_id"] and head["sha256"] != output_hash:
                refuse("CORRECTION_SOURCE_CHANGED")
            if head["sha256"] != output_hash:
                self._register(row, source, output, head["id"])
            else:
                self.repo.sync_personal(tid, source_hash, output_hash, self.ingestion.parser.version,
                                        self.ingestion.parser.parse(output))
            return self.repo.execute("complete", sid, tid, id=cid, operation_id=operation_id,
                                     source_sha256=source_hash, output_sha256=output_hash)
        finally:
            self.slots.release()
