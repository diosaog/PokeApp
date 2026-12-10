"""League roulette: approved catalog, receipts and authenticated API authority."""

from copy import deepcopy
import json
from pathlib import Path
import re
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.config import APIConfig
from app.api.dependencies import ApiContainer
from app.api.main import create_app
from app.api.models import AuthenticatedPrincipal
from app.api.security import require_enabled_principal
from app.application.roulette import RouletteService
from app.domain.roulette import DEFAULT_CATALOG, RouletteCatalog
from app.domain.shop_item_uses import SHOP_USES
from app.domain.weekly_roulette import RouletteError
from app.repositories.errors import PersistenceError
from app.repositories.supabase.roulette import SupabaseRouletteRepository

ROOT = Path(__file__).resolve().parents[1]
SID, TID, CID, OP, SPIN = (str(uuid4()) for _ in range(5))
NOW = "2026-12-02T03:00:00+00:00"


def receipt(**changes):
    return dict(spin_id=SPIN, season_id=SID, trainer_id=TID,
                configuration_id=DEFAULT_CATALOG.id, credit_id=CID, credit_kind="periodic", created_at=NOW,
                reward=DEFAULT_CATALOG.tiers[0].rewards[0].public("common"), delivery_status="delivered",
                purchase_id=None, egg_reward_id=None, bonus_credits=0, coin_amount=2) | changes


def feed_row(**changes):
    return dict(spin_id=str(uuid4()), season_id=SID, trainer_id=str(uuid4()), display_name="Bea",
                credit_kind="matchday", created_at=NOW,
                reward=DEFAULT_CATALOG.tiers[2].rewards[0].public("epic")) | changes


def state(**changes):
    return dict(enabled=True, can_draw=True, available_credits=3,
                available_credits_by_kind=dict(periodic=2, matchday=1, bonus=0), next_credit_kind="periodic",
                next_credit_at="2026-12-05T03:00:00+00:00", server_time=NOW,
                configuration_id=DEFAULT_CATALOG.id, catalog_definition=DEFAULT_CATALOG.payload(),
                last_draw=receipt()) | changes


