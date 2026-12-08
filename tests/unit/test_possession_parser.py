import pytest

from nba_sim.data.contracts.enums import EventType, PossessionOutcome
from nba_sim.data.contracts.events import PlayByPlayEvent
from nba_sim.data.normalization.possession_parser import (
    reconstruct_possessions,
)

HOME = "1610612743"
AWAY = "1610612747"


def make_event(
    sequence: int,
    event_type: EventType,
    team_id: str | None = None,
    *,
    subtype: str | None = None,
    description: str | None = None,
    points: int = 0,
    game_id: str = "test-game",
    period: int = 1,
) -> PlayByPlayEvent:
    return PlayByPlayEvent(
        game_id=game_id,
        source="unit-test",
        event_sequence=sequence,
        period=period,
        period_clock_remaining_ms=max(
            0,
            720000 - (sequence * 1000),
        ),
        event_type=event_type,
        source_sub_type=subtype,
        team_id=team_id,
        description=description,
        points_scored=points,
    )


def parse(events):
    return reconstruct_possessions(
        events,
        home_team_id=HOME,
        away_team_id=AWAY,
    )


def test_opening_tip_and_made_baskets():
    events = [
        make_event(1, EventType.PERIOD_START),
        make_event(
            2,
            EventType.JUMP_BALL,
            HOME,
            description="Jump Ball: Tip to Away",
        ),
        make_event(3, EventType.SHOT_MADE, AWAY, points=2),
        make_event(4, EventType.SHOT_MADE, HOME, points=2),
        make_event(5, EventType.PERIOD_END),
    ]

    result = parse(events)

    assert len(result.possessions) == 2

    first, second = result.possessions

    assert first.offense_team_id == AWAY
    assert first.start_event_sequence == 2
    assert first.end_event_sequence == 3
    assert first.points_scored == 2
    assert first.outcome == PossessionOutcome.MADE_FIELD_GOAL

    assert second.offense_team_id == HOME
    assert second.start_event_sequence == 3
    assert second.end_event_sequence == 4
    assert second.points_scored == 2


def test_defensive_rebound_ends_and_starts_possession():
    events = [
        make_event(1, EventType.SHOT_MISSED, AWAY),
        make_event(2, EventType.REBOUND, HOME),
        make_event(3, EventType.SHOT_MADE, HOME, points=2),
    ]

    result = parse(events)

    assert len(result.possessions) == 2

    first, second = result.possessions

    assert first.offense_team_id == AWAY
    assert first.outcome == PossessionOutcome.DEFENSIVE_REBOUND
    assert first.end_event_sequence == 2

    assert second.offense_team_id == HOME
    assert second.start_event_sequence == 2
    assert second.outcome == PossessionOutcome.MADE_FIELD_GOAL


def test_offensive_rebound_keeps_possession_and_marks_second_chance():
    events = [
        make_event(1, EventType.SHOT_MISSED, HOME),
        make_event(2, EventType.REBOUND, HOME),
        make_event(3, EventType.SHOT_MADE, HOME, points=2),
    ]

    result = parse(events)

    assert len(result.possessions) == 1

    possession = result.possessions[0]

    assert possession.offense_team_id == HOME
    assert possession.is_second_chance is True
    assert possession.points_scored == 2
    assert possession.outcome == PossessionOutcome.MADE_FIELD_GOAL


def test_turnover_transfers_possession():
    events = [
        make_event(
            1,
            EventType.TURNOVER,
            HOME,
            subtype="Bad Pass",
        ),
        make_event(2, EventType.SHOT_MADE, AWAY, points=2),
    ]

    result = parse(events)

    assert len(result.possessions) == 2

    first, second = result.possessions

    assert first.offense_team_id == HOME
    assert first.outcome == PossessionOutcome.TURNOVER

    assert second.offense_team_id == AWAY
    assert second.points_scored == 2
    assert second.outcome == PossessionOutcome.MADE_FIELD_GOAL


