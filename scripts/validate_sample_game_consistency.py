import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import polars as pl

PROJECT_ROOT = Path(__file__).resolve().parents[1]

RAW_ROOT = PROJECT_ROOT / "data" / "raw" / "nba_catalog"

PROCESSED_ROOT = PROJECT_ROOT / "data" / "processed" / "nba_catalog"

REPORT_ROOT = PROJECT_ROOT / "artifacts" / "reports"

MINUTES_TOLERANCE_SECONDS = 6.0
PLAYER_TIME_TOLERANCE_MS = 1


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    """Load JSON Lines records."""

    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate historical NBA game data consistency.")
    parser.add_argument(
        "--game-id",
        type=str,
        required=True,
        help="NBA game ID to validate.",
    )
    return parser.parse_args()


def find_sample_game(game_id: str) -> tuple[Path, Path, dict]:
    manifests = sorted(RAW_ROOT.glob("season=*/game_id=*/manifest.json"))

    matches = [path for path in manifests if path.parent.name == f"game_id={game_id}"]

    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly one manifest for game {game_id}, found {len(matches)}."
        )

    manifest_path = matches[0]
    game_dir = manifest_path.parent

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    game = manifest["game"]

    processed_dir = PROCESSED_ROOT / f"season={game['season']}" / f"game_id={game['game_id']}"

    return game_dir, processed_dir, manifest


def add_check(
    checks: list[dict[str, Any]],
    name: str,
    passed: bool,
    details: Any,
) -> None:
    checks.append(
        {
            "name": name,
            "passed": bool(passed),
            "details": details,
        }
    )


