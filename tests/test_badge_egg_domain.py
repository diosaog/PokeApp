from dataclasses import asdict, replace
from uuid import uuid4
import unittest

from app.domain.badge_eggs import eligible_pool, evolution_family, FORBIDDEN_SPECIES
from app.domain.pokemon_identity import (
    TrustedNativeIdentityEvidence, PokemonEntity, PokemonLocation,
    ParsedPokemonObservation, reconcile_pokemon, badge_egg_identity_proven,
)
from app.save_parser.write_models import WriteIntent, WriteSafetyError


def egg(**changes):
    return TrustedNativeIdentityEvidence(**dict(
        schema_version=2, format=6, pid=12345, encryption_constant=98765,
        ot_tid=12, ot_sid=34, ot_name="EggTest", ot_gender=0, origin_version=24,
        language=7, met_location=0, met_level=1, met_date=None,
        egg_location=60002, egg_date="2026-12-01", ivs=(1, 2, 3, 4, 5, 6),
        is_egg=True, source_trainer_match=True,
    ) | changes)


class BadgeEggDomainTests(unittest.TestCase):
    def test_pool_unique_bases_babies_branches_and_single_species(self):
        pool = eligible_pool("Y")
        self.assertEqual(tuple(sorted(set(pool))), pool)
        self.assertTrue({443, 390, 137, 172, 298, 132, 201} <= set(pool))
        self.assertTrue({445, 392, 474, 25, 183, 184}.isdisjoint(pool))
        self.assertTrue(FORBIDDEN_SPECIES.isdisjoint(pool))
        self.assertTrue(all(species <= 721 for species in pool))

    def test_excludes_whole_family_from_any_stage_or_branch(self):
        for species in (133, 134, 135, 136, 196, 197, 470, 471, 700):
            self.assertNotIn(133, eligible_pool("Y", (species,)))
        for species in (172, 25, 26):
            self.assertNotIn(172, eligible_pool("X", (species,)))
        self.assertEqual(frozenset((137, 233, 474)), evolution_family(474))
        self.assertEqual(eligible_pool("Y", (443, 445)), eligible_pool("Y", (445,)))

    def test_each_species_has_one_entry_and_games_have_real_limits(self):
        self.assertIn(803, eligible_pool("US"))
        self.assertNotIn(803, eligible_pool("SN"))
        for bad in ("PT", "", None):
            with self.assertRaises(ValueError):
                eligible_pool(bad)
        for bad in (0, 808, True, "443"):
            with self.assertRaises(ValueError):
                eligible_pool("Y", (bad,))

    def test_only_immutable_provenance_accepts_egg_and_natural_hatch(self):
        original, entity_id = egg(), str(uuid4())
        proof = {"reward_id": str(uuid4()), "pokemon_entity_id": entity_id, "egg_evidence": asdict(original)}
        hatched = replace(original, is_egg=False, met_location=12, met_date="2026-12-02")
        self.assertTrue(badge_egg_identity_proven(original, proof))
        self.assertTrue(badge_egg_identity_proven(hatched, proof))
        for changed in (replace(hatched, pid=1), replace(hatched, encryption_constant=2),
                        replace(hatched, ivs=(31,)*6), replace(hatched, met_level=5),
                        replace(hatched, met_location=0), replace(hatched, met_date="2026-11-30"),
                        replace(hatched, egg_date="2026-12-02"), replace(hatched, ot_name="Other")):
            self.assertFalse(badge_egg_identity_proven(changed, proof))
        frozen = proof | {"current_evidence": asdict(hatched)}
        self.assertTrue(badge_egg_identity_proven(hatched, frozen))
        self.assertFalse(badge_egg_identity_proven(replace(hatched, met_location=13), frozen))
        self.assertFalse(badge_egg_identity_proven(original, frozen))

    def test_reconciliation_preserves_entity_after_hatching_but_rejects_clones(self):
        original, save_id = egg(), str(uuid4())
        obs = ParsedPokemonObservation(PokemonLocation("box", 6, 1), original)
        self.assertEqual("AMBIGUOUS", reconcile_pokemon((), (obs,), save_file_id=save_id).bindings[0].outcome)
        proof = {"reward_id": str(uuid4()), "pokemon_entity_id": str(uuid4()), "egg_evidence": asdict(original)}
        first = reconcile_pokemon((), (obs,), save_file_id=save_id, badge_egg_provenance=(proof,))
        self.assertEqual("NEW", first.bindings[0].outcome)
        entity_id = first.bindings[0].pokemon_entity_id
        proof["pokemon_entity_id"] = entity_id
        previous = (PokemonEntity(entity_id, original),)
        hatch = replace(obs, evidence=replace(original, is_egg=False, met_location=12, met_date="2026-12-02"))
        result = reconcile_pokemon(previous, (hatch,), save_file_id=str(uuid4()), badge_egg_provenance=(proof,))
        self.assertEqual(("MATCHED", entity_id), (result.bindings[0].outcome, result.bindings[0].pokemon_entity_id))
        duplicate = replace(hatch, location=PokemonLocation("party", 0, 1))
        result = reconcile_pokemon(previous, (hatch, duplicate), save_file_id=str(uuid4()), badge_egg_provenance=(proof,))
        self.assertTrue(all(binding.outcome == "AMBIGUOUS" for binding in result.bindings))
        poisoned = reconcile_pokemon(previous, (hatch,), save_file_id=str(uuid4()),
            badge_egg_provenance=(proof,), unresolved_evidence=(original,))
        self.assertEqual("AMBIGUOUS", poisoned.bindings[0].outcome)

    def test_native_intent_rejects_changed_shape_numbers_and_seed(self):
        mutation = dict(kind="grant_badge_egg", reward_id=str(uuid4()), species_id=443,
                        egg_seed="1"*64, awarded_on="2026-12-01")
        create = lambda m: WriteIntent.create(expected_sha256="a"*64, game="Y", trainer_key="b"*64, mutation=m)
        self.assertEqual(create(mutation).operation_id, create(mutation).operation_id)
        for changes in ({"species_id": True}, {"species_id": 722}, {"egg_seed": "2"*63},
                        {"awarded_on": "2026-02-30"}, {"box_index": 0}, {"reward_id": "anything"}):
            with self.assertRaises(WriteSafetyError):
                create(mutation | changes)


if __name__ == "__main__":
    unittest.main()