def test_two_free_throws_close_at_second_attempt():
    events = [
        make_event(
            1,
            EventType.FOUL,
            AWAY,
            subtype="Shooting",
        ),
        make_event(
            2,
            EventType.FREE_THROW,
            HOME,
            subtype="Free Throw 1 of 2",
            points=1,
        ),
        make_event(
            3,
            EventType.FREE_THROW,
            HOME,
            subtype="Free Throw 2 of 2",
            points=1,
        ),
    ]

    result = parse(events)

    assert len(result.possessions) == 1

    possession = result.possessions[0]

    assert possession.offense_team_id == HOME
    assert possession.points_scored == 2
    assert possession.outcome == PossessionOutcome.FREE_THROWS
    assert possession.end_event_sequence == 3


def test_missed_last_free_throw_offensive_rebound_continues():
    events = [
        make_event(1, EventType.FOUL, AWAY, subtype="Shooting"),
        make_event(
            2,
            EventType.FREE_THROW,
            HOME,
            subtype="Free Throw 1 of 1",
            points=0,
        ),
        make_event(3, EventType.REBOUND, HOME),
        make_event(4, EventType.SHOT_MADE, HOME, points=2),
    ]

    result = parse(events)

    assert len(result.possessions) == 1

    possession = result.possessions[0]

    assert possession.offense_team_id == HOME
    assert possession.is_second_chance is True
    assert possession.points_scored == 2
    assert possession.outcome == PossessionOutcome.MADE_FIELD_GOAL


def test_missed_last_free_throw_defensive_rebound_transfers():
    events = [
        make_event(1, EventType.FOUL, AWAY, subtype="Shooting"),
        make_event(
            2,
            EventType.FREE_THROW,
            HOME,
            subtype="Free Throw 1 of 1",
            points=0,
        ),
        make_event(3, EventType.REBOUND, AWAY),
        make_event(4, EventType.PERIOD_END),
    ]

    result = parse(events)

    assert len(result.possessions) == 2

    first, second = result.possessions

    assert first.offense_team_id == HOME
    assert first.outcome == PossessionOutcome.DEFENSIVE_REBOUND

    assert second.offense_team_id == AWAY
    assert second.outcome == PossessionOutcome.PERIOD_END


def test_and_one_includes_field_goal_and_free_throw():
    events = [
        make_event(1, EventType.PERIOD_START),
        make_event(2, EventType.SHOT_MADE, HOME, points=2),
        make_event(
            3,
            EventType.FOUL,
            AWAY,
            subtype="Shooting",
        ),
        make_event(
            4,
            EventType.FREE_THROW,
            HOME,
            subtype="Free Throw 1 of 1",
            points=1,
        ),
    ]

    result = parse(events)

    assert len(result.possessions) == 1

    possession = result.possessions[0]

    assert possession.offense_team_id == HOME
    assert possession.points_scored == 3
    assert possession.outcome == PossessionOutcome.FREE_THROWS
    assert possession.end_event_sequence == 4


def test_technical_free_throw_is_administrative():
    events = [
        make_event(1, EventType.PERIOD_START),
        make_event(2, EventType.SHOT_MADE, HOME, points=2),
        make_event(
            3,
            EventType.FREE_THROW,
            AWAY,
            subtype="Free Throw Technical",
            points=1,
        ),
        make_event(4, EventType.SHOT_MADE, AWAY, points=2),
    ]

    result = parse(events)

    assert len(result.possessions) == 2

    assert result.administrative_points_by_team == {AWAY: 1}
    assert result.administrative_free_throw_sequences == (3,)

    assert result.possessions[0].points_scored == 2
    assert result.possessions[1].points_scored == 2


def test_rebound_between_free_throw_attempts_is_ignored():
    events = [
        make_event(1, EventType.FOUL, AWAY, subtype="Shooting"),
        make_event(
            2,
            EventType.FREE_THROW,
            HOME,
            subtype="Free Throw 1 of 2",
            points=0,
        ),
        make_event(
            3,
            EventType.REBOUND,
            HOME,
            subtype="Normal Rebound",
        ),
        make_event(
            4,
            EventType.FREE_THROW,
            HOME,
            subtype="Free Throw 2 of 2",
            points=1,
        ),
    ]

    result = parse(events)

    assert len(result.possessions) == 1

    possession = result.possessions[0]

    assert possession.points_scored == 1
    assert possession.is_second_chance is False
    assert possession.outcome == PossessionOutcome.FREE_THROWS


