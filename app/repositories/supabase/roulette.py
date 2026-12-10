"""Own-season roulette RPC. No client reward, roll or direct wallet write."""

from app.domain.weekly_roulette import RouletteError
from app.repositories.errors import PersistenceError


class SupabaseRouletteRepository:
    def __init__(self, client):
        self.client = client

    def execute(self, operation, **values):
        return self._call("api_roulette", {"operation": operation, **values})

    def feed(self, **values):
        """Read-only League feed (099): every participant's newest prizes."""
        return self._call("api_roulette_feed", values)

    def _call(self, function, request):
        try:
            data = self.client.rpc(function, {"r": request}).execute().data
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
