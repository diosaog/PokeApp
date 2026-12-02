"""Browser read projections. No raw metadata, storage paths or identity evidence."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, PlainSerializer, field_validator, model_validator
from app.api.cup_models import CupSide
from app.api.progress_models import ProgressRead

ExactDecimalText = Annotated[
    Decimal, Field(allow_inf_nan=False),
    PlainSerializer(lambda value: format(value, "f"), return_type=str, when_used="json"),
]


class SeasonRead(BaseModel):
    id: UUID
    name: str
    status: str
    current_matchday_id: UUID | None = None
    initial_assignment_rule: Literal["observed_deaths_v1"] | None = None


class SeasonPage(BaseModel):
    items: list[SeasonRead]
    next_offset: int | None


class TrainerRead(BaseModel):
    id: UUID
    display_name: str


class PlayerRead(BaseModel):
    id: UUID
    trainer_id: UUID
    status: str
    display_name: str
    badges_count: int | None = None
    progress: ProgressRead = Field(default_factory=ProgressRead)


class DayRead(BaseModel):
    id: UUID
    number: int
    status: str


class MatchRead(BaseModel):
    id: UUID
    matchday_id: UUID
    division_id: UUID
    player_a_id: UUID
    player_b_id: UUID
    winner_id: UUID | None
    status: str


class MoveRead(BaseModel):
    name: str
    pp: int | None = None


class PokemonRead(BaseModel):
    species: str
    form: int | None = Field(default=None, ge=0, le=255)
    item_generation: Literal[3, 4, 5, 6, 7] | None = None
    nickname: str = ""
    level: int | None = None
    types: list[str] = Field(default_factory=list)
    item: str = ""
    moves: list[MoveRead] = Field(default_factory=list)
    is_shiny: bool = False
    # Observed in the same save, never guessed from a nickname. Older
    # projections did not retain this fact and therefore remain unknown.
    is_egg: bool | None = None
    # Public competitive state.  These are labels only; mutation rules remain
    # server-side and private save metadata is never exposed.
    status_flags: list[Literal["robado", "blindado", "revivido"]] = Field(
        default_factory=list, max_length=3
    )

    @model_validator(mode="after")
    def conceal_unhatched_pokemon(self):
        # This is the browser projection only. Canonical parsed saves and
        # identity evidence retain the real species for native verification.
        if self.is_egg is True:
            self.species = "Huevo"
            self.nickname = "Huevo"
            self.form = None
            self.level = None
            self.types = []
            self.item = ""
            self.moves = []
            self.is_shiny = False
        return self


class StatsRead(BaseModel):
    hp: int
    atk: int
    defense: int
    spa: int
    spd: int
    spe: int


class PrivatePokemonRead(PokemonRead):
    ability: str = ""
    nature: str = ""
    ivs: StatsRead | None = None
    evs: StatsRead | None = None
    # From the same parsed save; absent (None) in older projections.
    gender: Literal["M", "F", "N"] | None = None

    @model_validator(mode="after")
    def conceal_unhatched_details(self):
        if self.is_egg is True:
            self.ability = ""
            self.nature = ""
            self.ivs = None
            self.evs = None
            self.gender = None
        return self

    @field_validator("gender", mode="before")
    @classmethod
    def known_gender(cls, value):
        # Team Lock snapshots stored before 078 carry the DTO default "".
        return value if value in ("M", "F", "N") else None


class LockRead(BaseModel):
    trainer_id: UUID
    matchday_id: UUID
    locked_at: datetime
    is_late: bool
    timing_status: Literal["on_time", "late", "unknown"] = "unknown"
    public_team_snapshot: list[PokemonRead]


class DivisionRead(BaseModel):
    id: UUID
    code: str
    name: str


class MembershipRead(BaseModel):
    season_player_id: UUID
    division_id: UUID
    effective_from_matchday_number: int
    effective_to_matchday_number: int | None
    eligibility_ends_before_matchday_number: int | None


class StandingRead(BaseModel):
    # V2 snapshot 'trainer_id' is a season-player ID, never a trainer ID.
    season_player_id: UUID
    division: str
    position: int
    division_position: int
    points_awarded: int
    score: Decimal
    position_end: int | None = Field(default=None, ge=1)
    tie_status: Literal["unique", "externally_resolved", "unresolved_neutral"] | None = None
    actual_segment_deaths: int | None = Field(default=None, ge=0)
    wins: int | None = Field(default=None, ge=0)
    losses: int | None = Field(default=None, ge=0)
    point_penalties: Decimal | None = Field(default=None, allow_inf_nan=False)
    net_points: Decimal | None = Field(default=None, allow_inf_nan=False)
    placement_rewards: list[str] | None = None
    # 086: automatic criterion among equal wins (direct match or stretch deaths).
    tiebreak: Literal["head_to_head", "segment_deaths"] | None = None


class SnapshotRead(BaseModel):
    matchday_id: UUID
    revision: int
    closed_at: datetime
    standings: list[StandingRead]


class PointsRead(BaseModel):
    season_player_id: UUID
    earned_points: Decimal
    points_reduction: Decimal
    dead_points_penalty: Decimal
    sanctioned_points: Decimal
    source_matchday_id: UUID


class ProvisionalStandingRead(StandingRead):
    # Unknown or contested placements remain null; closed StandingRead keeps
    # its stricter historical contract.
    position: int | None = Field(default=None, ge=1)
    division_position: int | None = Field(default=None, ge=1)
    score: Decimal | None = Field(default=None, allow_inf_nan=False)


class MatchdayScoreRead(BaseModel):
    matchday_id: UUID
    standings: list[ProvisionalStandingRead]
    provisional: bool = True


class OverviewRead(BaseModel):
    season: SeasonRead
    players: list[PlayerRead]
    days: list[DayRead]
    matches: list[MatchRead]
    divisions: list[DivisionRead]
    memberships: list[MembershipRead]
    snapshots: list[SnapshotRead]
    points: list[PointsRead]
    locks: list[LockRead]
    balance: str | None = Field(pattern=r"^-?(0|[1-9][0-9]*)$")
    matchday_scores: list[MatchdayScoreRead] = Field(default_factory=list)


class LeagueStandingRead(BaseModel):
    season_player_id: UUID
    trainer_id: UUID
    display_name: str
    status: str
    total_points: ExactDecimalText | None
    points_source_matchday_id: UUID | None
    coin_balance: str = Field(pattern=r"^-?(0|[1-9][0-9]*)$")
    dead_count: int | None = Field(ge=0, le=30)
    dead_count_source: Literal["observed_current_save", "observed_personal_save", "unknown"]
    dead_count_observed_at: datetime | None
    # 070: total_points is the one total shown. In an active season it already
    # includes the current deaths and sanctions (the cumulative figures the
    # next closing records); official_points is the last closing's figure.
    official_points: Decimal | None = Field(default=None, allow_inf_nan=False)
    # The participant's dead box (default 8), set by an administrator.
    dead_box_number: int | None = Field(default=None, ge=1, le=32)
    normal_wins: int | None = Field(default=None, ge=0)
    total_penalties: Decimal | None = Field(default=None, allow_inf_nan=False)
    historical_deaths: int | None = Field(default=None, ge=0)
    historical_deaths_status: Literal["known", "unknown", "incomplete"] | None = None
    historical_deaths_source: str | None = None
    points_provisional: bool | None = None
    # Presence of this participant's League save, independent of personal previews.
    league_save_status: Literal["linked", "unlinked", "unavailable"] = "unavailable"
    # Owner 2026-11-18: already a victim in the current robbery round (the same
    # rotation the robbery board applies). None when it could not be read.
    robbed_this_round: bool | None = None


class LeagueGeneralRead(BaseModel):
    season: SeasonRead
    days: list[DayRead]
    # Server ordering is presentation only; no sporting rank or inferred title.
    rows: list[LeagueStandingRead] = Field(max_length=500)
    # The current robbery round (085 rotation); None when it could not be read.
    robbery_round: int | None = Field(default=None, ge=1)


class SaveRead(BaseModel):
    id: UUID
    parser_status: str
    parser_version: str
    uploaded_at: datetime
    game: str | None = None


class SlotRead(BaseModel):
    location: str
    pokemon_entity_id: UUID | None = None
    pokemon: PrivatePokemonRead


class PCRead(BaseModel):
    save: SaveRead | None
    status: Literal["no_current_save", "not_ready", "ready", "unsupported_payload"]
    pokemon: list[SlotRead]
    # The season participant's dead box; None outside a season (personal record).
    dead_box: int | None = Field(default=None, ge=1, le=32)


class PublicSlotRead(BaseModel):
    location: str
    pokemon: PokemonRead


class TrainerCollectionRead(BaseModel):
    """Live save facts, separate from official Team Locks; no identities or raw data."""

    status: Literal["no_current_save", "not_ready", "ready", "unsupported_payload"]
    pokemon: list[PublicSlotRead]
    game: str | None = None
    source: Literal["league", "personal"] | None = None
    reason: Literal["no_linked_save", "no_synced_save", "processing", "unsupported_payload", "ineligible_personal_save"] | None = None
    revived_after_wipe: int | None = Field(default=None, ge=0, strict=True)
    dead_box: int | None = Field(default=None, ge=1, le=32)


GameCode = Literal["X", "Y", "OR", "AS", "SN", "MN", "US", "UM"]


class ItemUseOption(BaseModel):
    code: str
    name: str
    item_id: int
    games: list[GameCode]


class ItemUseRead(BaseModel):
    """How a Shop item is used (072, app/domain/shop_item_uses.py): `bag` and
    `choice` reach the bag through the Launcher; `compatible` is for the
    trainer's league game (null while no save is accepted yet)."""

    mode: Literal["pokemon", "bag", "choice", "permission", "training", "unavailable", "unknown"]
    training_effect: Literal["nature", "iv", "ivs"] | None = None
    games: list[GameCode]
    compatible: bool | None = None
    reason: Literal["ITEM_NOT_USABLE", "ITEM_INCOMPATIBLE_WITH_GAME"] | None = None
    options: list[ItemUseOption] = Field(default_factory=list)


