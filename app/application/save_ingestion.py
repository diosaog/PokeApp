"""Original bytes â†’ isolated server parser â†’ existing authoritative V2 save model."""

from dataclasses import asdict
from hashlib import sha256
from threading import BoundedSemaphore
from uuid import NAMESPACE_URL, uuid5

from app.domain.pokemon_identity import (
    ParsedPokemonObservation,
    PokemonEntity,
    digest,
    identity_evidence_from_dict,
    reconcile_pokemon,
    trusted_native_identity,
)
from app.repositories.supabase.season_admin import SeasonAdminRejected
from app.save_parser.files import MAX_SAVE_BYTES
from app.save_parser.models import SaveError, progress_evidence
from app.save_parser.registration import SaveRegistration, observation_digest


# ParsedPokemon.gender: 0 male, 1 female, 2 genderless (PKHeX convention).
GENDERS = ("M", "F", "N")


def reject(code, status=409):
    raise SeasonAdminRejected(code, status)


def parsed_payload(observation, save_id, trainer_id, raw_hash):
    """Neutral slot envelope already consumed by PC, identity and progress reads."""

    def stats(values):
        return dict(zip(("hp", "atk", "defense", "spa", "spd", "spe"), values))

    def pokemon(p):
        if p is None:
            return None
        value = {
            "species": f"PokÃ©mon #{p.species_id}",
            "nickname": p.nickname,
            "level": p.level,
            "types": [],
            "item": f"Item #{p.item_id}" if p.item_id else "",
            "item_generation": observation.generation,
            "moves": [{"name": f"Move #{m.id}", "pp": m.pp} for m in p.moves if m.id],
            "is_shiny": p.shiny,
            # Facts the trusted parser already reads, kept so the owner's
            # Showdown export and Team Lock snapshots name the exact Pokémon
            # (Meowstic-F, Rotom-Wash, a male Pikachu) in every game.
            "gender": GENDERS[p.gender],
            "form": p.form,
            "ability": f"Ability #{p.ability_id}",
            "nature": f"Nature #{p.nature_id}",
            "ivs": stats(p.ivs),
            "evs": stats(p.evs),
            "identity_evidence": asdict(p.identity),
            "legacy_fingerprints": [],
        }
        if observation.native_progress is not None:
            value["identity_evidence"] = asdict(
                trusted_native_identity(
                    p.identity, trainer=observation.trainer, is_egg=p.is_egg
                )
            )
            value["is_egg"] = p.is_egg
        if observation.game in {"OR", "AS", "SN", "MN", "US", "UM"}:
            # Public form/type facts from the same trusted parser, never inferred
            # from nickname or from another game's species table.
            value.update(form=p.form, item_generation=observation.generation)
            value["types"] = list(dict.fromkeys(f"Type #{t}" for t in p.type_ids))
        return value

    result = {
        "save_record_id": save_id,
        "trainer_id": trainer_id,
        "source_hash": raw_hash,
        "game": observation.game,
        "generation": observation.generation,
        "trainer": observation.trainer.model_dump(mode="json"),
        "observed_progress": progress_evidence(observation, raw_hash),
        "party": [
            {"slot_number": i, "pokemon": pokemon(p)}
            for i, p in enumerate(observation.party, 1)
        ],
        "boxes": [
            {
                "box_number": b.number,
                "slots": [
                    {"slot_number": i, "pokemon": pokemon(p)}
                    for i, p in enumerate(b.slots, 1)
                ],
            }
            for b in observation.boxes
        ],
    }
    if observation.native_progress is not None:
        result["native_progress"] = observation.native_progress.model_dump(mode="json")
        result["identity_policy_version"] = 2
    return result


