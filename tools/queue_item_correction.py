"""Queue one owner-authorized wrong-delivery correction and repair its cloud save.

Read-only plan by default. The private service-only RPC verifies an enabled
administrator and the exact paid, already delivered Lupa purchase. Original
save bytes and delivery receipts are retained; the Launcher later applies the
same authorized replacement automatically to the player's current local file.
"""

import argparse
import json
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from app.api.config import APIConfig
from app.application.item_corrections import ItemCorrections
from app.application.save_ingestion import TrustedSaveIngestion
from app.repositories.supabase.http import create_client
from app.repositories.supabase.item_corrections import SupabaseItemCorrectionRepository
from app.repositories.supabase.save_ingestion import SupabaseSaveIngestionRepository
from app.save_parser.adapter import PkhexProcessParser
from app.save_parser.writer import PkhexProcessWriter
from tools.validate_supabase_v2_rls import _load_env_file


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("season", "trainer", "purchase", "actor"):
        cli.add_argument("--"+name, required=True, type=lambda s: str(UUID(s)))
    cli.add_argument("--native", type=Path, required=True)
    cli.add_argument("--env-file", type=Path, required=True)
    cli.add_argument("--evidence", type=Path, required=True)
    cli.add_argument("--apply", action="store_true")
    cli.add_argument("--owner-authorized", action="store_true")
    args = cli.parse_args()
    if args.apply and not args.owner_authorized:
        raise ValueError("Explicit owner authorization required")
    if args.evidence.resolve().is_relative_to(Path(__file__).resolve().parents[1]) and not args.evidence.resolve().is_relative_to(
        Path(__file__).resolve().parents[1] / "data"):
        raise ValueError("Evidence must be private, outside tracked source")
    _load_env_file(args.env_file)
    config = APIConfig.from_env()
    if config.supabase_url.rstrip("/") != "https://uwleqeuzsveqlugugzba.supabase.co":
        raise ValueError("Pinned V2 required")
    client = create_client(config.supabase_url, config.supabase_service_role_key)
    repo = SupabaseItemCorrectionRepository(client)
    parser, native = PkhexProcessParser(args.native), PkhexProcessWriter(args.native)
    service = ItemCorrections(repo, TrustedSaveIngestion(SupabaseSaveIngestionRepository(client), parser), native)
    saved = repo.current(args.season, args.trainer)
    source = repo.read_source(saved)
    read = native.inventory(source, ("zoom_lens", "wide_lens"))
    cid = str(uuid5(NAMESPACE_URL, f"pokeapp:delivery-correction:{args.purchase}:zoom_lens:wide_lens"))
    request = dict(id=cid, purchase_id=args.purchase, actor_trainer_id=args.actor,
        reason="Corrección autorizada por el propietario: la compra de Lupa entregó un Telescopio.",
        game=read["game"], authorized_trainer_key=read["trainer_key"], cloud_source_sha256=saved["sha256"])
    row = dict(request, season_id=args.season, trainer_id=args.trainer, from_item="zoom_lens", to_item="wide_lens")
    _, prepared = service._prepare(row, source)
    if parser.parse(source).model_dump() != parser.parse(prepared.output).model_dump():
        raise ValueError("Unexpected Pokemon/trainer/progress change")
    proof = dict(status="PLANNED", correction_id=cid, source_sha256=saved["sha256"],
                 output_sha256=prepared.output_hash, before=read["items"],
                 after=native.inventory(prepared.output, ("zoom_lens", "wide_lens"))["items"])
    args.evidence.mkdir(parents=True, exist_ok=True)
    plan_file = args.evidence / "plan.json"
    plan_file.write_text(json.dumps(proof, indent=2)+"\n", encoding="utf-8")
    if args.apply:
        protected = ("purchases", "item_deliveries", "coin_transactions", "team_locks")
        def capture():
            state = {table: client.table(table).select("*").eq("trainer_id", args.trainer).order("id").execute().data
                     for table in protected}
            players = client.table("season_players").select("id").eq("trainer_id", args.trainer).execute().data
            player_ids = [player["id"] for player in players]
            for table in ("league_death_history", "league_death_events"):
                rows = client.table(table).select("*").in_("season_player_id", player_ids).execute().data if player_ids else []
                # Ordinary save ingestion advances the observation pointer;
                # death counts, offsets, events and official history must stay.
                if table == "league_death_history":
                    rows = [{key: value for key, value in row.items()
                             if key not in ("revision", "last_identity_revision_id", "updated_at")}
                            for row in rows]
                state[table] = sorted(rows, key=lambda row: json.dumps(row, sort_keys=True))
            state["death_totals"] = {}
            for player_id in player_ids:
                totals = client.rpc("league_death_totals", {"pid": player_id}).execute().data
                state["death_totals"][player_id] = {key: totals.get(key) for key in (
                    "known", "blocking_reason", "actual_deaths", "wipe_deaths", "death_penalty_tenths",
                    "wipe_counter", "wipe_revision", "recorded_deaths", "raw_recorded_deaths", "invalidated_event_ids")}
            return state
        before = capture()
        for label, data in (("original.sav", source), ("corrected.sav", prepared.output)):
            destination = args.evidence / label
            if destination.exists() and destination.read_bytes() != data:
                raise ValueError("Existing private evidence differs")
            if not destination.exists():
                destination.write_bytes(data)
        queued = repo.execute("queue", args.season, args.trainer, **request)
        result = service.apply_cloud(args.season, args.trainer, queued["id"])
        head = repo.current(args.season, args.trainer)
        if head["sha256"] != prepared.output_hash or repo.read_source(head) != prepared.output:
            raise ValueError("Cloud readback differs")
        if repo.read_source(saved) != source:
            raise ValueError("Original immutable save changed")
        after = capture()
        if before != after:
            raise ValueError("Protected purchase/economy/competitive rows changed")
        proof.update(status="CLOUD_APPLIED_LOCAL_PENDING", cloud_save_file_id=head["id"],
                     correction_status=result["status"], protected_purchase_rows_and_competitive_facts_unchanged=True,
                     pokemon_trainer_progress_unchanged=True)
        (args.evidence / "result.json").write_text(json.dumps(proof, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(proof, indent=2))


if __name__ == "__main__":
    main()
