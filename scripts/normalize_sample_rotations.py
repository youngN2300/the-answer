import argparse
import json
from collections import Counter
from pathlib import Path

import polars as pl

from nba_sim.data.normalization.rotation_adapter import adapt_rotation_frame

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_ROOT = PROJECT_ROOT / "data" / "raw" / "nba_catalog"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Normalize player rotations for a selected NBA game."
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
    print("THE ANSWER - ROTATION NORMALIZATION")
    print("=" * 65)

    print(f"\nGame ID: {game_id}")
    print(f"Season: {season}")

    raw_path = game_dir / "game_rotations.parquet"
    frame = pl.read_parquet(raw_path)

    stints = adapt_rotation_frame(
        frame=frame,
        source=manifest["source"],
    )

    output_dir = (
        PROJECT_ROOT
        / "data"
        / "processed"
        / "nba_catalog"
        / f"season={season}"
        / f"game_id={game_id}"
    )

    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / "player_rotation_stints.jsonl"

    with output_path.open("w", encoding="utf-8") as file:
        for stint in stints:
            file.write(
                json.dumps(
                    stint.model_dump(mode="json"),
                    ensure_ascii=False,
                )
                + "\n"
            )

    team_counts = Counter(stint.team_id for stint in stints)
    quality_counts = Counter(str(stint.matches_box_score).lower() for stint in stints)

    report = {
        "game_id": game_id,
        "season": season,
        "source": manifest["source"],
        "raw_rotation_count": frame.height,
        "canonical_rotation_count": len(stints),
        "unique_players": len({stint.player_id for stint in stints}),
        "team_stint_counts": dict(team_counts),
        "matches_box_score_counts": dict(quality_counts),
        "timeline_start_ms": min(stint.in_game_elapsed_ms for stint in stints),
        "timeline_end_ms": max(stint.out_game_elapsed_ms for stint in stints),
        "output_file": str(output_path.relative_to(PROJECT_ROOT)),
    }

    report_path = PROJECT_ROOT / "artifacts" / "reports" / f"rotation_normalization_{game_id}.json"

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print(f"\nRaw records: {frame.height}")
    print(f"Canonical stints: {len(stints)}")
    print(f"Unique players: {report['unique_players']}")

    print("\nStints per team:")
    for team_id, count in sorted(team_counts.items()):
        print(f"  {team_id}: {count}")

    print("\nBox score quality:")
    for status, count in quality_counts.items():
        print(f"  {status}: {count}")

    print(f"\nSaved: {output_path}")
    print(f"Report: {report_path}")

    print("\nROTATION NORMALIZATION COMPLETED")


if __name__ == "__main__":
    main()
