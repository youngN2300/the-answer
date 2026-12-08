import argparse
import json
from pathlib import Path

from nba_sim.data.contracts.player_stints import PlayerRotationStint
from nba_sim.data.normalization.lineup_reconstruction import reconstruct_lineups

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_ROOT = PROJECT_ROOT / "data" / "raw" / "nba_catalog"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Reconstruct five-player lineups for a selected NBA game."
    )
    parser.add_argument(
        "--game-id",
        type=str,
        required=True,
        help="NBA game ID to process.",
    )
    return parser.parse_args()


def load_game_manifest(game_id: str) -> tuple[Path, dict]:
    manifests = sorted(RAW_ROOT.glob("season=*/game_id=*/manifest.json"))

    matches = [path for path in manifests if path.parent.name == f"game_id={game_id}"]

    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly one manifest for game {game_id}, found {len(matches)}."
        )

    manifest_path = matches[0]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    return manifest_path.parent, manifest


def load_rotation_stints(path: Path) -> list[PlayerRotationStint]:
    if not path.exists():
        raise FileNotFoundError(f"Rotation input file not found: {path}")

    stints: list[PlayerRotationStint] = []

    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        if not line.strip():
            continue

        try:
            stints.append(PlayerRotationStint.model_validate_json(line))
        except Exception as exc:
            raise ValueError(f"Invalid rotation stint at JSONL line {line_number}: {exc}") from exc

    if not stints:
        raise ValueError("No player rotation stints found in input file.")

    return stints


def main() -> None:
    args = parse_args()

    raw_game_dir, manifest = load_game_manifest(args.game_id)

    game = manifest["game"]
    game_id = str(game["game_id"])
    season = int(game["season"])
    home_team_id = str(game["home_team_id"])
    away_team_id = str(game["away_team_id"])

    game_dir = (
        PROJECT_ROOT
        / "data"
        / "processed"
        / "nba_catalog"
        / f"season={season}"
        / f"game_id={game_id}"
    )

    input_path = game_dir / "player_rotation_stints.jsonl"
    output_path = game_dir / "lineup_stints.jsonl"

    report_path = PROJECT_ROOT / "artifacts" / "reports" / f"lineup_reconstruction_{game_id}.json"

    print("=" * 65)
    print("THE ANSWER - LINEUP RECONSTRUCTION")
    print("=" * 65)

    stints = load_rotation_stints(input_path)

    result = reconstruct_lineups(
        stints=stints,
        game_id=game_id,
        home_team_id=home_team_id,
        away_team_id=away_team_id,
    )

    lineups = result.lineups
    unique_players = {stint.player_id for stint in stints}

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as file:
        for lineup in lineups:
            file.write(
                json.dumps(
                    lineup.model_dump(mode="json"),
                    ensure_ascii=False,
                )
                + "\n"
            )

    report = {
        "game_id": game_id,
        "season": season,
        "home_team_id": home_team_id,
        "away_team_id": away_team_id,
        "player_rotation_stint_count": len(stints),
        "unique_players": len(unique_players),
        "lineup_count": len(lineups),
        "diagnostics": result.diagnostics,
        "output_file": str(output_path.relative_to(PROJECT_ROOT)),
    }

    report_path.parent.mkdir(parents=True, exist_ok=True)

    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"\nGame: {game_id}")
    print(f"Season: {season}")
    print(f"Home team: {home_team_id}")
    print(f"Away team: {away_team_id}")
    print(f"Player stints: {len(stints)}")
    print(f"Unique players: {len(unique_players)}")
    print(f"Reconstructed lineup stints: {len(lineups)}")

    print("\nDiagnostics:")
    for key, value in result.diagnostics.items():
        if key == "invalid_intervals":
            print(f"  {key}: {len(value)}")
        else:
            print(f"  {key}: {value}")

    print(f"\nSaved: {output_path}")
    print(f"Report: {report_path}")
    print("\nLINEUP RECONSTRUCTION COMPLETED")


if __name__ == "__main__":
    main()
