"""Unmounted server-side draw coordinator, with durable repository authority.

No HTTP adapter or app container imports this module. Entropy is server-only;
the database independently resolves both integer positions against its frozen
catalog and atomically stores a receipt plus a pending delivery instruction.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from app.domain.weekly_roulette import Catalog, RouletteError, Tier, identifier, select, week_window


def timestamp(value):
    try:
        if type(value) is not str:
            raise ValueError()
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None or result.utcoffset() is None:
            raise ValueError()
        return result.astimezone(UTC)
    except (ValueError, TypeError):
        raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE") from None


def iso(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class DrawRequest:
    configuration_id: str
    idempotency_key: str

    def __post_init__(self):
        identifier(self.configuration_id)
        identifier(self.idempotency_key)

    def payload(self):
        return {"configuration_id": self.configuration_id, "idempotency_key": self.idempotency_key}


@dataclass(frozen=True)
class PublicReward:
    id: str
    name: str
    tier: Tier
    icon: str | None = None

    @classmethod
    def parse(cls, raw):
        # Reuse the catalog's string/reference validation, without disclosing
        # private delivery references or weights through the public contract.
        from app.domain.weekly_roulette import Reward, RewardReference
        try:
            if not isinstance(raw, Mapping) or set(raw) not in (
                {"id", "name", "tier"}, {"id", "name", "tier", "icon"}):
                raise ValueError()
            icon = raw.get("icon")
            if icon is not None and (type(icon) is not str or not icon.startswith("/") or icon.startswith("//")):
                raise ValueError()
            checked = Reward(raw["id"], raw["name"], 1, RewardReference("receipt", "pending"),
                             None if icon is None else icon[1:])
            return cls(checked.id, checked.name, Tier(raw["tier"]), icon)
        except (ValueError, TypeError, KeyError):
            raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE") from None

    def payload(self):
        result = {"id": self.id, "name": self.name, "tier": str(self.tier)}
        if self.icon is not None:
            result["icon"] = self.icon
        return result


@dataclass(frozen=True)
class Receipt:
    spin_id: str
    trainer_id: str
    period_start: datetime
    week_ends_at: datetime
    configuration_id: str
    reward: PublicReward
    delivery_status: str = "pending"

    @classmethod
    def parse(cls, raw, trainer_id):
        try:
            if not isinstance(raw, Mapping) or set(raw) != {
                "spin_id", "trainer_id", "period_start", "week_ends_at", "configuration_id", "reward", "delivery_status"}:
                raise ValueError()
            if raw["trainer_id"] != trainer_id or raw["delivery_status"] != "pending":
                raise ValueError()
            start, end = timestamp(raw["period_start"]), timestamp(raw["week_ends_at"])
            if start >= end:
                raise ValueError()
            return cls(identifier(raw["spin_id"]), identifier(raw["trainer_id"]), start, end,
                       identifier(raw["configuration_id"]), PublicReward.parse(raw["reward"]))
        except (ValueError, TypeError, KeyError):
            raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE") from None

    def payload(self):
        return {"spin_id": self.spin_id, "period_start": iso(self.period_start),
                "week_ends_at": iso(self.week_ends_at), "configuration_id": self.configuration_id,
                "reward": self.reward.payload(), "delivery_status": self.delivery_status}


@dataclass(frozen=True)
class Ticket:
    ticket_id: str
    settings_revision: int
    catalog: Catalog
    period_start: datetime
    week_ends_at: datetime

    @classmethod
    def parse(cls, raw, trainer_id, request):
        try:
            if not isinstance(raw, Mapping) or set(raw) != {
                "ticket_id", "trainer_id", "configuration_id", "idempotency_key", "settings_revision",
                "period_start", "week_ends_at", "server_time", "catalog"}:
                raise ValueError()
            if (raw["trainer_id"] != trainer_id or raw["configuration_id"] != request.configuration_id
                or raw["idempotency_key"] != request.idempotency_key
                or type(raw["settings_revision"]) is not int or raw["settings_revision"] < 1):
                raise ValueError()
            catalog = Catalog.parse(raw["catalog"])
            if catalog.id != request.configuration_id:
                raise ValueError()
            window = week_window(timestamp(raw["server_time"]), catalog.policy)
            if (window.period_start != timestamp(raw["period_start"])
                or window.week_ends_at != timestamp(raw["week_ends_at"])):
                raise ValueError()
            return cls(identifier(raw["ticket_id"]), raw["settings_revision"], catalog,
                       window.period_start, window.week_ends_at)
        except RouletteError as error:
            if error.code == "ROULETTE_TIMEZONE_UNAVAILABLE":
                raise
            raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE") from None
        except (ValueError, TypeError, KeyError):
            raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE") from None


class Repository(Protocol):
    def execute(self, operation: str, **values) -> dict: ...


class WeeklyRouletteService:
    """Actor must come from a verified server session in a future API adapter.

    SQL rechecks enabled trainer, active membership, server time and immutable
    configuration. No season or client clock is accepted by this service.
    """
    def __init__(self, repository: Repository, *, randbelow: Callable[[int], int] | None = None):
        self.repository = repository
        self._randbelow = randbelow

    def spin(self, trainer_id: str, request: DrawRequest) -> Receipt:
        identifier(trainer_id)
        if not isinstance(request, DrawRequest):
            raise RouletteError("ROULETTE_INVALID_REQUEST")
        scope = {"trainer_id": trainer_id, **request.payload()}
        response = self.repository.execute("prepare", **scope)
        if set(response) == {"receipt"}:
            # Another device/configuration may already own the global week.
            return Receipt.parse(response["receipt"], trainer_id)
        if set(response) != {"ticket"}:
            raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE")
        ticket = Ticket.parse(response["ticket"], trainer_id, request)
        choice = select(ticket.catalog, self._randbelow)
        response = self.repository.execute("commit", **scope, ticket_id=ticket.ticket_id,
            settings_revision=ticket.settings_revision, tier_roll=choice.tier_roll, reward_roll=choice.reward_roll)
        if set(response) != {"receipt"}:
            raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE")
        return Receipt.parse(response["receipt"], trainer_id)

    def recover(self, trainer_id: str, request: DrawRequest) -> Receipt | None:
        identifier(trainer_id)
        if not isinstance(request, DrawRequest):
            raise RouletteError("ROULETTE_INVALID_REQUEST")
        result = self.repository.execute("recover", trainer_id=trainer_id, **request.payload())
        if set(result) != {"receipt"}:
            raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE")
        return None if result["receipt"] is None else Receipt.parse(result["receipt"], trainer_id)

    def read(self, trainer_id: str):
        identifier(trainer_id)
        result = self.repository.execute("state", trainer_id=trainer_id)
        if (not isinstance(result, Mapping) or set(result) != {"configuration", "catalog", "server_time", "period_start",
            "week_ends_at", "available", "available_at", "last_draw"}
            or type(result["available"]) is not bool):
            raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE")
        normalized = {**result, "server_time": iso(timestamp(result["server_time"]))}
        for key in ("period_start", "week_ends_at", "available_at"):
            if result[key] is not None:
                normalized[key] = iso(timestamp(result[key]))
        config = result["configuration"]
        if not isinstance(config, Mapping) or set(config) != {"id", "enabled"} or type(config["enabled"]) is not bool:
            raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE")
        if config["id"] is not None:
            identifier(config["id"])
        if not isinstance(result["catalog"], list):
            raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE")
        catalog = [PublicReward.parse(reward).payload() for reward in result["catalog"]]
        if len({reward["id"] for reward in catalog}) != len(catalog):
            raise RouletteError("ROULETTE_INVALID_REPOSITORY_RESPONSE")
        receipt = None if result["last_draw"] is None else Receipt.parse(result["last_draw"], trainer_id)
        return {**normalized, "catalog": catalog, "last_draw": None if receipt is None else receipt.payload()}
