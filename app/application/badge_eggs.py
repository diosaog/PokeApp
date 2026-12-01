"""Server-selected, once-only badge eggs; actual native output is the proof."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import secrets
from threading import BoundedSemaphore

from app.domain.badge_eggs import CATALOG_VERSION, eligible_pool
from app.repositories.supabase.season_admin import SeasonAdminRejected
from app.save_parser.write_models import WriteIntent


def refuse(code, status=409):
    raise SeasonAdminRejected(code, status)


def pool_hash(game, pool):
    return sha256(json.dumps({"catalog_version": CATALOG_VERSION, "game": game, "species": list(pool)},
        sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def available_pool(context):
    excluded = [*context["history_species"], *(row["spec"]["species_id"] for row in context["prior_draws"])]
    return eligible_pool(context["payload"]["game"], excluded)


class BadgeEggRewards:
    def __init__(self, repository, parser, native, *, after_registration=None):
        self.repo, self.parser, self.native = repository, parser, native
        self.after_registration = after_registration or (lambda sid, tid: None)
        self.slots = BoundedSemaphore(2)

    def _call(self, operation, sid, tid, **values):
        return self.repo.execute(operation, sid, tid, **values)

    def load(self, sid, tid, reward_id, operation_id=None):
        return self._call("load", sid, tid, reward_id=reward_id, operation_id=operation_id)

    def listing(self, sid, tid):
        result = self._call("list", sid, tid)
        context = self._call("context", sid, tid, reward_id=None)
        for row in result["items"]:
            if row["status"] != "PENDING":
                continue
            if context["player"]["dead_box_number"] == 6:
                row["blocked_reason"] = "EGG_REWARD_BOX6_IS_DEAD_BOX"
                continue
            scoped = {**context, "prior_draws": [d for d in context["prior_draws"] if d["reward_id"] != row["reward_id"]]}
            pool = available_pool(scoped)
            if not pool:
                row["blocked_reason"] = "EGG_REWARD_POOL_EMPTY"
            elif row.get("spec") and (row["spec"]["catalog_version"] != CATALOG_VERSION
                or row["spec"]["species_id"] not in pool):
                row["blocked_reason"] = "EGG_REWARD_DRAW_FAMILY_OWNED"
        return result

    def claim(self, sid, tid, reward_id, body):
        if not self.slots.acquire(blocking=False):
            refuse("EGG_REWARD_VERIFIER_BUSY", 429)
        try:
            return self._claim(sid, tid, reward_id, body)
        finally:
            self.slots.release()

    def _claim(self, sid, tid, reward_id, body):
        operation_id = body["operation_id"]
        try:
            previous = self.load(sid, tid, reward_id, operation_id)
        except SeasonAdminRejected as error:
            if error.code != "EGG_REWARD_OPERATION_NOT_FOUND":
                raise
        else:
            if (previous["source_sha256"], previous["identity_revision_id"]) != (
                body["source_sha256"], body["identity_revision_id"]):
                refuse("EGG_REWARD_IDEMPOTENCY_CONFLICT")
            return previous
        row = self.load(sid, tid, reward_id)
        if row["status"] == "COMPLETED":
            return row
        if row["status"] == "RESERVED":
            refuse("EGG_REWARD_CLAIMED")
        for attempt in range(3):
            context = self._call("context", sid, tid, reward_id=reward_id)
            saved, revision = context["save"], context["revision"]
            if (saved["sha256"], revision["id"]) != (body["source_sha256"], body["identity_revision_id"]):
                refuse("EGG_REWARD_SOURCE_CHANGED")
            if context["player"]["dead_box_number"] == 6:
                refuse("EGG_REWARD_BOX6_IS_DEAD_BOX")
            source = self.repo.read_source(saved)
            capacity = self.native.egg_reward_capacity(source)
            if capacity["source_sha256"] != saved["sha256"] or capacity["game"] != context["payload"]["game"]:
                refuse("EGG_REWARD_SOURCE_CHANGED")
            if capacity["box_index"] != 5 or capacity["can_insert"] is not True:
                refuse("EGG_REWARD_BOX_FULL")
            pool = available_pool(context)
            if not pool:
                refuse("EGG_REWARD_POOL_EMPTY")
            spec = row.get("spec")
            if spec is not None:
                if spec["catalog_version"] != CATALOG_VERSION or spec["species_id"] not in pool:
                    refuse("EGG_REWARD_DRAW_FAMILY_OWNED")
            else:
                spec = dict(schema_version=1, catalog_version=CATALOG_VERSION, pool_hash=pool_hash(capacity["game"], pool),
                    species_id=pool[secrets.randbelow(len(pool))], egg_seed=secrets.token_hex(32),
                    awarded_on=datetime.now(timezone.utc).date().isoformat())
            mutation = {"kind": "grant_badge_egg", "reward_id": reward_id,
                **{key: spec[key] for key in ("species_id", "egg_seed", "awarded_on")}}
            intent = WriteIntent.create(expected_sha256=saved["sha256"], game=capacity["game"],
                trainer_key=capacity["trainer_key"], mutation=mutation)
            prepared = self.native.prepare(source, intent)
            from app.application.save_ingestion import badge_egg_registration

            # Prove prospective identity/provenance before issuing a write.
            # Native generation checks current-byte collisions; this also
            # catches retained historical identities and poisoned evidence.
            badge_egg_registration(sid, tid, self.parser.parse(prepared.output), self.parser.version,
                saved["id"], sha256(prepared.output).hexdigest(), context["registration"], reward_id, spec)
            try:
                return self._call("reserve", sid, tid, reward_id=reward_id, **body, save_file_id=saved["id"],
                    context_hash=context["context_hash"], spec=spec, eligible_pool=list(pool), intent=intent.to_payload())
            except SeasonAdminRejected as error:
                if error.code != "EGG_REWARD_DRAW_CONTEXT_CHANGED" or attempt == 2:
                    raise
                # Another own grant reserved a family first. No outcome from
                # this failed reservation was issued or persisted; read again.
                row = self.load(sid, tid, reward_id)
        raise AssertionError("Unreachable badge egg reservation")

    def release(self, sid, tid, reward_id, operation_id):
        return self._call("release", sid, tid, reward_id=reward_id, operation_id=operation_id)

    def complete(self, sid, tid, reward_id, operation_id, output):
        if not self.slots.acquire(blocking=False):
            refuse("EGG_REWARD_VERIFIER_BUSY", 429)
        try:
            return self._complete(sid, tid, reward_id, operation_id, output)
        finally:
            self.slots.release()

    def _complete(self, sid, tid, reward_id, operation_id, output):
        row = self.load(sid, tid, reward_id, operation_id)
        output_hash = sha256(output).hexdigest()
        if row["status"] == "COMPLETED":
            if row["output_sha256"] != output_hash:
                refuse("EGG_REWARD_IDEMPOTENCY_CONFLICT")
            return row
        if row["status"] != "RESERVED":
            refuse("EGG_REWARD_NOT_RESERVED")
        context = self._call("context", sid, tid, reward_id=reward_id)
        saved = context["save"]
        if (saved["id"], saved["sha256"], context["revision"]["id"]) != (
            row["save_file_id"], row["source_sha256"], row["identity_revision_id"]):
            refuse("EGG_REWARD_SOURCE_CHANGED")
        source = self.repo.read_source(saved)
        intent = WriteIntent.create(**row["intent"])
        prepared = self.native.prepare(source, intent)
        self.native.verify(source, output, intent, prepared)
        observed = self.parser.parse(output)
        from app.application.save_ingestion import badge_egg_registration

        registration = badge_egg_registration(sid, tid, observed, self.parser.version, saved["id"], output_hash,
            context["registration"], reward_id, row["spec"])
        self.repo.store_raw(registration["storage_key"], output, output_hash)
        receipt = self._call("complete", sid, tid, reward_id=reward_id, operation_id=operation_id,
            output_sha256=output_hash, registration=registration, result={"semantic_diff": prepared.semantic_diff})
        try:
            self.after_registration(sid, tid)
        except Exception:
            pass  # verified registration is already committed
        return receipt
