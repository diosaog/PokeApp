"""Service-only correction journal; immutable canonical save storage."""

from datetime import UTC, datetime
from hashlib import sha256

from app.repositories.errors import PersistenceError
from app.repositories.supabase.season_admin import SeasonAdminRejected


class SupabaseItemCorrectionRepository:
    def __init__(self, client):
        self.client = client

    def execute(self, operation, sid, tid, **values):
        try:
            return self.client.rpc("api_item_delivery_correction", {"r": {
                "operation": operation, "season_id": sid, "trainer_id": tid, **values,
            }}).execute().data
        except Exception as error:
            code, message = str(getattr(error, "code", "")), str(getattr(error, "message", ""))
            if code in {"PT403", "PT404", "PT409", "PT422"} and message.startswith("correction_"):
                raise SeasonAdminRejected(message.upper(), int(code[2:])) from None
            raise PersistenceError("Item correction unavailable") from None

    def current(self, sid, tid):
        try:
            players = self.client.table("season_players").select("current_save_file_id").eq(
                "season_id", sid).eq("trainer_id", tid).execute().data
            if not players or not players[0]["current_save_file_id"]:
                raise ValueError()
            rows = self.client.table("save_files").select(
                "id,season_id,trainer_id,sha256,storage_bucket,storage_key").eq(
                "id", players[0]["current_save_file_id"]).eq("trainer_id", tid).eq(
                "season_id", sid).execute().data
            return rows[0]
        except Exception:
            raise PersistenceError("Correction source unavailable") from None

    def read_source(self, saved):
        key = f"trusted/{saved['trainer_id']}/{saved['season_id']}/{saved['sha256']}.sav"
        if saved["storage_bucket"] != "raw-saves" or saved["storage_key"] != key:
            raise PersistenceError("Correction source invalid")
        data = self.client.storage.from_("raw-saves").download(key)
        if sha256(data).hexdigest() != saved["sha256"]:
            raise PersistenceError("Correction source invalid")
        return data

    def sync_personal(self, tid, source_hash, output_hash, parser_version, observed):
        # Never replace another game's personal save or a newer personal file.
        from app.application.save_ingestion import parsed_payload
        from app.save_parser.registration import observation_digest

        row = dict(sha256=output_hash, observation_digest=observation_digest(observed, parser_version),
                   parser_version=parser_version, game=observed.game,
                   payload=parsed_payload(observed, tid, tid, output_hash), uploaded_at=datetime.now(UTC).isoformat())
        try:
            self.client.table("trainer_personal_saves").update(row).eq(
                "trainer_id", tid).eq("sha256", source_hash).execute()
        except Exception:
            raise PersistenceError("Correction personal sync unavailable") from None
