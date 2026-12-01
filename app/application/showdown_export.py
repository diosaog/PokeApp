"""«Generar Poképaste»: the owner's current party as Pokémon Showdown text.

Built on request only, from the very PCRead projection the trainer profile's
«Equipo» card displays (personal or League save, already scoped to the
authenticated owner). Never a Team Lock snapshot, never a write: the save,
its EVs and every stored projection stay exactly as they are.
"""

from __future__ import annotations

import re

from app.api.read_models import PCRead
from app.api.showdown_models import ShowdownExportRead, ShowdownWarningRead
from app.application.pokemon_read_context import GAME_GENERATIONS
from app.domain.league_levels import matchday_level_cap
from app.domain.showdown import export_team
from app.repositories.errors import NotFoundError, PersistenceError

_PARTY = re.compile(r"^Equipo · ([1-6])$")


class ShowdownUnavailable(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def league_party_export(repository, season_id: str, trainer_id: str) -> ShowdownExportRead:
    """Use the server's current matchday, never a browser-selected day or badges.

    A missing/finished League context retains the party's actual levels. The
    lookup and export are read-only; neither a save nor a Team Lock is rewritten.
    """
    from app.application.frontend_reads import FrontendReads

    reader = FrontendReads(repository)
    season = reader.season(season_id)
    pc = reader.pc(season_id, trainer_id)
    return party_export(pc, matchday_number=_current_matchday_number(reader, season, season_id))


def personal_league_matchday(repository, season_id: str, trainer_id: str, game: str | None) -> int | None:
    """The selected League's cap context for a newer personal party.

    The party source stays personal. A League context is accepted only for its
    own active participant and the same game the League has already bound.
    Merely supplying a season UUID cannot choose a level, a party or an actor.
    """
    from app.application.frontend_reads import FrontendReads

    if game not in {"X", "Y"}:
        return None
    reader = FrontendReads(repository)
    try:
        season = reader.season(season_id)
    except NotFoundError:
        return None
    if season["status"] != "active":
        return None
    participants = reader.rows(
        "public_season_players", "id,trainer_id,status",
        season_id=season_id, trainer_id=trainer_id,
    )
    if len(participants) > 1:
        raise PersistenceError("Ambiguous League participant")
    if not participants:
        return None
    participant = participants[0]
    if str(participant["trainer_id"]) != trainer_id:
        raise PersistenceError("Invalid League participant scope")
    if participant["status"] != "active" or reader.league_game(season_id, trainer_id) != game:
        return None
    return _current_matchday_number(reader, season, season_id)


def _current_matchday_number(reader, season: dict, season_id: str) -> int | None:
    """A shared, read-only lookup of the authoritative current day."""
    number = None
    current_day = season.get("current_matchday_id")
    if season["status"] == "active" and current_day:
        days = reader.rows(
            "public_matchdays", "id,number,status",
            season_id=season_id, id=current_day,
        )
        if len(days) > 1:
            raise PersistenceError("Ambiguous current matchday")
        if days:
            day = days[0]
            if (str(day["id"]) != str(current_day)
                or type(day["number"]) is not int or day["number"] < 1):
                raise PersistenceError("Invalid current matchday")
            if day["status"] in {"scheduled", "open", "closed"}:
                number = day["number"]
    return number


def party_export(pc: PCRead, *, matchday_number: int | None = None) -> ShowdownExportRead:
    if pc.status != "ready" or pc.save is None:
        raise ShowdownUnavailable("SHOWDOWN_SAVE_NOT_READY")
    party = sorted(
        (
            (int(match.group(1)), slot.pokemon)
            for slot in pc.pokemon
            if (match := _PARTY.match(slot.location))
        ),
        key=lambda pair: pair[0],
    )
    if not party:
        raise ShowdownUnavailable("SHOWDOWN_TEAM_EMPTY")
    generation = GAME_GENERATIONS.get(pc.save.game or "", 6)
    level_cap = matchday_level_cap(pc.save.game, matchday_number)
    # Work on new dictionaries only. A capped export normalizes every slot,
    # including Pokémon below the cap or without an observed level.
    team = [pokemon.model_dump(mode="json") for _, pokemon in party]
    if level_cap is not None:
        team = [{**pokemon, "level": level_cap} for pokemon in team]
    result = export_team(
        team,
        generation=generation,
        projection="private",
    )
    if not result.count:
        raise ShowdownUnavailable("SHOWDOWN_TEAM_EMPTY")
    # Warning slots refer to the exported order, i.e. the party order.
    slots = [number for number, _ in party]
    return ShowdownExportRead(
        save_id=pc.save.id,
        uploaded_at=pc.save.uploaded_at,
        game=pc.save.game,
        text=result.text,
        count=result.count,
        matchday_number=matchday_number if level_cap is not None else None,
        level_cap=level_cap,
        warnings=[
            ShowdownWarningRead(
                code=w.code, slot=slots[w.slot - 1], detail=w.detail[:200]
            )
            for w in result.warnings
        ],
    )