class ItemRead(BaseModel):
    id: UUID
    code: str
    name: str
    category: str
    description: str
    base_price: int
    use: ItemUseRead | None = None


class PromotionRead(BaseModel):
    id: UUID
    shop_item_id: UUID
    status: str
    effective_price: int
    stock_total: int | None
    stock_used: int
    activates_at: datetime | None = None
    ends_at: datetime | None = None


class ShopRead(BaseModel):
    items: list[ItemRead]
    promotions: list[PromotionRead]
    balance: str | None = Field(pattern=r"^-?(0|[1-9][0-9]*)$")
    season_status: str
    # The game of the save this trainer's league uses (null before one).
    league_game: GameCode | None = None


class DeliveryRead(BaseModel):
    """The single use of an in-game object: in the trainer's Launcher
    (RESERVED), in the bag (DELIVERED) or recorded (USED)."""

    status: Literal["RESERVED", "DELIVERED", "USED"]
    kind: Literal["bag", "permission"]
    item_code: str | None = None
    item_name: str | None = None
    game: GameCode | None = None
    finished_at: datetime | None = None


class PurchaseRead(BaseModel):
    id: UUID
    shop_item_id: UUID
    status: str
    total_price: int
    purchased_at: datetime
    item_name: str
    item_code: str
    purchase_season_id: UUID | None = None
    training_status: Literal["RESERVED", "APPLIED"] | None = None
    acquisition_type: Literal["paid", "reward"] = "paid"
    # A prize won at the roulette (a draw-proven reward purchase).
    roulette_prize: bool | None = None
    physical_state: str | None = None
    use: ItemUseRead | None = None
    delivery: DeliveryRead | None = None


