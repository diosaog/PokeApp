"""Private badge-egg RPC; immutable, trainer-scoped canonical save storage."""

from app.repositories.errors import PersistenceError
from app.repositories.supabase.season_admin import SeasonAdminRejected
from app.repositories.supabase.training import SupabaseTrainingRepository


class SupabaseBadgeEggRepository:
    rpc_name = "api_badge_egg_operation"

    def __init__(self, client):
        self.client = client
        self.storage = SupabaseTrainingRepository(client)

    def execute(self, operation, season_id, trainer_id, **values):
        try:
            return self.client.rpc(self.rpc_name, {"r": {
                "operation": operation, "season_id": season_id, "trainer_id": trainer_id, **values,
            }}).execute().data
        except Exception as error:
            message = str(getattr(error, "message", ""))
            code = str(getattr(error, "code", ""))
            if code in {"PT403", "PT404", "PT409", "PT422"}:
                if message.startswith("egg_reward_"):
                    raise SeasonAdminRejected(message.upper(), int(code[2:])) from None
                if message.startswith("training_"):
                    raise SeasonAdminRejected("EGG_REWARD_" + message.removeprefix("training_").upper(), int(code[2:])) from None
            raise PersistenceError("Badge egg rewards unavailable") from None

    def read_source(self, saved):
        return self.storage.read_source(saved)

    def store_raw(self, key, data, digest):
        self.storage.store_raw(key, data, digest)
