from dataclasses import dataclass
from typing import Any

from nba_sim.data.contracts.lineups import LineupStint
from nba_sim.data.contracts.player_stints import PlayerRotationStint


@dataclass(frozen=True)
class LineupReconstructionResult:
    lineups: tuple[LineupStint, ...]
    diagnostics: dict[str, Any]


def reconstruct_lineups(
    stints: list[PlayerRotationStint],
    game_id: str,
    home_team_id: str,
    away_team_id: str,
) -> LineupReconstructionResult:
    """
    Reconstruct complete 5v5 lineups from player rotation intervals.

    Source intervals use cumulative game-clock milliseconds.
    Intervals follow the half-open convention [start, end).
    """

    if home_team_id == away_team_id:
        raise ValueError("Home and away teams must be different.")

    if not stints:
        raise ValueError("Cannot reconstruct lineups from empty stints.")

    game_ids = {stint.game_id for stint in stints}

    if game_ids != {game_id}:
        raise ValueError("All rotation records must belong to the requested game.")

    observed_teams = {stint.team_id for stint in stints}
    expected_teams = {home_team_id, away_team_id}

    if observed_teams != expected_teams:
        raise ValueError(
            "Rotation data must contain exactly the home and away teams. "
            f"Expected {expected_teams}, received {observed_teams}."
        )

    positive_stints = [
        stint for stint in stints if stint.out_game_elapsed_ms > stint.in_game_elapsed_ms
    ]

    if not positive_stints:
        raise ValueError("No positive-duration rotation intervals found.")

    boundaries = sorted(
        {
            boundary
            for stint in positive_stints
            for boundary in (
                stint.in_game_elapsed_ms,
                stint.out_game_elapsed_ms,
            )
        }
    )

    reconstructed: list[LineupStint] = []
    invalid_intervals: list[dict[str, Any]] = []

    diagnostics = {
        "total_timeline_intervals": 0,
        "valid_timeline_intervals": 0,
        "underfilled_intervals": 0,
        "overfilled_intervals": 0,
        "duplicate_player_intervals": 0,
        "covered_game_clock_ms": 0,
        "uncovered_game_clock_ms": 0,
    }

    current_start: int | None = None
    current_end: int | None = None
    current_key: tuple[tuple[str, ...], tuple[str, ...]] | None = None

    def flush_current_lineup() -> None:
        nonlocal current_start, current_end, current_key

        if current_start is None or current_end is None or current_key is None:
            return

        home_players, away_players = current_key

        reconstructed.append(
            LineupStint(
                game_id=game_id,
                stint_sequence=len(reconstructed) + 1,
                start_elapsed_game_ms=current_start,
                end_elapsed_game_ms=current_end,
                home_team_id=home_team_id,
                away_team_id=away_team_id,
                home_player_ids=home_players,
                away_player_ids=away_players,
            )
        )

        current_start = None
        current_end = None
        current_key = None

    for start_ms, end_ms in zip(
        boundaries,
        boundaries[1:],
        strict=False,
    ):
        if end_ms <= start_ms:
            continue

        diagnostics["total_timeline_intervals"] += 1

        # No substitution boundary can occur inside this interval.
        midpoint = (start_ms + end_ms) / 2

        active = [
            stint
            for stint in positive_stints
            if stint.in_game_elapsed_ms <= midpoint and midpoint < stint.out_game_elapsed_ms
        ]

        home_active = [stint.player_id for stint in active if stint.team_id == home_team_id]

        away_active = [stint.player_id for stint in active if stint.team_id == away_team_id]

        home_unique = tuple(sorted(set(home_active)))
        away_unique = tuple(sorted(set(away_active)))

        reasons = []

        if len(home_active) < 5 or len(away_active) < 5:
            diagnostics["underfilled_intervals"] += 1
            reasons.append("underfilled_lineup")

        if len(home_active) > 5 or len(away_active) > 5:
            diagnostics["overfilled_intervals"] += 1
            reasons.append("overfilled_lineup")

        if len(home_active) != len(home_unique) or len(away_active) != len(away_unique):
            diagnostics["duplicate_player_intervals"] += 1
            reasons.append("duplicate_player_stint")

        if set(home_unique) & set(away_unique):
            reasons.append("player_in_both_lineups")

        if (
            len(home_active) != 5
            or len(away_active) != 5
            or len(home_unique) != 5
            or len(away_unique) != 5
            or set(home_unique) & set(away_unique)
        ):
            flush_current_lineup()

            diagnostics["uncovered_game_clock_ms"] += end_ms - start_ms

            invalid_intervals.append(
                {
                    "start_elapsed_game_ms": start_ms,
                    "end_elapsed_game_ms": end_ms,
                    "home_active_records": len(home_active),
                    "home_unique_players": len(home_unique),
                    "away_active_records": len(away_active),
                    "away_unique_players": len(away_unique),
                    "reasons": reasons,
                }
            )

            continue

        diagnostics["valid_timeline_intervals"] += 1
        diagnostics["covered_game_clock_ms"] += end_ms - start_ms

        lineup_key = (home_unique, away_unique)

        # Merge adjacent intervals when neither team's lineup changes.
        if current_key == lineup_key and current_end == start_ms:
            current_end = end_ms
        else:
            flush_current_lineup()

            current_start = start_ms
            current_end = end_ms
            current_key = lineup_key

    flush_current_lineup()

    diagnostics["reconstructed_lineup_stints"] = len(reconstructed)

    return LineupReconstructionResult(
        lineups=tuple(reconstructed),
        diagnostics={
            **diagnostics,
            "invalid_intervals": invalid_intervals,
            "timeline_start_ms": boundaries[0],
            "timeline_end_ms": boundaries[-1],
        },
    )