def main() -> None:
    args = parse_args()
    game_dir, processed_dir, manifest = find_sample_game(args.game_id)

    game = manifest["game"]
    game_id = str(game["game_id"])

    print("=" * 70)
    print("THE ANSWER - HISTORICAL DATA CONSISTENCY")
    print("=" * 70)

    rotations = pl.read_parquet(game_dir / "game_rotations.parquet")

    player_logs = pl.read_parquet(game_dir / "player_game_logs.parquet")

    events = load_jsonl(processed_dir / "game_events.jsonl")

    lineups = load_jsonl(processed_dir / "lineup_stints.jsonl")

    checks: list[dict[str, Any]] = []

    # ---------------------------------------------------------
    # 1. Source quality
    # ---------------------------------------------------------

    all_rotation_flags_true = rotations["matches_box_score"].all()

    add_check(
        checks,
        "all_rotation_records_match_box_score",
        all_rotation_flags_true,
        {
            "records": rotations.height,
            "true_records": int(rotations["matches_box_score"].sum()),
        },
    )

    # ---------------------------------------------------------
    # 2. Aggregate player rotation statistics
    # ---------------------------------------------------------

    rotation_aggregates = (
        rotations.with_columns((pl.col("out_time") - pl.col("in_time")).alias("rotation_seconds"))
        .group_by(["team_id", "player_id"])
        .agg(
            pl.col("rotation_seconds").sum(),
            pl.col("pts").sum().alias("rotation_points"),
            pl.col("plus_minus").sum().alias("rotation_plus_minus"),
        )
    )

    log_records = player_logs.to_dicts()

    rotation_map = {
        (str(row["team_id"]), str(row["player_id"])): row for row in rotation_aggregates.to_dicts()
    }

    log_map = {(str(row["team_id"]), str(row["player_id"])): row for row in log_records}

    rotation_keys = set(rotation_map)
    log_keys = set(log_map)

    player_sets_match = rotation_keys == log_keys

    add_check(
        checks,
        "rotation_players_match_player_game_logs",
        player_sets_match,
        {
            "rotation_players": len(rotation_keys),
            "box_score_players": len(log_keys),
            "missing_from_rotations": sorted(log_keys - rotation_keys),
            "missing_from_box_score": sorted(rotation_keys - log_keys),
        },
    )

    # ---------------------------------------------------------
    # 3. Player minutes, points and plus-minus comparison
    # ---------------------------------------------------------

    player_comparisons = []

    for key in sorted(rotation_keys | log_keys):
        rotation = rotation_map.get(key)
        log = log_map.get(key)

        if rotation is None or log is None:
            continue

        rotation_seconds = float(rotation["rotation_seconds"])

        box_score_seconds = float(log["min"]) * 60

        minutes_difference = abs(rotation_seconds - box_score_seconds)

        rotation_points = int(rotation["rotation_points"])
        box_score_points = int(log["pts"])

        rotation_plus_minus = int(rotation["rotation_plus_minus"])

        box_score_plus_minus = int(log["plus_minus"])

        player_comparisons.append(
            {
                "team_id": key[0],
                "player_id": key[1],
                "rotation_minutes_seconds": round(rotation_seconds, 3),
                "box_score_minutes_seconds": round(box_score_seconds, 3),
                "minutes_difference_seconds": round(minutes_difference, 3),
                "rotation_points": rotation_points,
                "box_score_points": box_score_points,
                "points_match": rotation_points == box_score_points,
                "rotation_plus_minus": rotation_plus_minus,
                "box_score_plus_minus": box_score_plus_minus,
                "plus_minus_match": (rotation_plus_minus == box_score_plus_minus),
            }
        )

    minutes_ok = bool(player_comparisons) and all(
        item["minutes_difference_seconds"] <= MINUTES_TOLERANCE_SECONDS
        for item in player_comparisons
    )

    points_ok = bool(player_comparisons) and all(
        item["points_match"] for item in player_comparisons
    )

    add_check(
        checks,
        "player_minutes_within_tolerance",
        minutes_ok,
        {
            "tolerance_seconds": MINUTES_TOLERANCE_SECONDS,
            "max_difference_seconds": max(
                (item["minutes_difference_seconds"] for item in player_comparisons),
                default=None,
            ),
        },
    )

    add_check(
        checks,
        "player_points_match_box_scores",
        points_ok,
        {
            "players_checked": len(player_comparisons),
            "mismatches": [item for item in player_comparisons if not item["points_match"]],
        },
    )

    plus_minus_mismatches = [item for item in player_comparisons if not item["plus_minus_match"]]

    # Informational only: box score sources can disagree.
    plus_minus_summary = {
        "players_checked": len(player_comparisons),
        "mismatches": len(plus_minus_mismatches),
        "records": plus_minus_mismatches,
        "affects_core_validation": False,
    }

    # ---------------------------------------------------------
    # 4. Team scoring reconciliation
    # ---------------------------------------------------------

    rotation_team_points = {
        str(row["team_id"]): int(row["pts"])
        for row in (rotations.group_by("team_id").agg(pl.col("pts").sum()).to_dicts())
    }

    log_team_points = {
        str(row["team_id"]): int(row["pts"])
        for row in (player_logs.group_by("team_id").agg(pl.col("pts").sum()).to_dicts())
    }

    last_event = max(
        events,
        key=lambda event: event["event_sequence"],
    )

    final_scores = {
        str(game["home_team_id"]): int(last_event["home_score"]),
        str(game["away_team_id"]): int(last_event["away_score"]),
    }

    team_score_comparisons = {}

    for team_id, final_score in final_scores.items():
        rotation_points = rotation_team_points.get(team_id)
        log_points = log_team_points.get(team_id)

        team_score_comparisons[team_id] = {
            "final_event_score": final_score,
            "rotation_points": rotation_points,
            "player_log_points": log_points,
            "rotation_match": rotation_points == final_score,
            "player_log_match": log_points == final_score,
        }

    team_points_ok = all(
        values["rotation_match"] and values["player_log_match"]
        for values in team_score_comparisons.values()
    )

    add_check(
        checks,
        "team_points_match_final_score",
        team_points_ok,
        team_score_comparisons,
    )

    # ---------------------------------------------------------
    # 5. Lineup coverage and continuity
    # ---------------------------------------------------------

    ordered_lineups = sorted(
        lineups,
        key=lambda item: item["start_elapsed_game_ms"],
    )

    expected_duration_ms = max(
        event["elapsed_game_ms"] for event in events if event["elapsed_game_ms"] is not None
    )

    lineup_contiguous = bool(ordered_lineups)

    lineup_sizes_valid = bool(ordered_lineups)

    lineup_player_time_ms: dict[str, int] = defaultdict(int)

    previous_end = None

    for lineup in ordered_lineups:
        start = int(lineup["start_elapsed_game_ms"])
        end = int(lineup["end_elapsed_game_ms"])

        home_players = lineup["home_player_ids"]
        away_players = lineup["away_player_ids"]

        if end <= start:
            lineup_sizes_valid = False

        if (
            len(home_players) != 5
            or len(set(home_players)) != 5
            or len(away_players) != 5
            or len(set(away_players)) != 5
        ):
            lineup_sizes_valid = False

        if set(home_players) & set(away_players):
            lineup_sizes_valid = False

        if previous_end is not None and start != previous_end:
            lineup_contiguous = False

        previous_end = end

        duration = end - start

        for player_id in home_players:
            lineup_player_time_ms[player_id] += duration

        for player_id in away_players:
            lineup_player_time_ms[player_id] += duration

    lineup_full_coverage = (
        bool(ordered_lineups)
        and ordered_lineups[0]["start_elapsed_game_ms"] == 0
        and ordered_lineups[-1]["end_elapsed_game_ms"] == expected_duration_ms
        and lineup_contiguous
    )

    add_check(
        checks,
        "lineups_cover_entire_game_without_gaps",
        lineup_full_coverage,
        {
            "lineup_count": len(ordered_lineups),
            "game_duration_ms": expected_duration_ms,
            "covered_duration_ms": sum(
                item["end_elapsed_game_ms"] - item["start_elapsed_game_ms"]
                for item in ordered_lineups
            ),
            "contiguous": lineup_contiguous,
        },
    )

    add_check(
        checks,
        "every_lineup_is_valid_five_on_five",
        lineup_sizes_valid,
        {"lineup_count": len(ordered_lineups)},
    )

    # ---------------------------------------------------------
    # 6. Compare lineup player time with source rotation time
    # ---------------------------------------------------------

    rotation_player_time_ms = {}

    for row in rotation_aggregates.to_dicts():
        player_id = str(row["player_id"])

        rotation_player_time_ms[player_id] = rotation_player_time_ms.get(player_id, 0) + round(
            float(row["rotation_seconds"]) * 1000
        )

    lineup_time_comparisons = []

    for player_id in sorted(set(rotation_player_time_ms) | set(lineup_player_time_ms)):
        rotation_ms = rotation_player_time_ms.get(player_id, 0)
        lineup_ms = lineup_player_time_ms.get(player_id, 0)

        lineup_time_comparisons.append(
            {
                "player_id": player_id,
                "rotation_ms": rotation_ms,
                "lineup_ms": lineup_ms,
                "difference_ms": abs(rotation_ms - lineup_ms),
            }
        )

    lineup_player_time_ok = bool(lineup_time_comparisons) and all(
        item["difference_ms"] <= PLAYER_TIME_TOLERANCE_MS for item in lineup_time_comparisons
    )

    add_check(
        checks,
        "lineup_player_time_matches_rotation_stints",
        lineup_player_time_ok,
        {
            "tolerance_ms": PLAYER_TIME_TOLERANCE_MS,
            "max_difference_ms": max(item["difference_ms"] for item in lineup_time_comparisons),
        },
    )

    # ---------------------------------------------------------
    # 7. Final report
    # ---------------------------------------------------------

    passed_checks = sum(item["passed"] for item in checks)

    failed_checks = [item for item in checks if not item["passed"]]

    report = {
        "project": "THE ANSWER",
        "game_id": str(game_id),
        "season": game["season"],
        "game_type": game["game_type"],
        "final_scores": final_scores,
        "source_quality": {
            "rotation_records": rotations.height,
            "matches_box_score_all_true": bool(all_rotation_flags_true),
        },
        "lineup_reconstruction": {
            "lineup_count": len(ordered_lineups),
            "unique_players": len(rotation_keys),
            "timeline_duration_ms": expected_duration_ms,
        },
        "player_comparisons": player_comparisons,
        "plus_minus_review": plus_minus_summary,
        "checks": checks,
        "summary": {
            "passed": passed_checks,
            "failed": len(failed_checks),
            "success": not failed_checks,
        },
    }

    report_path = REPORT_ROOT / f"game_consistency_{game_id}.json"

    report_path.parent.mkdir(parents=True, exist_ok=True)

    report_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print("\nCONSISTENCY CHECKS")
    print("-" * 60)

    for item in checks:
        status = "PASS" if item["passed"] else "FAIL"
        print(f"{status:<8} {item['name']}")

    print("\nPLUS-MINUS REVIEW")
    print(f"Mismatches: {plus_minus_summary['mismatches']}")

    print("\nFINAL RESULT")
    print(f"Passed: {passed_checks}/{len(checks)}")
    print(f"Failed: {len(failed_checks)}")

    print(f"\nReport saved: {report_path}")

    if failed_checks:
        raise SystemExit("Consistency validation failed. Review the JSON report.")

    print("\nTHE ANSWER - DATA CONSISTENCY PASSED")


if __name__ == "__main__":
    main()
