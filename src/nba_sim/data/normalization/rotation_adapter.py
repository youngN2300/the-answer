import math
from typing import Any

import polars as pl

from nba_sim.data.contracts.player_stints import PlayerRotationStint

REQUIRED_COLUMNS = {
    "game_id",
    "team_id",
    "player_id",
    "period",
    "in_time",
    "out_time",
    "pts",
    "plus_minus",
    "matches_box_score",
}


def required_string(value: Any, field: str) -> str:
    if value is None:
        raise ValueError(f"{field} cannot be null.")

    result = str(value).strip()

    if not result:
        raise ValueError(f"{field} cannot be empty.")

    return result


def required_integer(value: Any, field: str) -> int:
    if value is None:
        raise ValueError(f"{field} cannot be null.")

    numeric = float(value)

    if not math.isfinite(numeric) or not numeric.is_integer():
        raise ValueError(f"{field} must be a finite integer.")

    return int(numeric)


def seconds_to_milliseconds(value: Any, field: str) -> int:
    if value is None:
        raise ValueError(f"{field} cannot be null.")

    seconds = float(value)

    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError(f"{field} must be finite and non-negative.")

    return round(seconds * 1000)


def adapt_rotation_row(
    row: dict[str, Any],
    source: str,
) -> PlayerRotationStint:
    """Convert one raw rotation record into a canonical player stint."""

    return PlayerRotationStint(
        game_id=required_string(row.get("game_id"), "game_id"),
        source=source,
        team_id=required_string(row.get("team_id"), "team_id"),
        player_id=required_string(row.get("player_id"), "player_id"),
        start_period=required_integer(row.get("period"), "period"),
        in_game_elapsed_ms=seconds_to_milliseconds(
            row.get("in_time"),
            "in_time",
        ),
        out_game_elapsed_ms=seconds_to_milliseconds(
            row.get("out_time"),
            "out_time",
        ),
        points_scored=required_integer(row.get("pts"), "pts"),
        plus_minus=required_integer(
            row.get("plus_minus"),
            "plus_minus",
        ),
        matches_box_score=row.get("matches_box_score"),
    )


def adapt_rotation_frame(
    frame: pl.DataFrame,
    source: str,
) -> list[PlayerRotationStint]:
    """Normalize all player rotation records for exactly one game."""

    missing_columns = REQUIRED_COLUMNS - set(frame.columns)

    if missing_columns:
        raise ValueError(f"Missing rotation columns: {sorted(missing_columns)}")

    if frame.is_empty():
        raise ValueError("Rotation dataset is empty.")

    game_ids = frame["game_id"].unique().to_list()

    if len(game_ids) != 1 or game_ids[0] is None:
        raise ValueError("Expected exactly one non-null game_id.")

    duplicate_key_columns = [
        "game_id",
        "team_id",
        "player_id",
        "period",
        "in_time",
        "out_time",
    ]

    duplicate_count = frame.height - frame.unique(subset=duplicate_key_columns).height

    if duplicate_count:
        raise ValueError(f"Found {duplicate_count} duplicate rotation records.")

    ordered = frame.sort(["in_time", "team_id", "player_id"])

    return [adapt_rotation_row(row, source) for row in ordered.iter_rows(named=True)]
