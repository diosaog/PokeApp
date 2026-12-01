"""Read-only badge reward status omits draw details; native operations keep them."""

from copy import deepcopy
import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient

from app.api.config import APIConfig
from app.api.dependencies import ApiContainer
from app.api.main import create_app
from app.api.models import AuthenticatedPrincipal
from app.api.security import require_enabled_principal
from app.domain.badge_eggs import CATALOG_VERSION
from test_badge_egg_service import SID, TID, RID, REV, SAVE, OP, pending


class BadgeEggStatusPrivacyTests(unittest.TestCase):
    def setUp(self):
        self.row = pending() | dict(
            operation_id=OP, source_sha256="a" * 64, identity_revision_id=REV,
            save_file_id=SAVE,
            spec=dict(schema_version=1, catalog_version=CATALOG_VERSION,
                      pool_hash="b" * 64, species_id=23, egg_seed="c" * 64,
                      awarded_on="2026-12-01"),
            intent=dict(game="Y", expected_sha256="a" * 64, trainer_key="d" * 64,
                        mutation=dict(kind="grant_badge_egg", reward_id=RID,
                                      species_id=23, egg_seed="c" * 64,
                                      awarded_on="2026-12-01")),
        )
        # Return the exact retained objects, not copies: a route that mutates
        # either object would destroy native recovery/provenance and fail here.
        self.listing = dict(season_id=SID, trainer_id=TID, source_sha256="a" * 64,
                            identity_revision_id=REV, items=[self.row])
        self.service = Mock()
        self.service.listing.return_value = self.listing
        for action in ("load", "claim", "release", "complete"):
            getattr(self.service, action).return_value = self.row
        app = create_app(container=ApiContainer(badge_egg_service=self.service),
                         config=APIConfig(badge_eggs_enabled=True))
        app.dependency_overrides[require_enabled_principal] = lambda: AuthenticatedPrincipal(TID, "Fixture", False, True)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.path = f"/v1/launcher/seasons/{SID}/badge-eggs"

    def assert_status_only(self, mon):
        self.assertIsNone(mon["spec"])
        self.assertIsNone(mon["intent"])
        for secret in ("species_id", "egg_seed", "pool_hash", "trainer_key", "grant_badge_egg"):
            self.assertNotIn(secret, str(mon))

    def test_listing_hides_plans_for_pending_reserved_and_completed_without_mutation(self):
        for status in ("PENDING", "RESERVED", "COMPLETED"):
            with self.subTest(status=status):
                self.row["status"] = status
                before = deepcopy(self.listing)
                response = self.client.get(self.path)
                self.assertEqual(response.status_code, 200, response.text)
                data = response.json()
                self.assert_status_only(data["items"][0])
                self.assertEqual(data["items"][0]["status"], status)
                self.assertEqual((data["source_sha256"], data["identity_revision_id"]), ("a" * 64, REV))
                self.assertEqual(self.listing, before)

    def test_load_without_operation_is_status_only_and_retains_server_plan(self):
        before = deepcopy(self.row)
        response = self.client.get(f"{self.path}/{RID}")
        self.assertEqual(response.status_code, 200, response.text)
        self.assert_status_only(response.json())
        self.assertEqual(self.row, before)
        self.service.load.assert_called_once_with(SID, TID, RID, None)

    def test_operation_bound_native_load_keeps_exact_draw_and_intent(self):
        before = deepcopy(self.row)
        response = self.client.get(f"{self.path}/{RID}", params={"operation_id": OP})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["spec"], self.row["spec"])
        self.assertEqual(response.json()["intent"], self.row["intent"])
        self.assertEqual(self.row, before)
        self.service.load.assert_called_once_with(SID, TID, RID, OP)

    def test_native_claim_release_and_complete_keep_exact_receipts(self):
        for endpoint, kwargs in (
            ("claim", dict(json=dict(operation_id=OP, source_sha256="a" * 64, identity_revision_id=REV))),
            ("release", dict(json=dict(operation_id=OP))),
            ("complete", dict(params={"operation_id": OP}, content=b"verified output",
                              headers={"Content-Type": "application/octet-stream"})),
        ):
            with self.subTest(endpoint=endpoint):
                before = deepcopy(self.row)
                response = self.client.put(f"{self.path}/{RID}/{endpoint}", **kwargs)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["spec"], self.row["spec"])
                self.assertEqual(response.json()["intent"], self.row["intent"])
                self.assertEqual(self.row, before)


if __name__ == "__main__":
    unittest.main()
