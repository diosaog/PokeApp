"""Roulette eggs share the Box 6 egg protocol without leaking their species."""

import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient
from app.api.config import APIConfig
from app.api.dependencies import ApiContainer
from app.api.main import create_app
from app.api.models import AuthenticatedPrincipal
from app.api.security import require_enabled_principal
from app.domain.shop_item_uses import BAG_ITEMS, describe_use
from app.launcher.badge_eggs import BadgeEggRemote, RewardEggRemote
import test_badge_egg_status_privacy as privacy
import test_badge_egg_service as protocol


class RouletteEggPrivacyTests(privacy.BadgeEggStatusPrivacyTests):
    """The same privacy guarantees hold on the unified queue."""

    def setUp(self):
        super().setUp()
        self.row.update(threshold=None, source="roulette")  # a roulette egg is not a badge milestone
        app = create_app(container=ApiContainer(reward_egg_service=self.service), config=APIConfig(badge_eggs_enabled=True))
        app.dependency_overrides[require_enabled_principal] = lambda: AuthenticatedPrincipal(protocol.TID, "Fixture", False, True)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.path = f"/v1/launcher/seasons/{protocol.SID}/reward-eggs"


class RewardQueueTests(unittest.TestCase):
    def test_native_egg_remote_uses_unified_queue_for_old_and_new_reward_ids(self):
        session = Mock()
        remote = RewardEggRemote(session, protocol.SID)
        remote.get(protocol.RID, protocol.OP)
        session.request.assert_called_once_with(
            "GET", f"/v1/launcher/seasons/{protocol.SID}/reward-eggs/{protocol.RID}?operation_id={protocol.OP}")
        remote.complete(protocol.RID, protocol.OP, b"verified output")
        session.upload.assert_called_once_with(
            f"/v1/launcher/seasons/{protocol.SID}/reward-eggs/{protocol.RID}/complete?operation_id={protocol.OP}",
            b"verified output")
        # Older Launchers keep the badge-only queue.
        old = Mock()
        BadgeEggRemote(old, protocol.SID).list()
        old.request.assert_called_once_with("GET", f"/v1/launcher/seasons/{protocol.SID}/badge-eggs")

    def test_unified_queue_follows_the_egg_switch_not_the_roulette_switch(self):
        service = Mock()
        service.listing.return_value = dict(season_id=protocol.SID, trainer_id=protocol.TID, source_sha256="a" * 64,
                                            identity_revision_id=protocol.REV, items=[])
        app = create_app(container=ApiContainer(reward_egg_service=service),
                         config=APIConfig(badge_eggs_enabled=True, roulette_enabled=False))
        app.dependency_overrides[require_enabled_principal] = lambda: AuthenticatedPrincipal(protocol.TID, "Fixture", False, True)
        with TestClient(app) as client:
            self.assertEqual(200, client.get(f"/v1/launcher/seasons/{protocol.SID}/reward-eggs").status_code)
            self.assertEqual(404, client.get(f"/v1/seasons/{protocol.SID}/roulette").status_code)
        with TestClient(create_app(container=ApiContainer(), config=APIConfig())) as client:
            self.assertEqual(404, client.get(f"/v1/launcher/seasons/{protocol.SID}/reward-eggs").status_code)

    def test_no_client_authorization_for_species_or_draw_plan(self):
        service = Mock()
        app = create_app(container=ApiContainer(reward_egg_service=service), config=APIConfig(badge_eggs_enabled=True))
        app.dependency_overrides[require_enabled_principal] = lambda: AuthenticatedPrincipal(protocol.TID, "Fixture", False, True)
        with TestClient(app) as client:
            response = client.put(f"/v1/launcher/seasons/{protocol.SID}/reward-eggs/{protocol.RID}/claim", json={
                "operation_id": protocol.OP, "source_sha256": "a" * 64, "identity_revision_id": protocol.REV,
                "species_id": 150})
        self.assertEqual(422, response.status_code)
        service.claim.assert_not_called()

    def test_berry_voucher_offers_every_gen6_berry(self):
        use = describe_use("bayas_ruleta", "Y")
        self.assertEqual("choice", use["mode"])
        self.assertEqual({*range(149, 213), 686, 687, 688}, {o["item_id"] for o in use["options"]})
        self.assertEqual((154, "Baya Zanama"), BAG_ITEMS["leppa_berry"])
        self.assertEqual(67, len(use["options"]))
        self.assertIs(use["compatible"], True)


if __name__ == "__main__":
    unittest.main()
