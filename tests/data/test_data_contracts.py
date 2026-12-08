from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from nba_sim.data.contracts import (
    EventType,
    GameRecord,
    GameStatus,
    LineupStint,
    PlayByPlayEvent,
    PlayerRotationStint,
    PossessionOutcome,
    PossessionRecord,
    SeasonType,
)


def test_valid_final_game():
    game = GameRecord(
        game_id="0022300001",
        source="nba_stats",
        source_game_id="0022300001",
        season_id="2023-24",
        season_type=SeasonType.REGULAR_SEASON,
        game_date=date(2023, 10, 24),
        tipoff_datetime_utc=datetime(2023, 10, 25, 0, 30, tzinfo=UTC),
        home_team_id="TEAM_A",
        away_team_id="TEAM_B",
        status=GameStatus.FINAL,
        home_score=108,
        away_score=107,
    )

    assert game.status == GameStatus.FINAL


def test_final_game_requires_scores():
    with pytest.raises(ValidationError):
        GameRecord(
            game_id="0022300001",
            source="nba_stats",
            source_game_id="0022300001",
            season_id="2023-24",
            season_type=SeasonType.REGULAR_SEASON,
            game_date=date(2023, 10, 24),
            home_team_id="TEAM_A",
            away_team_id="TEAM_B",
            status=GameStatus.FINAL,
        )


def test_game_teams_must_be_different():
    with pytest.raises(ValidationError):
        GameRecord(
            game_id="0022300001",
            source="nba_stats",
            source_game_id="0022300001",
            season_id="2023-24",
            season_type=SeasonType.REGULAR_SEASON,
            game_date=date(2023, 10, 24),
            home_team_id="TEAM_A",
            away_team_id="TEAM_A",
            status=GameStatus.SCHEDULED,
        )


def test_game_datetime_is_normalized_to_utc():
    game = GameRecord(
        game_id="0022300001",
        source="nba_stats",
        source_game_id="0022300001",
        season_id="2023-24",
        season_type=SeasonType.REGULAR_SEASON,
        game_date=date(2023, 10, 24),
        tipoff_datetime_utc=datetime(2023, 10, 25, 0, 30, tzinfo=UTC),
        home_team_id="TEAM_A",
        away_team_id="TEAM_B",
        status=GameStatus.SCHEDULED,
    )

    assert game.tipoff_datetime_utc.utcoffset().total_seconds() == 0


def test_valid_lineup():
    lineup = LineupStint(
        game_id="0022300001",
        stint_sequence=1,
        start_elapsed_game_ms=0,
        end_elapsed_game_ms=60_000,
        home_team_id="TEAM_A",
        away_team_id="TEAM_B",
        home_player_ids=("1", "2", "3", "4", "5"),
        away_player_ids=("6", "7", "8", "9", "10"),
    )

    assert len(lineup.home_player_ids) == 5


def test_lineup_requires_unique_players():
    with pytest.raises(ValidationError):
        LineupStint(
            game_id="0022300001",
            stint_sequence=1,
            start_elapsed_game_ms=0,
            end_elapsed_game_ms=60_000,
            home_team_id="TEAM_A",
            away_team_id="TEAM_B",
            home_player_ids=("1", "2", "3", "4", "4"),
            away_player_ids=("6", "7", "8", "9", "10"),
        )


def test_player_cannot_appear_for_both_teams():
    with pytest.raises(ValidationError):
        LineupStint(
            game_id="0022300001",
            stint_sequence=1,
            start_elapsed_game_ms=0,
            end_elapsed_game_ms=60_000,
            home_team_id="TEAM_A",
            away_team_id="TEAM_B",
            home_player_ids=("1", "2", "3", "4", "5"),
            away_player_ids=("5", "6", "7", "8", "9"),
        )


def test_lineup_requires_positive_duration():
    with pytest.raises(ValidationError):
        LineupStint(
            game_id="0022300001",
            stint_sequence=1,
            start_elapsed_game_ms=60_000,
            end_elapsed_game_ms=60_000,
            home_team_id="TEAM_A",
            away_team_id="TEAM_B",
            home_player_ids=("1", "2", "3", "4", "5"),
            away_player_ids=("6", "7", "8", "9", "10"),
        )


def test_rotation_stint_can_cross_period_boundary():
    stint = PlayerRotationStint(
        game_id="0022300001",
        source="nba_stats",
        team_id="TEAM_A",
        player_id="1",
        start_period=1,
        in_game_elapsed_ms=600_000,
        out_game_elapsed_ms=750_000,
        points_scored=5,
        plus_minus=3,
        matches_box_score=True,
    )

    assert stint.out_game_elapsed_ms > 720_000


def test_rotation_stint_end_cannot_precede_start():
    with pytest.raises(ValidationError):
        PlayerRotationStint(
            game_id="0022300001",
            source="nba_stats",
            team_id="TEAM_A",
            player_id="1",
            start_period=1,
            in_game_elapsed_ms=750_000,
            out_game_elapsed_ms=600_000,
            points_scored=5,
            plus_minus=3,
            matches_box_score=True,
        )


def test_play_by_play_event_preserves_source_fields():
    event = PlayByPlayEvent(
        game_id="0022300001",
        source="nba_stats",
        event_sequence=10,
        source_action_number=8,
        period=1,
        elapsed_game_ms=125_000,
        period_clock_remaining_ms=595_000,
        event_type=EventType.SHOT_MADE,
        source_action_type="Made Shot",
        source_sub_type="Jump Shot",
        actor_id="PLAYER_1",
        description="Made 2PT Jump Shot",
        points_scored=2,
        home_score=2,
        away_score=0,
        matches_box_score=True,
    )

    assert event.event_sequence == 10
    assert event.source_action_number == 8
    assert event.points_scored == 2


def test_possession_clock_cannot_move_forward():
    with pytest.raises(ValidationError):
        PossessionRecord(
            game_id="0022300001",
            possession_sequence=1,
            offense_team_id="TEAM_A",
            defense_team_id="TEAM_B",
            start_period=1,
            end_period=1,
            start_event_sequence=10,
            end_event_sequence=15,
            start_clock_remaining_ms=600_000,
            end_clock_remaining_ms=620_000,
            points_scored=2,
            outcome=PossessionOutcome.MADE_FIELD_GOAL,
        )