class TargetRead(BaseModel):
    pokemon_entity_id: UUID
    trainer_id: UUID
    location: str
    visibility: Literal["own", "public_team_lock", "rival_save"]
    can_shield: bool = False
    pokemon: PokemonRead


class UnlimitedItemRead(BaseModel):
    # Virtual permanent item: availability is unlimited, never a stored quantity.
    code: Literal["rare_candy", "heart_scale"]
    item_id: int
    name: str
    label: str
    description: str
    availability: Literal["unlimited"] = "unlimited"


class InventoryRead(BaseModel):
    purchases: list[PurchaseRead]
    targets: list[TargetRead]
    unlimited_items: list[UnlimitedItemRead] = Field(default_factory=list)
    # Revive and robbery are applied to the save through the Launcher (Phase 23
    # onwards). Older APIs omit the field and the web keeps their direct
    # redemption, so a web release never removes a flow its API still serves.
    physical_items: Literal[True] = True
    league_game: GameCode | None = None


class HallRead(BaseModel):
    id: UUID
    season_id: UUID
    competition_type: str
    champion_trainer_id: UUID | None
    finalist_trainer_id: UUID | None
    finalized_at: datetime
    cup_id: UUID | None
    cup_certificate_id: UUID | None
    champion_side_id: UUID | None
    finalist_side_id: UUID | None
    cup_sides: list[CupSide] | None
    cup_checksum: str | None


class HallPage(BaseModel):
    items: list[HallRead]
    next_offset: int | None
