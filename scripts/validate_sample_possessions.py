import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROCESSED_ROOT = PROJECT_ROOT / "data" / "processed" / "nba_catalog"
REPORT_ROOT = PROJECT_ROOT / "artifacts" / "reports"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Independently validate reconstructed NBA possessions."
    )
    parser.add_argument(
        "--game-id",
        required=True,
        help="NBA game ID to validate.",
    )
    return parser.parse_args()


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def is_technical_free_throw(event: dict[str, Any]) -> bool:
    text = " ".join(
        value or ""
        for value in (
            event.get("source_sub_type"),
            event.get("description"),
        )
    )
    return "technical" in text.casefold()


def get_free_throw_attempt(event: dict[str, Any]) -> tuple[int, int] | None:
    text = " ".join(
        value or ""
        for value in (
            event.get("source_sub_type"),
            event.get("description"),
        )
    )

    match = re.search(
        r"free\s*throw\s+(\d+)\s+of\s+(\d+)",
        text,
        re.IGNORECASE,
    )

    if match is None:
        return None

    attempt, total = int(match.group(1)), int(match.group(2))

    if total < 1 or attempt < 1 or attempt > total:
        return None

    return attempt, total


def independently_detect_second_chance(
    events: list[dict[str, Any]],
    offense_team_id: str,
) -> bool:
    """
    Detect an offensive rebound after a missed field goal or
    missed final regular free throw.

    Rebounds between non-final free throws and technical free throws
    are treated as administrative source records.
    """

    missed_field_goal_pending = False
    missed_final_free_throw_pending = False
    awaiting_next_free_throw = False
    skip_technical_rebound = False

    for event in events:
        event_type = event["event_type"]
        team_id = event.get("team_id")

        if event_type == "free_throw":
            if is_technical_free_throw(event):
                missed_field_goal_pending = False
                missed_final_free_throw_pending = False
                skip_technical_rebound = True
                continue

            attempt_info = get_free_throw_attempt(event)

            if attempt_info is None:
                missed_field_goal_pending = False
                missed_final_free_throw_pending = False
                awaiting_next_free_throw = False
                continue

            attempt, total = attempt_info
            missed_field_goal_pending = False

            if attempt < total:
                missed_final_free_throw_pending = False
                awaiting_next_free_throw = True
            else:
                awaiting_next_free_throw = False
                missed_final_free_throw_pending = (
                    team_id == offense_team_id and event.get("shot_outcome") == "missed"
                )

            continue

        if (
            event_type == "shot_missed"
            and team_id == offense_team_id
            and event.get("is_field_goal")
        ):
            missed_field_goal_pending = True
            missed_final_free_throw_pending = False
            continue

        if event_type == "shot_made" and team_id == offense_team_id:
            missed_field_goal_pending = False
            missed_final_free_throw_pending = False
            continue

        if event_type == "rebound":
            if skip_technical_rebound:
                skip_technical_rebound = False
                continue

            if awaiting_next_free_throw:
                continue

            if team_id == offense_team_id and (
                missed_field_goal_pending or missed_final_free_throw_pending
            ):
                return True

            missed_field_goal_pending = False
            missed_final_free_throw_pending = False
            continue

        # If the offense resumes control after a missed final FT
        # without a recorded rebound, the parser treats it as a
        # second-chance continuation.
        if missed_final_free_throw_pending and team_id == offense_team_id:
            if event_type in {
                "shot_made",
                "shot_missed",
                "turnover",
            }:
                return True

    return False


def terminal_event_matches(
    possession: dict[str, Any],
    end_event: dict[str, Any],
) -> bool | None:
    outcome = possession["outcome"]
    offense = possession["offense_team_id"]
    defense = possession["defense_team_id"]

    event_type = end_event["event_type"]
    team_id = end_event.get("team_id")

    if outcome == "made_field_goal":
        return event_type == "shot_made" and team_id == offense

    if outcome == "free_throws":
        return (
            event_type == "free_throw"
            and team_id == offense
            and not is_technical_free_throw(end_event)
        )

    if outcome == "defensive_rebound":
        return event_type == "rebound" and team_id == defense

    if outcome == "turnover":
        return event_type == "turnover" and team_id == offense

    if outcome == "period_end":
        return event_type == "period_end"

    # OTHER is reported for manual review rather than silently
    # classified as a pass or failure.
    return None


