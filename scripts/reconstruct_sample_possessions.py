import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from nba_sim.data.contracts.events import PlayByPlayEvent
from nba_sim.data.normalization.possession_parser import (
    reconstruct_possessions,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_ROOT = PROJECT_ROOT / "data" / "raw" / "nba_catalog"
PROCESSED_ROOT = PROJECT_ROOT / "data" / "processed" / "nba_catalog"
REPORT_ROOT = PROJECT_ROOT / "artifacts" / "reports"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Reconstruct possessions for a selected NBA game.")
    parser.add_argument(
        "--game-id",
        type=str,
        required=True,
        help="NBA game ID to process.",
    )
    return parser.parse_args()


def load_game_manifest(game_id: str) -> dict:
    manifests = sorted(RAW_ROOT.glob("season=*/game_id=*/manifest.json"))

    matches = [path for path in manifests if path.parent.name == f"game_id={game_id}"]

    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly one manifest for game {game_id}, found {len(matches)}."
        )

    return json.loads(matches[0].read_text(encoding="utf-8"))


def load_events(path: Path) -> list[PlayByPlayEvent]:
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")

    events: list[PlayByPlayEvent] = []

    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        if not line.strip():
            continue

        try:
            event = PlayByPlayEvent.model_validate_json(line)
        except Exception as exc:
            raise ValueError(f"Invalid event at JSONL line {line_number}: {exc}") from exc

        events.append(event)

    if not events:
        raise ValueError("No events found in input file.")

    return events


def main() -> None:
    args = parse_args()
    manifest = load_game_manifest(args.game_id)

    game = manifest["game"]
    game_id = str(game["game_id"])
    season = int(game["season"])

    home_team_id = str(game["home_team_id"])
    away_team_id = str(game["away_team_id"])

    input_path = PROCESSED_ROOT / f"season={season}" / f"game_id={game_id}" / "game_events.jsonl"

    output_path = REPORT_ROOT / f"possession_reconstruction_{game_id}.json"

    print("=" * 65)
    print("THE ANSWER - POSSESSION RECONSTRUCTION")
    print("=" * 65)

    print(f"\nGame: {game_id}")
    print(f"Season: {season}")
    print(f"Home team: {home_team_id}")
    print(f"Away team: {away_team_id}")
    print(f"\nInput: {input_path}")

    events = load_events(input_path)

    print(f"Loaded events: {len(events)}")

    result = reconstruct_possessions(
        events,
        home_team_id=home_team_id,
        away_team_id=away_team_id,
    )

    possessions = result.possessions

    points_by_team: defaultdict[str, int] = defaultdict(int)
    possessions_by_team: Counter[str] = Counter()
    outcomes_by_team: defaultdict[str, Counter[str]] = defaultdict(Counter)

    for possession in possessions:
        points_by_team[possession.offense_team_id] += possession.points_scored
        possessions_by_team[possession.offense_team_id] += 1
        outcomes_by_team[possession.offense_team_id][possession.outcome.value] += 1

    for team_id, points in result.administrative_points_by_team.items():
        points_by_team[team_id] += points

    final_home_score = next(
        (event.home_score for event in reversed(events) if event.home_score is not None),
        None,
    )

    final_away_score = next(
        (event.away_score for event in reversed(events) if event.away_score is not None),
        None,
    )

    expected_scores = {
        home_team_id: final_home_score,
        away_team_id: final_away_score,
    }

    point_reconciliation = {}

    for team_id, expected in expected_scores.items():
        reconstructed = points_by_team.get(team_id, 0)

        point_reconciliation[team_id] = {
            "possession_and_administrative_points": reconstructed,
            "play_by_play_final_score": expected,
            "matches": (reconstructed == expected if expected is not None else None),
        }

    diagnostic_counts = Counter(diagnostic.code for diagnostic in result.diagnostics)

    possessions_by_period = Counter(possession.start_period for possession in possessions)

    report = {
        "game_id": game_id,
        "season": season,
        "home_team_id": home_team_id,
        "away_team_id": away_team_id,
        "raw_event_count": len(events),
        "possession_count": len(possessions),
        "final_score": {
            "home": final_home_score,
            "away": final_away_score,
        },
        "possession_points_by_team": dict(points_by_team),
        "administrative_points_by_team": dict(result.administrative_points_by_team),
        "administrative_free_throw_sequences": (result.administrative_free_throw_sequences),
        "possessions_by_team": dict(possessions_by_team),
        "outcomes_by_team": {team_id: dict(counts) for team_id, counts in outcomes_by_team.items()},
        "possessions_by_start_period": dict(possessions_by_period),
        "point_reconciliation": point_reconciliation,
        "all_team_points_reconciled": all(
            item["matches"] is True for item in point_reconciliation.values()
        ),
        "diagnostic_count": len(result.diagnostics),
        "diagnostic_counts": dict(diagnostic_counts),
        "diagnostic_examples": [
            {
                "event_sequence": item.event_sequence,
                "code": item.code,
                "message": item.message,
            }
            for item in result.diagnostics[:30]
        ],
        "possessions": [
            {
                "sequence": possession.possession_sequence,
                "offense_team_id": possession.offense_team_id,
                "defense_team_id": possession.defense_team_id,
                "start_period": possession.start_period,
                "end_period": possession.end_period,
                "start_event_sequence": possession.start_event_sequence,
                "end_event_sequence": possession.end_event_sequence,
                "points_scored": possession.points_scored,
                "outcome": possession.outcome.value,
                "is_second_chance": possession.is_second_chance,
            }
            for possession in possessions
        ],
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)

    output_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print("\nPOSSESSION SUMMARY")
    print("-" * 45)
    print(f"Total possessions: {len(possessions)}")

    print("\nPossessions by team:")
    print(f"Home ({home_team_id}): {possessions_by_team[home_team_id]}")
    print(f"Away ({away_team_id}): {possessions_by_team[away_team_id]}")

    print("\nPossessions by period:")
    for period, count in sorted(possessions_by_period.items()):
        period_label = f"OT {period - 4}" if period > 4 else f"Period {period}"
        print(f"{period_label:<15} {count}")

    print("\nPoints reconciliation:")
    print(f"Home: reconstructed {points_by_team[home_team_id]} | actual {final_home_score}")
    print(f"Away: reconstructed {points_by_team[away_team_id]} | actual {final_away_score}")

    print("\nOutcomes:")
    for team_id, counts in outcomes_by_team.items():
        print(f"\nTeam {team_id}:")
        for outcome, count in sorted(counts.items()):
            print(f"  {outcome:<25} {count}")

    print("\nDIAGNOSTICS")
    print("-" * 45)
    print(f"Total diagnostics: {len(result.diagnostics)}")

    for code, count in diagnostic_counts.most_common():
        print(f"{code:<35} {count}")

    print(f"\nAll team points reconciled: {report['all_team_points_reconciled']}")
    print(f"Report saved: {output_path}")
    print("\nPOSSESSION RECONSTRUCTION COMPLETED")


if __name__ == "__main__":
    main()
