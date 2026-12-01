"""Own automatic badge rewards; the trainer never supplies an egg or a plan."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_api_container
from app.api.errors import api_error
from app.api.security import require_enabled_principal
from app.repositories.errors import PersistenceError
from app.repositories.supabase.season_admin import SeasonAdminRejected
from app.save_parser.files import MAX_SAVE_BYTES
from app.save_parser.models import SaveError
from app.save_parser.writer import NativeWriteError

router = APIRouter(prefix="/v1/launcher/seasons/{season_id}/badge-eggs", tags=["badge egg rewards"])
Reader = Depends(require_enabled_principal)
Container = Depends(get_api_container)


class ClaimBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_id: UUID
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    identity_revision_id: UUID


class ReleaseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_id: UUID


class EggSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    catalog_version: str
    pool_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    species_id: int = Field(strict=True, ge=1, le=721)
    egg_seed: str = Field(pattern=r"^[a-f0-9]{64}$")
    awarded_on: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class EggReceipt(BaseModel):
    reward_id: UUID
    season_id: UUID
    trainer_id: UUID
    threshold: Literal[2, 4, 6, 8]
    status: Literal["PENDING", "RESERVED", "COMPLETED"]
    operation_id: UUID | None
    source_sha256: str | None
    identity_revision_id: UUID | None
    save_file_id: UUID | None
    spec: EggSpec | None
    intent: dict | None
    output_sha256: str | None
    claim_released: bool
    created_at: datetime
    reserved_at: datetime | None
    completed_at: datetime | None
    blocked_reason: str | None


class EggList(BaseModel):
    season_id: UUID
    trainer_id: UUID
    source_sha256: str
    identity_revision_id: UUID
    items: list[EggReceipt]


def execute(container, operation, *args):
    service = getattr(container, "badge_egg_service", None)
    if service is None:
        raise api_error(503, "EGG_REWARD_UNAVAILABLE", "Las recompensas de medallas todavía no están disponibles.")
    try:
        return getattr(service, operation)(*args)
    except SeasonAdminRejected as error:
        raise api_error(error.status, error.code, "La recompensa permanece pendiente hasta poder entregarla.") from None
    except (SaveError, NativeWriteError) as error:
        code = error.code.value if isinstance(error, SaveError) else error.code
        raise api_error(409, code, "No se pudo verificar esta entrega; se conserva la recompensa.") from None
    except (PersistenceError, ValueError, TypeError, KeyError):
        raise api_error(503, "EGG_REWARD_UNAVAILABLE", "No se puede comprobar la entrega ahora.") from None


def status_receipt(receipt):
    # Status views do not need the native draw or write plan. Work on a new
    # dictionary so the immutable operation/provenance receipt stays exact.
    return {**receipt, "spec": None, "intent": None}


@router.get("", response_model=EggList)
def listing(season_id: UUID, principal=Reader, container=Container):
    result = execute(container, "listing", str(season_id), principal.trainer_id)
    return {**result, "items": [status_receipt(row) for row in result["items"]]}


@router.get("/{reward_id}", response_model=EggReceipt)
def load(season_id: UUID, reward_id: UUID, operation_id: UUID | None = None, principal=Reader, container=Container):
    result = execute(container, "load", str(season_id), principal.trainer_id, str(reward_id),
        str(operation_id) if operation_id else None)
    return result if operation_id else status_receipt(result)


@router.put("/{reward_id}/claim", response_model=EggReceipt)
def claim(season_id: UUID, reward_id: UUID, payload: ClaimBody, principal=Reader, container=Container):
    return execute(container, "claim", str(season_id), principal.trainer_id, str(reward_id), payload.model_dump(mode="json"))


@router.put("/{reward_id}/release", response_model=EggReceipt)
def release(season_id: UUID, reward_id: UUID, payload: ReleaseBody, principal=Reader, container=Container):
    return execute(container, "release", str(season_id), principal.trainer_id, str(reward_id), str(payload.operation_id))


@router.put("/{reward_id}/complete", response_model=EggReceipt)
async def complete(season_id: UUID, reward_id: UUID, operation_id: UUID, request: Request, principal=Reader, container=Container):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/octet-stream":
        raise api_error(415, "EGG_REWARD_BYTES_REQUIRED", "Se necesita el resultado original de la entrega.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_SAVE_BYTES:
            raise api_error(413, "EGG_REWARD_RESULT_TOO_LARGE", "La partida supera el tamaño permitido.")
        data.extend(chunk)
    if not data:
        raise api_error(422, "EGG_REWARD_BYTES_REQUIRED", "Se necesita el resultado original de la entrega.")
    return await run_in_threadpool(execute, container, "complete", str(season_id), principal.trainer_id,
        str(reward_id), str(operation_id), bytes(data))
