import math
from collections import Counter, defaultdict
from typing import Any

import polars as pl

REQUIRED_COLUMNS = {
    "game_id",
    "action_id",
    "period",
    "time",
    "team_id",
    "person_id",
    "action_type",
    "sub_type",
    "description",
    "shot_result",
    "pts",
    "home_score",
    "away_score",
}

FOCUS_ACTION_TYPES = {
    "free throw",
    "foul",
    "rebound",
    "turnover",
    "violation",
    "jump ball",
}


EVENT_FIELDS = (
    "action_id",
    "action_number",
    "period",
    "time",
    "team_id",
    "person_id",
    "action_type",
    "sub_type",
    "description",
    "shot_result",
    "is_field_goal",
    "shot_value",
    "pts",
    "home_score",
    "away_score",
)


def clean_value(value: Any) -> Any:
    """Convert non-finite numeric values to JSON-safe nulls."""

    if isinstance(value, float) and not math.isfinite(value):
        return None

    return value


def event_view(row: dict[str, Any]) -> dict[str, Any]:
    """Return the fields needed to inspect an event."""

    return {field: clean_value(row.get(field)) for field in EVENT_FIELDS}


def label(value: Any) -> str:
    if value is None:
        return "<NULL>"

    result = str(value).strip()

    return result if result else "<EMPTY>"


def counter_report(counter: Counter) -> list[dict[str, Any]]:
    return [{"value": value, "count": count} for value, count in counter.most_common()]


def audit_possession_events(
    frame: pl.DataFrame,
    home_team_id: str,
    away_team_id: str,
    context_radius: int = 2,
) -> dict[str, Any]:
    """
    Analyze raw events before implementing possession segmentation.

    This is a diagnostic step. It does not determine possession IDs.
    """

    if home_team_id == away_team_id:
        raise ValueError("Home and away teams must be different.")

    if frame.is_empty():
        raise ValueError("Event dataset is empty.")

    missing_columns = REQUIRED_COLUMNS - set(frame.columns)

    if missing_columns:
        raise ValueError(f"Missing required columns: {sorted(missing_columns)}")

    if context_radius < 0:
        raise ValueError("Context radius cannot be negative.")

    game_ids = frame["game_id"].unique().to_list()

    if len(game_ids) != 1 or game_ids[0] is None:
        raise ValueError("Expected exactly one non-null game_id.")

    if frame["action_id"].null_count() > 0:
        raise ValueError("action_id cannot contain null values.")

    if frame["action_id"].n_unique() != frame.height:
        raise ValueError("Duplicate action_id values detected.")

    rows = frame.sort("action_id").to_dicts()

    action_counts = Counter()
    subtype_counts = defaultdict(Counter)
    description_counts = defaultdict(Counter)

    null_action_events = []
    time_order_violations = []

    for index, row in enumerate(rows):
        action_type = label(row.get("action_type"))
        subtype = label(row.get("sub_type"))
        description = label(row.get("description"))

        action_counts[action_type] += 1
        subtype_counts[action_type][subtype] += 1
        description_counts[action_type][description] += 1

        if action_type in {"<NULL>", "<EMPTY>"}:
            null_action_events.append(event_view(row))

        if index == 0:
            continue

        previous_time = rows[index - 1].get("time")
        current_time = row.get("time")

        if previous_time is None or current_time is None:
            continue

        if current_time < previous_time:
            time_order_violations.append(
                {
                    "previous_action_id": rows[index - 1]["action_id"],
                    "current_action_id": row["action_id"],
                    "previous_time": previous_time,
                    "current_time": current_time,
                }
            )

    # Score transitions are reported as diagnostics, not used
    # to infer possession boundaries.
    score_transition_mismatches = []

    previous_home_score = 0
    previous_away_score = 0

    for row in rows:
        current_home_score = row.get("home_score")
        current_away_score = row.get("away_score")

        if current_home_score is None or current_away_score is None:
            continue

        current_home_score = int(current_home_score)
        current_away_score = int(current_away_score)

        home_delta = current_home_score - previous_home_score
        away_delta = current_away_score - previous_away_score

        points = int(row.get("pts") or 0)
        team_id = row.get("team_id")

        expected_home_delta = points if team_id == home_team_id else 0
        expected_away_delta = points if team_id == away_team_id else 0

        if home_delta != expected_home_delta or away_delta != expected_away_delta:
            if home_delta != 0 or away_delta != 0 or points != 0:
                score_transition_mismatches.append(
                    {
                        "action_id": row["action_id"],
                        "action_type": row.get("action_type"),
                        "team_id": team_id,
                        "event_points": points,
                        "home_score_delta": home_delta,
                        "away_score_delta": away_delta,
                    }
                )

        previous_home_score = current_home_score
        previous_away_score = current_away_score

    # Create surrounding event windows for possession-related events.
    contexts = []

    for index, row in enumerate(rows):
        action_type = label(row.get("action_type")).casefold()

        if action_type not in FOCUS_ACTION_TYPES:
            continue

        start = max(0, index - context_radius)
        end = min(len(rows), index + context_radius + 1)

        contexts.append(
            {
                "focus_action_id": row["action_id"],
                "focus_action_type": row.get("action_type"),
                "focus_sub_type": row.get("sub_type"),
                "events": [event_view(context_row) for context_row in rows[start:end]],
            }
        )

    # The source provides one cumulative game score.
    final_row = rows[-1]

    final_scores = {
        "home": int(final_row["home_score"]),
        "away": int(final_row["away_score"]),
    }

    event_points_sum = sum(int(row.get("pts") or 0) for row in rows)

    return {
        "game_id": str(game_ids[0]),
        "raw_event_count": len(rows),
        "action_id_unique_count": frame["action_id"].n_unique(),
        "action_id_min": int(rows[0]["action_id"]),
        "action_id_max": int(rows[-1]["action_id"]),
        "action_type_counts": counter_report(action_counts),
        "subtype_counts": {
            action: counter_report(counter) for action, counter in subtype_counts.items()
        },
        "description_counts": {
            action: counter_report(counter) for action, counter in description_counts.items()
        },
        "null_action_type_count": len(null_action_events),
        "null_action_type_events": null_action_events,
        "time_order_violation_count": len(time_order_violations),
        "time_order_violations": time_order_violations,
        "final_scores": final_scores,
        "event_points_sum": event_points_sum,
        "final_score_total": sum(final_scores.values()),
        "event_points_equal_final_score_total": (event_points_sum == sum(final_scores.values())),
        "score_transition_mismatch_count": len(score_transition_mismatches),
        "score_transition_mismatches": score_transition_mismatches,
        "focus_event_context_count": len(contexts),
        "focus_event_contexts": contexts,
    }
