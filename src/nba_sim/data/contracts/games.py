from datetime import UTC, date, datetime

from pydantic import Field, model_validator

from nba_sim.data.contracts.base import CanonicalModel
from nba_sim.data.contracts.enums import GameStatus, SeasonType


class GameRecord(CanonicalModel):
    """
    Canonical representation of an NBA game.
    """

    game_id: str = Field(min_length=1)

    source: str = Field(min_length=1)
    source_game_id: str = Field(min_length=1)

    season_id: str = Field(min_length=1)
    season_type: SeasonType

    game_date: date
    tipoff_datetime_utc: datetime | None = None

    home_team_id: str = Field(min_length=1)
    away_team_id: str = Field(min_length=1)

    status: GameStatus = GameStatus.UNKNOWN

    home_score: int | None = Field(default=None, ge=0)
    away_score: int | None = Field(default=None, ge=0)

    is_neutral_site: bool = False

    source_updated_at_utc: datetime | None = None

    @model_validator(mode="after")
    def validate_teams_and_scores(self):
        if self.home_team_id == self.away_team_id:
            raise ValueError("Home and away teams must be different.")

        if self.status == GameStatus.FINAL:
            if self.home_score is None or self.away_score is None:
                raise ValueError("Final games must have both final scores.")

        return self

    @model_validator(mode="after")
    def normalize_timestamps(self):
        timestamp_fields = (
            "tipoff_datetime_utc",
            "source_updated_at_utc",
        )

        for field_name in timestamp_fields:
            value = getattr(self, field_name)

            if value is None:
                continue

            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{field_name} must be timezone-aware.")

            object.__setattr__(
                self,
                field_name,
                value.astimezone(UTC),
            )

        return self
