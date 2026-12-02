"""Silent badge rewards, applied only to freshly closed, stable League saves.

No cached/cloud save is ever installed. The official current-byte receipt comes
first; the server chooses the immutable egg. A durable claim journal separates
the API nonce from the writer's deterministic operation id. Lost replies and
restarts reconcile that same operation rather than delivering another egg.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import time
from uuid import UUID, uuid4

from app.launcher.backend import BackendError
from app.launcher.write_engine import PairedApplyPermit, WriteIntent
from app.launcher.write_files import WriteSafetyError

KIND = "grant_badge_egg"
SETTLED = ("COMPLETED", "RELEASED")
QUIET_SECONDS = 5.0


def pending_badge_eggs(engine):
    """Read-only startup/recovery check; absence is not an outstanding claim."""
    if engine is None:
        return []
    with engine._db() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='badge_egg_bindings'").fetchone():
            return []
        return [r for (raw,) in db.execute("SELECT record FROM badge_egg_bindings")
                if (r := json.loads(raw))["state"] not in SETTLED]


@dataclass(frozen=True)
class ClosedSnapshot:
    path: str
    device: int
    inode: int
    size: int
    mtime_ns: int
    sha256: str
    data: bytes

    @property
    def witness(self):
        return (self.path, self.device, self.inode, self.size, self.mtime_ns, self.sha256)


class QuietClosedSave:
    """Every observation reads actual bytes. Reopen/resave/replace resets quiet.

    `observe` never sleeps, and keeps only a witness rather than old save bytes.
    The mature snapshot is the read performed on that very polling turn.
    """

    def __init__(self, files, selected, *, stop=lambda: False, clock=time.monotonic,
                 quiet_seconds=QUIET_SECONDS):
        self.files, self.selected, self.stop = files, selected, stop
        self.clock, self.quiet_seconds = clock, quiet_seconds
        self.reset()

    def reset(self):
        self._witness, self._since, self._scope = None, None, None

    def capture(self):
        if self.stop() or not self.selected():
            raise WriteSafetyError("BADGE_EGGS_DEFERRED")
        self.files.assert_closed(True)
        path = self.files.path(Path(self.selected()))
        before = path.stat()
        data = self.files.read_path(path)
        after = path.stat()
        stamp = lambda stat: (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)
        self.files.assert_closed(True)
        if (stamp(before) != stamp(after) or len(data) != after.st_size
            or str(path) != str(Path(self.selected()).absolute()) or self.stop()):
            raise WriteSafetyError("BADGE_EGGS_SOURCE_CHANGED")
        return ClosedSnapshot(str(path), after.st_dev, after.st_ino, after.st_size,
                              after.st_mtime_ns, sha256(data).hexdigest(), data)

    def observe(self, scope):
        try:
            current = self.capture()
        except (OSError, WriteSafetyError):
            self.reset()
            return None
        now = self.clock()
        if current.witness != self._witness or scope != self._scope:
            self._witness, self._scope, self._since = current.witness, scope, now
            return None
        return current if now - self._since >= self.quiet_seconds else None

    def require_current(self, expected):
        if not self.selected() or str(Path(self.selected()).absolute()) != expected.path:
            self.reset()
            raise WriteSafetyError("BADGE_EGGS_SOURCE_CHANGED")
        current = self.capture()
        if current.witness != expected.witness:
            self.reset()
            raise WriteSafetyError("BADGE_EGGS_SOURCE_CHANGED")
        return current


def qualified_emulator_path(selected, game, candidates):
    """Restrict unattended writes to a discovered game's actual SDMC save.

    Never choose another candidate. A newer/tied competing save is ambiguous;
    a manual export/backup with matching trainer bytes does not qualify.
    """
    if not selected:
        return False
    from app.launcher.discovery import TITLE_GAMES
    canonical = os.path.normcase(str(Path(selected).absolute()))
    matching = [c for c in candidates if c.get("game") == game]
    own = [c for c in matching if os.path.normcase(str(Path(c.get("path", "")).absolute())) == canonical]
    if len(own) != 1 or own[0].get("modified") is None:
        return False
    parts = [part.casefold() for part in Path(selected).parts]
    if (len(parts) < 9 or parts[-5:] != ["00040000", parts[-4], "data", "00000001", "main"]
        or TITLE_GAMES.get(parts[-4]) != game or "nintendo 3ds" not in parts):
        return False
    return not any(c is not own[0] and (c.get("modified") is None or c["modified"] >= own[0]["modified"])
                   for c in matching)


class BadgeEggRemote:
    def __init__(self, session, season_id):
        self.session, self.sid = session, str(UUID(season_id))

    def _path(self, reward_id=None, step=""):
        base = f"/v1/launcher/seasons/{self.sid}/badge-eggs"
        return base if reward_id is None else f"{base}/{UUID(reward_id)}{step}"

    def list(self):
        return self.session.request("GET", self._path())

    def get(self, reward_id, operation_id):
        return self.session.request("GET", self._path(reward_id, f"?operation_id={UUID(operation_id)}"))

    def claim(self, reward_id, operation_id, source_sha256, identity_revision_id):
        return self.session.request("PUT", self._path(reward_id, "/claim"), body={
            "operation_id": operation_id, "source_sha256": source_sha256,
            "identity_revision_id": identity_revision_id})

    def release(self, reward_id, operation_id):
        return self.session.request("PUT", self._path(reward_id, "/release"), body={"operation_id": operation_id})

    def complete(self, reward_id, operation_id, output):
        return self.session.upload(self._path(reward_id, f"/complete?operation_id={UUID(operation_id)}"), output)


class RewardEggRemote(BadgeEggRemote):
    """The complete Box 6 queue (badge and roulette eggs), same protocol.

    Journal records from older versions hold badge reward UUIDs; this queue
    recovers those too, so an upgrade never strands a half-finished delivery.
    """

    def _path(self, reward_id=None, step=""):
        base = f"/v1/launcher/seasons/{self.sid}/reward-eggs"
        return base if reward_id is None else f"{base}/{UUID(reward_id)}{step}"


class LauncherBadgeEggs:
    def __init__(self, controller, remote, *, trainer_id, recovery_context_check,
                 stop=lambda: False, clock=time.monotonic, context_check=lambda: True):
        self.controller, self.remote, self.engine = controller, remote, controller.engine
        self.sid, self.tid = remote.sid, str(UUID(trainer_id))
        self.stop, self.context_check = stop, context_check
        self.recovery_context_check = recovery_context_check
        if self.engine is None or not self.engine.allows(KIND):
            raise WriteSafetyError("BADGE_EGGS_DISABLED")
        self.quiet = QuietClosedSave(self.engine.files, controller.selected, stop=stop, clock=clock)
        with self.engine._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS badge_egg_bindings(id TEXT PRIMARY KEY,record TEXT NOT NULL)")

    def records(self):
        with self.engine._db() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT record FROM badge_egg_bindings")]

    def pending(self):
        return [r for r in self.records() if r["state"] not in SETTLED
                and r["season_id"] == self.sid and r["trainer_id"] == self.tid]

    def _state(self, record, state):
        record.update(state=state, updated_at=datetime.now(UTC).isoformat())
        with self.engine._db() as db:
            db.execute("INSERT INTO badge_egg_bindings VALUES(?,?) ON CONFLICT(id) DO UPDATE SET record=excluded.record",
                       (record["operation_id"], json.dumps(record, sort_keys=True, separators=(",", ":"))))
        self._gate()

    def _gate(self):
        self.controller.gate.recovery_required = bool(pending_badge_eggs(self.engine)) or (
            any(r.status in ("PREPARED", "AWAITING_CONFIRMATION", "RECOVERY_REQUIRED") for r in self.engine.pending())
            or self.controller._transfer_notice() is not None)

    def _guard(self):
        if self.stop() or not self.context_check():
            self.quiet.reset()
            raise WriteSafetyError("BADGE_EGGS_DEFERRED")

    def _recovery_guard(self):
        # Proving a past write does not depend on the selected save or whether
        # a game is now open, but MUST remain in the journal owner's session.
        if self.stop() or not self.recovery_context_check():
            raise WriteSafetyError("BADGE_EGGS_DEFERRED")

    @staticmethod
    def _proven_unwritten(local):
        return (not local or not local.get("commit_started") or (
            local.get("status") == "REJECTED"
            and local.get("error") == "INTERRUPTED_WITH_ORIGINAL_PRESERVED"))

    @staticmethod
    def _receipt(data, record, status):
        if (not isinstance(data, dict) or data.get("reward_id") != record["reward_id"]
            or data.get("operation_id") != record["operation_id"] or data.get("status") != status
            or data.get("season_id") != record["season_id"] or data.get("trainer_id") != record["trainer_id"]):
            raise WriteSafetyError("BADGE_EGGS_RECEIPT_MISMATCH")

    def _local(self, record):
        if not record.get("engine_operation_id"):
            return None
        try:
            return self.engine._load(record["engine_operation_id"])
        except WriteSafetyError as error:
            if error.code == "WRITE_OPERATION_NOT_FOUND":
                return None
            raise

    def _release_unwritten(self, record):
        self.quiet.reset()
        self._recovery_guard()
        local = self._local(record)
        if local:
            if not self._proven_unwritten(local) or local["status"] in ("APPLIED_VERIFIED", "RESTORED_VERIFIED"):
                raise WriteSafetyError("BADGE_EGGS_RECOVERY_REQUIRED")
            if local["status"] not in ("REJECTED",):
                self.controller._record(self.engine.abandon_unapplied_badge_egg(record["engine_operation_id"],
                    paired_permit=PairedApplyPermit(record["engine_operation_id"])))
        self._recovery_guard()
        receipt = self.remote.release(record["reward_id"], record["operation_id"])
        self._recovery_guard()
        self._receipt(receipt, record, "PENDING")
        if receipt.get("claim_released") is not True:
            raise WriteSafetyError("BADGE_EGGS_RECEIPT_MISMATCH")
        self._state(record, "RELEASED")

    def _complete(self, record):
        self._recovery_guard()
        local = self._local(record)
        if not local or local["status"] != "APPLIED_VERIFIED":
            raise WriteSafetyError("BADGE_EGGS_RECOVERY_REQUIRED")
        intent = WriteIntent.create(**record["intent"])
        source = self.engine._backup_bytes(local)
        prepared = self.engine.native.prepare(source, intent)
        if prepared.output_hash != local["output_hash"]:
            raise WriteSafetyError("BADGE_EGGS_RECOVERY_REQUIRED")
        self.engine.native.verify(source, prepared.output, intent, prepared)
        self._recovery_guard()
        receipt = self.remote.complete(record["reward_id"], record["operation_id"], prepared.output)
        self._recovery_guard()
        self._receipt(receipt, record, "COMPLETED")
        if receipt.get("source_sha256") != intent.expected_sha256 or receipt.get("output_sha256") != prepared.output_hash:
            raise WriteSafetyError("BADGE_EGGS_RECEIPT_MISMATCH")
        self._state(record, "COMPLETED")
        self.controller.on_verified()
        return receipt

    def settle(self):
        if not self.pending():
            return {"completed": [], "waiting": []}
        with self.controller._operation(recovery=True):
            return self._settle()

    def _settle(self):
        completed, waiting = [], []
        for record in self.pending():
            local = None
            try:
                self._recovery_guard()
                local = self._local(record)
                if local and local["status"] in ("PREPARED", "RECOVERY_REQUIRED"):
                    self.controller._record(self.engine.reconcile(record["engine_operation_id"]))
                    local = self._local(record)
                if local and local["status"] == "APPLIED_VERIFIED":
                    # Completion is idempotent and uses the retained original,
                    # never overwriting a save the trainer progressed meanwhile.
                    self._complete(record)
                    completed.append(record["reward_id"])
                elif self._proven_unwritten(local):
                    # A lost claim response is read back by its original nonce;
                    # it never authorizes speculative preparation or another draw.
                    self._recovery_guard()
                    receipt = self.remote.get(record["reward_id"], record["operation_id"])
                    self._recovery_guard()
                    if receipt.get("claim_released") is True:
                        self._receipt(receipt, record, "PENDING")
                        if local and local["status"] != "REJECTED":
                            self.controller._record(self.engine.abandon_unapplied_badge_egg(record["engine_operation_id"],
                                paired_permit=PairedApplyPermit(record["engine_operation_id"])))
                        self._state(record, "RELEASED")
                    else:
                        self._receipt(receipt, record, "RESERVED")
                        self._release_unwritten(record)
                else:
                    waiting.append(record["reward_id"])
            except BackendError as error:
                try:
                    self._recovery_guard()
                except WriteSafetyError:
                    waiting.append(record["reward_id"])
                    continue
                if error.status == 404 and not local:
                    # Authoritative lookup proves a claim never existed. There
                    # cannot be a native write without the journaled intent.
                    self._state(record, "RELEASED")
                else:
                    waiting.append(record["reward_id"])
            except (WriteSafetyError, OSError):
                waiting.append(record["reward_id"])
        self._gate()
        return {"completed": completed, "waiting": waiting}

    def poll(self, *, game, trainer_key, canonical_receipt):
        """One silent attempt per turn; canonical_receipt(hash) is read-only.

        A missing receipt returns NEEDS_SYNC; the runtime's ordinary trusted
        upload of current bytes remains responsible for creating that receipt.
        """
        settled = self.settle()
        if settled["waiting"]:
            return {"status": "WAITING", **settled}
        self._guard()
        snapshot = self.quiet.observe((self.sid, self.tid, game, trainer_key))
        if snapshot is None:
            return {"status": "QUIET_WAIT"}
        if not canonical_receipt(snapshot.sha256):
            return {"status": "NEEDS_SYNC"}
        listing = self.remote.list()
        if (listing.get("season_id") != self.sid or listing.get("trainer_id") != self.tid
            or listing.get("source_sha256") != snapshot.sha256):
            return {"status": "NEEDS_SYNC"}
        revision = str(UUID(listing["identity_revision_id"]))
        reward = next((r for r in listing.get("items", [])
                       if r.get("status") == "PENDING" and not r.get("blocked_reason")), None)
        if reward is None:
            return {"status": "IDLE"}
        rid = str(UUID(reward["reward_id"]))
        with self.controller._operation(recovery=True):
            self._guard()
            if pending_badge_eggs(self.engine) or self.engine.pending() or self.controller._transfer_notice() is not None:
                return {"status": "WAITING"}
            source = self.quiet.require_current(snapshot)
            if not canonical_receipt(source.sha256):
                return {"status": "NEEDS_SYNC"}
            read = self.engine.native.egg_reward_capacity(source.data)
            if (read.get("game"), read.get("trainer_key"), read.get("source_sha256"), read.get("box_index")) != (
                game, trainer_key, source.sha256, 5):
                raise WriteSafetyError("BADGE_EGGS_OTHER_SAVE")
            if read.get("can_insert") is not True:
                return {"status": "BOX_FULL"}
            self._guard()
            self.quiet.require_current(snapshot)
            record = dict(operation_id=str(uuid4()), reward_id=rid, season_id=self.sid,
                trainer_id=self.tid, path=source.path, source_sha256=source.sha256,
                identity_revision_id=revision, created_at=datetime.now(UTC).isoformat(),
                engine_operation_id=None, intent=None)
            self._state(record, "CLAIMING")
            try:
                self._recovery_guard()
                claimed = self.remote.claim(rid, record["operation_id"], source.sha256, revision)
            except BackendError as error:
                self._recovery_guard()
                if error.status in (403, 404, 409, 422):
                    # An explicit rejected claim has not reserved this nonce.
                    self._state(record, "RELEASED")
                raise
            self._recovery_guard()
            self._receipt(claimed, record, "RESERVED")
            intent = WriteIntent.create(**claimed["intent"])
            mutation = intent.mutation
            if (intent.expected_sha256, intent.game, intent.trainer_key, mutation.get("kind"), mutation.get("reward_id")) != (
                source.sha256, game, trainer_key, KIND, rid):
                raise WriteSafetyError("BADGE_EGGS_RECEIPT_MISMATCH")
            if claimed.get("source_sha256") != source.sha256 or claimed.get("identity_revision_id") != revision:
                raise WriteSafetyError("BADGE_EGGS_RECEIPT_MISMATCH")
            record.update(intent=intent.to_payload(), engine_operation_id=intent.operation_id)
            self._state(record, "RESERVED")
            try:
                self._guard()
                self.quiet.require_current(snapshot)
                target = self.engine.enroll(Path(source.path))
                local = self._local(record)
                if (local and local["status"] == "REJECTED" and local.get("error") in (
                    "EGG_DEFERRED_BEFORE_APPLY", "INTERRUPTED_WITH_ORIGINAL_PRESERVED")):
                    self.engine.rearm_unapplied_badge_egg(intent.operation_id, target=target,
                        paired_permit=PairedApplyPermit(intent.operation_id), closed_emulator_confirmed=True)
                prepared = self.engine.prepare(target, intent, closed_emulator_confirmed=True)
                if prepared.status != "AWAITING_CONFIRMATION":
                    raise WriteSafetyError(prepared.error or "BADGE_EGGS_DEFERRED")
                self._guard()
                self.quiet.require_current(snapshot)
                applied = self.engine.confirm(intent.operation_id, closed_emulator_confirmed=True,
                    paired_permit=PairedApplyPermit(intent.operation_id))
            except Exception:
                local = self._local(record)
                if not local or not local.get("commit_started"):
                    self._release_unwritten(record)
                raise
            if applied.status != "APPLIED_VERIFIED" or applied.current_matches_receipt is not True:
                raise WriteSafetyError("BADGE_EGGS_RECOVERY_REQUIRED")
            self.controller._record(applied)
            self._state(record, "WRITTEN")
            self.quiet.reset()
            try:
                self._complete(record)
                return {"status": "COMPLETED", "reward_id": rid}
            except BackendError:
                return {"status": "WRITTEN", "reward_id": rid}