def main() -> None:
    args = parse_args()
    game_id = args.game_id

    game_dir = PROCESSED_ROOT / "season=2024" / f"game_id={game_id}"

    report = load_json(REPORT_ROOT / f"possession_reconstruction_{game_id}.json")
    events = load_jsonl(game_dir / "game_events.jsonl")

    possessions = report["possessions"]

    event_map = {event["event_sequence"]: event for event in events}

    point_errors = []
    second_chance_errors = []
    terminal_event_errors = []
    other_outcomes = []

    reconstructed_team_points: defaultdict[str, int] = defaultdict(int)

    for possession in possessions:
        start = possession["start_event_sequence"]
        end = possession["end_event_sequence"]
        offense = possession["offense_team_id"]

        if start >= end:
            point_errors.append(
                {
                    "possession": possession["sequence"],
                    "error": "Invalid event boundaries",
                }
            )
            continue

        # Convention: the start event is a shared possession
        # boundary. Scoring events belong to (start, end].
        relevant_events = [event for event in events if start < event["event_sequence"] <= end]

        scoring_events = [
            event
            for event in relevant_events
            if event.get("team_id") == offense
            and not (event["event_type"] == "free_throw" and is_technical_free_throw(event))
        ]

        independently_reconstructed_points = sum(
            event.get("points_scored", 0) for event in scoring_events
        )

        expected_points = possession["points_scored"]

        reconstructed_team_points[offense] += expected_points

        if independently_reconstructed_points != expected_points:
            point_errors.append(
                {
                    "possession": possession["sequence"],
                    "parser_points": expected_points,
                    "event_points": independently_reconstructed_points,
                }
            )

        expected_second_chance = independently_detect_second_chance(
            relevant_events,
            offense,
        )

        if possession["is_second_chance"] != expected_second_chance:
            second_chance_errors.append(
                {
                    "possession": possession["sequence"],
                    "parser_flag": possession["is_second_chance"],
                    "event_flag": expected_second_chance,
                }
            )

        end_event = event_map.get(end)

        if end_event is None:
            terminal_event_errors.append(
                {
                    "possession": possession["sequence"],
                    "error": f"Missing end event {end}",
                }
            )
        else:
            terminal_match = terminal_event_matches(
                possession,
                end_event,
            )

            if terminal_match is False:
                terminal_event_errors.append(
                    {
                        "possession": possession["sequence"],
                        "outcome": possession["outcome"],
                        "terminal_event": end_event["event_type"],
                        "terminal_team": end_event.get("team_id"),
                    }
                )

        if possession["outcome"] == "other":
            other_outcomes.append(
                {
                    "possession": possession["sequence"],
                    "start": start,
                    "end": end,
                }
            )

    home_id = report["home_team_id"]
    away_id = report["away_team_id"]

    admin_points = report["administrative_points_by_team"]
    final_score = report["final_score"]

    team_reconciliation = {
        home_id: (
            reconstructed_team_points[home_id] + admin_points.get(home_id, 0) == final_score["home"]
        ),
        away_id: (
            reconstructed_team_points[away_id] + admin_points.get(away_id, 0) == final_score["away"]
        ),
    }

    diagnostics = report["diagnostic_count"]

    checks = {
        "possession_point_attribution": len(point_errors) == 0,
        "second_chance_flags": len(second_chance_errors) == 0,
        "terminal_event_alignment": len(terminal_event_errors) == 0,
        "team_score_reconciliation": all(team_reconciliation.values()),
        "parser_diagnostics": diagnostics == 0,
    }

    print("=" * 65)
    print("THE ANSWER - INDEPENDENT POSSESSION VALIDATION")
    print("=" * 65)

    print(f"\nGame: {game_id}")
    print(f"Events: {len(events)}")
    print(f"Possessions: {len(possessions)}")

    print("\nVALIDATION CHECKS")
    print("-" * 50)

    for name, passed in checks.items():
        print(f"{'PASS' if passed else 'FAIL':<8} {name}")

    print("\nDETAILS")
    print("-" * 50)
    print(f"Point attribution errors: {len(point_errors)}")
    print(f"Second-chance flag errors: {len(second_chance_errors)}")
    print(f"Terminal event errors: {len(terminal_event_errors)}")
    print(f"Parser diagnostics: {diagnostics}")
    print(f"OTHER outcomes requiring review: {len(other_outcomes)}")

    print("\nTEAM SCORE RECONCILIATION")
    print("-" * 50)

    print(
        f"Home: {reconstructed_team_points[home_id]} possession points "
        f"+ {admin_points.get(home_id, 0)} administrative points "
        f"= {final_score['home']}"
    )
    print(
        f"Away: {reconstructed_team_points[away_id]} possession points "
        f"+ {admin_points.get(away_id, 0)} administrative points "
        f"= {final_score['away']}"
    )

    for label, errors in (
        ("POINT ERRORS", point_errors),
        ("SECOND-CHANCE ERRORS", second_chance_errors),
        ("TERMINAL EVENT ERRORS", terminal_event_errors),
    ):
        if errors:
            print(f"\n{label}:")
            for error in errors[:20]:
                print(error)

    if other_outcomes:
        print("\nOTHER OUTCOMES:")
        for item in other_outcomes:
            print(item)

    print("\nFINAL RESULT")
    print("-" * 50)

    passed = sum(checks.values())
    print(f"Passed: {passed}/{len(checks)}")

    if passed == len(checks):
        print("INDEPENDENT POSSESSION VALIDATION PASSED")
    else:
        raise SystemExit("Independent possession validation failed. Review the details.")


if __name__ == "__main__":
    main()
