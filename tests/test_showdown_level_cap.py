"""Current League cap changes only the owner's exported Showdown text."""

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import re
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.dependencies import ApiContainer
from app.api.main import create_app
from app.api.read_models import PCRead
from app.application.showdown_export import party_export
from app.domain.league_levels import MATCHDAY_LEVEL_CAPS, matchday_level_cap
from app.domain.showdown import export_team
from test_api_frontend_reads import DAY, SID, PID, ReadStore
from test_api_phase8b import FakePrincipalRepository, FakeTokenVerifier, TRAINER_ID
from test_showdown_export import stored


def pc(team, game="Y"):
    return PCRead(
        save=dict(id=str(uuid4()), parser_status="parsed", parser_version="v",
                  uploaded_at=datetime(2026, 12, 1, tzinfo=timezone.utc), game=game),
        status="ready",
        pokemon=[dict(location=f"Equipo · {i}", pokemon=p)
                 for i, p in enumerate(team, 1)],
    )


class LevelCapTests(unittest.TestCase):
    def test_six_slots_above_below_missing_and_at_cap_are_all_44_without_mutation(self):
        team = [stored(n, level=level, moves=(85,), item=234, ability=9,
                       ivs=(0, 3, 5, 9, 17, 31), nature=10)
                for n, level in zip((25, 1, 4, 7, 133, 143), (1, 43, 44, 46, 100, None))]
        source = pc(team)
        before = source.model_dump(mode="json")
        actual = party_export(source, matchday_number=2)
        self.assertEqual((actual.matchday_number, actual.level_cap, actual.count), (2, 44, 6))
        self.assertEqual(re.findall(r"^Level: (\d+)$", actual.text, re.M), ["44"] * 6)
        self.assertEqual(source.model_dump(mode="json"), before)
        # Compare every non-level field with the uncapped private export.
        uncapped = party_export(source)
        strip_levels = lambda text: re.sub(r"^Level: \d+\n", "", text, flags=re.M)
        self.assertEqual(strip_levels(actual.text), strip_levels(uncapped.text))
        self.assertNotIn("level_unavailable", [w.code for w in actual.warnings])

    def test_each_configured_day_uses_its_rulebook_cap(self):
        self.assertEqual(dict(MATCHDAY_LEVEL_CAPS), {1: 30, 2: 44, 3: 58, 4: 82})
        for day, cap in MATCHDAY_LEVEL_CAPS.items():
            with self.subTest(day=day):
                actual = party_export(pc([stored(25)]), matchday_number=day)
                self.assertIn(f"Level: {cap}\n", actual.text)
                self.assertEqual((actual.matchday_number, actual.level_cap), (day, cap))
        rulebook = (Path(__file__).resolve().parents[1]
                    / "web/src/features/normativa-content.ts").read_text(encoding="utf-8")
        configured = {int(day): int(cap) for day, cap in
                      re.findall(r"matchday:\s*(\d+),\s*cap:\s*(\d+)", rulebook)}
        self.assertEqual(dict(MATCHDAY_LEVEL_CAPS), configured)

    def test_personal_unknown_day_and_other_games_retain_actual_levels(self):
        for game, day in (("Y", None), ("Y", 5), ("OR", 2), ("US", 2), (None, 2)):
            with self.subTest(game=game, day=day):
                result = party_export(pc([stored(25, level=46)], game), matchday_number=day)
                self.assertIn("Level: 46\n", result.text)
                self.assertIsNone(result.level_cap)
                self.assertIsNone(result.matchday_number)
        self.assertIsNone(matchday_level_cap("Y", True))

    def test_public_team_lock_export_remains_at_stored_level(self):
        snapshot = [stored(25, level=46)]
        before = deepcopy(snapshot)
        result = export_team(snapshot, generation=6, projection="public")
        self.assertIn("Level: 46\n", result.text)
        self.assertEqual(snapshot, before)