def test_period_end_closes_open_possession():
    events = [
        make_event(1, EventType.SHOT_MISSED, HOME),
        make_event(2, EventType.PERIOD_END),
    ]

    result = parse(events)

    assert len(result.possessions) == 1

    possession = result.possessions[0]

    assert possession.outcome == PossessionOutcome.PERIOD_END
    assert possession.end_event_sequence == 2


def test_parser_rejects_duplicate_event_sequences():
    events = [
        make_event(1, EventType.SHOT_MADE, HOME, points=2),
        make_event(1, EventType.SHOT_MISSED, AWAY),
    ]

    with pytest.raises(ValueError, match="Duplicate event sequences"):
        parse(events)


def test_parser_rejects_multiple_games():
    events = [
        make_event(1, EventType.SHOT_MADE, HOME, points=2),
        make_event(
            2,
            EventType.SHOT_MISSED,
            AWAY,
            game_id="another-game",
        ),
    ]

    with pytest.raises(ValueError, match="exactly one game"):
        parse(events)


def test_jump_ball_same_team_retains_active_possession():
    events = [
        make_event(1, EventType.SHOT_MISSED, HOME),
        make_event(
            2,
            EventType.JUMP_BALL,
            AWAY,
            description="Jump Ball: Tip to Home",
        ),
        make_event(3, EventType.TURNOVER, HOME),
        make_event(4, EventType.SHOT_MADE, AWAY, points=2),
    ]

    result = parse(events)

    assert len(result.possessions) == 2

    first, second = result.possessions

    assert first.offense_team_id == HOME
    assert first.start_event_sequence == 1
    assert first.end_event_sequence == 3
    assert first.outcome == PossessionOutcome.TURNOVER

    assert second.offense_team_id == AWAY
    assert second.start_event_sequence == 3
    assert second.end_event_sequence == 4
    assert second.outcome == PossessionOutcome.MADE_FIELD_GOAL

    assert not result.diagnostics


def test_jump_ball_opponent_wins_and_new_possession_starts():
    events = [
        make_event(1, EventType.SHOT_MISSED, HOME),
        make_event(
            2,
            EventType.JUMP_BALL,
            HOME,
            description="Jump Ball: Tip to Away",
        ),
        make_event(3, EventType.SHOT_MADE, AWAY, points=2),
    ]

    result = parse(events)

    assert len(result.possessions) == 2

    first, second = result.possessions

    assert first.offense_team_id == HOME
    assert first.start_event_sequence == 1
    assert first.end_event_sequence == 2
    assert first.outcome == PossessionOutcome.OTHER

    assert second.offense_team_id == AWAY
    assert second.start_event_sequence == 2
    assert second.end_event_sequence == 3
    assert second.outcome == PossessionOutcome.MADE_FIELD_GOAL

    assert not result.diagnostics


def test_away_from_play_foul_after_made_basket_is_administrative():
    events = [
        make_event(1, EventType.PERIOD_START),
        make_event(2, EventType.SHOT_MADE, HOME, points=2),
        make_event(
            3,
            EventType.FOUL,
            AWAY,
            subtype="Away From Play",
            description="Booker AWAY.FROM.PLAY.FOUL",
        ),
        make_event(
            4,
            EventType.FREE_THROW,
            HOME,
            subtype="Free Throw 1 of 1",
            points=1,
        ),
        make_event(5, EventType.SHOT_MADE, AWAY, points=3),
    ]

    result = parse(events)

    assert len(result.possessions) == 2

    first, second = result.possessions

    assert first.offense_team_id == HOME
    assert first.points_scored == 2
    assert first.outcome == PossessionOutcome.MADE_FIELD_GOAL

    assert second.offense_team_id == AWAY
    assert second.start_event_sequence == 2
    assert second.end_event_sequence == 5
    assert second.points_scored == 3
    assert second.outcome == PossessionOutcome.MADE_FIELD_GOAL

    assert result.administrative_points_by_team == {HOME: 1}
    assert result.administrative_free_throw_sequences == (4,)
    assert not result.diagnostics
