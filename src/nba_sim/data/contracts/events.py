from pydantic import Field

from nba_sim.data.contracts.base import CanonicalModel
from nba_sim.data.contracts.enums import EventType, ShotOutcome


class EventParticipant(CanonicalModel):
    """A player participating in a play-by-play event."""

    player_id: str = Field(min_length=1)

    role: str = Field(min_length=1)

    team_id: str | None = None


class PlayByPlayEvent(CanonicalModel):
    """
    Canonical representation of an NBA play-by-play action.

    event_sequence corresponds to the source action_id.
    source_action_number is preserved but is not a unique key.
    """

    game_id: str = Field(min_length=1)

    source: str = Field(min_length=1)

    event_sequence: int = Field(ge=0)

    source_action_number: int | None = Field(
        default=None,
        ge=0,
    )

    period: int = Field(ge=1)

    elapsed_game_ms: int | None = Field(
        default=None,
        ge=0,
    )

    period_clock_remaining_ms: int | None = Field(
        default=None,
        ge=0,
    )

    event_type: EventType

    source_action_type: str | None = None
    source_sub_type: str | None = None

    team_id: str | None = None

    # person_id can be a player, coach, or another source identifier.
    # It must not automatically be interpreted as a player ID.
    actor_id: str | None = None

    participants: tuple[EventParticipant, ...] = ()

    description: str | None = None

    shot_outcome: ShotOutcome | None = None
    source_shot_result: str | None = None

    is_field_goal: bool | None = None

    shot_value: int | None = Field(default=None, ge=0)
    shot_distance: int | None = Field(default=None, ge=0)

    shot_x_tenths_ft: int | None = None
    shot_y_tenths_ft: int | None = None

    points_scored: int = Field(default=0, ge=0)

    home_score: int | None = Field(default=None, ge=0)
    away_score: int | None = Field(default=None, ge=0)

    matches_box_score: bool | None = None