class TrustedSaveIngestion:
    def __init__(self, repository, parser, after_registration=None):
        self.repository, self.parser = repository, parser
        self.slots = BoundedSemaphore(2)
        # Optional best-effort hook (Administración › Avisos): only queues work
        # on its own thread, never delays or fails an accepted registration.
        self.after_registration = after_registration

    def context(self, season_id, trainer_id):
        context = self.repository.execute(
            "context", {"season_id": season_id, "trainer_id": trainer_id}
        )
        # The trainer's own bound game and in-game trainer (null before the
        # first accepted save): the Launcher sends this season only the save
        # it accepts and explains when another game is selected.
        identity = context.get("save_identity")
        return {
            "current_save_id": context["current_save_id"],
            "save_identity": identity if isinstance(identity, dict) else None,
        }

    def receipt(self, season_id, trainer_id, raw_hash):
        return SaveRegistration.model_validate(
            self.repository.execute(
                "receipt",
                {"season_id": season_id, "trainer_id": trainer_id, "sha256": raw_hash},
            )
        )

    def receive(
        self, season_id, trainer_id, raw_hash, expected_save_id, local_digest, data
    ):
        if not data or len(data) > MAX_SAVE_BYTES:
            reject("INVALID_SAVE_SIZE", 413)
        if sha256(data).hexdigest() != raw_hash:
            reject("SAVE_HASH_MISMATCH")
        if not self.slots.acquire(blocking=False):
            reject("SAVE_PARSER_BUSY", 429)
        try:
            return self._receive(
                season_id, trainer_id, raw_hash, expected_save_id, local_digest, data
            )
        finally:
            self.slots.release()

    def _receive(self, sid, tid, raw_hash, expected, local_digest, data):
        scope = {"season_id": sid, "trainer_id": tid}
        # Reconciliation before parsing/storage. Never rewind a newer current save on replay.
        try:
            receipt = self.receipt(sid, tid, raw_hash)
        except SeasonAdminRejected as error:
            if error.status != 404:
                raise
        else:
            if receipt.observation_digest != local_digest:
                reject("SAVE_PARSE_MISMATCH")
            return receipt
        context = self.repository.execute("context", scope)
        if context["current_save_id"] != expected:
            reject("SAVE_CONTEXT_CHANGED")
        try:
            observed = self.parser.parse(data)
        except SaveError as error:
            reject(error.code.value, 422)
        observed_digest = observation_digest(observed, self.parser.version)
        if observed_digest != local_digest:
            reject("SAVE_PARSE_MISMATCH")
        identity = {
            "game": observed.game,
            "trainer": observed.trainer.model_dump(mode="json"),
        }
        if (
            context["save_identity"] is not None
            and context["save_identity"] != identity
        ):
            reject("SAVE_TRAINER_MISMATCH")
        if context["current_save_id"] is not None and context["save_identity"] is None:
            reject("SAVE_IDENTITY_UNPROVEN")
        request = registration_request(
            sid, tid, raw_hash, expected, observed, self.parser.version, context
        )
        key = request["storage_key"]
        self.repository.store_raw(key, data, raw_hash)
        registration = SaveRegistration.model_validate(
            self.repository.execute("register", request)
        )
        if self.after_registration is not None:
            try:
                self.after_registration(sid, tid)
            except Exception:  # noqa: BLE001 - the save is already accepted
                pass
        return registration


