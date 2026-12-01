"""Private replay RPC transport; never sends uploaded HTML to the database."""

from app.repositories.errors import PersistenceError
from app.repositories.supabase.season_admin import SeasonAdminRejected


class SupabaseReplayRepository:
    def __init__(self, client):
        self.client = client

    @classmethod
    def from_url_key(cls, url, key):
        from app.repositories.supabase.http import create_client
        return cls(create_client(url, key))

    def execute(self, operation, **values):
        try:
            data = self.client.rpc("api_match_replays", {"r": {"operation": operation, **values}}).execute().data
        except Exception as error:
            code, message = str(getattr(error, "code", "")), str(getattr(error, "message", ""))
            if code in {"PT403", "PT404", "PT409", "PT422"} and message.startswith("replay_"):
                raise SeasonAdminRejected(message.upper(), int(code[2:])) from None
            raise PersistenceError("Replay temporarily unavailable") from None
        if not isinstance(data, dict):
            raise PersistenceError("Invalid replay response")
        return data