class LeagueCapApiTests(unittest.TestCase):
    def setUp(self):
        self.store = ReadStore()
        self.store.data["public_matchdays"] = [dict(id=DAY, season_id=SID, number=2, status="scheduled")]
        self.store.data["parsed_saves"][0]["payload"].update(
            game="Y", party=[dict(slot_number=1, pokemon=stored(25, level=46))],
        )
        self.client = TestClient(create_app(container=ApiContainer(
            token_verifier=FakeTokenVerifier(), principal_repository=FakePrincipalRepository(),
            frontend_read_repository=self.store,
        )))
        self.addCleanup(self.client.close)
        self.headers = {"Authorization": "Bearer validated"}
        self.path = f"/v1/read/seasons/{SID}/pc/showdown"

    def get(self, suffix=""):
        return self.client.get(self.path + suffix, headers=self.headers)

    def test_current_day_is_server_selected_and_source_rows_never_change(self):
        before = deepcopy(self.store.data)
        response = self.get(f"?matchday_number=4&level_cap=100&trainer_id={uuid4()}")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["matchday_number"], response.json()["level_cap"]), (2, 44))
        self.assertIn("Level: 44\n", response.json()["text"])
        self.assertEqual(self.store.data, before)
        day_call = next(call for call in self.store.calls if call[0] == "public_matchdays")
        self.assertEqual(day_call[2], dict(season_id=SID, id=DAY))
        save_call = next(call for call in self.store.calls if call[0] == "save_files")
        self.assertEqual(save_call[2]["trainer_id"], TRAINER_ID)

    def test_finished_season_or_missing_current_day_does_not_invent_cap(self):
        for change in (dict(status="finished"), dict(current_matchday_id=None)):
            with self.subTest(change=change):
                original = deepcopy(self.store.data["seasons"][0])
                self.store.data["seasons"][0].update(change)
                response = self.get()
                self.assertEqual(response.status_code, 200, response.text)
                self.assertIsNone(response.json()["level_cap"])
                self.assertIn("Level: 46\n", response.json()["text"])
                self.store.data["seasons"][0] = original

    def test_other_season_day_cannot_supply_a_cap(self):
        self.store.data["public_matchdays"][0]["season_id"] = str(uuid4())
        response = self.get()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()["level_cap"])
        self.assertIn("Level: 46\n", response.json()["text"])

    def test_unready_save_keeps_existing_clear_conflict(self):
        self.store.data["parsed_saves"] = []
        response = self.get()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"]["code"], "SHOWDOWN_SAVE_NOT_READY")

    def test_anonymous_export_is_refused_before_any_source_read(self):
        self.assertEqual(self.client.get(self.path).status_code, 401)
        self.assertEqual(self.store.calls, [])


class PersonalLeagueCapApiTests(unittest.TestCase):
    def setUp(self):
        self.store = ReadStore()
        self.store.data["public_matchdays"] = [dict(id=DAY, season_id=SID, number=2, status="scheduled")]
        self.store.data["public_season_players"] = [dict(
            id=PID, season_id=SID, trainer_id=TRAINER_ID, status="active",
        )]
        self.store.data["save_files"][0]["metadata"] = {"save_identity": {"game": "Y"}}
        self.source = pc([stored(25, level=46), stored(1, level=20)])
        source, self.owners = self.source, []
        owners = self.owners

        class PersonalParty:
            def pc(self, trainer_id):
                owners.append(trainer_id)
                return source

        self.client = TestClient(create_app(container=ApiContainer(
            token_verifier=FakeTokenVerifier(), principal_repository=FakePrincipalRepository(),
            frontend_read_repository=self.store, personal_saves=PersonalParty(),
        )))
        self.addCleanup(self.client.close)
        self.headers = {"Authorization": "Bearer validated"}

    def get(self, query=""):
        return self.client.get("/v1/me/pc/showdown" + query, headers=self.headers)

    def test_newer_personal_party_keeps_its_identity_and_only_exported_levels_change(self):
        before = self.source.model_dump(mode="json")
        rows_before = deepcopy(self.store.data)
        response = self.get(f"?season_id={SID}&level_cap=100&matchday_number=4&trainer_id={uuid4()}")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual((body["matchday_number"], body["level_cap"]), (2, 44))
        self.assertEqual(re.findall(r"^Level: (\d+)$", body["text"], re.M), ["44", "44"])
        self.assertEqual(body["save_id"], str(self.source.save.id))
        self.assertEqual(body["uploaded_at"], self.source.save.uploaded_at.isoformat().replace("+00:00", "Z"))
        self.assertEqual(self.owners, [TRAINER_ID])
        self.assertEqual(self.source.model_dump(mode="json"), before)
        self.assertEqual(self.store.data, rows_before)
        call = next(c for c in self.store.calls if c[0] == "public_season_players")
        self.assertEqual(call[2], dict(season_id=SID, trainer_id=TRAINER_ID))

    def test_plain_personal_export_stays_uncapped_even_for_a_league_participant(self):
        response = self.get()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()["level_cap"])
        self.assertIn("Level: 46\n", response.json()["text"])
        self.assertIn("Level: 20\n", response.json()["text"])
        self.assertEqual(self.store.calls, [])

    def test_unrelated_or_inactive_membership_cannot_supply_a_cap(self):
        for participant in ([], [dict(id=PID, season_id=SID, trainer_id=str(uuid4()), status="active")],
                            [dict(id=PID, season_id=SID, trainer_id=TRAINER_ID, status="retired")]):
            with self.subTest(participant=participant):
                self.store.data["public_season_players"] = participant
                response = self.get(f"?season_id={SID}")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertIsNone(response.json()["level_cap"])
                self.assertIn("Level: 46\n", response.json()["text"])

    def test_unknown_finished_or_discarded_context_cannot_supply_a_cap(self):
        for change in (None, "finished", "discarded"):
            with self.subTest(change=change):
                self.store.data["seasons"][0]["status"] = change or "active"
                response = self.get(f"?season_id={uuid4() if change is None else SID}")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertIsNone(response.json()["level_cap"])
                self.assertIn("Level: 46\n", response.json()["text"])

    def test_other_game_or_unproven_game_binding_cannot_supply_a_cap(self):
        for metadata in ({"save_identity": {"game": "SN"}}, {}):
            with self.subTest(metadata=metadata):
                self.store.data["save_files"][0]["metadata"] = metadata
                response = self.get(f"?season_id={SID}")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertIsNone(response.json()["level_cap"])
                self.assertIn("Level: 46\n", response.json()["text"])
