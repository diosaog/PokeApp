"""Owner-scoped automatic repair of an already authorized delivery mistake."""

import base64
import binascii
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_api_container
from app.api.errors import api_error
from app.api.security import require_enabled_principal
from app.repositories.errors import PersistenceError
from app.repositories.supabase.season_admin import SeasonAdminRejected
from app.save_parser.writer import NativeWriteError

router = APIRouter(prefix="/v1/launcher/seasons/{season_id}/item-corrections", tags=["item corrections"])
Reader = Depends(require_enabled_principal)
Container = Depends(get_api_container)


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_id: UUID
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    game: str = Field(pattern=r"^(X|Y|OR|AS|SN|MN|US|UM)$")


class Release(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_id: UUID


class Proof(Release):
    source_base64: str = Field(min_length=1, max_length=1024 * 1024)
    output_base64: str = Field(min_length=1, max_length=1024 * 1024)


def expose(row):
    return {key: row.get(key) for key in (
        "id", "purchase_id", "from_item", "to_item", "game", "authorized_trainer_key",
        "status", "operation_id", "source_sha256", "output_sha256",
    )}


def execute(container, operation, *args):
    service = getattr(container, "item_correction_service", None)
    if service is None:
        raise api_error(503, "CORRECTION_UNAVAILABLE", "No se puede comprobar la corrección ahora.")
    try:
        result = getattr(service, operation)(*args)
        return {"items": [expose(row) for row in result["items"]]} if operation == "listing" else expose(result)
    except SeasonAdminRejected as error:
        raise api_error(error.status, error.code, "La corrección del objeto no puede continuar ahora.") from None
    except NativeWriteError as error:
        raise api_error(409, error.code, "No se ha podido verificar el cambio del objeto.") from None
    except (PersistenceError, ValueError, TypeError, KeyError):
        raise api_error(503, "CORRECTION_UNAVAILABLE", "No se puede verificar la corrección ahora.") from None


@router.get("")
def listing(season_id: UUID, principal=Reader, container=Container):
    return execute(container, "listing", str(season_id), principal.trainer_id)


@router.put("/{correction_id}/claim")
def claim(season_id: UUID, correction_id: UUID, payload: Claim, principal=Reader, container=Container):
    return execute(container, "claim", str(season_id), principal.trainer_id, str(correction_id),
                   payload.model_dump(mode="json"))


@router.put("/{correction_id}/release")
def release(season_id: UUID, correction_id: UUID, payload: Release, principal=Reader, container=Container):
    return execute(container, "release", str(season_id), principal.trainer_id, str(correction_id), str(payload.operation_id))


@router.put("/{correction_id}/complete")
async def complete(season_id: UUID, correction_id: UUID, request: Request, principal=Reader, container=Container):
    if request.headers.get("content-type", "").split(";", 1)[0].strip() != "application/json":
        raise api_error(415, "CORRECTION_PROOF_REQUIRED", "Se necesita la prueba original del cambio.")
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 2 * 1024 * 1024 + 4096:
            raise api_error(413, "CORRECTION_PROOF_TOO_LARGE", "La prueba supera el tamaño permitido.")
    try:
        payload = Proof.model_validate_json(raw)
        source = base64.b64decode(payload.source_base64, validate=True)
        output = base64.b64decode(payload.output_base64, validate=True)
    except (ValidationError, binascii.Error, ValueError):
        raise api_error(422, "CORRECTION_PROOF_INVALID", "Se necesita la prueba original del cambio.") from None
    return await run_in_threadpool(execute, container, "complete", str(season_id), principal.trainer_id,
                                   str(correction_id), str(payload.operation_id), source, output)
