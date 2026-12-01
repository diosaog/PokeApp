"""Bounded HTML intake, authorized canonical log storage and an unlisted viewer."""

import re
import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import HTMLResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_api_container
from app.api.errors import api_error
from app.api.replay_models import ReplayPage, ReplayPreview, ReplayRead, ReplayReplace, ReplayUpload
from app.api.security import require_enabled_principal
from app.domain.battle_replay import MAX_JSON_BYTES, ReplayRejected, replay_viewer, viewer_headers
from app.repositories.errors import PersistenceError
from app.repositories.supabase.season_admin import SeasonAdminRejected

router = APIRouter(tags=["battle replays"])
Reader = Depends(require_enabled_principal)
Container = Depends(get_api_container)
BASE = "/v1/seasons/{season_id}/matches/{match_id}/replay"


def execute(container, operation, *args):
    service = getattr(container, "replay_service", None)
    if service is None:
        raise api_error(503, "REPLAY_UNAVAILABLE", "Las repeticiones no están disponibles ahora.")
    try:
        return getattr(service, operation)(*args)
    except ReplayRejected as error:
        raise api_error(413 if error.code == "REPLAY_TOO_LARGE" else 422, error.code,
            "Selecciona una repetición HTML completa descargada de Pokémon Showdown.") from None
    except SeasonAdminRejected as error:
        raise api_error(error.status, error.code, "No se puede guardar o consultar esta repetición.") from None
    except (PersistenceError, ValueError, TypeError, KeyError):
        raise api_error(503, "REPLAY_UNAVAILABLE", "La repetición no está disponible ahora.") from None


async def upload_body(request, model):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise api_error(415, "REPLAY_JSON_REQUIRED", "Selecciona el archivo HTML desde PokeApp.")
    length = request.headers.get("content-length")
    if length and (not length.isdigit() or int(length) > MAX_JSON_BYTES):
        raise api_error(413, "REPLAY_TOO_LARGE", "El archivo supera el límite de 2 MiB.")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_JSON_BYTES:
            raise api_error(413, "REPLAY_TOO_LARGE", "El archivo supera el límite de 2 MiB.")
        raw.extend(chunk)
    try:
        return model.model_validate_json(raw)
    except ValidationError:
        raise api_error(422, "REPLAY_INVALID_REQUEST", "Selecciona un archivo HTML válido.") from None


@router.get("/v1/read/seasons/{season_id}/replays", response_model=ReplayPage)
def listing(season_id: UUID, principal=Reader, container=Container):
    return execute(container, "listing", str(season_id), principal.trainer_id)


@router.post(BASE + "/preview", response_model=ReplayPreview, openapi_extra={"requestBody": {
    "required": True, "content": {"application/json": {"schema": ReplayUpload.model_json_schema()}}}})
async def preview(season_id: UUID, match_id: UUID, request: Request, principal=Reader, container=Container):
    body = await upload_body(request, ReplayUpload)
    return await run_in_threadpool(execute, container, "preview", str(season_id), str(match_id),
                                  principal.trainer_id, body.filename, body.html)


@router.put(BASE, response_model=ReplayRead, openapi_extra={"requestBody": {
    "required": True, "content": {"application/json": {"schema": ReplayReplace.model_json_schema()}}}})
async def replace(season_id: UUID, match_id: UUID, request: Request, principal=Reader, container=Container,
                  idempotency_key: UUID = Header(alias="Idempotency-Key")):
    body = await upload_body(request, ReplayReplace)
    return await run_in_threadpool(execute, container, "replace", str(season_id), str(match_id),
        principal.trainer_id, body.filename, body.html, body.expected_revision, str(idempotency_key))


@router.get("/v1/replays/{watch_token}/watch", response_class=HTMLResponse)
def watch(watch_token: str, container=Container):
    if not re.fullmatch(r"[a-f0-9]{64}", watch_token):
        raise api_error(404, "REPLAY_NOT_FOUND", "La repetición ya no está disponible.")
    row = execute(container, "watch", watch_token)
    nonce = secrets.token_urlsafe(24)
    return HTMLResponse(replay_viewer(row["battle_log"], row["player_a"], row["player_b"], nonce),
                        headers=viewer_headers(nonce))
