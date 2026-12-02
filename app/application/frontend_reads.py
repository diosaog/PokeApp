"""Safe read composition; mutations remain authoritative in their existing services."""

from datetime import datetime
import re

from app.api.read_models import (
    HallPage,
    OverviewRead,
    PCRead,
    SeasonPage,
    ShopRead,
    TrainerRead,
    InventoryRead,
    LeagueGeneralRead,
    TrainerCollectionRead,
)
from app.application.progress import progress_read
from app.application.pokemon_read_context import (
    game_item_generation,
    pokemon_context,
    with_item_generation,
)
from app.api.progress_models import ProgressRead
from app.repositories.errors import NotFoundError, PersistenceError
from app.repositories.supabase.frontend_reads import FrontendReadRepository

# A save's own numeric object reference ("Item #234"): its name depends on the
# game's item table. Named objects ("Leftovers") never need one.
_SAVE_ITEM = re.compile(r"^(?:item|objeto)?\s*#?\s*\d+$", re.IGNORECASE)


def personal_dead_box_count(record, trainer_id, box_number):
    """A complete server-parsed personal box is a public count, never League proof."""
    try:
        payload = record["payload"]
        if (str(record["trainer_id"]) != trainer_id
            or record["game"] not in {"X", "Y", "OR", "AS", "SN", "MN", "US", "UM"}
            or not re.fullmatch(r"[a-f0-9]{64}", record["sha256"])
            or not record["parser_version"]
            or not isinstance(payload, dict)
            or payload.get("game") != record["game"]
            or payload.get("trainer_id") != trainer_id
            or payload.get("save_record_id") != trainer_id
            or payload.get("source_hash") != record["sha256"]
            or not isinstance(payload.get("boxes"), list)):
            return None
        boxes = [b for b in payload["boxes"] if isinstance(b, dict)
                 and type(b.get("box_number")) is int and b["box_number"] == box_number]
        if len(boxes) != 1 or not isinstance(boxes[0].get("slots"), list):
            return None
        slots = boxes[0]["slots"]
        if (len(slots) != 30 or any(not isinstance(s, dict)
            or type(s.get("slot_number")) is not int or "pokemon" not in s
            or (s["pokemon"] is not None and (not isinstance(s["pokemon"], dict) or not s["pokemon"]))
            for s in slots) or {s["slot_number"] for s in slots} != set(range(1, 31))):
            return None
        observed_at = datetime.fromisoformat(record["uploaded_at"])
        if observed_at.tzinfo is None:
            return None
        return sum(s["pokemon"] is not None for s in slots), observed_at
    except (KeyError, TypeError, ValueError):
        return None


def public_daily_standing(snapshot, standing):
    """Keep historical positions; expose only explicit modern sporting facts."""
    result = dict(
        season_player_id=standing["trainer_id"],
        division=standing["division_id"],
        **{
            key: standing[key]
            for key in ("position", "division_position", "points_awarded", "score")
        },
    )
    inputs = snapshot.get("inputs")
    ranking = inputs.get("ranking") if isinstance(inputs, dict) else None
    if ranking is None:
        return result
    if not isinstance(ranking, dict):
        raise PersistenceError("Unsupported official ranking")
    rule = ranking.get("rule")
    if rule == "legacy_pre_10_5d":
        return result
    if rule not in ("wins_adjusted_deaths_v1", "wins_segment_deaths_v2", "wins_h2h_deaths_v3"):
        raise PersistenceError("Unsupported official ranking")
    metadata = standing.get("metadata")
    if not isinstance(metadata, dict) or metadata.get("ranking_rule") != rule:
        raise PersistenceError("Missing official sporting position")
    position, division_position = result["position"], result["division_position"]
    end, size, status = (
        metadata.get("position_end"),
        metadata.get("tie_size"),
        metadata.get("tie_status"),
    )
    if (
        any(
            type(value) is not int or value < 1
            for value in (position, division_position, end, size)
        )
        or end < position
        or status not in ("unique", "externally_resolved", "unresolved_neutral")
        or (status == "unresolved_neutral" and (size < 2 or end - position + 1 != size))
        or (status != "unresolved_neutral" and end != position)
        or (status == "unique" and size != 1)
        or (status == "externally_resolved" and size < 2)
    ):
        raise PersistenceError("Invalid official sporting position")
    result.update(position_end=end, tie_status=status)
    if rule in ("wins_segment_deaths_v2", "wins_h2h_deaths_v3"):
        names = ("actual_segment_deaths", "wins", "losses", "point_penalties", "net_points", "placement_rewards")
        # 086: which automatic criterion placed the trainer among equal wins.
        for name in names + (("tiebreak",) if rule == "wins_h2h_deaths_v3" else ()):
            if name not in metadata:
                raise PersistenceError("Missing official League scoring breakdown")
            result[name] = metadata[name]
    return result


