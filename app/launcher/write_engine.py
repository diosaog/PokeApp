"""Durable local write protocol; only the kinds listed below reach a real save.

Neither an API/renderer JSON object nor a database right grants a mutation.
This does not certify a hostile same-user filesystem or arbitrary emulator.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections.abc import Callable
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import wraps
from hashlib import sha256
from pathlib import Path
from threading import RLock
from typing import Protocol
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from app.launcher.write_files import EnrolledTarget, WindowsWriteFiles, WriteSafetyError
from app.save_parser.write_models import PreparedNative, WriteIntent

GAMES = frozenset(("X", "Y", "OR", "AS", "SN", "MN", "US", "UM"))
# Owner decision 2026-10-28 (real tests between two players): Rare Candy and
# Heart Scale (add_item) and the two legs of a robbery (transfer_remove /
# transfer_insert) are enabled. Every one still goes through this engine:
# verified backup first, emulator closed, exact source bytes, native re-read;
# a robbery leg also needs the server's paired begin (PairedApplyPermit) and the
# hosted verifier's proofs. Which trainers may run them is decided server-side.
# test_marking never passes this switch.
# revive (owner decision 2026-11-09, Launcher 0.26.13): applied only by its
# coordinated flow (app/launcher/revive.py) after the server's claim; the comodín
# is consumed by the server once the hosted verifier has proved the result.
# 072 (owner decision 2026-10-29): deliver_item puts one paid Shop object in the
# bag; like a robbery leg it applies only with the in-process permit of the
# delivery flow, after the server reserved that purchase (app/launcher/item_delivery.py).
# max_friendship («Felicidad máxima»): owner-authorized release with Launcher
# 0.26.12 (2026-11-05). Free and unlimited like add_item, through the same
# engine: emulator closed, exact source, verified backup, native re-read.
# level_box («Caja 4», owner request 2026-12-14): free and unlimited too; its
# level is decided here from the badges of the same save (app/launcher/box_level.py).
PRODUCTION_MUTATIONS: frozenset[str] = frozenset(
    {"add_item", "deliver_item", "correct_item_delivery", "transfer_remove", "transfer_insert", "virtual_training", "max_friendship", "level_box", "revive", "grant_badge_egg"}
)
PUBLIC_READY_MUTATIONS: frozenset[str] = frozenset(
    {"add_item", "deliver_item", "correct_item_delivery", "transfer_remove", "transfer_insert", "virtual_training", "max_friendship", "level_box", "revive", "grant_badge_egg"}
)
# Applied only by their coordinated flow (PairedApplyPermit), never by the
# generic «confirm» of a prepared change.
COORDINATED_MUTATIONS: frozenset[str] = frozenset(
    {"deliver_item", "correct_item_delivery", "transfer_remove", "transfer_insert", "virtual_training", "revive", "grant_badge_egg"}
)
PENDING = ("PREPARED", "AWAITING_CONFIRMATION", "RECOVERY_REQUIRED")
# Owner decision 2026-10-26: one ordinary daily restore point per save, kept 30 days.
DAILY_RETENTION_DAYS = 30


def _serialized(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        with self._mutex:
            if self._operation_depth:
                return method(self, *args, **kwargs)
            if method.__name__ in ("prepare", "prepare_export"):
                target = args[0] if args else kwargs["target"]
                intent = args[1] if len(args) > 1 else kwargs["intent"]
                self._authorize(target, intent)
            else:
                identifier = args[0] if args else kwargs["operation_id"]
                target = self._target(self._load(identifier))
            target_key = _hash(os.path.normcase(target.path.name).encode("utf-8"))[:32]
            target_lock = target.path.parent / (
                ".pokeapp-write-" + target_key + ".lock"
            )
            with self.files.operation_lock(self.profile / "physical-write.lock"):
                # The path-derived lease also excludes other PokeApp profiles.
                # It does not claim to control external programs ignoring it.
                with (
                    nullcontext()
                    if method.__name__ == "export_backup"
                    else self.files.operation_lock(target_lock, delete_on_close=True)
                ):
                    self._operation_depth += 1
                    try:
                        return method(self, *args, **kwargs)
                    finally:
                        self._operation_depth -= 1

    return call


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _hash(data: bytes) -> str:
    return sha256(data).hexdigest()




class NativeWriter(Protocol):
    def validate_original(self, source: bytes, intent: WriteIntent) -> None: ...
    def prepare(self, source: bytes, intent: WriteIntent) -> PreparedNative: ...
    def verify(
        self,
        original: bytes,
        persisted: bytes,
        intent: WriteIntent,
        prepared: PreparedNative,
    ) -> None: ...


@dataclass(frozen=True)
class EngineeringCapability:
    """Held only by the explicit local fixture harness; never reconstructed from JSON."""

    fixture_root: Path

    @classmethod
    def for_fixture_root(cls, root: Path):
        return cls(WindowsWriteFiles().directory(root))


@dataclass(frozen=True)
class PairedApplyPermit:
    """In-process engineering permit after coordinated server begin; not an IPC DTO."""

    operation_id: str


@dataclass(frozen=True)
class WriteReceipt:
    operation_id: str
    status: str
    game: str
    error: str | None = None
    current_matches_receipt: bool | None = None
    mode: str = "apply"
    export_path: str | None = None
    applied_to_source: bool = False

    def public_status(self) -> dict:
        result = {
            "operation_id": self.operation_id,
            "status": self.status,
            "game": self.game,
            "error": self.error,
            "current_matches_receipt": self.current_matches_receipt,
        }
        if self.mode == "export" or self.status == "EXPORTED_VERIFIED":
            result.update(
                mode=self.mode,
                export_path=self.export_path,
                applied_to_source=self.applied_to_source,
            )
        return result


class LocalWriteEngine:
    def __init__(
        self,
        profile: Path,
        native: NativeWriter | None,
        *,
        files: WindowsWriteFiles | None = None,
        engineering_capability: EngineeringCapability | None = None,
        fault_hook: Callable[[str], None] | None = None,
    ):
        self.files = files or WindowsWriteFiles()
        self.profile = self.files.directory(profile, create=True)
        self.artifacts = self.files.directory(
            self.profile / "write-backups", create=True
        )
        self.database = self.profile / "physical-writes.sqlite3"
        self.native, self.capability = native, engineering_capability
        # Windows-only file primitives (msvcrt), loaded with a real engine: the
        # Linux verifier imports this module only for WriteIntent/PreparedNative.
        from app.launcher.export_files import WindowsExportFiles
        from app.launcher.handoff_files import WindowsHandoffFiles

        self.export_files = WindowsExportFiles()
        self.handoff = WindowsHandoffFiles()
        self.fault_hook = fault_hook or (lambda _stage: None)
        self.today = lambda: datetime.now().astimezone().date()  # local calendar day
        self._mutex, self._operation_depth = RLock(), 0
        self._db_check()
        with self._db() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS physical_writes "
                "(id TEXT PRIMARY KEY, record TEXT NOT NULL)"
            )

    def _db_check(self):
        self.files.path(self.profile, directory=True)
        self.files.path(self.artifacts, directory=True)
        if self.database.exists():
            self.files.path(self.database)

    @contextmanager
    def _db(self):
        self._db_check()
        connection = sqlite3.connect(self.database, timeout=5)
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("PRAGMA journal_mode=DELETE")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _load(self, operation_id: str) -> dict:
        operation_id = str(UUID(operation_id))
        with self._db() as connection:
            row = connection.execute(
                "SELECT record FROM physical_writes WHERE id=?",
                (operation_id,),
            ).fetchone()
        if row is None:
            raise WriteSafetyError("WRITE_OPERATION_NOT_FOUND")
        record = json.loads(row[0])
        if record["operation_id"] != operation_id:
            raise WriteSafetyError("WRITE_JOURNAL_INVALID")
        return record

    def _save(self, record: dict, *, insert: bool = False):
        with self._db() as connection:
            if insert:
                connection.execute(
                    "INSERT INTO physical_writes VALUES (?,?)",
                    (record["operation_id"], _json(record)),
                )
            else:
                count = connection.execute(
                    "UPDATE physical_writes SET record=? WHERE id=?",
                    (_json(record), record["operation_id"]),
                ).rowcount
                if count != 1:
                    raise WriteSafetyError("WRITE_JOURNAL_INVALID")

    @staticmethod
    def _receipt(record: dict, current_matches: bool | None = None) -> WriteReceipt:
        return WriteReceipt(
            record["operation_id"],
            record["status"],
            record["intent"]["game"],
            record.get("error"),
            current_matches,
            record.get("mode", record.get("phase", "apply")),
            record.get("final_path"),
            record.get("status") == "APPLIED_VERIFIED",
        )

    def status(self, operation_id: str) -> WriteReceipt:
        return self._receipt(self._load(operation_id))

    def target_path(self, operation_id: str) -> Path:
        """Local controller only; this path is never part of the public receipt."""
        return self._target(self._load(operation_id)).path

    def intent_for(self, operation_id: str) -> WriteIntent:
        return WriteIntent.create(**self._load(operation_id)["intent"])

    def pending(self) -> tuple[WriteReceipt, ...]:
        with self._db() as connection:
            records = [
                json.loads(row[0])
                for row in connection.execute(
                    "SELECT record FROM physical_writes ORDER BY id"
                )
            ]
        return tuple(self._receipt(row) for row in records if row["status"] in PENDING)

    def enroll(self, path: Path) -> EnrolledTarget:
        return self.files.enroll(path)

    def _authorize(self, target: EnrolledTarget, intent: WriteIntent):
        # Revalidate even if code constructed the dataclass directly.
        valid = WriteIntent.create(**intent.to_payload())
        if valid != intent:
            raise WriteSafetyError("INVALID_WRITE_INTENT")
        capability = self.capability
        kind = intent.mutation.get("kind")
        if type(capability) is not EngineeringCapability:
            if kind not in PRODUCTION_MUTATIONS or kind not in PUBLIC_READY_MUTATIONS:
                raise WriteSafetyError("PRODUCTION_WRITES_DISABLED")
            return
        if (
            kind
            not in (
                "test_marking",
                "revive",
                "transfer_remove",
                "transfer_insert",
                "add_item",
                "deliver_item",
                "correct_item_delivery",
                "virtual_training",
                "max_friendship",
                "level_box",
                "grant_badge_egg",
            )
            or target.path == capability.fixture_root
            or not target.path.is_relative_to(capability.fixture_root)
        ):
            raise WriteSafetyError("PRODUCTION_WRITES_DISABLED")
        self.files.path(capability.fixture_root, directory=True)

    def allows(self, kind) -> bool:
        if type(self.capability) is EngineeringCapability:
            return True
        return kind in PRODUCTION_MUTATIONS and kind in PUBLIC_READY_MUTATIONS

    def allows_operation(self, operation_id) -> bool:
        return self.allows(self._load(operation_id)["intent"]["mutation"]["kind"])

    def _native_prepare(self, source: bytes, intent: WriteIntent) -> PreparedNative:
        try:
            result = self.native.prepare(source, intent)
            if (
                not isinstance(result, PreparedNative)
                or result.game != intent.game
                or result.trainer_key != intent.trainer_key
                or result.source_hash != _hash(source)
                or result.output_hash != _hash(result.output)
                or len(source) != len(result.output)
                or result.output == source
                or not isinstance(result.semantic_diff, dict)
                or not result.semantic_diff
                or not isinstance(result.contract, dict)
                or not result.contract
                or len(_json(result.semantic_diff)) > 16384
                or len(_json(result.contract)) > 16384
            ):
                raise WriteSafetyError("INVALID_NATIVE_RESULT")
            self.native.verify(source, result.output, intent, result)
            return result
        except WriteSafetyError:
            raise
        except Exception:
            raise WriteSafetyError("NATIVE_VERIFICATION_FAILED") from None

    def _verify(
        self,
        original: bytes,
        persisted: bytes,
        intent: WriteIntent,
        prepared: PreparedNative,
    ):
        if (
            _hash(original) != intent.expected_sha256
            or _hash(persisted) != prepared.output_hash
        ):
            raise WriteSafetyError("ARTIFACT_HASH_CHANGED")
        try:
            self.native.verify(original, persisted, intent, prepared)
        except Exception:
            raise WriteSafetyError("NATIVE_VERIFICATION_FAILED") from None

    @staticmethod
    def _target(record: dict) -> EnrolledTarget:
        return EnrolledTarget(Path(record["target"]), record["device"], record["inode"])

    def _materials(self, record: dict) -> tuple[WriteIntent, bytes, PreparedNative]:
        intent = WriteIntent.create(**record["intent"])
        original = self._backup_bytes(record)
        prepared = PreparedNative(
            b"",
            intent.game,
            intent.trainer_key,
            intent.expected_sha256,
            record["output_hash"],
            record["semantic_diff"],
            record["contract"],
        )
        return intent, original, prepared

    def _backup_path(self, record, role="original"):
        identifier = (
            record["operation_id"]
            if role == "original"
            else str(uuid5(NAMESPACE_URL, record["operation_id"] + ":before_restore"))
        )
        return self.artifacts / (identifier + ".original")

    def _backup_bytes(self, record, role="original"):
        expected = (
            record["intent"]["expected_sha256"]
            if role == "original"
            else record["output_hash"]
        )
        try:
            data = self.files.read_path(self._backup_path(record, role))
            if len(data) != record["size"] or _hash(data) != expected:
                raise WriteSafetyError("BACKUP_INVALID")
            return data
        except (OSError, WriteSafetyError):
            raise WriteSafetyError("BACKUP_INVALID") from None

    def _validate_original(self, data, intent):
        try:
            self.native.validate_original(data, intent)
        except Exception:
            raise WriteSafetyError("NATIVE_VERIFICATION_FAILED") from None

    def backups_for(self, selected):
        """Local profile-only view. No cloud account, native process or file bytes."""
        if not selected:
            return []
        with self._db() as connection:
            records = [
                json.loads(row[0])
                for row in connection.execute(
                    "SELECT record FROM physical_writes ORDER BY id"
                )
            ]
        result = []
        for record in records:
            if os.path.normcase(record["target"]) != os.path.normcase(
                str(Path(selected).absolute())
            ):
                continue
            for role in ("original", "before_restore"):
                if role == "before_restore" and not record.get(
                    "restore_backup_created_at"
                ):
                    continue
                if role == "original" and record.get("backup_retired") == "RETIRED":
                    continue  # superseded: daily point plus a newer verified backup
                try:
                    self._backup_bytes(record, role)
                    verified = True
                except WriteSafetyError:
                    verified = False
                result.append(
                    {
                        "operation_id": record["operation_id"],
                        "role": role,
                        # 26D: state of the copy that was parked beside the save.
                        "beside_save": record.get(
                            "residue" if role == "original" else "restore_residue"
                        ),
                        "game": record["intent"]["game"],
                        "created_at": record.get(
                            "created_at"
                            if role == "original"
                            else "restore_backup_created_at"
                        ),
                        "verified": verified,
                        "status": record["status"],
                        "can_restore": verified
                        and role == "original"
                        and not record["intent"]["mutation"]["kind"].startswith(
                            "transfer_"
                        )
                        and record.get("protocol") == "no_replace_v1"
                        and record.get("commit_started", False)
                        and type(self.capability) is EngineeringCapability,
                    }
                )
        for day, meta in sorted(self._daily_points(selected).items(), reverse=True):
            result.append(
                {
                    "operation_id": meta["operation_id"],
                    "role": "daily",
                    "date": day,
                    "beside_save": None,
                    "game": meta["game"],
                    "created_at": meta["created_at"],
                    "verified": True,
                    "status": "DAILY",
                    "can_restore": False,
                }
            )
        return result

    @_serialized
    def export_backup(self, operation_id, *, destination: Path, role="original"):
        if role not in ("original", "before_restore", "daily"):
            raise WriteSafetyError("INVALID_BACKUP_ROLE")
        record = self._load(operation_id)
        final = Path(destination).absolute()
        self.files.path(final.parent, directory=True)
        if (
            final == self._target(record).path
            or final.is_relative_to(self.profile)
            or final.name.startswith(".pokeapp-")
        ):
            raise WriteSafetyError("UNSAFE_BACKUP_DESTINATION")
        if role == "daily":
            source, data = self._daily_source(record)
        else:
            source = self._backup_path(record, role)
            data = self._backup_bytes(record, role)
        stage = final.parent / (".pokeapp-copy-" + str(uuid4()) + ".partial")
        with (
            self.handoff.pin(final),
            self.export_files.strict_source(source) as backup,
        ):
            if self.files.read(backup) != data:
                raise WriteSafetyError("BACKUP_INVALID")
            with self.export_files.new_stage(stage) as output:
                if output.write(data) != len(data):
                    raise WriteSafetyError("SHORT_WRITE")
                output.flush()
                os.fsync(output.fileno())
                if self.files.read(output) != data:
                    raise WriteSafetyError("BACKUP_COPY_INVALID")
                self.handoff.rename_new(output, final)
                if self.files.read(output) != data:
                    raise WriteSafetyError("BACKUP_COPY_INVALID")
        return {"status": "BACKUP_EXPORTED_VERIFIED", "operation_id": operation_id}

    def _verify_displaced_original(self, record: dict, original: bytes):
        if not record["commit_started"]:
            raise WriteSafetyError("UNEXPECTED_OUTPUT_WITHOUT_COMMIT")
        witness = Path(record["target"]).parent / (
            ".pokeapp-" + record["operation_id"] + ".displaced"
        )
        if self.files.read_path(witness) != original:
            raise WriteSafetyError("DISPLACED_SOURCE_CHANGED")

    @_serialized
    def prepare(
        self,
        target: EnrolledTarget,
        intent: WriteIntent,
        *,
        closed_emulator_confirmed: bool,
    ) -> WriteReceipt:
        self._authorize(target, intent)
        self.files.assert_closed(closed_emulator_confirmed)
        operation_id = intent.operation_id
        try:
            existing = self._load(operation_id)
        except WriteSafetyError as error:
            if error.code != "WRITE_OPERATION_NOT_FOUND":
                raise
        else:
            if existing["intent"] != intent.to_payload() or existing["target"] != str(
                target.path
            ):
                raise WriteSafetyError("OPERATION_ID_REUSED")
            return self.reconcile(operation_id)
        if self.artifacts == target.path.parent or target.path.is_relative_to(
            self.profile
        ):
            raise WriteSafetyError("BACKUP_LOCATION_NOT_SEPARATE")
        with (
            self.handoff.pin(target.path),
            self.handoff.held(target.path, [target.device, target.inode]) as stream,
        ):
            original = self.files.read(stream)
            if _hash(original) != intent.expected_sha256:
                raise WriteSafetyError("SOURCE_HASH_CHANGED")
            self._validate_original(original, intent)
            record = {
                "operation_id": operation_id,
                "intent": intent.to_payload(),
                "target": str(target.path),
                "device": target.device,
                "inode": target.inode,
                "size": len(original),
                "output_hash": None,
                "semantic_diff": None,
                "contract": None,
                "status": "PREPARED",
                "error": None,
                "commit_started": False,
                "phase": "apply",
                "mode": "apply",
                "protocol": "no_replace_v1",
                "created_at": datetime.now(UTC).isoformat(),
                "backup_verified": False,
                "handoff_phase": "BACKUP_INTENT",
                "stage_identity": None,
                "park_identity": [target.device, target.inode],
            }
            self._save(record, insert=True)
            try:
                self.fault_hook("prepared")
                self.files.create_verified(
                    self.artifacts / (operation_id + ".original"),
                    original,
                    immutable=True,
                )
                if self._backup_bytes(record) != original:
                    raise WriteSafetyError("BACKUP_INVALID")
                record.update(backup_verified=True, handoff_phase="BACKUP_VERIFIED")
                self._save(record)
                self.fault_hook("backup_verified")
                prepared = self._native_prepare(original, intent)
                record.update(
                    output_hash=prepared.output_hash,
                    semantic_diff=prepared.semantic_diff,
                    contract=prepared.contract,
                )
                self._save(record)
                self.files.create_verified(
                    target.path.parent / (".pokeapp-" + operation_id + ".stage"),
                    prepared.output,
                )
                self.fault_hook("stage_verified")
                if self.files.read(stream) != original:
                    raise WriteSafetyError("SOURCE_HASH_CHANGED")
                self.files.assert_same_path(target.path, target.device, target.inode)
                record["status"] = "AWAITING_CONFIRMATION"
                stage = target.path.parent / (".pokeapp-" + operation_id + ".stage")
                enrolled_stage = self.files.enroll(stage)
                record["stage_identity"] = [enrolled_stage.device, enrolled_stage.inode]
                record["handoff_phase"] = "PREPARED"
                self._save(record)
            except Exception as error:
                record.update(
                    status="REJECTED", error=self._error(error, "PREPARATION_FAILED")
                )
                self._save(record)
                raise WriteSafetyError(record["error"]) from None
        return self._receipt(record)

    @_serialized
    def prepare_export(
        self,
        target: EnrolledTarget,
        intent: WriteIntent,
        *,
        destination_directory: Path,
        closed_emulator_confirmed: bool,
    ) -> WriteReceipt:
        """Prepare a verified new-file export; the selected source is never written."""
        self._authorize(target, intent)
        self.files.assert_closed(closed_emulator_confirmed)
        destination = self.export_files.directory(Path(destination_directory))
        if destination == target.path.parent:
            raise WriteSafetyError("EXPORT_DESTINATION_MUST_BE_SEPARATE")
        operation_id = intent.operation_id
        try:
            existing = self._load(operation_id)
        except WriteSafetyError as error:
            if error.code != "WRITE_OPERATION_NOT_FOUND":
                raise
        else:
            if (
                existing.get("mode") != "export"
                or existing["intent"] != intent.to_payload()
                or existing["target"] != str(target.path)
                or existing["destination"] != str(destination)
            ):
                raise WriteSafetyError("OPERATION_ID_REUSED")
            return self.reconcile(operation_id)
        with self.export_files.strict_source(target.path) as stream:
            original = self.files.read(stream)
            if _hash(original) != intent.expected_sha256:
                raise WriteSafetyError("SOURCE_HASH_CHANGED")
            prepared = self._native_prepare(original, intent)
            final = destination / f"export-{operation_id}.save"
            if final.exists():
                raise WriteSafetyError("EXPORT_DESTINATION_OCCUPIED")
            record = {
                "operation_id": operation_id,
                "intent": intent.to_payload(),
                "target": str(target.path),
                "device": target.device,
                "inode": target.inode,
                "size": len(original),
                "output_hash": prepared.output_hash,
                "semantic_diff": prepared.semantic_diff,
                "contract": prepared.contract,
                "status": "AWAITING_CONFIRMATION",
                "error": None,
                "commit_started": False,
                "phase": "export",
                "mode": "export",
                "destination": str(destination),
                "final_path": str(final),
                "stage_path": None,
                "stage_identity": None,
            }
            self._save(record, insert=True)
            try:
                self.files.create_verified(
                    self.artifacts / (operation_id + ".original"),
                    original,
                    immutable=True,
                )
                self.files.create_verified(
                    self.artifacts / (operation_id + ".export"),
                    prepared.output,
                )
                self.fault_hook("export_prepared")
            except Exception as error:
                record.update(
                    status="REJECTED",
                    error=self._error(error, "EXPORT_PREPARATION_FAILED"),
                )
                self._save(record)
                raise WriteSafetyError(record["error"]) from None
        return self._receipt(record)

    @staticmethod
    def _error(error: Exception, fallback: str) -> str:
        return error.code if isinstance(error, WriteSafetyError) else fallback

    @_serialized
    def confirm(
        self,
        operation_id: str,
        *,
        closed_emulator_confirmed: bool,
        paired_permit: PairedApplyPermit | None = None,
    ) -> WriteReceipt:
        record = self._load(operation_id)
        kind = record["intent"]["mutation"]["kind"]
        if kind in COORDINATED_MUTATIONS and (
            type(paired_permit) is not PairedApplyPermit
            or paired_permit.operation_id != operation_id
        ):
            raise WriteSafetyError(
                "DELIVERY_COORDINATED_APPLICATION_REQUIRED"
                if kind in ("deliver_item", "correct_item_delivery", "virtual_training")
                else "TRANSFER_COORDINATED_APPLICATION_REQUIRED"
            )
        if record.get("mode") == "export":
            return self._confirm_export(
                record, closed_emulator_confirmed=closed_emulator_confirmed
            )
        if record.get("protocol") != "no_replace_v1":
            raise WriteSafetyError("LEGACY_WRITE_PROTOCOL_DISABLED")
        receipt = self._confirm_handoff(
            record, closed_emulator_confirmed=closed_emulator_confirmed
        )
        self._retire_residue(operation_id)
        self._apply_retention(operation_id)
        return receipt

    def _daily_folder(self, target):
        key = _hash(os.path.normcase(str(Path(target).absolute())).encode("utf-8"))
        return self.profile / "daily-backups" / key[:32]

    def _daily_points(self, target):
        """Recognized daily points only: manifest, name and bytes all agree."""
        folder, points = self._daily_folder(target), {}
        if not folder.is_dir():
            return points
        for manifest in sorted(folder.glob("*.json")):
            try:
                day = date.fromisoformat(manifest.stem).isoformat()
                meta = json.loads(self.files.read_path(manifest))
                data = self.files.read_path(folder / (day + ".sav"))
                if (
                    meta["date"] == day == manifest.stem
                    and os.path.normcase(meta["target"])
                    == os.path.normcase(str(Path(target).absolute()))
                    and meta["size"] == len(data)
                    and meta["sha256"] == _hash(data)
                ):
                    points[day] = meta
            except (OSError, ValueError, KeyError, TypeError, WriteSafetyError):
                continue  # unrecognized: never listed, never deleted
        return points

    def _daily_source(self, record):
        for day, meta in self._daily_points(record["target"]).items():
            if meta["operation_id"] == record["operation_id"]:
                path = self._daily_folder(record["target"]) / (day + ".sav")
                return path, self.files.read_path(path)
        raise WriteSafetyError("BACKUP_INVALID")

    def _apply_retention(self, operation_id):
        """Daily restore points (30 days) instead of one permanent copy per write.

        After a verified apply the save's verified pre-modification bytes become
        the day's point unless one exists (never overwritten). Older transactional
        backups of the same save are then retired only if their own record is
        terminal verified under this policy, their bytes still verify and their day
        has a recognized point, and no operation on the save is pending. Kept:
        this operation's backup (the latest good copy), pending, failed, uncertain
        or restored records, robbery legs and every pre-policy backup. Expiry
        removes recognized points older than 30 days, never the newest. Any doubt
        keeps everything and records why.
        """
        record = self._load(operation_id)
        if record["status"] != "APPLIED_VERIFIED" or record.get("mode") == "export":
            return
        kind = record["intent"]["mutation"]["kind"]
        transfer = kind.startswith("transfer_") or kind == "correct_item_delivery"
        try:
            original = self._backup_bytes(record)
            today = self.today()
            day = today.isoformat()
            self.files.directory(self.profile / "daily-backups", create=True)
            folder = self.files.directory(
                self._daily_folder(record["target"]), create=True
            )
            if not (folder / (day + ".sav")).exists():
                self.files.create_verified(
                    folder / (day + ".sav"), original, immutable=True
                )
                meta = {
                    "date": day,
                    "target": record["target"],
                    "game": record["intent"]["game"],
                    "trainer_key": record["intent"]["trainer_key"],
                    "sha256": _hash(original),
                    "size": len(original),
                    "operation_id": operation_id,
                    "created_at": datetime.now(UTC).isoformat(),
                }
                self.files.create_verified(
                    folder / (day + ".json"),
                    _json(meta).encode("utf-8"),
                    immutable=True,
                )
            points = self._daily_points(record["target"])
            if day not in points:
                raise WriteSafetyError("DAILY_POINT_UNVERIFIED")
            if transfer:
                return  # coordinated robbery/correction proofs keep their backups
            record.update(retention="daily_v1", retention_day=day)
            self._save(record)
            with self._db() as connection:
                same_save = [
                    row
                    for row in (
                        json.loads(item[0])
                        for item in connection.execute(
                            "SELECT record FROM physical_writes ORDER BY id"
                        )
                    )
                    if os.path.normcase(row["target"])
                    == os.path.normcase(record["target"])
                ]
            if any(row["status"] in PENDING for row in same_save):
                return  # recovery may still depend on any of them
            for other in same_save:
                if (
                    other["operation_id"] == operation_id
                    or other.get("retention") != "daily_v1"
                    or other.get("retention_day") not in points
                    or other["status"] != "APPLIED_VERIFIED"
                    or other.get("residue") != "REMOVED"
                    or other.get("restore_backup_created_at")
                    or other.get("backup_retired") == "RETIRED"
                    or other["intent"]["mutation"]["kind"].startswith("transfer_")
                    or other.get("created_at", "") >= record.get("created_at", "")
                ):
                    continue
                backup = self._backup_path(other)
                if other.get("backup_retired") != "INTENT":
                    try:
                        self._backup_bytes(other)
                    except WriteSafetyError:
                        continue  # changed or unreadable: not proven, never deleted
                    other["backup_retired"] = "INTENT"
                    self._save(other)
                if backup.exists():
                    backup.chmod(0o600)
                    backup.unlink()
                other["backup_retired"] = "RETIRED"
                self._save(other)
            newest = max(points)
            for old in points:
                if old == newest or (today - date.fromisoformat(old)).days < (
                    DAILY_RETENTION_DAYS
                ):
                    continue
                for suffix in (".sav", ".json"):
                    path = folder / (old + suffix)
                    if path.exists():
                        path.chmod(0o600)
                        path.unlink()
        except (OSError, ValueError, WriteSafetyError) as error:
            record = self._load(operation_id)
            record["retention_error"] = self._error(error, "RETENTION_SKIPPED")
            self._save(record)

    def _retire_residue(self, operation_id):
        """Remove the parked copy beside the save once provably redundant.

        Terminal verified records only. The file must be the journal's recorded
        identity, byte-identical to a verified profile backup, and the intent is
        journaled first, so a crash at any point is completed or kept on the next
        reconcile. Any doubt keeps the file and records why; never age-based.
        """
        record = self._load(operation_id)
        if record.get("protocol") != "no_replace_v1":
            return
        # One journal field per artifact: the parked original and, after a
        # restore, the parked applied output.
        if record["status"] == "APPLIED_VERIFIED" and record.get("park_identity"):
            key, suffix, identity, role = (
                "residue",
                ".displaced",
                record["park_identity"],
                "original",
            )
        elif record["status"] == "RESTORED_VERIFIED" and record.get(
            "restore_backup_created_at"
        ):
            key, suffix, identity, role = (
                "restore_residue",
                ".restored-output",
                record.get("stage_identity"),
                "before_restore",
            )
        else:
            return
        if record.get(key) in ("REMOVED", "KEPT_CHANGED"):
            return
        path = self._handoff_path(record, suffix)
        try:
            expected = self._backup_bytes(record, role)  # verified hash and size
            if not path.exists():
                record[key] = "REMOVED"
                self._save(record)
                return
            with self.handoff.held(path, identity) as parked:
                if self.files.read(parked) != expected:
                    record[key] = "KEPT_CHANGED"
                    self._save(record)
                    return
                record[key] = "REMOVAL_INTENT"
                self._save(record)
                self.handoff.delete_held(parked)
            record[key] = "REMOVED"
        except (OSError, WriteSafetyError) as error:
            record[key] = "KEPT_" + self._error(error, "UNVERIFIED")
        self._save(record)

    def _handoff_path(self, record, suffix):
        return self._target(record).path.parent / (
            ".pokeapp-" + record["operation_id"] + suffix
        )

    def _confirm_handoff(self, record, *, closed_emulator_confirmed):
        self.files.assert_closed(closed_emulator_confirmed)
        if record["status"] != "AWAITING_CONFIRMATION":
            return self._reconcile_handoff(record)
        intent, original, prepared = self._materials(record)
        target = self._target(record)
        self._authorize(target, intent)
        try:
            with ExitStack() as stack:
                stack.enter_context(self.handoff.pin(target.path))
                stack.enter_context(self.handoff.pin(self._backup_path(record)))
                backup = stack.enter_context(
                    self.export_files.strict_source(self._backup_path(record))
                )
                if self.files.read(backup) != original or not record.get(
                    "backup_verified"
                ):
                    raise WriteSafetyError("BACKUP_INVALID")
                source = stack.enter_context(
                    self.handoff.held(target.path, [target.device, target.inode])
                )
                if self.files.read(source) != original:
                    raise WriteSafetyError("SOURCE_HASH_CHANGED")
                candidate = stack.enter_context(
                    self.handoff.held(
                        self._handoff_path(record, ".stage"), record["stage_identity"]
                    )
                )
                self._verify(original, self.files.read(candidate), intent, prepared)
                record.update(
                    status="RECOVERY_REQUIRED",
                    commit_started=True,
                    handoff_phase="PARK_INTENT",
                    error="HANDOFF_INTERRUPTED",
                )
                self._save(record)
                self.fault_hook("before_park")
                self.files.assert_closed(closed_emulator_confirmed)
                self.handoff.rename_new(
                    source, self._handoff_path(record, ".displaced")
                )
                self.fault_hook("after_park")
                record["handoff_phase"] = "PUBLISH_INTENT"
                self._save(record)
                self.handoff.rename_new(candidate, target.path)
                self.fault_hook("after_publish")
                self._verify(original, self.files.read(candidate), intent, prepared)
                if (
                    self.files.read(backup) != original
                    or self.files.read(source) != original
                ):
                    raise WriteSafetyError("BACKUP_INVALID")
                self.handoff.verify_name(candidate, target.path)
                self.fault_hook("after_verify")
                record.update(
                    status="APPLIED_VERIFIED", error=None, handoff_phase="VERIFIED"
                )
                self._save(record)
            return self._receipt(record, True)
        except Exception as error:
            record.update(
                status="RECOVERY_REQUIRED" if record["commit_started"] else "REJECTED",
                error=self._error(error, "HANDOFF_FAILED"),
            )
            self._save(record)
            return self._receipt(record)

    def _reconcile_handoff(self, record):
        """No namespace writes. Actual file identity AND native bytes decide."""
        if record["status"] == "REJECTED":
            return self._receipt(record)
        target = self._target(record)
        try:
            original = self._backup_bytes(record)
            intent = WriteIntent.create(**record["intent"])
            self._validate_original(original, intent)
            with (
                self.handoff.pin(target.path),
                self.handoff.held(target.path) as current,
            ):
                data, identity = (
                    self.files.read(current),
                    self.handoff.identity(current),
                )
                if record["status"] in ("APPLIED_VERIFIED", "RESTORED_VERIFIED"):
                    expected_hash = (
                        record["output_hash"]
                        if record["status"] == "APPLIED_VERIFIED"
                        else intent.expected_sha256
                    )
                    expected_id = (
                        record.get("restore_identity")
                        if record["status"] == "RESTORED_VERIFIED"
                        else record["stage_identity"]
                    )
                    return self._receipt(
                        record, _hash(data) == expected_hash and identity == expected_id
                    )
                if record["phase"] == "restore":
                    if identity == record.get("restore_identity") and data == original:
                        self._validate_original(data, intent)
                        record.update(
                            status="RESTORED_VERIFIED",
                            error=None,
                            handoff_phase="RESTORED",
                        )
                    else:
                        raise WriteSafetyError("RESTORE_NOT_APPLIED")
                elif data == original and identity == [target.device, target.inode]:
                    if (
                        record["status"] == "AWAITING_CONFIRMATION"
                        and not record["commit_started"]
                    ):
                        _, _, prepared = self._materials(record)
                        with self.handoff.held(
                            self._handoff_path(record, ".stage"),
                            record["stage_identity"],
                        ) as stage:
                            self._verify(
                                original, self.files.read(stage), intent, prepared
                            )
                        return self._receipt(record, True)
                    record.update(
                        status="REJECTED", error="INTERRUPTED_WITH_ORIGINAL_PRESERVED"
                    )
                elif record["commit_started"] and identity == record["stage_identity"]:
                    _, _, prepared = self._materials(record)
                    self._verify(original, data, intent, prepared)
                    with self.handoff.held(
                        self._handoff_path(record, ".displaced"),
                        record["park_identity"],
                    ) as parked:
                        if self.files.read(parked) != original:
                            raise WriteSafetyError("DISPLACED_SOURCE_CHANGED")
                    record.update(
                        status="APPLIED_VERIFIED", error=None, handoff_phase="VERIFIED"
                    )
                else:
                    raise WriteSafetyError("EXTERNAL_CHANGE_PRESERVED")
                self._save(record)
                return self._receipt(record, True)
        except Exception as error:
            # An established receipt is history; loss of current file never replays it.
            if record["status"] in ("APPLIED_VERIFIED", "RESTORED_VERIFIED"):
                return self._receipt(record, False)
            record.update(
                status="RECOVERY_REQUIRED",
                error=self._error(error, "SAVE_PATH_UNAVAILABLE"),
            )
            self._save(record)
            return self._receipt(record)

    def _restore_handoff(self, record, *, closed_emulator_confirmed):
        self.files.assert_closed(closed_emulator_confirmed)
        self._authorize(self._target(record), WriteIntent.create(**record["intent"]))
        reconciled = self._reconcile_handoff(record)
        if reconciled.status == "RESTORED_VERIFIED":
            return reconciled
        record = self._load(record["operation_id"])
        try:
            intent, original, prepared = self._materials(record)
            self._validate_original(original, intent)
            target = self._target(record)
            with ExitStack() as stack:
                stack.enter_context(self.handoff.pin(target.path))
                stack.enter_context(self.handoff.pin(self._backup_path(record)))
                backup = stack.enter_context(
                    self.export_files.strict_source(self._backup_path(record))
                )
                if self.files.read(backup) != original:
                    raise WriteSafetyError("BACKUP_INVALID")
                current = None
                if target.path.exists():
                    current = stack.enter_context(
                        self.handoff.held(target.path, record["stage_identity"])
                    )
                    output = self.files.read(current)
                    self._verify(original, output, intent, prepared)
                    # Every restore also preserves the current, validated candidate.
                    if not record.get("restore_backup_created_at"):
                        self.files.create_verified(
                            self._backup_path(record, "before_restore"),
                            output,
                            immutable=True,
                        )
                        record["restore_backup_created_at"] = datetime.now(
                            UTC
                        ).isoformat()
                        self._save(record)
                    if self._backup_bytes(record, "before_restore") != output:
                        raise WriteSafetyError("BACKUP_INVALID")
                    before_restore = stack.enter_context(
                        self.export_files.strict_source(
                            self._backup_path(record, "before_restore")
                        )
                    )
                    if self.files.read(before_restore) != output:
                        raise WriteSafetyError("BACKUP_INVALID")
                elif not record["commit_started"]:
                    raise WriteSafetyError("UNEXPECTED_MISSING_SOURCE")
                elif record.get("residue") == "REMOVED":
                    # Parked copy retired after a verified apply: the profile
                    # backup, verified above, is the original.
                    pass
                else:
                    # Prove which original was parked; an absent name alone is insufficient.
                    parked = stack.enter_context(
                        self.handoff.held(
                            self._handoff_path(record, ".displaced"),
                            record["park_identity"],
                        )
                    )
                    if self.files.read(parked) != original:
                        raise WriteSafetyError("DISPLACED_SOURCE_CHANGED")
                stage_path = self._handoff_path(record, ".restore")
                if not record.get("restore_identity"):
                    record.update(
                        phase="restore",
                        status="RECOVERY_REQUIRED",
                        error="RESTORE_INTERRUPTED",
                        handoff_phase="RESTORE_STAGE_INTENT",
                    )
                    self._save(record)
                    self.files.create_verified(stage_path, original)
                    created = self.files.enroll(stage_path)
                    record["restore_identity"] = [created.device, created.inode]
                    self._save(record)
                stage = stack.enter_context(
                    self.handoff.held(stage_path, record["restore_identity"])
                )
                if self.files.read(stage) != original:
                    raise WriteSafetyError("BACKUP_INVALID")
                self._validate_original(self.files.read(stage), intent)
                record.update(
                    phase="restore",
                    status="RECOVERY_REQUIRED",
                    error="RESTORE_INTERRUPTED",
                    handoff_phase="RESTORE_PARK_INTENT",
                )
                self._save(record)
                self.fault_hook("before_restore")
                if current is not None:
                    self.handoff.rename_new(
                        current, self._handoff_path(record, ".restored-output")
                    )
                self.fault_hook("restore_after_park")
                record["handoff_phase"] = "RESTORE_PUBLISH_INTENT"
                self._save(record)
                self.handoff.rename_new(stage, target.path)
                self.fault_hook("after_restore")
                self._validate_original(self.files.read(stage), intent)
                self.handoff.verify_name(stage, target.path)
                record.update(
                    status="RESTORED_VERIFIED", error=None, handoff_phase="RESTORED"
                )
                self._save(record)
            return self._receipt(record, True)
        except Exception as error:
            record.update(
                status="RECOVERY_REQUIRED", error=self._error(error, "RESTORE_FAILED")
            )
            self._save(record)
            return self._receipt(record)

    def _confirm_export(self, record, *, closed_emulator_confirmed: bool):
        intent, original, prepared = self._materials(record)
        target = self._target(record)
        self._authorize(target, intent)
        self.files.assert_closed(closed_emulator_confirmed)
        final = Path(record["final_path"])
        stage = Path(
            record["stage_path"]
            or (
                Path(record["destination"])
                / f".export-{record['operation_id']}.partial"
            )
        )
        record["stage_path"] = str(stage)
        try:
            with self.export_files.strict_source(target.path) as source:
                if self.files.read(source) != original:
                    raise WriteSafetyError("SOURCE_HASH_CHANGED")
                if final.exists():
                    raise WriteSafetyError("EXPORT_DESTINATION_OCCUPIED")
                record.update(
                    status="RECOVERY_REQUIRED",
                    commit_started=True,
                    error="EXPORT_COMMIT_INTERRUPTED",
                )
                self._save(record)
                with self.export_files.new_stage(stage) as output:
                    data = self.files.read_path(
                        self.artifacts / (record["operation_id"] + ".export")
                    )
                    self._verify(original, data, intent, prepared)
                    if output.write(data) != len(data):
                        raise WriteSafetyError("SHORT_WRITE")
                    output.flush()
                    os.fsync(output.fileno())
                    if self.files.read(output) != data:
                        raise WriteSafetyError("EXPORT_CHANGED_DURING_WRITE")
                    self._verify(original, self.files.read(output), intent, prepared)
                    identity = os.fstat(output.fileno())
                    record["stage_identity"] = [identity.st_dev, identity.st_ino]
                    self._save(record)
                    self.fault_hook("export_stage_created")
                    self.export_files.publish_new(output, final)
                    self.fault_hook("export_after_publish")
                with self.export_files.strict_source(final) as published:
                    persisted = self.files.read(published)
                    self._verify(original, persisted, intent, prepared)
                record.update(
                    status="EXPORTED_VERIFIED", error=None, commit_started=False
                )
                self._save(record)
                return self._receipt(record, False)
        except Exception as error:
            record.update(
                status="RECOVERY_REQUIRED"
                if record.get("commit_started")
                else "REJECTED",
                error=self._error(error, "EXPORT_FAILED"),
            )
            self._save(record)
            return self._receipt(record, False)

    @_serialized
    def cancel_paired_prepared(
        self, operation_id: str, *, paired_permit
    ) -> WriteReceipt:
        """Retain backup/stage; only abandon an unstarted, server-cancelled pair
        or an unapplied Shop delivery (072).

        No namespace mutation or compensating restore is performed here.
        """
        record = self._load(operation_id)
        if (
            type(paired_permit) is not PairedApplyPermit
            or paired_permit.operation_id != operation_id
            or record["intent"]["mutation"].get("kind") not in COORDINATED_MUTATIONS
            or record.get("commit_started")
            or record.get("phase") == "restore"
        ):
            raise WriteSafetyError("TRANSFER_COORDINATED_RECOVERY_REQUIRED")
        target = self._target(record)
        with self.handoff.pin(target.path), self.handoff.held(target.path) as current:
            if (
                self.handoff.identity(current) != [target.device, target.inode]
                or _hash(self.files.read(current))
                != record["intent"]["expected_sha256"]
            ):
                raise WriteSafetyError("EXTERNAL_CHANGE_PRESERVED")
            record.update(status="REJECTED", error="TRANSFER_CANCELLED_BEFORE_APPLY")
            self._save(record)
        return self._receipt(record, True)

    def abandon_unapplied_badge_egg(self, operation_id: str, *, paired_permit) -> WriteReceipt:
        """Abandon only the journal of an unstarted grant; never open its target.

        A legitimate emulator resave/replacement must remain byte-for-byte intact.
        The profile lease serializes the record with every engine mutation even
        when that original path has disappeared or been replaced by a new file.
        """
        with self._mutex, self.files.operation_lock(self.profile / "physical-write.lock"):
            record = self._load(operation_id)
            if (type(paired_permit) is not PairedApplyPermit
                or paired_permit.operation_id != operation_id
                or record["intent"]["mutation"].get("kind") != "grant_badge_egg"
                or record.get("commit_started") or record.get("phase") == "restore"
                or record.get("status") not in (*PENDING, "REJECTED")):
                raise WriteSafetyError("TRANSFER_COORDINATED_RECOVERY_REQUIRED")
            record.update(status="REJECTED", error="EGG_DEFERRED_BEFORE_APPLY")
            self._save(record)
            return self._receipt(record, False)

    @_serialized
    def rearm_unapplied_badge_egg(self, operation_id: str, *, target: EnrolledTarget,
                                 paired_permit, closed_emulator_confirmed=True) -> WriteReceipt:
        """Reuse a proven unapplied egg after a fresh coordinated server claim.

        A deterministic grant may have the same native operation ID after a
        release. Re-arming revalidates the current source and every retained
        material; it neither installs a backup nor overwrites a namespace entry.
        """
        record = self._load(operation_id)
        intent = WriteIntent.create(**record["intent"])
        self._authorize(target, intent)
        if (type(paired_permit) is not PairedApplyPermit
            or paired_permit.operation_id != operation_id
            or intent.mutation.get("kind") != "grant_badge_egg"
            or record["status"] != "REJECTED"
            or record.get("error") not in ("EGG_DEFERRED_BEFORE_APPLY", "INTERRUPTED_WITH_ORIGINAL_PRESERVED")
            or record.get("phase") != "apply" or record.get("mode") != "apply"
            or record.get("protocol") != "no_replace_v1"
            or str(target.path) != record["target"]):
            raise WriteSafetyError("TRANSFER_COORDINATED_RECOVERY_REQUIRED")
        self.files.assert_closed(closed_emulator_confirmed)
        original = self._backup_bytes(record)
        self._validate_original(original, intent)
        prepared = self._native_prepare(original, intent)
        stage = self._handoff_path(record, ".stage")
        displaced = self._handoff_path(record, ".displaced")
        with self.handoff.pin(target.path), self.handoff.held(target.path) as current:
            if (self.handoff.identity(current) != [target.device, target.inode]
                or self.files.read(current) != original or os.path.lexists(displaced)):
                raise WriteSafetyError("EXTERNAL_CHANGE_PRESERVED")
            if not os.path.lexists(stage):
                self.files.create_verified(stage, prepared.output)
            enrolled_stage = self.files.enroll(stage)
            with self.handoff.held(stage, [enrolled_stage.device, enrolled_stage.inode]) as candidate:
                self._verify(original, self.files.read(candidate), intent, prepared)
            self.files.assert_closed(closed_emulator_confirmed)
            self.files.assert_same_path(target.path, target.device, target.inode)
            if self.files.read(current) != original or os.path.lexists(displaced):
                raise WriteSafetyError("EXTERNAL_CHANGE_PRESERVED")
            record.update(device=target.device, inode=target.inode, size=len(original),
                park_identity=[target.device, target.inode],
                stage_identity=[enrolled_stage.device, enrolled_stage.inode],
                output_hash=prepared.output_hash, semantic_diff=prepared.semantic_diff,
                contract=prepared.contract, status="AWAITING_CONFIRMATION", error=None,
                commit_started=False, handoff_phase="PREPARED",
                rearmed_at=datetime.now(UTC).isoformat())
            self._save(record)
            return self._receipt(record, True)

    @_serialized
    def reconcile(self, operation_id: str) -> WriteReceipt:
        """Observe before retry; this method NEVER replaces a save."""
        record = self._load(operation_id)
        if record.get("mode") == "export":
            return self._reconcile_export(record)
        if record.get("backup_retired"):
            # Terminal verified history whose backup the daily policy retired.
            try:
                current = _hash(self.files.read_path(self._target(record).path))
            except (OSError, WriteSafetyError):
                return self._receipt(record, False)
            return self._receipt(record, current == record["output_hash"])
        if record.get("protocol") == "no_replace_v1":
            receipt = self._reconcile_handoff(record)
            self._retire_residue(operation_id)  # also clears residue from older runs
            return receipt
        if record["status"] == "REJECTED":
            return self._receipt(record)
        try:
            intent, original, prepared = self._materials(record)
            target = self._target(record)
            current = self.files.read_path(target.path)
            digest = _hash(current)
            if record["status"] == "RESTORED_VERIFIED":
                return self._receipt(record, digest == intent.expected_sha256)
            if digest == record["output_hash"]:
                self._verify(original, current, intent, prepared)
                self._verify_displaced_original(record, original)
                if record["phase"] == "restore":
                    record.update(
                        status="RECOVERY_REQUIRED", error="RESTORE_NOT_APPLIED"
                    )
                else:
                    if record["status"] != "APPLIED_VERIFIED":
                        # A failed/crashed post-replace flush is not proof of durability.
                        self.files.flush(target.path)
                        if self.files.read_path(target.path) != current:
                            raise WriteSafetyError("EXTERNAL_CHANGE_PRESERVED")
                    record.update(status="APPLIED_VERIFIED", error=None)
                self._save(record)
                return self._receipt(record, True)
            if record["status"] == "APPLIED_VERIFIED":
                # A later legitimate edit does not undo an established historical receipt.
                return self._receipt(record, False)
            if digest == intent.expected_sha256:
                if record["phase"] == "restore":
                    record.update(status="RESTORED_VERIFIED", error=None)
                elif (
                    record["status"] == "AWAITING_CONFIRMATION"
                    and not record["commit_started"]
                ):
                    stage = target.path.parent / (".pokeapp-" + operation_id + ".stage")
                    self._verify(
                        original, self.files.read_path(stage), intent, prepared
                    )
                    return self._receipt(record, True)
                else:
                    record.update(
                        status="REJECTED", error="INTERRUPTED_WITH_ORIGINAL_PRESERVED"
                    )
                self._save(record)
                return self._receipt(record, True)
            record.update(status="RECOVERY_REQUIRED", error="EXTERNAL_CHANGE_PRESERVED")
        except Exception as error:
            record.update(
                status="RECOVERY_REQUIRED",
                error=self._error(error, "RECOVERY_CHECK_FAILED"),
            )
        self._save(record)
        return self._receipt(record)

    def _reconcile_export(self, record):
        """Read-only export recovery; never retries publication or touches source."""
        if record["status"] == "REJECTED":
            return self._receipt(record)
        try:
            intent, original, prepared = self._materials(record)
            final = Path(record["final_path"])
            if final.name != f"export-{record['operation_id']}.save":
                raise WriteSafetyError("INVALID_EXPORT_DESTINATION")
            if final.exists():
                with self.export_files.strict_source(final) as stream:
                    persisted = self.files.read(stream)
                self._verify(original, persisted, intent, prepared)
                record.update(
                    status="EXPORTED_VERIFIED", error=None, commit_started=False
                )
                self._save(record)
                return self._receipt(record, False)
            stage = Path(record["stage_path"]) if record.get("stage_path") else None
            if stage is not None and stage.exists():
                # A partial is never treated as a completed export.
                record.update(
                    status="RECOVERY_REQUIRED", error="EXPORT_PARTIAL_UNPUBLISHED"
                )
            else:
                record.update(status="RECOVERY_REQUIRED", error="EXPORT_NOT_PUBLISHED")
        except Exception as error:
            record.update(
                status="RECOVERY_REQUIRED",
                error=self._error(error, "EXPORT_RECOVERY_REQUIRED"),
            )
        self._save(record)
        return self._receipt(record, False)

    @_serialized
    def restore(
        self, operation_id: str, *, closed_emulator_confirmed: bool
    ) -> WriteReceipt:
        record = self._load(operation_id)
        if record.get("backup_retired"):
            raise WriteSafetyError("BACKUP_RETIRED_USE_DAILY_POINT")
        if record["intent"]["mutation"]["kind"].startswith("transfer_"):
            raise WriteSafetyError("TRANSFER_COORDINATED_RECOVERY_REQUIRED")
        if record.get("protocol") != "no_replace_v1":
            raise WriteSafetyError("LEGACY_WRITE_PROTOCOL_DISABLED")
        receipt = self._restore_handoff(
            record, closed_emulator_confirmed=closed_emulator_confirmed
        )
        self._retire_residue(operation_id)
        return receipt


WriteEngine = LocalWriteEngine
