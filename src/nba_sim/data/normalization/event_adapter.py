import math
from typing import Any

import polars as pl

from nba_sim.data.contracts.events import PlayByPlayEvent
from nba_sim.data.normalization.event_mapping import (
    classify_event_type,
    normalize_shot_outcome,
)
from nba_sim.data.normalization.game_clock import (
    elapsed_seconds_to_ms,
    period_clock_remaining_ms,
)


def is_missing(value: Any) -> bool:
    if value is None:
        return True

    if isinstance(value, float) and math.isnan(value):
        return True

    return False


def optional_string(value: Any) -> str | None:
    if is_missing(value):
        return None

    return str(value)


def optional_integer(value: Any, field: str) -> int | None:
    if is_missing(value):
        return None

    numeric_value = float(value)

    if not math.isfinite(numeric_value):
        raise ValueError(f"{field} must be finite.")

    if not numeric_value.is_integer():
        raise ValueError(f"{field} must be an integer.")

    return int(numeric_value)


def optional_boolean(value: Any, field: str) -> bool | None:
    if is_missing(value):
        return None

    if not isinstance(value, bool):
        raise ValueError(f"{field} must be a boolean.")

    return value


def required_integer(value: Any, field: str) -> int:
    result = optional_integer(value, field)

    if result is None:
        raise ValueError(f"Required field '{field}' is missing.")

    return result


def adapt_event_row(
    row: dict[str, Any],
    source: str,
) -> PlayByPlayEvent:
    """
    Convert one raw NBA catalog event into a canonical event.

    Raw source values are preserved wherever possible.
    Derived clock fields are calculated separately.
    """

    game_id = optional_string(row.get("game_id"))

    if game_id is None:
        raise ValueError("Event is missing game_id.")

    action_id = required_integer(
        row.get("action_id"),
        "action_id",
    )

    action_number = optional_integer(
        row.get("action_number"),
        "action_number",
    )

    period = required_integer(
        row.get("period"),
        "period",
    )

    elapsed_seconds = row.get("time")

    if is_missing(elapsed_seconds):
        elapsed_seconds = None
    else:
        elapsed_seconds = float(elapsed_seconds)

        if not math.isfinite(elapsed_seconds):
            raise ValueError("Event time must be finite.")

    elapsed_ms = elapsed_seconds_to_ms(elapsed_seconds)

    remaining_ms = period_clock_remaining_ms(
        period=period,
        elapsed_game_seconds=elapsed_seconds,
    )

    action_type = optional_string(row.get("action_type"))
    sub_type = optional_string(row.get("sub_type"))
    description = optional_string(row.get("description"))

    shot_result = optional_string(row.get("shot_result"))

    event_type = classify_event_type(
        action_type=action_type,
        sub_type=sub_type,
        description=description,
    )

    shot_outcome = normalize_shot_outcome(
        action_type=action_type,
        shot_result=shot_result,
    )

    points_scored = required_integer(
        row.get("pts"),
        "pts",
    )

    return PlayByPlayEvent(
        game_id=game_id,
        source=source,
        event_sequence=action_id,
        source_action_number=action_number,
        period=period,
        elapsed_game_ms=elapsed_ms,
        period_clock_remaining_ms=remaining_ms,
        event_type=event_type,
        source_action_type=action_type,
        source_sub_type=sub_type,
        team_id=optional_string(row.get("team_id")),
        actor_id=optional_string(row.get("person_id")),
        description=description,
        shot_outcome=shot_outcome,
        source_shot_result=shot_result,
        is_field_goal=optional_boolean(
            row.get("is_field_goal"),
            "is_field_goal",
        ),
        shot_value=optional_integer(
            row.get("shot_value"),
            "shot_value",
        ),
        shot_distance=optional_integer(
            row.get("shot_distance"),
            "shot_distance",
        ),
        shot_x_tenths_ft=optional_integer(
            row.get("x"),
            "x",
        ),
        shot_y_tenths_ft=optional_integer(
            row.get("y"),
            "y",
        ),
        points_scored=points_scored,
        home_score=optional_integer(
            row.get("home_score"),
            "home_score",
        ),
        away_score=optional_integer(
            row.get("away_score"),
            "away_score",
        ),
        matches_box_score=optional_boolean(
            row.get("matches_box_score"),
            "matches_box_score",
        ),
    )


def adapt_event_frame(
    frame: pl.DataFrame,
    source: str,
) -> list[PlayByPlayEvent]:
    """
    Convert an entire single-game DataFrame.

    Enforces:
    - Exactly one game per input frame.
    - Non-null event IDs.
    - Unique event IDs.
    - Deterministic action ordering.
    """

    required_columns = {
        "game_id",
        "action_id",
        "period",
        "time",
        "pts",
        "action_type",
        "sub_type",
        "description",
    }

    missing_columns = required_columns - set(frame.columns)

    if missing_columns:
        raise ValueError(f"Missing required source columns: {sorted(missing_columns)}")

    game_ids = frame["game_id"].unique().to_list()

    if len(game_ids) != 1 or game_ids[0] is None:
        raise ValueError("Expected exactly one non-null game_id.")

    if frame["action_id"].null_count() > 0:
        raise ValueError("action_id cannot contain null values.")

    if frame["action_id"].n_unique() != frame.height:
        raise ValueError("Duplicate action_id values detected.")

    ordered_frame = frame.sort("action_id")

    events = [
        adapt_event_row(
            row=row,
            source=source,
        )
        for row in ordered_frame.iter_rows(named=True)
    ]

    return events
