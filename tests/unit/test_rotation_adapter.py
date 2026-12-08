import polars as pl
import pytest
from pydantic import ValidationError

from nba_sim.data.normalization.rotation_adapter import (
    adapt_rotation_frame,
    adapt_rotation_row,
)


def sample_rotation(**overrides):
    row = {
        "game_id": "0022300061",
        "team_id": "1610612743",
        "player_id": "PLAYER_1",
        "period": 1,
        "in_time": 10.5,
        "out_time": 20.25,
        "pts": 8,
        "plus_minus": 3,
        "matches_box_score": True,
    }

    row.update(overrides)
    return row


def test_rotation_times_convert_to_milliseconds():
    stint = adapt_rotation_row(
        sample_rotation(),
        source="billmill_nba_catalog",
    )

    assert stint.in_game_elapsed_ms == 10_500
    assert stint.out_game_elapsed_ms == 20_250


def test_rotation_source_fields_are_preserved():
    stint = adapt_rotation_row(
        sample_rotation(matches_box_score=False),
        source="billmill_nba_catalog",
    )

    assert stint.points_scored == 8
    assert stint.plus_minus == 3
    assert stint.matches_box_score is False


def test_rotation_rejects_reversed_interval():
    with pytest.raises(ValidationError):
        adapt_rotation_row(
            sample_rotation(in_time=20, out_time=10),
            source="billmill_nba_catalog",
        )


def test_frame_rejects_multiple_games():
    frame = pl.DataFrame(
        [
            sample_rotation(),
            sample_rotation(game_id="OTHER_GAME", player_id="PLAYER_2"),
        ]
    )

    with pytest.raises(ValueError, match="exactly one"):
        adapt_rotation_frame(frame, "billmill_nba_catalog")


def test_frame_rejects_duplicate_rotation_records():
    row = sample_rotation()

    frame = pl.DataFrame([row, row])

    with pytest.raises(ValueError, match="duplicate"):
        adapt_rotation_frame(frame, "billmill_nba_catalog")


def test_frame_rejects_missing_columns():
    frame = pl.DataFrame(
        {
            "game_id": ["0022300061"],
            "player_id": ["PLAYER_1"],
        }
    )

    with pytest.raises(ValueError, match="Missing rotation columns"):
        adapt_rotation_frame(frame, "billmill_nba_catalog")
