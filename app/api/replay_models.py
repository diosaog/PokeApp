from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.battle_replay import MAX_HTML_BYTES


class ReplayUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(min_length=1, max_length=200)
    html: str = Field(min_length=1, max_length=MAX_HTML_BYTES, repr=False)


class ReplayReplace(ReplayUpload):
    expected_revision: int = Field(ge=0, le=2147483646, strict=True)


class ReplayPreview(BaseModel):
    player_a: str
    player_b: str
    winner: str | None
    turns: int


class ReplayRead(BaseModel):
    id: UUID
    match_id: UUID
    filename: str
    player_a: str
    player_b: str
    winner: str | None
    uploaded_at: datetime
    revision: int
    watch_url: str
    can_edit: bool


class ReplayPage(BaseModel):
    season_id: UUID
    items: list[ReplayRead]