def concurrently(*calls):
    """Run a screen's independent reads and return their results in order.

    They run ONE AFTER ANOTHER on purpose; the name stays so the call sites keep
    marking which reads are independent. On 2026-12-02 they ran at once (up to
    eight per screen). Opening the web fires about ten screen reads together, so
    one page load put dozens of queries on PostgREST, whose database pool holds
    about ten connections and answers 503 after waiting 10 s for one
    (`db_pool_acquisition_timeout`). With six trainers playing, reads took
    5–16 s and some failed («No se pudo conectar con PokeApp»). Sequential reads
    keep at most one Supabase query in flight per request, the load the pool
    was sized for. The first failing call, in the given order, raises (an
    unknown season is still a 404 first).
    """
    return [call() for call in calls]


class FrontendReads:
    def __init__(self, repository: FrontendReadRepository):
        self.repo = repository

    def rows(self, table, columns, **filters):
        # Never silently present a truncated competition as complete.
        rows = self.repo.rows(table, columns, filters=filters, limit=501)
        if len(rows) > 500:
            raise PersistenceError("Read capacity exceeded")
        return rows

    def seasons(self, offset=0):
        rows = self.repo.rows(
            "public_seasons", "id,name,status", offset=offset, limit=51
        )
        return SeasonPage(
            items=rows[:50], next_offset=offset + 50 if len(rows) > 50 else None
        )

    def trainers(self):
        return [
            TrainerRead.model_validate(r)
            for r in self.rows("public_trainers", "id,display_name")
        ]

    def league_general(self, sid):
        # The aggregate, the participants and the robbery round are independent
        # reads: run them together (the aggregate's 404 still comes first).
        reader = getattr(self.repo, "robbery_round_victims", None)

        def robbery_round():
            if not callable(reader):
                return None
            try:
                return reader(sid)
            except PersistenceError:
                return None

        def aggregate():
            value = self.repo.league_general(sid)
            if value is None:
                raise NotFoundError("Season not found")
            return value

        result, participants, robbery = concurrently(
            aggregate,
            lambda: self.rows(
                "season_players", "id,trainer_id,current_save_file_id", season_id=sid
            ),
            robbery_round,
        )
        data = LeagueGeneralRead.model_validate(result)
        if str(data.season.id) != sid or data.season.status == "discarded":
            raise PersistenceError("Invalid league scope")
        by_id = {str(p["id"]): p for p in participants}
        if len(by_id) != len(participants):
            raise PersistenceError("Ambiguous League participants")
        for row in data.rows:
            participant = by_id.get(str(row.season_player_id))
            if participant is None or str(participant["trainer_id"]) != str(row.trainer_id):
                raise PersistenceError("Invalid League participant scope")
            row.league_save_status = (
                "linked" if participant["current_save_file_id"] is not None else "unlinked"
            )
            if (row.league_save_status == "unlinked" and row.status == "active"
                and data.season.status in ("draft", "active") and row.dead_box_number is not None):
                tid = str(row.trainer_id)
                if not self.rows("trainers", "id", id=tid, globally_enabled=True):
                    continue
                personal = self.rows("trainer_personal_saves",
                    "trainer_id,sha256,parser_version,game,payload,uploaded_at", trainer_id=tid)
                if len(personal) > 1:
                    raise PersistenceError("Ambiguous personal save")
                seen = personal_dead_box_count(personal[0], tid, row.dead_box_number) if personal else None
                if seen is not None:
                    row.dead_count, row.dead_count_observed_at = seen
                    row.dead_count_source = "observed_personal_save"
        self._robbery_round(data, robbery)
        return data

    @staticmethod
    def _robbery_round(data, result):
        """Owner 2026-11-18: the standings mark who was already robbed this round.

        A label only: when the rotation cannot be read the standings still
        load, with the field absent rather than a guessed «no robado».
        """
        if data.season.status != "active":
            return
        if not isinstance(result, dict) or not isinstance(result.get("victims"), list):
            return
        victims = {str(value) for value in result["victims"]}
        data.robbery_round = result.get("round")
        for row in data.rows:
            row.robbed_this_round = str(row.trainer_id) in victims

    def season(self, sid):
        rows = self.rows("seasons", "id,name,status,current_matchday_id,metadata", id=sid)
        if not rows or rows[0]["status"] == "discarded":
            raise NotFoundError("Season not found")
        season = dict(rows[0])
        metadata = season.pop("metadata", {})
        season["initial_assignment_rule"] = metadata.get("initial_assignment_rule")
        return season

    def balance(self, sid, tid):
        players = self.rows("season_players", "id", season_id=sid, trainer_id=tid)
        if not players:
            return None
        rows = self.rows(
            "public_coin_balances", "trainer_id,balance", season_id=sid, trainer_id=tid
        )
        value = rows[0]["balance"] if rows else "0"
        # The SQL aggregate is an exact integer string, never a browser Number.
        # Keep compatibility with the old numeric projection during rollout.
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            raise PersistenceError("Invalid wallet balance")
        return str(value)

    def overview(self, sid, tid):
        # Inicio and Liga open with this read: its thirteen independent queries
        # run together (production p50 was ~1.8 s when they ran one by one).
        league_reader = getattr(self.repo, "league_general", None)
        (season, trainer_rows, players, observed, snapshot_rows, league, points, days,
         matches, divisions, memberships, locks, balance) = concurrently(
            lambda: self.season(sid),
            self.trainers,
            lambda: self.rows("public_season_players", "id,trainer_id,status", season_id=sid),
            lambda: self.repo.observed_progress(sid),
            lambda: self.rows(
                "public_matchday_snapshots",
                "matchday_id,revision,closed_at,snapshot",
                season_id=sid,
            ),
            # The existing aggregate RPC carries the current matchday's provisional
            # scoring. Historical rows still come only from their frozen snapshots.
            lambda: league_reader(sid) if callable(league_reader) else None,
            lambda: self.rows(
                "public_sanctioned_points",
                "season_player_id,earned_points::text,points_reduction::text,dead_points_penalty::text,sanctioned_points::text,source_matchday_id",
                season_id=sid,
            ),
            lambda: self.rows("public_matchdays", "id,number,status", season_id=sid),
            lambda: self.rows(
                "public_matches",
                "id,matchday_id,division_id,player_a_id,player_b_id,winner_id,status",
                season_id=sid,
            ),
            lambda: self.rows("public_divisions", "id,code,name", season_id=sid),
            lambda: self.rows(
                "public_division_memberships",
                "season_player_id,division_id,effective_from_matchday_number,effective_to_matchday_number,eligibility_ends_before_matchday_number",
                season_id=sid,
            ),
            lambda: self.rows(
                "public_team_locks",
                "trainer_id,matchday_id,locked_at,is_late,timing_status,public_team_snapshot",
                season_id=sid,
            ),
            lambda: self.balance(sid, tid),
        )
        trainers = {str(t.id): t.display_name for t in trainer_rows}
        if (not isinstance(observed, list) or len(observed) > 500
            or len(observed) != len(players)
            or len({r["id"] for r in observed}) != len(observed)
            or {(r["id"], r["trainer_id"]) for r in observed}
                != {(p["id"], p["trainer_id"]) for p in players}):
            raise PersistenceError("Invalid observed roster")
        progress = {r["id"]: progress_read(r) for r in observed}
        for p in players:
            fact = progress[p["id"]]
            p.update(
                display_name=trainers.get(p["trainer_id"], "Entrenador no disponible"),
                # Compatibility field keeps its primary-region meaning. Never use
                # a legacy default counter as proof of an observed zero.
                badges_count=len(fact.regions[0].earned_badges) if fact.regions else None,
                progress=fact,
            )
        snapshots = []
        for r in snapshot_rows:
            snapshot = r.pop("snapshot")
            if snapshot.get("schema_version") != 2:
                raise PersistenceError("Unsupported official snapshot")
            r["standings"] = [
                public_daily_standing(snapshot, s) for s in snapshot["standings"]
            ]
            snapshots.append(r)
        if league is not None and (not isinstance(league, dict) or str(league.get("season", {}).get("id")) != sid):
            raise PersistenceError("Invalid provisional League scope")
        return OverviewRead(
            season=season,
            players=players,
            snapshots=snapshots,
            points=points,
            days=days,
            matches=matches,
            divisions=divisions,
            memberships=memberships,
            locks=locks,
            balance=balance,
            matchday_scores=league.get("matchday_scores", []) if league else [],
        )

    def progress(self, sid, tid):
        rows = self.repo.observed_progress(sid, tid)
        if rows is None:
            raise NotFoundError("Season not found")
        if not rows:
            return ProgressRead()
        if len(rows) != 1 or rows[0]["trainer_id"] != tid:
            raise PersistenceError("Invalid progress owner")
        return progress_read(rows[0])

    def pc(self, sid, tid):
        # Inicio's «Tu equipo»: the season check and the save chain together;
        # an unknown season is still the first error.
        return concurrently(lambda: self.season(sid), lambda: self._pc(sid, tid))[1]

    def trainer_collection(self, sid, tid):
        # Two rounds instead of one query after another: the season with the
        # participant, then the counter with the save chain. Errors keep their
        # order (season, participant, counter, collection).
        season, players = concurrently(
            lambda: self.season(sid),
            lambda: self.rows("season_players", "id,status,current_save_file_id",
                              season_id=sid, trainer_id=tid),
        )
        if not players:
            raise NotFoundError("Participant not found")
        if len(players) != 1:
            raise PersistenceError("Ambiguous participant")

        def counter():
            stats = self.rows("season_player_stats", "revived_after_wipe",
                              season_player_id=players[0]["id"])
            if len(stats) > 1:
                raise PersistenceError("Ambiguous counter")
            return stats

        stats, collection = concurrently(counter, lambda: self._pc(sid, tid, public=True))
        # During preparation no competitive save may be linked yet. The current
        # participant's synced save can still supply the existing PUBLIC field
        # allowlist. Never use it as an official lock or competitive evidence.
        # A broken/foreign competitive pointer is not a reason to broaden access.
        if collection.status == "no_current_save" and not players[0].get("current_save_file_id"):
            if season["status"] in ("draft", "active") and players[0].get("status") == "active":
                collection = self._personal_collection(tid)
            else:
                collection.reason = "ineligible_personal_save"
        return TrainerCollectionRead.model_validate({
            **collection.model_dump(),
            "revived_after_wipe": stats[0].get("revived_after_wipe") if stats else None,
        })

    def _personal_collection(self, tid, *, public=True):
        from app.application.personal_saves import PersonalSaves

        # Only a currently enabled participant reaches this path. Private IVs,
        # abilities, identities, file IDs/hashes and metadata never leave it.
        enabled = self.rows("trainers", "id", id=tid, globally_enabled=True)
        if not enabled:
            return TrainerCollectionRead(status="no_current_save", pokemon=[], reason="ineligible_personal_save")
        rows = self.rows("trainer_personal_saves",
                         "trainer_id,sha256,parser_version,game,payload,uploaded_at", trainer_id=tid)
        if len(rows) > 1:
            raise PersistenceError("Ambiguous personal save")
        if not rows:
            return TrainerCollectionRead(status="no_current_save", pokemon=[], reason="no_synced_save")
        row = rows[0]
        if str(row["trainer_id"]) != tid:
            raise PersistenceError("Personal save owner mismatch")
        class SelectedSave:
            def get(self, trainer_id):
                if trainer_id != tid:
                    raise PersistenceError("Personal save scope mismatch")
                return row
        # public=False only for the owner's own Team Preview (079).
        return PersonalSaves(SelectedSave(), None).pc(tid, public=public)

    def _public_flags(self, sid, entity_ids):
        reader = getattr(self.repo, "public_pokemon_flags", None)
        if not callable(reader):
            return {}
        flags = reader(sid, sorted({str(value) for value in entity_ids if value}))
        if not isinstance(flags, dict):
            raise PersistenceError("Invalid Pokemon flags")
        allowed = {"robado", "blindado", "revivido"}
        result = {}
        for entity_id, values in flags.items():
            if not isinstance(entity_id, str) or not isinstance(values, list):
                raise PersistenceError("Invalid Pokemon flags")
            clean = []
            for value in values:
                if value in allowed and value not in clean:
                    clean.append(value)
            result[entity_id] = clean
        return result

    def _pc(self, sid, tid, *, public=False):
        # Caller has already validated the season in this request.
        players = self.rows(
            "season_players",
            "current_save_file_id,dead_box_number",
            season_id=sid,
            trainer_id=tid,
        )
        if len(players) > 1:
            raise PersistenceError("Ambiguous participant")
        current = players[0]["current_save_file_id"] if players else None
        # 070: which box holds this participant's dead Pokémon (default 8).
        dead_box = players[0].get("dead_box_number") if players else None

        def result(save, status, pokemon):
            if public:
                return TrainerCollectionRead(
                    status=status, pokemon=pokemon, dead_box=dead_box, source="league" if save else None,
                    reason={"no_current_save": "no_linked_save", "not_ready": "processing",
                            "unsupported_payload": "unsupported_payload"}.get(status)
                )
            return PCRead(save=save, status=status, pokemon=pokemon, dead_box=dead_box)

        saves = (
            self.rows(
                "save_files",
                "id,parser_status,parser_version,uploaded_at,sha256",
                id=current,
                season_id=sid,
                trainer_id=tid,
                deleted_at=None,
            )
            if current
            else []
        )
        if not saves:
            return result(save=None, status="no_current_save", pokemon=[])
        save = saves[0]
        parsed = (
            self.rows(
                "parsed_saves",
                "status,schema_version,payload",
                save_file_id=current,
                parser_version=save["parser_version"],
            )
            if save["parser_status"] == "parsed"
            else []
        )
        if not parsed or parsed[0]["status"] != "parsed":
            return result(save=save, status="not_ready", pokemon=[])
        payload = parsed[0]["payload"]
        if parsed[0]["schema_version"] != 1 or not isinstance(payload, dict):
            return result(save=save, status="unsupported_payload", pokemon=[])
        for key, expected in (
            ("save_record_id", current),
            ("trainer_id", tid),
            ("source_hash", save["sha256"]),
        ):
            if key in payload and payload[key] != expected:
                raise PersistenceError("Parsed identity mismatch")
        # Accept the neutral slotted DTO only; never infer IDs from species/slots.
        if public and not all(isinstance(payload.get(key), list) for key in ("party", "boxes")):
            # A partial legacy payload is not evidence of empty boxes/dead Box 8.
            return result(save=save, status="unsupported_payload", pokemon=[])
        party, boxes = payload.get("party", []), payload.get("boxes", [])
        if any("slot_number" not in s or "pokemon" not in s for s in party):
            return result(save=save, status="unsupported_payload", pokemon=[])
        # Public labels are allowed only after the existing unambiguous identity
        # reconciliation.  A repository without this optional projection keeps
        # the historical read shape for compatibility with old adapters/tests.
        can_read_flags = callable(getattr(self.repo, "public_pokemon_flags", None))
        entities = (
            self.observed_entities(sid, tid, current)
            if not public or can_read_flags
            else {}
        )
        flags = self._public_flags(sid, entities.values())
        pokemon = [
            dict(
                location=f"Equipo · {s['slot_number']}",
                pokemon={
                    **pokemon_context(s["pokemon"], payload),
                    "status_flags": flags.get(
                        entities.get(("party", 0, s["slot_number"])), []
                    ),
                },
                **({} if public else {"pokemon_entity_id": entities.get(("party", 0, s["slot_number"]))}),
            )
            for s in party
            if s.get("pokemon")
        ]
        for box in boxes:
            for slot in box["slots"]:
                if slot.get("pokemon"):
                    pokemon.append(
                        dict(
                            location=f"Caja {box['box_number']} · {slot['slot_number']}",
                            pokemon={
                                **pokemon_context(slot["pokemon"], payload),
                                "status_flags": flags.get(
                                    entities.get(("box", box["box_number"], slot["slot_number"])), []
                                ),
                            },
                            **({} if public else {"pokemon_entity_id": entities.get(("box", box["box_number"], slot["slot_number"]))}),
                        )
                    )
        game = payload.get("game")
        if game not in {"X", "Y", "OR", "AS", "SN", "MN", "US", "UM"}:
            game = None
        ready = result(save={**save, "game": game}, status="ready", pokemon=pokemon)
        if public:
            ready.game = game
        return ready

    def shop(self, sid, tid):
        # Independent reads together; the offers need the season's matchday.
        season, game, items, balance = concurrently(
            lambda: self.season(sid),
            lambda: self.league_game(sid, tid),
            lambda: self.rows(
                "public_shop_items", "id,code,name,category,description,base_price"
            ),
            lambda: self.balance(sid, tid),
        )
        promotions = (
            self.rows(
                "public_shop_promotions",
                "id,shop_item_id,status,effective_price,stock_total,stock_used,activates_at,ends_at",
                season_id=sid,
                matchday_id=season["current_matchday_id"] if season["status"] == "active" else None,
            )
            if season["status"] in ("active", "finished", "archived")
            else []
        )
        from app.domain.shop_item_uses import describe_use

        # Reward-only catalogue entries have no shop price and can only be
        # acquired from their immutable draw proof, never the purchase UI.
        items = [item for item in items if item["base_price"] > 0]
        for item in items:
            item["use"] = describe_use(item["code"], game)
        return ShopRead(
            items=items,
            promotions=promotions,
            balance=balance,
            season_status=season["status"],
            league_game=game,
        )

    def league_identity(self, sid, tid):
        """Server-accepted identity of this participant's competitive save."""
        players = self.rows(
            "season_players", "current_save_file_id", season_id=sid, trainer_id=tid
        )
        save = players[0]["current_save_file_id"] if players else None
        if not save:
            return None
        rows = self.rows("save_files", "metadata", id=save, season_id=sid, trainer_id=tid)
        identity = (rows[0].get("metadata") or {}).get("save_identity") if rows else None
        return identity if isinstance(identity, dict) else None

    def frozen_team(self, sid, tid, team):
        """A Team Lock snapshot stored without its item table, named with the
        game of this participant's League save (one identity per season: a
        lock can only come from that save). Public and already shown in the
        League overview; nothing else is read or exposed."""
        if not isinstance(team, list) or not any(
            isinstance(mon, dict)
            and not mon.get("item_generation")
            and _SAVE_ITEM.match(str(mon.get("item") or ""))
            for mon in team
        ):
            return team
        if not hasattr(self, "_league_games"):
            reader = getattr(self.repo, "observed_progress", None)
            try:
                rows = (reader(sid) if callable(reader) else None) or []
            except PersistenceError:
                rows = []
            self._league_games = {
                str(row.get("trainer_id")): row.get("game")
                for row in rows
                if isinstance(row, dict)
            }
        return with_item_generation(
            team, game_item_generation(self._league_games.get(str(tid)))
        )

    def league_game(self, sid, tid):
        """The game of the save this trainer's season accepted (its bound
        identity), or None before one: what the Shop's compatibility uses."""
        from app.domain.shop_item_uses import GAMES

        identity = self.league_identity(sid, tid)
        game = identity.get("game") if isinstance(identity, dict) else None
        return game if game in GAMES else None

    def observed_entities(self, sid, tid, save):
        # Look up recorded reconciliations, never manufacture identity from a slot.
        observations = self.rows(
            "pokemon_observations",
            "pokemon_entity_id,source,box_number,slot_number,outcome",
            season_id=sid,
            trainer_id=tid,
            save_file_id=save,
        )
        if not observations:
            return {}
        entities = {
            r["id"]
            for r in self.rows(
                "pokemon_entities",
                "id",
                season_id=sid,
                owner_trainer_id=tid,
                identity_status="unambiguous",
            )
        }
        return {
            (o["source"], o["box_number"], o["slot_number"]): o["pokemon_entity_id"]
            for o in observations
            if o["outcome"] in ("NEW", "MATCHED") and o["pokemon_entity_id"] in entities
        }

    def inventory(self, sid, tid):
        purchase_columns = "id,shop_item_id,status,total_price,purchased_at,acquisition_type,season_id,metadata"
        # Three rounds of parallel reads instead of ~15 one-by-one round trips.
        # Round 1 depends only on the request.
        season, pc, shield_targets, purchases, historical_virtual = concurrently(
            lambda: self.season(sid),
            lambda: self._pc(sid, tid),
            lambda: set(self.repo.shield_targets(sid, tid)),
            lambda: self.rows("purchases", purchase_columns, season_id=sid, trainer_id=tid),
            # The owner's explicit virtual-consumable rule also covers an old paid
            # purchase in a stopped season. Draw-proven virtual gifts use the same
            # three effects; original season/ledger/proof remain intact. No other
            # historical inventory crosses this boundary.
            lambda: self.rows("purchases", purchase_columns, trainer_id=tid, status="pending"),
        )
        day = season["current_matchday_id"]
        # Round 2: the current day's frozen teams and the catalogue, each only
        # when it was read before (no lock without a current day, no catalogue
        # without purchases).
        locks, catalog_rows = concurrently(
            (lambda: self.rows(
                "team_locks",
                "trainer_id,save_file_id,public_team_snapshot",
                season_id=sid,
                matchday_id=day,
            )) if day else (lambda: None),
            (lambda: self.rows("shop_items", "id,code,name"))
            if purchases or historical_virtual else (lambda: None),
        )
        catalog = {i["id"]: i for i in catalog_rows} if catalog_rows is not None else {}
        known = {p["id"] for p in purchases}
        from app.domain.roulette import is_roulette_gift_purchase

        purchases.extend(p for p in historical_virtual if p["id"] not in known
            and p.get("status") == "pending"
            and (p.get("acquisition_type") == "paid" or is_roulette_gift_purchase(p))
            and catalog.get(p["shop_item_id"], {}).get("code") in
                ("menta_naturaleza", "chapa_plateada", "chapa_dorada"))
        codes = [catalog[p["shop_item_id"]]["code"] for p in purchases]
        rival_locks = [lock for lock in locks or [] if lock["trainer_id"] != tid]
        # Round 3: everything that needed the locks, the purchases or the catalogue.
        entities, use_rows, game, training_rows, delivery_rows, correction_rows = concurrently(
            (lambda: self.repo.observed_entities_for_locks(sid, rival_locks)) if day else (lambda: {}),
            (lambda: self.rows(
                'item_use_authorizations', 'purchase_id,status,expires_at',
                season_id=sid, trainer_id=tid, superseded_at=None,
            )) if any(code in ('revivir_pokemon', 'robar_pokemon') for code in codes) else (lambda: None),
            (lambda: self.league_game(sid, tid)) if purchases else (lambda: None),
            (lambda: self.rows("training_operations", "purchase_id,status", trainer_id=tid))
            if any(code in ("menta_naturaleza", "chapa_plateada", "chapa_dorada") for code in codes)
            else (lambda: None),
            (lambda: self.rows(
                "item_deliveries",
                "purchase_id,kind,item_code,game,status,finished_at",
                season_id=sid,
                trainer_id=tid,
            )) if purchases else (lambda: None),
            (lambda: self.rows(
                "item_delivery_corrections", "purchase_id,to_item,cloud_applied_at,completed_at",
                season_id=sid, trainer_id=tid,
            )) if purchases else (lambda: None),
        )
        targets = [
            dict(
                pokemon_entity_id=s.pokemon_entity_id,
                trainer_id=tid,
                location=s.location,
                visibility="own",
                can_shield=str(s.pokemon_entity_id) in shield_targets,
                pokemon=s.pokemon.model_dump(),
            )
            for s in pc.pokemon
            if s.pokemon_entity_id
        ]
        # Rivals: only the already-public frozen team. Never read a rival parsed save,
        # box contents, private snapshot, raw evidence, flags or candidate keys.
        if day:
            for lock in locks:
                if lock["trainer_id"] == tid:
                    continue
                for index, pokemon in enumerate(lock["public_team_snapshot"], 1):
                    entity = entities.get((lock["trainer_id"], "party", 0, index))
                    if entity:
                        targets.append(
                            dict(
                                pokemon_entity_id=entity,
                                trainer_id=lock["trainer_id"],
                                location=f"Equipo fijado · {index}",
                                visibility="public_team_lock",
                                pokemon=pokemon,
                            )
                        )
        from app.domain.item_use_status import physical_state
        from app.domain.shop_item_uses import BAG_ITEMS, describe_use

        uses = {a['purchase_id']: a for a in use_rows} if use_rows is not None else {}
        training = {
            t["purchase_id"]: t["status"]
            for t in training_rows
            if t["status"] in ("RESERVED", "APPLIED")
        } if training_rows is not None else {}
        deliveries = {
            d["purchase_id"]: d for d in delivery_rows if d["status"] != "RELEASED"
        } if delivery_rows is not None else {}
        corrections = {
            c["purchase_id"]: c for c in correction_rows
            if c.get("cloud_applied_at") or c.get("completed_at")
        } if correction_rows is not None else {}
        for purchase in purchases:
            # Only the derived flag leaves the server; the draw link stays private.
            purchase["roulette_prize"] = is_roulette_gift_purchase(purchase)
            purchase.pop("metadata", None)
            purchase["purchase_season_id"] = purchase.get("season_id")
            purchase["training_status"] = training.get(purchase["id"])
            item = catalog[purchase["shop_item_id"]]
            purchase.update(item_name=item["name"], item_code=item["code"])
            purchase['physical_state'] = physical_state(
                item['code'], uses.get(purchase['id']), used=purchase['status'] == 'used'
            )
            purchase["use"] = describe_use(item["code"], game)
            delivery = deliveries.get(purchase["id"])
            if delivery:
                correction = corrections.get(purchase["id"])
                if correction:
                    delivery = dict(delivery, item_code=correction["to_item"])
                purchase["delivery"] = {
                    **{k: delivery[k] for k in ("status", "kind", "item_code", "game", "finished_at")},
                    "item_name": BAG_ITEMS.get(delivery["item_code"], (None, None))[1],
                }
        from app.domain.unlimited_items import UNLIMITED_ITEMS

        return InventoryRead(
            purchases=purchases,
            targets=targets,
            unlimited_items=[dict(item) for item in UNLIMITED_ITEMS],
            league_game=game,
        )

    def hall(self, offset=0):
        columns = "id,season_id,competition_type,champion_trainer_id,finalist_trainer_id,finalized_at,cup_id,cup_certificate_id,champion_side_id,finalist_side_id,cup_sides,cup_checksum"
        rows = self.repo.rows("public_hall_of_fame", columns, offset=offset, limit=51)
        return HallPage(
            items=rows[:50], next_offset=offset + 50 if len(rows) > 50 else None
        )