class CatalogTests(unittest.TestCase):
    def test_exact_owner_distribution_and_public_probabilities(self):
        self.assertEqual([t.weight for t in DEFAULT_CATALOG.tiers], [5000, 3500, 1200, 300])
        public = DEFAULT_CATALOG.public()
        self.assertEqual(len(public), 28)
        self.assertEqual(sum(r["base_probability_bp"] for r in public), 10000)
        self.assertAlmostEqual(sum(r["bonus_probability_bp"] for r in public), 10000)
        by_id = {r["id"]: r for r in public}
        # Owner table of 2026-12-01: every reward with its exact share.
        expected = {
            "common.coins": 3500, "common.berry-voucher": 1500,
            "rare.coins": 650, "rare.gem-voucher": 600, "rare.white-herb": 500, "rare.wide-lens": 400,
            "rare.scope-lens": 300, "rare.type-booster-voucher": 650, "rare.eject-button": 200, "rare.red-card": 200,
            "epic.coins": 360, "epic.focus-sash": 150, "epic.air-balloon": 100, "epic.toxic-orb": 60,
            "epic.flame-orb": 60, "epic.egg": 150, "epic.fossil-voucher": 100, "epic.extra-spins": 100,
            "epic.extra-capture": 120,
            "legendary.coins": 60, "legendary.leftovers": 40, "legendary.life-orb": 20,
            "legendary.ability-capsule": 40, "legendary.mint": 30, "legendary.silver-cap": 20,
            "legendary.choice-scarf": 30, "legendary.choice-specs": 30, "legendary.choice-band": 30,
        }
        self.assertEqual({k: v["base_probability_bp"] for k, v in by_id.items()}, expected)
        self.assertEqual(by_id["epic.extra-spins"]["bonus_probability_bp"], 0)
        self.assertAlmostEqual(by_id["epic.egg"]["bonus_probability_bp"], 150 * 1200 / 1100)
        for tier, amount in (("common", 5000), ("rare", 3500), ("epic", 1200), ("legendary", 300)):
            self.assertAlmostEqual(sum(r["bonus_probability_bp"] for r in public if r["tier"] == tier), amount)
        self.assertNotIn("reference", str(public))
        keys = {r.reference.key for t in DEFAULT_CATALOG.tiers for r in t.rewards}
        self.assertFalse(keys & {"chapa_dorada", "mineral_evolutivo"})
        self.assertEqual({r.reference.key for t in DEFAULT_CATALOG.tiers for r in t.rewards
                          if r.reference.namespace == "coins"}, {"2", "4", "6", "8"})
        for t in DEFAULT_CATALOG.tiers:
            for r in t.rewards:
                if r.reference.namespace == "purchase":
                    self.assertIn(r.reference.key, SHOP_USES, r.id)
                if r.icon:
                    self.assertTrue((ROOT / "web/public" / r.icon).is_file(), r.icon)

    def test_migration_embeds_exactly_this_catalog(self):
        sql = (ROOT / "supabase/v2/migrations/096_accumulating_roulette.sql").read_text(encoding="utf-8")
        literal = re.search(r"\$catalog\$\n select '(.*?)'::jsonb\n\$catalog\$", sql, re.S).group(1)
        self.assertEqual(json.loads(literal), DEFAULT_CATALOG.payload())

    def test_catalogue_roundtrip_and_invalid_effect_weight_or_id_rejected(self):
        raw = DEFAULT_CATALOG.payload()
        before = deepcopy(raw)
        self.assertEqual(RouletteCatalog.parse(raw), DEFAULT_CATALOG)
        self.assertEqual(raw, before)
        for change in ("id", "weight", "unknown_effect", "gold", "policy", "schema_bool", "tier_order", "dup"):
            value = deepcopy(raw)
            if change == "id": value["id"] = "client configuration"
            elif change == "weight": value["tiers"][0]["rewards"][0]["weight"] += 1
            elif change == "unknown_effect": value["tiers"][0]["rewards"][0]["reference"] = dict(namespace="save", key="x")
            elif change == "gold": value["tiers"][0]["rewards"][0]["reference"] = dict(namespace="purchase", key="chapa_dorada")
            elif change == "schema_bool": value["schema_version"] = True
            elif change == "tier_order": value["tiers"].reverse()
            elif change == "dup": value["tiers"][1]["rewards"][0]["id"] = "common.coins"
            else: value["policy"] = {"clock": "browser"}
            with self.subTest(change=change), self.assertRaises(RouletteError):
                RouletteCatalog.parse(value)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.repo = Mock()
        self.service = RouletteService(self.repo)

    def test_a_spin_is_one_atomic_server_command_with_the_idempotency_key(self):
        self.repo.execute.return_value = {"receipt": receipt()}
        value = self.service.spin(SID, TID, OP)
        self.assertEqual(value["spin_id"], SPIN)
        self.assertNotIn("trainer_id", value)
        self.repo.execute.assert_called_once_with("draw", season_id=SID, trainer_id=TID, idempotency_key=OP)

    def test_recovery_and_history_return_receipts_only(self):
        self.repo.execute.return_value = {"receipt": receipt()}
        self.assertEqual(self.service.recover(SID, TID, OP)["receipt"]["spin_id"], SPIN)
        self.repo.execute.return_value = {"receipt": None}
        self.assertEqual(self.service.recover(SID, TID, OP), {"receipt": None})
        self.repo.execute.return_value = {"items": [receipt()]}
        self.assertEqual(len(self.service.history(SID, TID)["items"]), 1)
        self.repo.execute.return_value = {"items": [receipt()] * 101}
        with self.assertRaises(RouletteError):
            self.service.history(SID, TID)
        self.repo.execute.return_value = {"items": [receipt() | {"season_id": str(uuid4())}]}
        with self.assertRaises(RouletteError):
            self.service.history(SID, TID)

    def test_league_feed_shows_who_won_what_and_nothing_private(self):
        rows = [feed_row(), feed_row(trainer_id=TID, display_name="Ana", credit_kind="periodic")]
        raw = {"items": [rows[0] | {"purchase_id": str(uuid4()), "reference": {"key": "PRIVATE"},
                                    "tier_roll": 9999, "delivery_status": "pending"}, rows[1]]}
        self.repo.feed.return_value = raw
        value = self.service.feed(SID, TID)
        self.repo.feed.assert_called_once_with(season_id=SID, trainer_id=TID)
        self.assertEqual([item["display_name"] for item in value["items"]], ["Bea", "Ana"])
        self.assertEqual(set(value["items"][0]), {"spin_id", "trainer_id", "display_name", "credit_kind",
                                                  "created_at", "reward"})
        for private in ("PRIVATE", "purchase_id", "tier_roll", "delivery_status", "season_id"):
            self.assertNotIn(private, str(value))
        self.repo.feed.return_value = {"items": []}
        self.assertEqual(self.service.feed(SID, TID), {"items": []})
        for bad in ({"items": [feed_row()] * 301}, {"items": [feed_row(season_id=str(uuid4()))]},
                    {"items": [feed_row(display_name="")]}, {"items": [feed_row(credit_kind="gift")]},
                    {"items": [feed_row(created_at="2026-12-02")]}, {"items": [feed_row(reward={"id": "x"})]},
                    {"items": "all"}, {"items": [], "extra": 1}, None):
            self.repo.feed.return_value = bad
            with self.subTest(bad=bad), self.assertRaises(RouletteError):
                self.service.feed(SID, TID)

    def test_malformed_or_foreign_receipts_are_refused(self):
        for bad in (receipt(trainer_id=str(uuid4())), receipt(season_id=str(uuid4())),
                    receipt(coin_amount=3), receipt(delivery_status="granted"), receipt(credit_kind="gift"),
                    receipt(bonus_credits=2), receipt(credit_kind="bonus", bonus_credits=2, coin_amount=0),
                    receipt(purchase_id=str(uuid4())), receipt(created_at="2026-12-02")):
            self.repo.execute.return_value = {"receipt": bad}
            with self.subTest(bad=bad), self.assertRaises(RouletteError):
                self.service.spin(SID, TID, OP)
        self.repo.execute.return_value = {"receipt": None}
        with self.assertRaises(RouletteError):
            self.service.spin(SID, TID, OP)

    def test_private_egg_plans_never_cross_the_boundary(self):
        egg = next(r for r in DEFAULT_CATALOG.tiers[2].rewards if r.id == "epic.egg")
        raw = receipt(egg_reward_id=str(uuid4()), coin_amount=0, delivery_status="pending",
                      reward=egg.public("epic")) | {"intent": {"species_id": 23}, "spec": {"egg_seed": "PRIVATE"}}
        self.repo.execute.return_value = {"receipt": raw}
        value = self.service.recover(SID, TID, OP)["receipt"]
        self.assertNotIn("PRIVATE", str(value))
        self.assertNotIn("species", str(value))
        self.assertNotIn("intent", value)

    def test_state_public_odds_counts_and_last_receipt_are_scoped_and_allowlisted(self):
        raw = state() | {"trainer_id": TID, "egg_seed": "PRIVATE", "secret": "PRIVATE"}
        before = deepcopy(raw)
        self.repo.execute.return_value = raw
        value = self.service.state(SID, TID)
        self.assertEqual(value["available_credits_by_kind"], dict(periodic=2, matchday=1, bonus=0))
        self.assertEqual(len(value["catalog"]), 28)
        self.assertTrue(value["can_draw"])
        self.assertNotIn("PRIVATE", str(value))
        self.assertNotIn("reference", str(value))
        self.assertEqual(raw, before)
        for bad in (state(available_credits=2), state(next_credit_kind=None), state(enabled=False),
                    state(configuration_id=str(uuid4())), state(last_draw=receipt(trainer_id=str(uuid4()))),
                    state(catalog_definition={"id": DEFAULT_CATALOG.id})):
            self.repo.execute.return_value = bad
            with self.subTest(bad=bad), self.assertRaises(RouletteError):
                self.service.state(SID, TID)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.service = Mock(state=Mock(return_value=RouletteService(SimpleNamespace(execute=lambda *a, **k: state())).state(SID, TID)),
                            spin=Mock(return_value={k: v for k, v in receipt().items() if k != "trainer_id"}))
        self.app = create_app(container=ApiContainer(roulette_service=self.service), config=APIConfig(roulette_enabled=True))
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.principal = AuthenticatedPrincipal(trainer_id=TID, is_admin=False,
            display_name="Synthetic trainer", globally_enabled=True)
        self.path = f"/v1/seasons/{SID}/roulette"

    def authorize(self):
        self.app.dependency_overrides[require_enabled_principal] = lambda: self.principal

    def test_league_feed_is_read_for_the_verified_principal(self):
        self.assertEqual(self.client.get(self.path + "/feed").status_code, 401)
        self.service.feed.assert_not_called()
        self.authorize()
        item = {k: v for k, v in feed_row().items() if k != "season_id"}
        self.service.feed.return_value = {"items": [item]}
        response = self.client.get(self.path + "/feed")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["items"][0]["display_name"], "Bea")
        self.service.feed.assert_called_once_with(SID, TID)
        refusal = RouletteError("ROULETTE_NOT_PARTICIPANT")
        refusal.status = 404
        self.service.feed.side_effect = refusal
        response = self.client.get(self.path + "/feed")
        self.assertEqual((response.status_code, response.json()["detail"]["code"]), (404, "ROULETTE_NOT_PARTICIPANT"))
        self.service.feed.side_effect = PersistenceError("PRIVATE missing function")
        response = self.client.get(self.path + "/feed")
        self.assertEqual((response.status_code, response.json()["detail"]["code"]), (503, "ROULETTE_UNAVAILABLE"))
        self.assertNotIn("PRIVATE", response.text)

    def test_private_status_and_draw_need_authentication(self):
        self.assertEqual(self.client.get(self.path).status_code, 401)
        self.assertEqual(self.client.post(self.path + "/draw", json={}, headers={"Idempotency-Key": OP}).status_code, 401)
        self.service.state.assert_not_called()
        self.service.spin.assert_not_called()

    def test_verified_principal_owns_status_and_draw_no_client_authority_fields(self):
        self.authorize()
        response = self.client.get(self.path)
        self.assertEqual(response.status_code, 200, response.text)
        self.service.state.assert_called_once_with(SID, TID)
        response = self.client.post(self.path + "/draw", json={}, headers={"Idempotency-Key": OP})
        self.assertEqual(response.status_code, 200, response.text)
        self.service.spin.assert_called_once_with(SID, TID, OP)
        for body in ({"trainer_id": str(uuid4())}, {"reward_id": "legendary.leftovers"},
                     {"tier_roll": 9999}, {"server_time": NOW}, {"configuration_id": DEFAULT_CATALOG.id}):
            self.assertEqual(self.client.post(self.path + "/draw", json=body,
                headers={"Idempotency-Key": OP}).status_code, 422)
        self.assertEqual(self.service.spin.call_count, 1)
        self.assertEqual(self.client.post(self.path + "/draw", json={}).status_code, 422)
        self.assertEqual(self.client.post(self.path + "/draw", json={}, headers={"Idempotency-Key": "no"}).status_code, 422)

    def test_default_flag_is_off_and_legacy_weekly_route_absent(self):
        with TestClient(create_app(container=ApiContainer())) as client:
            self.assertEqual(client.get(self.path).status_code, 404)
        self.assertEqual(self.client.get("/v1/me/weekly-roulette").status_code, 404)
        self.assertFalse(APIConfig.from_env({}).roulette_enabled)
        self.assertTrue(APIConfig.from_env({"POKEAPP_ROULETTE_ENABLED": "true"}).roulette_enabled)

    def test_refusals_map_to_player_messages_and_never_expose_private_text(self):
        self.authorize()
        self.service.state.side_effect = PersistenceError("PRIVATE database credential")
        response = self.client.get(self.path)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("PRIVATE", response.text)
        refusal = RouletteError("ROULETTE_NO_CREDITS")
        refusal.status = 409
        self.service.spin.side_effect = refusal
        response = self.client.post(self.path + "/draw", json={}, headers={"Idempotency-Key": OP})
        self.assertEqual((response.status_code, response.json()["detail"]["code"]), (409, "ROULETTE_NO_CREDITS"))
        broken = RouletteError("ROULETTE_INVALID_ENTROPY")
        broken.status = 422
        self.service.spin.side_effect = broken
        response = self.client.post(self.path + "/draw", json={}, headers={"Idempotency-Key": OP})
        self.assertEqual((response.status_code, response.json()["detail"]["code"]), (503, "ROULETTE_UNAVAILABLE"))


