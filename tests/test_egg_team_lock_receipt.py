"""The actual Team Lock PUT receipt must not reveal an unhatched Pokemon."""

from copy import deepcopy
import unittest

from fastapi.testclient import TestClient

from app.api.dependencies import ApiContainer
from app.api.main import create_app
from team_lock_fixtures import MATCHDAY, SAVE, SEASON, MemoryAtomicTeamLocks
from test_api_phase8b import FakePrincipalRepository, FakeTokenVerifier


class EggTeamLockReceiptTests(unittest.TestCase):
    def setUp(self):
        self.repository = MemoryAtomicTeamLocks()
        self.client = TestClient(create_app(container=ApiContainer(
            token_verifier=FakeTokenVerifier(),
            principal_repository=FakePrincipalRepository(),
            team_lock_repository=self.repository,
        )))
        self.addCleanup(self.client.close)

    def put(self):
        return self.client.put(
            f"/v1/seasons/{SEASON}/matchdays/{MATCHDAY}/team-lock",
            headers={"Authorization": "Bearer dummy"},
            json={"save_file_id": SAVE},
        )

    def test_put_conceals_both_egg_snapshots_without_mutating_source_or_storage(self):
        payload = self.repository.source.parsed["payload"]
        raw = payload["party"][0]["pokemon"]
        raw.update(species="Ekans", nickname="Secret species", is_egg=True,
                   is_shiny=True, sprite_url="https://example.invalid/ekans.png")
        before = deepcopy(payload)
        response = self.put()
        self.assertEqual(response.status_code, 200, response.text)
        receipt = response.json()
        stored = next(iter(self.repository.records.values()))
        for field in ("public_team_snapshot", "private_team_snapshot"):
            mon = receipt[field][0]
            self.assertTrue(mon["is_egg"])
            self.assertEqual((mon["species"], mon["nickname"]), ("Huevo", "Huevo"))
            self.assertIsNone(mon["level"])
            self.assertFalse(mon["is_shiny"])
            for forbidden in ("Ekans", "Secret species", "Competitive", "Bold", "Surf",
                              "sprite_url", "metadata", "identity_evidence", "original_trainer"):
                self.assertNotIn(forbidden, str(mon))
            # Only the response is concealed: official frozen facts stay exact.
            self.assertEqual(getattr(stored, field)[0]["species"], "Ekans")
            self.assertTrue(getattr(stored, field)[0]["is_egg"])
            self.assertEqual(receipt[field][1:], getattr(stored, field)[1:])
        self.assertEqual(payload, before)
        self.assertEqual(stored.private_team_snapshot[0]["ability"], "Competitive")
        self.assertEqual(stored.private_team_snapshot[0]["ivs"]["hp"], 31)
        self.assertIsNone(receipt["private_team_snapshot"][0]["ivs"])
        self.assertEqual(receipt["private_team_snapshot"][0]["ability"], "")

    def test_false_or_unknown_flag_preserves_existing_normal_receipt_shape(self):
        for flag in (False, None):
            with self.subTest(is_egg=flag):
                raw = self.repository.source.parsed["payload"]["party"][0]["pokemon"]
                raw.update(nickname="Huevo", is_egg=flag)
                response = self.put()
                self.assertEqual(response.status_code, 200, response.text)
                stored = next(iter(self.repository.records.values()))
                for field in ("public_team_snapshot", "private_team_snapshot"):
                    self.assertEqual(response.json()[field], getattr(stored, field))


if __name__ == "__main__":
    unittest.main()
