from pydantic import Field, model_validator

from nba_sim.data.contracts.base import CanonicalModel


class LineupStint(CanonicalModel):
    """
    Derived interval during which the same five players
    from each team are on the court.
    """

    game_id: str = Field(min_length=1)

    stint_sequence: int = Field(ge=1)

    start_elapsed_game_ms: int = Field(ge=0)
    end_elapsed_game_ms: int = Field(ge=0)

    home_team_id: str = Field(min_length=1)
    away_team_id: str = Field(min_length=1)

    home_player_ids: tuple[str, ...] = Field(
        min_length=5,
        max_length=5,
    )

    away_player_ids: tuple[str, ...] = Field(
        min_length=5,
        max_length=5,
    )

    @model_validator(mode="after")
    def validate_lineup(self):
        if self.home_team_id == self.away_team_id:
            raise ValueError("Home and away teams must differ.")

        if self.end_elapsed_game_ms <= self.start_elapsed_game_ms:
            raise ValueError("Lineup stint must have positive duration.")

        if len(set(self.home_player_ids)) != 5:
            raise ValueError("Home lineup requires five unique players.")

        if len(set(self.away_player_ids)) != 5:
            raise ValueError("Away lineup requires five unique players.")

        if set(self.home_player_ids) & set(self.away_player_ids):
            raise ValueError("A player cannot be on both teams.")

        return self
