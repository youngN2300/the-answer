import json
from pathlib import Path

import polars as pl

from nba_sim.data.validation.possession_event_audit import (
    audit_possession_events,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]

RAW_ROOT = PROJECT_ROOT / "data" / "raw" / "nba_catalog"

REPORT_ROOT = PROJECT_ROOT / "artifacts" / "reports"


def find_sample_game() -> tuple[Path, dict]:
    manifests = sorted(RAW_ROOT.glob("season=*/game_id=*/manifest.json"))

    if len(manifests) != 1:
        raise RuntimeError(f"Expected exactly one sample game, found {len(manifests)}.")

    manifest_path = manifests[0]

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    return manifest_path.parent, manifest


def main() -> None:
    game_dir, manifest = find_sample_game()

    game = manifest["game"]
    game_id = str(game["game_id"])

    frame = pl.read_parquet(game_dir / "game_events.parquet")

    report = audit_possession_events(
        frame=frame,
        home_team_id=str(game["home_team_id"]),
        away_team_id=str(game["away_team_id"]),
    )

    report["source"] = manifest["source"]
    report["season"] = game["season"]

    REPORT_ROOT.mkdir(parents=True, exist_ok=True)

    report_path = REPORT_ROOT / f"possession_event_audit_{game_id}.json"

    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print("=" * 65)
    print("THE ANSWER - POSSESSION EVENT AUDIT")
    print("=" * 65)

    print(f"\nGame: {game_id}")
    print(f"Raw events: {report['raw_event_count']}")

    print("\nACTION TYPES")
    print("-" * 45)

    for item in report["action_type_counts"]:
        print(f"{str(item['value']):<25} {item['count']:>5}")

    print("\nIMPORTANT SUBTYPES")
    print("-" * 45)

    for action_type in (
        "Free Throw",
        "Foul",
        "Rebound",
        "Turnover",
        "Violation",
    ):
        print(f"\n{action_type}:")

        values = report["subtype_counts"].get(action_type, [])

        for item in values:
            print(f"  {str(item['value']):<35} {item['count']}")

    print("\nEVENT QUALITY")
    print("-" * 45)
    print(f"Null action types: {report['null_action_type_count']}")
    print(f"Time ordering violations: {report['time_order_violation_count']}")
    print(f"Event points sum: {report['event_points_sum']}")
    print(f"Final score total: {report['final_score_total']}")
    print(f"Points total matches: {report['event_points_equal_final_score_total']}")
    print(f"Score transition mismatches: {report['score_transition_mismatch_count']}")

    print("\nFOCUS EVENT CONTEXTS")
    print("-" * 45)
    print(f"Context windows saved: {report['focus_event_context_count']}")

    print("\nNULL ACTION TYPE EVENTS")
    for event in report["null_action_type_events"]:
        print(f"  ID={event['action_id']} | {event['description']}")

    print(f"\nReport saved: {report_path}")
    print("\nPOSSESSION EVENT AUDIT COMPLETED")


if __name__ == "__main__":
    main()
