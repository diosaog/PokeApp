"""Authenticated own-season roulette. The server owns time, credits and outcome."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header

from app.api.dependencies import get_api_container
from app.api.errors import api_error
from app.api.roulette_models import (
    RouletteDrawBody, RouletteFeedRead, RouletteHistoryRead, RouletteReceiptRead, RouletteRecoveryRead,
    RouletteStateRead,
)
from app.api.security import require_enabled_principal
from app.domain.weekly_roulette import RouletteError
from app.repositories.errors import PersistenceError

router = APIRouter(prefix="/v1/seasons/{season_id}/roulette", tags=["roulette"])
Reader = Depends(require_enabled_principal)
Container = Depends(get_api_container)
Operation = Annotated[UUID, Header(alias="Idempotency-Key")]

MESSAGES = {
    "ROULETTE_NO_CREDITS": "No te quedan giros. El próximo llega con el contador de 72 horas o al cerrar la jornada.",
    "ROULETTE_DISABLED": "La ruleta está en pausa. Tus giros se conservan.",
    "ROULETTE_SEASON_UNAVAILABLE": "La ruleta solo gira mientras la Liga está activa.",
    "ROULETTE_NOT_ELIGIBLE": "Tu participación en esta Liga no está activa.",
    "ROULETTE_NOT_PARTICIPANT": "No participas en esta Liga.",
    "ROULETTE_TRAINER_DISABLED": "Tu entrenador no está activo.",
    "ROULETTE_IDEMPOTENCY_CONFLICT": "Esa tirada pertenece a otra Liga. Recarga la ruleta.",
}
FALLBACK_STATUS = {"ROULETTE_INVALID_REPOSITORY_RESPONSE": 503}


def execute(container, operation, *args):
    service = getattr(container, "roulette_service", None)
    if service is None:
        raise api_error(503, "ROULETTE_UNAVAILABLE", "La ruleta no está disponible todavía.")
    try:
        return getattr(service, operation)(*args)
    except RouletteError as error:
        status = getattr(error, "status", None) or FALLBACK_STATUS.get(error.code, 503)
        if status == 422 and error.code != "ROULETTE_INVALID_REQUEST":
            status = 503  # a selection/configuration fault is the server's, never the player's
        raise api_error(status, error.code if status != 503 else "ROULETTE_UNAVAILABLE",
                        MESSAGES.get(error.code, "No se puede completar ahora. Tus giros se conservan.")) from None
    except (PersistenceError, ValueError, TypeError, KeyError):
        raise api_error(503, "ROULETTE_UNAVAILABLE", "No se puede comprobar la ruleta ahora. Tus giros se conservan.") from None


@router.get("", response_model=RouletteStateRead)
def state(season_id: UUID, principal=Reader, container=Container):
    return execute(container, "state", str(season_id), principal.trainer_id)


@router.post("/draw", response_model=RouletteReceiptRead)
def draw(season_id: UUID, payload: RouletteDrawBody, operation_id: Operation,
         principal=Reader, container=Container):
    return execute(container, "spin", str(season_id), principal.trainer_id, str(operation_id))


@router.get("/operations/{operation_id}", response_model=RouletteRecoveryRead)
def recover(season_id: UUID, operation_id: UUID, principal=Reader, container=Container):
    return execute(container, "recover", str(season_id), principal.trainer_id, str(operation_id))


@router.get("/history", response_model=RouletteHistoryRead)
def history(season_id: UUID, principal=Reader, container=Container):
    return execute(container, "history", str(season_id), principal.trainer_id)


@router.get("/feed", response_model=RouletteFeedRead)
def feed(season_id: UUID, principal=Reader, container=Container):
    """Every participant's prizes, newest first (Ruleta › Historial)."""
    return execute(container, "feed", str(season_id), principal.trainer_id)