class RepositoryTests(unittest.TestCase):
    def test_rpc_scope_and_error_transport_do_not_allow_client_delivery(self):
        client = Mock()
        client.rpc.return_value.execute.return_value.data = {"receipt": None}
        repo = SupabaseRouletteRepository(client)
        self.assertEqual(repo.execute("recover", season_id=SID, trainer_id=TID, idempotency_key=OP), {"receipt": None})
        client.rpc.assert_called_once_with("api_roulette", {"r": dict(
            operation="recover", season_id=SID, trainer_id=TID, idempotency_key=OP)})
        error = Exception("PRIVATE")
        error.code, error.message = "PT409", "roulette_no_credits"
        client.rpc.return_value.execute.side_effect = error
        with self.assertRaises(RouletteError) as caught:
            repo.execute("draw")
        self.assertEqual((caught.exception.code, caught.exception.status), ("ROULETTE_NO_CREDITS", 409))
        client.rpc.return_value.execute.side_effect = Exception("PRIVATE")
        with self.assertRaises(PersistenceError) as caught:
            repo.execute("state")
        self.assertNotIn("PRIVATE", str(caught.exception))

    def test_feed_calls_its_own_read_only_function(self):
        client = Mock()
        client.rpc.return_value.execute.return_value.data = {"items": []}
        repo = SupabaseRouletteRepository(client)
        self.assertEqual(repo.feed(season_id=SID, trainer_id=TID), {"items": []})
        client.rpc.assert_called_once_with("api_roulette_feed", {"r": dict(season_id=SID, trainer_id=TID)})
        error = Exception("PRIVATE")
        error.code, error.message = "PT404", "roulette_not_participant"
        client.rpc.return_value.execute.side_effect = error
        with self.assertRaises(RouletteError) as caught:
            repo.feed(season_id=SID, trainer_id=TID)
        self.assertEqual((caught.exception.code, caught.exception.status), ("ROULETTE_NOT_PARTICIPANT", 404))

    def test_migration_099_only_adds_the_read_only_feed(self):
        sql = (ROOT / "supabase/v2/migrations/099_roulette_league_feed.sql").read_text(encoding="utf-8").lower()
        self.assertEqual(re.findall(r"create (?:or replace )?function public\.(\w+)", sql), ["api_roulette_feed"])
        self.assertIn("stable security definer", sql)
        self.assertIn("grant execute on function public.api_roulette_feed(jsonb) to service_role;", sql)
        for forbidden in ("insert ", "update ", "delete ", "alter ", "drop ", "truncate", "pg_advisory"):
            self.assertNotIn(forbidden, sql)


if __name__ == "__main__":
    unittest.main()
