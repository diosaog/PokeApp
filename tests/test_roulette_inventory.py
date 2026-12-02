"""Draw-proven inventory gifts use existing safe claim flows without shop sales."""

from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import uuid4

from app.api.main import create_app  # initialize the existing API/read composition
from app.application.frontend_reads import FrontendReads
from app.domain.roulette import is_roulette_gift_purchase
from app.repositories.supabase.item_delivery import SupabaseItemDeliveryRepository

SID, OLD, TID, DRAW = (str(uuid4()) for _ in range(4))


class RouletteInventoryTests(unittest.TestCase):
    def test_native_listing_includes_canonical_draw_gift_but_not_ordinary_legacy_rewards(self):
        paid, gift, legacy, malformed, sku = (str(uuid4()) for _ in range(5))
        base = dict(status="pending", shop_item_id=sku)
        rows = [
            dict(base, id=paid, acquisition_type="paid"),
            dict(base, id=gift, acquisition_type="reward", metadata={"roulette_draw_id": DRAW}),
            dict(base, id=legacy, acquisition_type="reward", metadata={}),
            dict(base, id=malformed, acquisition_type="reward", metadata={"roulette_draw_id": "client-text"}),
        ]
        repo = SupabaseItemDeliveryRepository(Mock())
        repo._rows = Mock(side_effect=[rows, [dict(id=sku, code="bayas_ruleta", name="Baya a elegir")]])
        result = repo.purchases(SID, TID)
        self.assertEqual({paid, gift}, {p["id"] for p in result})
        self.assertTrue(all(p["code"] == "bayas_ruleta" for p in result))
        self.assertEqual(repo._rows.call_args_list[0].kwargs, dict(season_id=SID, trainer_id=TID))
        self.assertIn("metadata", repo._rows.call_args_list[0].args[1])
        self.assertEqual(repo._rows.call_args_list[1].args[0], "shop_items")
        self.assertFalse(is_roulette_gift_purchase({"acquisition_type": "reward", "metadata": "PRIVATE"}))

    def test_reward_only_zero_price_family_is_never_an_api_shop_offer(self):
        zero, paid = str(uuid4()), str(uuid4())
        values = [dict(id=zero, code="bayas_ruleta", name="Baya a elegir", category="bayas", description="Regalo", base_price=0),
                  dict(id=paid, code="lupa", name="Lupa", category="competitivos", description="Objeto", base_price=5)]
        reads = FrontendReads(Mock())
        reads.season = lambda sid: {"status": "draft", "current_matchday_id": None}
        reads.league_game = lambda sid, tid: "Y"
        reads.balance = lambda sid, tid: "10"
        reads.rows = lambda table, *args, **kwargs: values if table == "public_shop_items" else []
        result = reads.shop(SID, TID)
        self.assertEqual(["lupa"], [p.code for p in result.items])

    def test_only_three_virtual_effects_and_only_proven_owned_gifts_carry_to_next_season(self):
        codes = ("menta_naturaleza", "chapa_plateada", "chapa_dorada", "bayas_ruleta", "restos")
        catalog = [dict(id=str(uuid4()), code=code, name=code) for code in codes]
        purchases = [dict(id=str(uuid4()), trainer_id=TID, season_id=OLD,
            shop_item_id=item["id"], status="pending", acquisition_type="reward", total_price=0,
            metadata={"roulette_draw_id": DRAW}, purchased_at="2026-12-02T03:00:00Z") for item in catalog]
        purchases += [dict(purchases[0], id=str(uuid4()), metadata={}),
                      dict(purchases[0], id=str(uuid4()), metadata={"roulette_draw_id": "invalid"}),
                      dict(purchases[0], id=str(uuid4()), trainer_id=str(uuid4())),
                      dict(purchases[0], id=str(uuid4()), status="used")]
        before = deepcopy(purchases)
        class Rows:
            def shield_targets(self, *args): return []
            def rows(self, table, columns, *, filters=None, **kwargs):
                rows = {"shop_items": catalog, "purchases": purchases}.get(table, [])
                return [deepcopy(p) for p in rows if all(p.get(k) == v for k, v in (filters or {}).items())]
        reads = FrontendReads(Rows())
        reads.season = lambda sid: {"current_matchday_id": None}
        reads._pc = lambda sid, tid: SimpleNamespace(pokemon=[])
        reads.league_game = lambda sid, tid: "Y"
        result = reads.inventory(SID, TID)
        self.assertEqual(set(codes[:3]), {p.item_code for p in result.purchases})
        self.assertEqual({OLD}, {str(p.purchase_season_id) for p in result.purchases})
        self.assertEqual({"training"}, {p.use.mode for p in result.purchases})
        self.assertNotIn("roulette_draw_id", result.model_dump_json())
        self.assertEqual(purchases, before)


if __name__ == "__main__":
    unittest.main()
