from pydantic import Field, model_validator

from nba_sim.data.contracts.base import CanonicalModel


class PlayerRotationStint(CanonicalModel):
    """
    One player's continuous interval on the court.

    Source in_time and out_time are converted into
    cumulative game-clock milliseconds.
    """

    game_id: str = Field(min_length=1)

    source: str = Field(min_length=1)

    team_id: str = Field(min_length=1)
    player_id: str = Field(min_length=1)

    start_period: int = Field(ge=1)

    in_game_elapsed_ms: int = Field(ge=0)
    out_game_elapsed_ms: int = Field(ge=0)

    points_scored: int = Field(ge=0)

    plus_minus: int

    matches_box_score: bool

    @model_validator(mode="after")
    def validate_interval(self):
        if self.out_game_elapsed_ms < self.in_game_elapsed_ms:
            raise ValueError("Stint end time cannot precede start time.")

        return self
