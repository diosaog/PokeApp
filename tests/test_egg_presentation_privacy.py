"""Unhatched save facts remain secret in browser projections, never in identity."""

from copy import deepcopy
import unittest

from app.api.read_models import PokemonRead, PrivatePokemonRead
from app.application.announcements import _mon
from app.application.frontend_reads import FrontendReads
from app.application.personal_saves import PersonalSaves
from app.application.showdown_export import party_export
from app.domain.services.team_locks import snapshots_from_parsed_payload
from app.domain.showdown import public_names
from test_api_frontend_reads import ReadStore, SID
from test_api_phase8b import TRAINER_ID
from test_api_team_preview import TeamPreviewTests, RIVAL
from test_personal_saves import Repo


def egg(**changes):
    return dict(
        species="Ekans", nickname="Secret species", is_egg=True,
        form=2, level=1, types=["Poison"], item="Item #1", item_generation=6,
        moves=[dict(name="Glare", pp=20)], is_shiny=True,
        ability="Intimidate", nature="Jolly", gender="F",
        ivs={k: 31 for k in ("hp", "atk", "defense", "spa", "spd", "spe")},
        evs={k: 0 for k in ("hp", "atk", "defense", "spa", "spd", "spe")},
    ) | changes


class EggPresentationPrivacyTests(unittest.TestCase):
    def assert_hidden(self, mon):
        self.assertIs(mon.is_egg, True)
        data = mon.model_dump()
        self.assertEqual((mon.species, mon.nickname), ("Huevo", "Huevo"))
        self.assertIsNone(mon.form)
        self.assertIsNone(mon.level)
        self.assertEqual((mon.types, mon.moves, mon.item, mon.is_shiny), ([], [], "", False))
        for value in ("Ekans", "Secret species", "Intimidate", "Glare", "Poison", "Jolly"):
            self.assertNotIn(value, str(data))
        if isinstance(mon, PrivatePokemonRead):
            self.assertEqual((mon.ability, mon.nature, mon.ivs, mon.evs, mon.gender),
                             ("", "", None, None, None))

    def test_public_and_private_contracts_hide_species_and_correlated_details(self):
        raw = egg()
        before = deepcopy(raw)
        for model in (PokemonRead, PrivatePokemonRead):
            self.assert_hidden(model.model_validate(raw))
        self.assertEqual(raw, before)

    def test_hatched_pokemon_keeps_its_real_details_and_unknown_is_not_inferred(self):
        for flag in (False, None):
            raw = egg(is_egg=flag, nickname="Huevo")
            mon = PrivatePokemonRead.model_validate(raw)
            self.assertEqual((mon.species, mon.form, mon.ability, mon.gender),
                             ("Ekans", 2, "Intimidate", "F"))
            self.assertIs(mon.is_egg, flag)

    def test_league_pc_and_public_collection_hide_both_party_and_boxes(self):
        store = ReadStore()
        payload = store.data["parsed_saves"][0]["payload"]
        payload["party"][0]["pokemon"] = egg()
        payload["boxes"] = [dict(box_number=6, slots=[dict(slot_number=1, pokemon=egg())])]
        before = deepcopy(store.data)
        reads = FrontendReads(store)
        for public in (False, True):
            pc = reads._pc(SID, TRAINER_ID, public=public)
            self.assertEqual(len(pc.pokemon), 2)
            for slot in pc.pokemon:
                self.assert_hidden(slot.pokemon)
        self.assertEqual(store.data, before)

    def test_personal_pc_and_public_collection_use_the_same_mask(self):
        repo = Repo()
        repo.row = dict(trainer_id=TRAINER_ID, sha256="a" * 64, parser_version="test",
                        uploaded_at="2026-12-01T10:00:00Z", game="Y",
                        payload=dict(game="Y", party=[dict(slot_number=1, pokemon=egg())], boxes=[]))
        before = deepcopy(repo.row)
        for public in (False, True):
            self.assert_hidden(PersonalSaves(repo, None).pc(TRAINER_ID, public=public).pokemon[0].pokemon)
        self.assertEqual(repo.row, before)

    def test_export_omits_eggs_instead_of_exporting_the_concealed_placeholder(self):
        store = ReadStore()
        store.data["parsed_saves"][0]["payload"].update(game="Y")
        store.data["parsed_saves"][0]["payload"]["party"][0]["pokemon"] = egg()
        store.data["parsed_saves"][0]["payload"]["party"].append(
            dict(slot_number=2, pokemon=dict(species="Pikachu", is_egg=False, level=20)))
        exported = party_export(FrontendReads(store)._pc(SID, TRAINER_ID))
        self.assertIn("Pikachu", exported.text)
        self.assertNotIn("Huevo", exported.text)
        self.assertNotIn("Ekans", exported.text)
        self.assertIn("egg_skipped", [w.code for w in exported.warnings])

    def test_frozen_snapshots_keep_the_observed_flag_without_altering_payload(self):
        payload = dict(party=[dict(slot_number=i, pokemon=egg(is_egg=i == 1)) for i in range(1, 7)])
        before = deepcopy(payload)
        public, private = snapshots_from_parsed_payload(payload)
        for snapshot in (public, private):
            self.assertEqual([p["is_egg"] for p in snapshot], [True, False, False, False, False, False])
            # Stored evidence retains actual species; read DTOs conceal it.
            self.assertEqual(snapshot[0]["species"], "Ekans")
            self.assert_hidden(PrivatePokemonRead.model_validate(snapshot[0]))
        self.assertEqual(payload, before)

    def test_announcements_do_not_reveal_frozen_egg_nickname_species_or_shiny(self):
        self.assertEqual(_mon(egg()), "**Huevo**")
        self.assertEqual(public_names(egg()), dict(species="Huevo", item=None))
        self.assertIn("Ekans", _mon(egg(is_egg=False)))


class EggPreviewPrivacyTests(unittest.TestCase):
    def setUp(self):
        TeamPreviewTests.setUp(self)
        for table, field in (("public_team_locks", "public_team_snapshot"),
                             ("team_locks", "private_team_snapshot")):
            for row in self.store.data[table]:
                row[field][0] = egg()

    def test_authenticated_preview_masks_owner_and_rival_and_scouting_retains_flag(self):
        before = deepcopy(self.store.data)
        for path, query in (
            ("team-preview", {"mode": "battle", "trainer_id": TRAINER_ID}),
            ("team-preview", {"mode": "spectator", "trainer_id": RIVAL}),
            ("scouting", {"trainer_id": RIVAL}),
        ):
            response = self.client.get(f"/v1/read/seasons/{SID}/{path}", params=query, headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            mon = data["team"][0] if path == "scouting" else data["teams"][0]["lock"]["team"][0]
            self.assertTrue(mon["is_egg"])
            self.assertEqual(mon["species"], "Huevo")
            for hidden in ("Ekans", "Secret species", "Intimidate", "Jolly", "Glare", "Poison"):
                self.assertNotIn(hidden, str(mon))
        self.assertEqual(self.store.data, before)


if __name__ == "__main__":
    unittest.main()
