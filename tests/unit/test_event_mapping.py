from nba_sim.data.contracts.enums import EventType, ShotOutcome
from nba_sim.data.normalization.event_mapping import (
    classify_event_type,
    normalize_shot_outcome,
)


def test_made_shot():
    result = classify_event_type(
        "Made Shot",
        "Jump Shot",
        "Player made 3PT shot",
    )

    assert result == EventType.SHOT_MADE


def test_period_start():
    result = classify_event_type(
        "period",
        "start",
        "Start of 1st quarter",
    )

    assert result == EventType.PERIOD_START


def test_period_end():
    result = classify_event_type(
        "period",
        "end",
        "End of 1st quarter",
    )

    assert result == EventType.PERIOD_END


def test_steal_without_action_type():
    result = classify_event_type(
        None,
        None,
        "Player STEAL by defensive player",
    )

    assert result == EventType.STEAL


def test_block_without_action_type():
    result = classify_event_type(
        None,
        None,
        "Player BLOCK by defensive player",
    )

    assert result == EventType.BLOCK


def test_unknown_event():
    result = classify_event_type(
        None,
        "Unknown",
        "Unrecognized source event",
    )

    assert result == EventType.OTHER


def test_made_shot_outcome():
    result = normalize_shot_outcome(
        "Made Shot",
        None,
    )

    assert result == ShotOutcome.MADE


def test_missed_free_throw_without_source_result():
    result = normalize_shot_outcome(
        "Free Throw",
        None,
    )

    assert result is None


def test_source_shot_result():
    result = normalize_shot_outcome(
        "Free Throw",
        "Missed",
    )

    assert result == ShotOutcome.MISSED
