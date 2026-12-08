import argparse
import json
from collections import Counter
from pathlib import Path

import polars as pl

from nba_sim.data.normalization.event_adapter import adapt_event_frame

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_ROOT = PROJECT_ROOT / "data" / "raw" / "nba_catalog"
OUTPUT_ROOT = PROJECT_ROOT / "data" / "processed" / "nba_catalog"
REPORT_ROOT = PROJECT_ROOT / "artifacts" / "reports"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Normalize play-by-play events for a selected NBA game."
    )
    parser.add_argument(
        "--game-id",
        type=str,
        default=None,
        help="Specific NBA game ID to normalize.",
    )
    return parser.parse_args()


def find_sample_game(game_id: str | None) -> tuple[Path, dict]:
    manifests = sorted(RAW_ROOT.glob("season=*/game_id=*/manifest.json"))

    if game_id is not None:
        manifests = [path for path in manifests if path.parent.name == f"game_id={game_id}"]

    if len(manifests) != 1:
        available = [
            path.parent.name.removeprefix("game_id=")
            for path in sorted(RAW_ROOT.glob("season=*/game_id=*/manifest.json"))
        ]

        if game_id is not None:
            raise RuntimeError(
                f"Expected exactly one manifest for game {game_id}, found {len(manifests)}."
            )

        raise RuntimeError(
            f"Expected exactly one sample manifest, found {len(manifests)}. "
            f"Pass --game-id to select one. Available games: {available}"
        )

    manifest_path = manifests[0]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    return manifest_path.parent, manifest


def main() -> None:
    args = parse_args()
    game_dir, manifest = find_sample_game(args.game_id)

    game = manifest["game"]
    game_id = str(game["game_id"])
    season = int(game["season"])

    print("=" * 65)
    print("THE ANSWER - EVENT NORMALIZATION")
    print("=" * 65)

    raw_path = game_dir / "game_events.parquet"
    raw_events = pl.read_parquet(raw_path)

    print(f"\nGame ID: {game_id}")
    print(f"Season: {season}")
    print(f"Raw events: {raw_events.height:,}")

    canonical_events = adapt_event_frame(
        frame=raw_events,
        source=manifest["source"],
    )

    event_counts = Counter(event.event_type.value for event in canonical_events)

    elapsed_missing = sum(event.elapsed_game_ms is None for event in canonical_events)

    unknown_events = event_counts.get("other", 0)

    output_dir = OUTPUT_ROOT / f"season={season}" / f"game_id={game_id}"
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / "game_events.jsonl"

    with output_path.open("w", encoding="utf-8") as file:
        for event in canonical_events:
            record = event.model_dump(mode="json")
            file.write(json.dumps(record, ensure_ascii=False) + "\n")

    report = {
        "game_id": game_id,
        "season": season,
        "source": manifest["source"],
        "raw_event_count": raw_events.height,
        "canonical_event_count": len(canonical_events),
        "event_type_counts": dict(event_counts),
        "unknown_event_count": unknown_events,
        "missing_elapsed_time_count": elapsed_missing,
        "first_event_sequence": (canonical_events[0].event_sequence if canonical_events else None),
        "last_event_sequence": (canonical_events[-1].event_sequence if canonical_events else None),
        "first_event_score": (
            {
                "home": canonical_events[0].home_score,
                "away": canonical_events[0].away_score,
            }
            if canonical_events
            else None
        ),
        "last_event_score": (
            {
                "home": canonical_events[-1].home_score,
                "away": canonical_events[-1].away_score,
            }
            if canonical_events
            else None
        ),
        "output_file": str(output_path.relative_to(PROJECT_ROOT)),
    }

    report_path = REPORT_ROOT / f"event_normalization_{game_id}.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)

    report_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print("\nEVENT COUNTS")
    print("-" * 45)

    for event_type, count in sorted(event_counts.items()):
        print(f"{event_type:<25} {count:>5}")

    print("\nVALIDATION SUMMARY")
    print("-" * 45)
    print(f"Raw events: {raw_events.height}")
    print(f"Canonical events: {len(canonical_events)}")
    print(f"Unknown events: {unknown_events}")
    print(f"Missing game clocks: {elapsed_missing}")

    print("\nFinal event score:")
    print(report["last_event_score"])

    print("\nSaved:")
    print(output_path)
    print(report_path)

    print("\nNORMALIZATION COMPLETED")


if __name__ == "__main__":
    main()
