"""League roulette reads and commands. The database owns time, credits and draws.

Each spin is one atomic RPC: PostgreSQL picks the credit, draws the reward with
the server's cryptographic generator and grants it in the same transaction.
This service only validates the response before it crosses to the browser, so
private fields (native egg plans, references, weights) never leave the server.
"""

from collections.abc import Mapping

from app.api.roulette_models import FEED_LIMIT, RouletteFeedItemRead, RouletteReceiptRead, RouletteStateRead
from app.application.weekly_roulette import timestamp
from app.domain.roulette import RouletteCatalog
from app.domain.weekly_roulette import RouletteError, identifier

STATE_FIELDS = ("enabled", "can_draw", "available_credits", "available_credits_by_kind",
                "next_credit_kind", "next_credit_at", "server_time")


def invalid():
    raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE")


def _scope(season_id, trainer_id, operation_id=None):
    result = {"season_id": identifier(season_id), "trainer_id": identifier(trainer_id)}
    if operation_id is not None:
        result["idempotency_key"] = identifier(operation_id)
    return result


def _receipt(raw, season_id, trainer_id):
    if (not isinstance(raw, Mapping) or raw.get("season_id") != season_id
            or raw.get("trainer_id") != trainer_id):
        invalid()
    try:
        # An explicit allowlist: stored references or private plans never pass.
        result = RouletteReceiptRead.model_validate({k: v for k, v in raw.items() if k != "trainer_id"})
        timestamp(raw["created_at"])
        grants = sum(map(bool, (result.purchase_id, result.egg_reward_id, result.coin_amount, result.bonus_credits)))
        if grants > 1 or (result.credit_kind == "bonus" and result.bonus_credits):
            invalid()
        return result.model_dump(mode="json")
    except RouletteError:
        raise
    except (ValueError, KeyError, TypeError, AttributeError):
        invalid()


class RouletteService:
    def __init__(self, repository):
        self.repo = repository

    def state(self, season_id, trainer_id):
        raw = self.repo.execute("state", **_scope(season_id, trainer_id))
        if not isinstance(raw, Mapping):
            invalid()
        try:
            catalog = RouletteCatalog.parse(raw["catalog_definition"])
            if raw["configuration_id"] != catalog.id:
                invalid()
            last = raw["last_draw"]
            value = {key: raw[key] for key in STATE_FIELDS} | {
                "configuration_id": catalog.id, "catalog": catalog.public(),
                "last_draw": None if last is None else _receipt(last, season_id, trainer_id)}
            result = RouletteStateRead.model_validate(value)
            timestamp(raw["server_time"])
            if raw["next_credit_at"] is not None:
                timestamp(raw["next_credit_at"])
            if result.available_credits != sum(result.available_credits_by_kind.model_dump().values()):
                invalid()
            if bool(result.available_credits) != (result.next_credit_kind is not None):
                invalid()
            if result.can_draw and not result.enabled:
                invalid()
            return result.model_dump(mode="json")
        except RouletteError:
            raise
        except (ValueError, KeyError, TypeError, AttributeError):
            invalid()

    def spin(self, season_id, trainer_id, operation_id):
        """Same key, same receipt: a retry never draws again."""
        result = self.repo.execute("draw", **_scope(season_id, trainer_id, operation_id))
        if not isinstance(result, Mapping) or set(result) != {"receipt"} or result["receipt"] is None:
            invalid()
        return _receipt(result["receipt"], season_id, trainer_id)

    def recover(self, season_id, trainer_id, operation_id):
        result = self.repo.execute("recover", **_scope(season_id, trainer_id, operation_id))
        if not isinstance(result, Mapping) or set(result) != {"receipt"}:
            invalid()
        return {"receipt": None if result["receipt"] is None else _receipt(result["receipt"], season_id, trainer_id)}

    def history(self, season_id, trainer_id):
        result = self.repo.execute("history", **_scope(season_id, trainer_id))
        if (not isinstance(result, Mapping) or set(result) != {"items"}
                or not isinstance(result["items"], list) or len(result["items"]) > 100):
            invalid()
        return {"items": [_receipt(row, season_id, trainer_id) for row in result["items"]]}

    def feed(self, season_id, trainer_id):
        """Ruleta › Historial: what everyone in the League won, newest first."""
        result = self.repo.feed(**_scope(season_id, trainer_id))
        if (not isinstance(result, Mapping) or set(result) != {"items"}
                or not isinstance(result["items"], list) or len(result["items"]) > FEED_LIMIT):
            invalid()
        try:
            items = []
            for raw in result["items"]:
                if not isinstance(raw, Mapping) or raw.get("season_id") != season_id:
                    invalid()
                # An explicit allowlist: only the public prize crosses.
                item = RouletteFeedItemRead.model_validate({k: v for k, v in raw.items() if k != "season_id"})
                timestamp(raw["created_at"])
                items.append(item.model_dump(mode="json"))
            return {"items": items}
        except RouletteError:
            raise
        except (ValueError, KeyError, TypeError, AttributeError):
            invalid()
