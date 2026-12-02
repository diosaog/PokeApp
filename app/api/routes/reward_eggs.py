"""Launcher 0.26.24+ Box 6 egg queue: badge AND roulette eggs, one protocol.

Same authority as /badge-eggs (which older Launchers keep using and which
lists badge eggs only); status reads never reveal the drawn species.
"""

from typing import Literal
from types import SimpleNamespace
from uuid import UUID

from fastapi import APIRouter, Request

from app.api.routes import badge_eggs as protocol

router = APIRouter(prefix="/v1/launcher/seasons/{season_id}/reward-eggs", tags=["reward egg delivery"])
Reader, Container = protocol.Reader, protocol.Container


class RewardEggReceipt(protocol.EggReceipt):
    threshold: Literal[2, 4, 6, 8] | None
    source: Literal["badge", "roulette"]


class RewardEggList(protocol.EggList):
    items: list[RewardEggReceipt]


def delegate(container):
    return SimpleNamespace(badge_egg_service=getattr(container, "reward_egg_service", None))


@router.get("", response_model=RewardEggList)
def listing(season_id: UUID, principal=Reader, container=Container):
    return protocol.listing(season_id, principal, delegate(container))


@router.get("/{reward_id}", response_model=RewardEggReceipt)
def load(season_id: UUID, reward_id: UUID, operation_id: UUID | None = None, principal=Reader, container=Container):
    return protocol.load(season_id, reward_id, operation_id, principal, delegate(container))


@router.put("/{reward_id}/claim", response_model=RewardEggReceipt)
def claim(season_id: UUID, reward_id: UUID, payload: protocol.ClaimBody, principal=Reader, container=Container):
    return protocol.claim(season_id, reward_id, payload, principal, delegate(container))


@router.put("/{reward_id}/release", response_model=RewardEggReceipt)
def release(season_id: UUID, reward_id: UUID, payload: protocol.ReleaseBody, principal=Reader, container=Container):
    return protocol.release(season_id, reward_id, payload, principal, delegate(container))


@router.put("/{reward_id}/complete", response_model=RewardEggReceipt)
async def complete(season_id: UUID, reward_id: UUID, operation_id: UUID, request: Request, principal=Reader,
                   container=Container):
    return await protocol.complete(season_id, reward_id, operation_id, request, principal, delegate(container))
