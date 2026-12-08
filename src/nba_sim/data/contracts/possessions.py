from pydantic import Field, model_validator

from nba_sim.data.contracts.base import CanonicalModel
from nba_sim.data.contracts.enums import PossessionOutcome


class PossessionRecord(CanonicalModel):
    """
    Canonical representation of an offensive possession.
    """

    game_id: str = Field(min_length=1)

    possession_sequence: int = Field(ge=1)

    offense_team_id: str = Field(min_length=1)
    defense_team_id: str = Field(min_length=1)

    start_period: int = Field(ge=1)
    end_period: int = Field(ge=1)

    start_event_sequence: int = Field(ge=0)
    end_event_sequence: int = Field(ge=0)

    start_clock_remaining_ms: int | None = Field(
        default=None,
        ge=0,
    )

    end_clock_remaining_ms: int | None = Field(
        default=None,
        ge=0,
    )

    points_scored: int = Field(ge=0)

    outcome: PossessionOutcome

    is_second_chance: bool = False
    is_transition: bool | None = None

    @model_validator(mode="after")
    def validate_possession(self):
        if self.offense_team_id == self.defense_team_id:
            raise ValueError("Offense and defense teams must be different.")

        if self.end_event_sequence < self.start_event_sequence:
            raise ValueError("Possession end event cannot precede start event.")

        if self.end_period < self.start_period:
            raise ValueError("Possession end period cannot precede start period.")

        if (
            self.start_period == self.end_period
            and self.start_clock_remaining_ms is not None
            and self.end_clock_remaining_ms is not None
            and self.end_clock_remaining_ms > self.start_clock_remaining_ms
        ):
            raise ValueError("Game clock must count down within a period.")

        return self