def registration_request(
    sid, tid, raw_hash, expected, observed, parser_version, context
):
    """Build the same native registration plan for ingestion and the private verifier.

    Context/provenance must come from persisted server authority, never client DTOs.
    """
    scope = {"season_id": sid, "trainer_id": tid}
    observed_digest = observation_digest(observed, parser_version)
    identity = {
        "game": observed.game,
        "trainer": observed.trainer.model_dump(mode="json"),
    }
    save_id = str(uuid5(NAMESPACE_URL, f"pokeapp:save:{sid}:{tid}:{raw_hash}"))
    parsed_id = str(uuid5(NAMESPACE_URL, f"pokeapp:parsed:{save_id}:{parser_version}"))
    payload = parsed_payload(observed, save_id, tid, raw_hash)
    plan = None
    if observed.generation < 6 or observed.native_progress is not None:
        native = observed.generation >= 6
        incoming = (
            tuple(
                ParsedPokemonObservation(
                    location,
                    trusted_native_identity(
                        p.identity, trainer=observed.trainer, is_egg=p.is_egg
                    ),
                )
                for location, p in observed.occupied()
            )
            if native
            else observed.identity_observations()
        )
        previous = tuple(
            PokemonEntity(
                r["id"],
                identity_evidence_from_dict(r["initial_evidence"]),
                r["identity_status"],
            )
            for r in context["entities"]
        )
        reconciliation = reconcile_pokemon(
            previous,
            incoming,
            save_file_id=save_id,
            proven_entity_ids=frozenset(context.get("proven_entity_ids", ())),
            # Authorized training replaces the scoped entity evidence before
            # building this plan, just as its SQL finalizer does atomically.
            # Use that current evidence, while retaining the immutable egg proof.
            badge_egg_provenance=tuple(
                proof | {"current_evidence": next(
                    (asdict(entity.evidence) for entity in previous if entity.id == proof["pokemon_entity_id"]),
                    proof.get("current_evidence") or proof["egg_evidence"],
                )} for proof in context.get("badge_egg_provenance", ())
            ),
            unresolved_evidence=tuple(
                identity_evidence_from_dict(e)
                for e in (
                    *context.get("unresolved_evidence", []),
                    *context.get("foreign_transfer_evidence", []),
                )
            )
            if native
            else (),
        )
        head = context["head"]
        plan = dict(
            **scope,
            save_file_id=save_id,
            parsed_save_id=parsed_id,
            parsed_payload=payload,
            expected_predecessor_id=head["id"] if head else None,
            capture_stream_id=head["capture_stream_id"]
            if head
            else str(uuid5(NAMESPACE_URL, f"pokeapp:accept:{sid}:{tid}")),
            capture_sequence=head["capture_sequence"] + 1 if head else 1,
            identity_schema_version=2 if native else 1,
            reconciliation_version=2 if native else 1,
            input_signature=digest([asdict(o) for o in incoming]),
            bindings=[],
        )
        for binding in reconciliation.bindings:
            obs = binding.observation
            plan["bindings"].append(
                {
                    **asdict(obs.location),
                    "outcome": binding.outcome,
                    "pokemon_entity_id": binding.pokemon_entity_id,
                    "candidate_entity_ids": list(binding.candidate_entity_ids),
                    "evidence": asdict(obs.evidence),
                    "candidate_key": obs.evidence.candidate_key,
                    "observation_signature": obs.signature,
                    "legacy_fingerprints": [],
                }
            )
    # 'trusted' prefix is deliberately outside browser-owned Storage path policies.
    key = f"trusted/{tid}/{sid}/{raw_hash}.sav"
    request = dict(
        **scope,
        sha256=raw_hash,
        save_id=save_id,
        parsed_id=parsed_id,
        expected_save_id=expected,
        storage_key=key,
        parser_version=parser_version,
        observation_digest=observed_digest,
        save_identity=identity,
        payload=payload,
        identity_plan=plan,
    )
    return request


def badge_egg_registration(sid, tid, observed, parser_version, source_save_id,
                           output_hash, context, reward_id, spec):
    """Only called after byte-for-byte regeneration of an authorized grant.

    This helper does not authorize client-supplied species or ordinary uploads.
    The completion transaction independently binds the resulting proof to its
    reserved operation/output, then atomically registers the new identity.
    """
    from uuid import UUID
    from app.domain.pokemon_identity import native_identity_collision

    UUID(reward_id)
    candidates = [(location, p) for location, p in observed.occupied()
                  if location.source == "box" and location.box_number == 6
                  and p.is_egg and p.species_id == spec["species_id"]]
    if len(candidates) != 1:
        reject("EGG_REWARD_VERIFICATION_REQUIRED")
    location, pokemon = candidates[0]
    evidence = trusted_native_identity(pokemon.identity, trainer=observed.trainer, is_egg=True)
    if (pokemon.level != 1 or pokemon.ability_id != 54 or pokemon.form != 0
        or not evidence.source_trainer_match or evidence.egg_date != spec["awarded_on"]
        or evidence.met_location != 0 or evidence.met_date is not None
        or any(native_identity_collision(evidence, identity_evidence_from_dict(row["initial_evidence"]))
               for row in context["entities"])):
        reject("EGG_REWARD_VERIFICATION_REQUIRED")
    save_id = str(uuid5(NAMESPACE_URL, f"pokeapp:save:{sid}:{tid}:{output_hash}"))
    entity_id = str(uuid5(UUID(save_id), "pokeapp-identity-v2:" + evidence.candidate_key))
    proof = {"reward_id": reward_id, "pokemon_entity_id": entity_id, "egg_evidence": asdict(evidence)}
    authorized = context | {"badge_egg_provenance": [*context.get("badge_egg_provenance", ()), proof]}
    request = registration_request(sid, tid, output_hash, source_save_id, observed, parser_version, authorized)
    bindings = [b for b in request["identity_plan"]["bindings"] if b["source"] == "box"
                and b["box_number"] == 6 and b["slot_number"] == location.slot_number]
    if len(bindings) != 1 or bindings[0]["outcome"] != "NEW" or bindings[0]["pokemon_entity_id"] != entity_id:
        reject("EGG_REWARD_VERIFICATION_REQUIRED")
    request["badge_egg_provenance"] = proof
    return request
