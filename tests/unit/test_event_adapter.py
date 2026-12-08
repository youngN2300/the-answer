import polars as pl
import pytest

from nba_sim.data.contracts.enums import (
    EventType,
    ShotOutcome,
)
from nba_sim.data.normalization.event_adapter import (
    adapt_event_frame,
    adapt_event_row,
)


def sample_row(**overrides):
    row = {
        "game_id": "0022300061",
        "action_id": 10,
        "action_number": 8,
        "period": 1,
        "time": 120.0,
        "team_id": "1610612743",
        "person_id": "PLAYER_1",
        "action_type": "Made Shot",
        "sub_type": "Jump Shot",
        "description": "Made 3PT Jump Shot",
        "shot_result": "Made",
        "is_field_goal": True,
        "shot_value": 3,
        "shot_distance": 25,
        "x": 100,
        "y": 150,
        "pts": 3,
        "home_score": 3,
        "away_score": 0,
        "matches_box_score": True,
    }

    row.update(overrides)

    return row


def test_made_shot_is_normalized():
    event = adapt_event_row(
        sample_row(),
        source="billmill_nba_catalog",
    )

    assert event.event_type == EventType.SHOT_MADE
    assert event.shot_outcome == ShotOutcome.MADE
    assert event.points_scored == 3


def test_elapsed_clock_is_converted():
    event = adapt_event_row(
        sample_row(time=120.0),
        source="billmill_nba_catalog",
    )

    assert event.elapsed_game_ms == 120_000
    assert event.period_clock_remaining_ms == 600_000


def test_action_number_is_preserved():
    event = adapt_event_row(
        sample_row(action_number=8),
        source="billmill_nba_catalog",
    )

    assert event.event_sequence == 10
    assert event.source_action_number == 8


def test_shot_coordinates_are_preserved():
    event = adapt_event_row(
        sample_row(x=100, y=150),
        source="billmill_nba_catalog",
    )

    assert event.shot_x_tenths_ft == 100
    assert event.shot_y_tenths_ft == 150


def test_steal_without_action_type():
    event = adapt_event_row(
        sample_row(
            action_type=None,
            sub_type=None,
            description="Player STEAL by defensive player",
            person_id="PLAYER_2",
            pts=0,
        ),
        source="billmill_nba_catalog",
    )

    assert event.event_type == EventType.STEAL
    assert event.actor_id == "PLAYER_2"


def test_null_game_clock_is_preserved():
    event = adapt_event_row(
        sample_row(time=None),
        source="billmill_nba_catalog",
    )

    assert event.elapsed_game_ms is None
    assert event.period_clock_remaining_ms is None


def test_unknown_source_event_is_preserved():
    event = adapt_event_row(
        sample_row(
            action_type=None,
            sub_type="Unknown",
            description="Unrecognized event",
            pts=0,
        ),
        source="billmill_nba_catalog",
    )

    assert event.event_type == EventType.OTHER
    assert event.source_sub_type == "Unknown"


def test_action_number_can_repeat():
    first = sample_row(action_id=10, action_number=8)
    second = sample_row(action_id=11, action_number=8)

    events = adapt_event_frame(
        pl.DataFrame([first, second]),
        source="billmill_nba_catalog",
    )

    assert len(events) == 2
    assert events[0].source_action_number == 8
    assert events[1].source_action_number == 8


def test_frame_rejects_duplicate_action_ids():
    first = sample_row(action_id=10)
    second = sample_row(action_id=10)

    with pytest.raises(ValueError, match="Duplicate action_id"):
        adapt_event_frame(
            pl.DataFrame([first, second]),
            source="billmill_nba_catalog",
        )


def test_frame_rejects_multiple_games():
    first = sample_row(game_id="GAME_A")
    second = sample_row(game_id="GAME_B", action_id=11)

    with pytest.raises(ValueError, match="exactly one"):
        adapt_event_frame(
            pl.DataFrame([first, second]),
            source="billmill_nba_catalog",
        )


def test_events_are_sorted_by_action_id():
    first = sample_row(action_id=20)
    second = sample_row(action_id=10)

    events = adapt_event_frame(
        pl.DataFrame([first, second]),
        source="billmill_nba_catalog",
    )

    assert events[0].event_sequence == 10
    assert events[1].event_sequence == 20
