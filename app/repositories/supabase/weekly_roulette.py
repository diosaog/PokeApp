"""Injected transport only. Intentionally absent from ApiContainer and routes."""

from app.domain.weekly_roulette import RouletteError
from app.repositories.errors import PersistenceError


class SupabaseWeeklyRouletteRepository:
    def __init__(self, client):
        self.client = client

    def execute(self, operation, **values):
        try:
            data = self.client.rpc("api_weekly_roulette", {"r": {"operation": operation, **values}}).execute().data
        except Exception as error:
            code, message = str(getattr(error, "code", "")), str(getattr(error, "message", ""))
            if code in {"PT403", "PT409", "PT422"} and message.startswith("roulette_"):
                raise RouletteError(message.upper()) from None
            raise PersistenceError("Weekly roulette temporarily unavailable") from None
        if not isinstance(data, dict):
            raise PersistenceError("Invalid weekly roulette response")
        return data
