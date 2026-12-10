"""Own roulette reads: public odds and receipts, never native egg plans."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Tier = Literal["common", "rare", "epic", "legendary"]
CreditKind = Literal["periodic", "matchday", "bonus"]
Count = Annotated[int, Field(strict=True, ge=0)]


class RouletteRewardRead(BaseModel):
    id: str
    name: str
    tier: Tier
    icon: str | None = None


class RouletteProbabilityRead(RouletteRewardRead):
    base_probability_bp: float = Field(ge=0, le=10000, allow_inf_nan=False)
    bonus_probability_bp: float = Field(ge=0, le=10000, allow_inf_nan=False)


class RouletteReceiptRead(BaseModel):
    spin_id: UUID
    season_id: UUID
    configuration_id: UUID
    credit_id: UUID
    credit_kind: CreditKind
    created_at: datetime
    reward: RouletteRewardRead
    delivery_status: Literal["delivered", "pending", "cancelled"]
    purchase_id: UUID | None
    egg_reward_id: UUID | None
    bonus_credits: Literal[0, 2]
    coin_amount: Literal[0, 2, 4, 6, 8]


class RouletteCreditCounts(BaseModel):
    periodic: Count
    matchday: Count
    bonus: Count


class RouletteStateRead(BaseModel):
    enabled: bool = Field(strict=True)
    # Spinning also needs an active League and an active participant.
    can_draw: bool = Field(strict=True)
    available_credits: Count
    available_credits_by_kind: RouletteCreditCounts
    next_credit_kind: CreditKind | None
    next_credit_at: datetime | None
    server_time: datetime
    configuration_id: UUID
    catalog: list[RouletteProbabilityRead] = Field(max_length=400)
    last_draw: RouletteReceiptRead | None


class RouletteRecoveryRead(BaseModel):
    receipt: RouletteReceiptRead | None


class RouletteHistoryRead(BaseModel):
    items: list[RouletteReceiptRead] = Field(max_length=100)


FEED_LIMIT = 300


class RouletteFeedItemRead(BaseModel):
    """One prize of the League: who won what and when, never its delivery."""
    spin_id: UUID
    trainer_id: UUID
    display_name: str = Field(min_length=1, max_length=200)
    credit_kind: CreditKind
    created_at: datetime
    reward: RouletteRewardRead


class RouletteFeedRead(BaseModel):
    items: list[RouletteFeedItemRead] = Field(max_length=FEED_LIMIT)


class RouletteDrawBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
