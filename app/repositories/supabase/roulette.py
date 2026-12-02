"""Own-season roulette RPC. No client reward, roll or direct wallet write."""

from app.domain.weekly_roulette import RouletteError
from app.repositories.errors import PersistenceError


class SupabaseRouletteRepository:
    def __init__(self, client):
        self.client = client

    def execute(self, operation, **values):
        try:
            data = self.client.rpc("api_roulette", {"r": {"operation": operation, **values}}).execute().data
        except Exception as error:
            code, message = str(getattr(error, "code", "")), str(getattr(error, "message", ""))
            if code in {"PT403", "PT404", "PT409", "PT422"} and message.startswith("roulette_"):
                refusal = RouletteError(message.upper())
                refusal.status = int(code[2:])
                raise refusal from None
            raise PersistenceError("Roulette temporarily unavailable") from None
        if not isinstance(data, dict):
            raise PersistenceError("Invalid roulette response")
        return data
