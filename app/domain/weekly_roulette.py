"""Strict standalone weekly roulette rules; no configured prizes or odds.

Calendar Monday 00:00 Europe/Madrid is a provisional server policy. A catalog
must be supplied explicitly; this module never chooses real rewards, edits a
save, or grants currency. Missing timezone data fails closed.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from enum import StrEnum
import re
import secrets
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class RouletteError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class Tier(StrEnum):
    COMMON = "common"
    RARE = "rare"
    EPIC = "epic"
    LEGENDARY = "legendary"


TIERS = tuple(Tier)
BASIS_POINTS = 10000
MAX_REWARDS_PER_TIER = 100
MAX_REWARD_WEIGHT = 1_000_000
_REF = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,79}$")


def identifier(value):
    try:
        if type(value) is not str or str(UUID(value)) != value:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise RouletteError("ROULETTE_INVALID_REQUEST") from None
    return value


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise RouletteError("ROULETTE_INVALID_CONFIGURATION")
    return value


def _reference(value):
    if type(value) is not str or not _REF.fullmatch(value):
        raise RouletteError("ROULETTE_INVALID_CONFIGURATION")
    return value


@dataclass(frozen=True)
class WeekPolicy:
    timezone: str = "Europe/Madrid"

    def __post_init__(self):
        if type(self.timezone) is not str or not 1 <= len(self.timezone) <= 80:
            raise RouletteError("ROULETTE_INVALID_WEEK_POLICY")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise RouletteError("ROULETTE_TIMEZONE_UNAVAILABLE") from None

    def payload(self):
        return {"timezone": self.timezone, "week_start": "iso_monday_00"}


@dataclass(frozen=True)
class WeekWindow:
    period_start: datetime
    week_ends_at: datetime

    def __post_init__(self):
        if (not isinstance(self.period_start, datetime) or not isinstance(self.week_ends_at, datetime)
            or self.period_start.tzinfo is None or self.week_ends_at.tzinfo is None
            or self.period_start >= self.week_ends_at):
            raise RouletteError("ROULETTE_INVALID_SERVER_TIME")


def week_window(server_now: datetime, policy: WeekPolicy | None = None):
    """Use an aware SERVER timestamp; no client clock enters eligibility."""
    if not isinstance(server_now, datetime) or server_now.tzinfo is None or server_now.utcoffset() is None:
        raise RouletteError("ROULETTE_INVALID_SERVER_TIME")
    if policy is not None and not isinstance(policy, WeekPolicy):
        raise RouletteError("ROULETTE_INVALID_WEEK_POLICY")
    try:
        zone = ZoneInfo((policy or WeekPolicy()).timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise RouletteError("ROULETTE_TIMEZONE_UNAVAILABLE") from None
    local = server_now.astimezone(zone)
    monday = local.date() - timedelta(days=local.weekday())
    start = datetime.combine(monday, time.min, zone)
    end = datetime.combine(monday + timedelta(days=7), time.min, zone)
    # Never silently reinterpret a calendar boundary if a future policy selects
    # a zone with a historical non-existent Monday midnight.
    if (start.astimezone(UTC).astimezone(zone).replace(tzinfo=None) != start.replace(tzinfo=None)
        or end.astimezone(UTC).astimezone(zone).replace(tzinfo=None) != end.replace(tzinfo=None)):
        raise RouletteError("ROULETTE_INVALID_WEEK_POLICY")
    return WeekWindow(start.astimezone(UTC), end.astimezone(UTC))


@dataclass(frozen=True)
class RewardReference:
    namespace: str
    key: str

    def __post_init__(self):
        _reference(self.namespace)
        _reference(self.key)

    def payload(self):
        return {"namespace": self.namespace, "key": self.key}


@dataclass(frozen=True)
class Reward:
    id: str
    name: str
    weight: int
    reference: RewardReference
    icon: str | None = None

    def __post_init__(self):
        _reference(self.id)
        _integer(self.weight, 1, MAX_REWARD_WEIGHT)
        if (type(self.name) is not str or not 1 <= len(self.name) <= 120
            or not self.name.strip() or not self.name.isprintable()):
            raise RouletteError("ROULETTE_INVALID_CONFIGURATION")
        if not isinstance(self.reference, RewardReference):
            raise RouletteError("ROULETTE_INVALID_CONFIGURATION")
        if self.icon is not None and (type(self.icon) is not str or len(self.icon) > 100
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./-]*", self.icon) or ".." in self.icon):
            raise RouletteError("ROULETTE_INVALID_CONFIGURATION")

    def payload(self):
        result = {"id": self.id, "name": self.name, "weight": self.weight, "reference": self.reference.payload()}
        if self.icon is not None:
            result["icon"] = self.icon
        return result

    def public(self, tier):
        result = {"id": self.id, "name": self.name, "tier": str(tier)}
        if self.icon is not None:
            result["icon"] = "/" + self.icon
        return result


@dataclass(frozen=True)
class TierConfiguration:
    tier: Tier
    weight: int
    rewards: tuple[Reward, ...]

    def __post_init__(self):
        if not isinstance(self.tier, Tier) or type(self.rewards) is not tuple:
            raise RouletteError("ROULETTE_INVALID_CONFIGURATION")
        _integer(self.weight, 0, BASIS_POINTS)
        if not 1 <= len(self.rewards) <= MAX_REWARDS_PER_TIER or not all(isinstance(r, Reward) for r in self.rewards):
            raise RouletteError("ROULETTE_UNCONFIGURED")


@dataclass(frozen=True)
class Catalog:
    id: str
    tiers: tuple[TierConfiguration, ...]
    policy: WeekPolicy = field(default_factory=WeekPolicy)

    def __post_init__(self):
        identifier(self.id)
        if (type(self.tiers) is not tuple or not all(isinstance(t, TierConfiguration) for t in self.tiers)
            or tuple(t.tier for t in self.tiers) != TIERS
            or not isinstance(self.policy, WeekPolicy)):
            raise RouletteError("ROULETTE_UNCONFIGURED")
        if sum(t.weight for t in self.tiers) != BASIS_POINTS:
            raise RouletteError("ROULETTE_INVALID_CONFIGURATION")
        ids = [reward.id for tier in self.tiers for reward in tier.rewards]
        if len(set(ids)) != len(ids):
            raise RouletteError("ROULETTE_INVALID_CONFIGURATION")

    def payload(self):
        return {"id": self.id, "policy": self.policy.payload(), "tiers": [
            {"tier": str(tier.tier), "weight": tier.weight, "rewards": [r.payload() for r in tier.rewards]}
            for tier in self.tiers]}

    @classmethod
    def parse(cls, raw):
        try:
            if not isinstance(raw, Mapping) or set(raw) != {"id", "policy", "tiers"}:
                raise RouletteError("ROULETTE_UNCONFIGURED")
            policy = raw["policy"]
            if set(policy) != {"timezone", "week_start"} or policy["week_start"] != "iso_monday_00":
                raise RouletteError("ROULETTE_INVALID_WEEK_POLICY")
            configured = []
            for tier in raw["tiers"]:
                if set(tier) != {"tier", "weight", "rewards"}:
                    raise RouletteError("ROULETTE_INVALID_CONFIGURATION")
                rewards = []
                for reward in tier["rewards"]:
                    if set(reward) not in ({"id", "name", "weight", "reference"}, {"id", "name", "weight", "reference", "icon"}):
                        raise RouletteError("ROULETTE_INVALID_CONFIGURATION")
                    reference = reward["reference"]
                    if set(reference) != {"namespace", "key"}:
                        raise RouletteError("ROULETTE_INVALID_CONFIGURATION")
                    if "icon" in reward and reward["icon"] is None:
                        raise RouletteError("ROULETTE_INVALID_CONFIGURATION")
                    rewards.append(Reward(reward["id"], reward["name"], reward["weight"],
                        RewardReference(**reference), reward.get("icon")))
                configured.append(TierConfiguration(Tier(tier["tier"]), tier["weight"], tuple(rewards)))
            return cls(raw["id"], tuple(configured), WeekPolicy(policy["timezone"]))
        except RouletteError:
            raise
        except (ValueError, TypeError, KeyError, AttributeError):
            raise RouletteError("ROULETTE_INVALID_CONFIGURATION") from None


@dataclass(frozen=True)
class Selection:
    tier_roll: int
    reward_roll: int
    tier: Tier
    reward: Reward


def select(catalog: Catalog, randbelow: Callable[[int], int] | None = None):
    if not isinstance(catalog, Catalog):
        raise RouletteError("ROULETTE_UNCONFIGURED")
    random_below = secrets.randbelow if randbelow is None else randbelow
    tier_roll = random_below(BASIS_POINTS)
    if type(tier_roll) is not int or not 0 <= tier_roll < BASIS_POINTS:
        raise RouletteError("ROULETTE_INVALID_ENTROPY")
    cumulative = 0
    chosen = None
    for tier in catalog.tiers:
        cumulative += tier.weight
        if tier_roll < cumulative:
            chosen = tier
            break
    if chosen is None:
        raise RouletteError("ROULETTE_INVALID_CONFIGURATION")
    total = sum(reward.weight for reward in chosen.rewards)
    reward_roll = random_below(total)
    if type(reward_roll) is not int or not 0 <= reward_roll < total:
        raise RouletteError("ROULETTE_INVALID_ENTROPY")
    cumulative = 0
    for reward in chosen.rewards:
        cumulative += reward.weight
        if reward_roll < cumulative:
            return Selection(tier_roll, reward_roll, chosen.tier, reward)
    raise RouletteError("ROULETTE_INVALID_CONFIGURATION")
