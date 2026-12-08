import pytest

from nba_sim.data.contracts.player_stints import PlayerRotationStint
from nba_sim.data.normalization.lineup_reconstruction import (
    reconstruct_lineups,
)

GAME_ID = "0022300061"
HOME = "HOME"
AWAY = "AWAY"


def make_stint(
    team: str,
    player: str,
    start: int = 0,
    end: int = 10_000,
    game_id: str = GAME_ID,
) -> PlayerRotationStint:
    return PlayerRotationStint(
        game_id=game_id,
        source="test",
        team_id=team,
        player_id=player,
        start_period=1,
        in_game_elapsed_ms=start,
        out_game_elapsed_ms=end,
        points_scored=0,
        plus_minus=0,
        matches_box_score=True,
    )


def complete_lineups(end: int = 10_000):
    home = [make_stint(HOME, f"H{i}", end=end) for i in range(1, 6)]

    away = [make_stint(AWAY, f"A{i}", end=end) for i in range(1, 6)]

    return home + away


def test_reconstructs_complete_five_on_five_lineup():
    result = reconstruct_lineups(
        complete_lineups(),
        GAME_ID,
        HOME,
        AWAY,
    )

    assert len(result.lineups) == 1
    assert result.diagnostics["underfilled_intervals"] == 0
    assert result.diagnostics["overfilled_intervals"] == 0

    lineup = result.lineups[0]

    assert len(lineup.home_player_ids) == 5
    assert len(lineup.away_player_ids) == 5


def test_substitution_creates_two_lineup_stints():
    stints = [
        make_stint(HOME, "H1", 0, 5_000),
        make_stint(HOME, "H6", 5_000, 10_000),
    ]

    stints += [make_stint(HOME, f"H{i}", 0, 10_000) for i in range(2, 6)]

    stints += [make_stint(AWAY, f"A{i}", 0, 10_000) for i in range(1, 6)]

    result = reconstruct_lineups(
        stints,
        GAME_ID,
        HOME,
        AWAY,
    )

    assert len(result.lineups) == 2

    assert result.lineups[0].end_elapsed_game_ms == 5_000
    assert result.lineups[1].start_elapsed_game_ms == 5_000

    assert "H1" in result.lineups[0].home_player_ids
    assert "H6" not in result.lineups[0].home_player_ids

    assert "H6" in result.lineups[1].home_player_ids
    assert "H1" not in result.lineups[1].home_player_ids


def test_adjacent_identical_lineups_are_merged():
    stints = [
        make_stint(HOME, "H1", 0, 5_000),
        make_stint(HOME, "H1", 5_000, 10_000),
    ]

    stints += [make_stint(HOME, f"H{i}", 0, 10_000) for i in range(2, 6)]

    stints += [make_stint(AWAY, f"A{i}", 0, 10_000) for i in range(1, 6)]

    result = reconstruct_lineups(
        stints,
        GAME_ID,
        HOME,
        AWAY,
    )

    assert len(result.lineups) == 1
    assert result.lineups[0].start_elapsed_game_ms == 0
    assert result.lineups[0].end_elapsed_game_ms == 10_000


def test_incomplete_lineup_is_not_reconstructed():
    stints = [make_stint(HOME, f"H{i}") for i in range(1, 5)]

    stints += [make_stint(AWAY, f"A{i}") for i in range(1, 6)]

    result = reconstruct_lineups(
        stints,
        GAME_ID,
        HOME,
        AWAY,
    )

    assert len(result.lineups) == 0
    assert result.diagnostics["underfilled_intervals"] == 1
    assert result.diagnostics["uncovered_game_clock_ms"] == 10_000


def test_overfilled_lineup_is_flagged():
    stints = complete_lineups()

    stints.append(make_stint(HOME, "H6"))

    result = reconstruct_lineups(
        stints,
        GAME_ID,
        HOME,
        AWAY,
    )

    assert len(result.lineups) == 0
    assert result.diagnostics["overfilled_intervals"] == 1


def test_duplicate_active_player_stint_is_flagged():
    stints = complete_lineups()

    stints.append(make_stint(HOME, "H1"))

    result = reconstruct_lineups(
        stints,
        GAME_ID,
        HOME,
        AWAY,
    )

    assert result.diagnostics["duplicate_player_intervals"] == 1
    assert len(result.lineups) == 0


def test_extra_team_is_rejected():
    stints = complete_lineups()
    stints.append(make_stint("THIRD_TEAM", "X1"))

    with pytest.raises(ValueError, match="exactly the home and away"):
        reconstruct_lineups(
            stints,
            GAME_ID,
            HOME,
            AWAY,
        )


def test_wrong_game_id_is_rejected():
    stints = complete_lineups()

    stints[0] = make_stint(
        HOME,
        "H1",
        game_id="OTHER_GAME",
    )

    with pytest.raises(ValueError, match="requested game"):
        reconstruct_lineups(
            stints,
            GAME_ID,
            HOME,
            AWAY,
        )
