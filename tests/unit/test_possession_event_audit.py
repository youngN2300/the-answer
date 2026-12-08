import polars as pl
import pytest

from nba_sim.data.validation.possession_event_audit import (
    audit_possession_events,
)

HOME = "HOME"
AWAY = "AWAY"


def make_event(**overrides):
    row = {
        "game_id": "TEST_GAME",
        "action_id": 1,
        "action_number": 1,
        "period": 1,
        "time": 10.0,
        "team_id": HOME,
        "person_id": "PLAYER_1",
        "action_type": "Made Shot",
        "sub_type": "Jump Shot",
        "description": "Made 2PT Jump Shot",
        "shot_result": "Made",
        "is_field_goal": True,
        "shot_value": 2,
        "pts": 2,
        "home_score": 2,
        "away_score": 0,
    }

    row.update(overrides)
    return row


def audit(rows):
    return audit_possession_events(
        pl.DataFrame(rows),
        home_team_id=HOME,
        away_team_id=AWAY,
    )


def test_audit_counts_event_types():
    report = audit(
        [
            make_event(action_id=1),
            make_event(
                action_id=2,
                action_type="Rebound",
                sub_type="Defensive Rebound",
                description="Defensive rebound",
                pts=0,
            ),
        ]
    )

    counts = {item["value"]: item["count"] for item in report["action_type_counts"]}

    assert counts["Made Shot"] == 1
    assert counts["Rebound"] == 1


def test_audit_detects_time_order_violations():
    report = audit(
        [
            make_event(action_id=1, time=20.0),
            make_event(action_id=2, time=10.0),
        ]
    )

    assert report["time_order_violation_count"] == 1


def test_audit_captures_null_action_type_events():
    report = audit(
        [
            make_event(
                action_type=None,
                sub_type=None,
                description="Player STEAL by defensive player",
                pts=0,
            ),
        ]
    )

    assert report["null_action_type_count"] == 1
    assert report["null_action_type_events"][0]["description"] == "Player STEAL by defensive player"


def test_audit_creates_free_throw_context():
    report = audit(
        [
            make_event(action_id=1, time=10.0),
            make_event(
                action_id=2,
                time=11.0,
                action_type="Foul",
                sub_type="Shooting",
                description="Shooting foul",
                pts=0,
            ),
            make_event(
                action_id=3,
                time=12.0,
                action_type="Free Throw",
                sub_type="Free Throw 1 of 2",
                description="Free Throw 1 of 2",
                shot_result="Made",
                is_field_goal=False,
                shot_value=None,
                pts=1,
                home_score=3,
            ),
        ]
    )

    assert report["focus_event_context_count"] == 2

    free_throw_context = next(
        item for item in report["focus_event_contexts"] if item["focus_action_type"] == "Free Throw"
    )

    assert free_throw_context["focus_action_id"] == 3
    assert len(free_throw_context["events"]) == 3


def test_audit_rejects_duplicate_action_ids():
    with pytest.raises(ValueError, match="Duplicate action_id"):
        audit(
            [
                make_event(action_id=1),
                make_event(action_id=1),
            ]
        )


def test_audit_rejects_multiple_games():
    with pytest.raises(ValueError, match="exactly one"):
        audit(
            [
                make_event(game_id="GAME_A"),
                make_event(game_id="GAME_B", action_id=2),
            ]
        )
