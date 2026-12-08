import argparse
import hashlib
import json
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from nba_sim.ingestion.sources.duckdb_catalog import (
    connect_to_nba_catalog,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_ROOT / "configs" / "data_sources" / "nba_sources.toml"
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "nba_catalog"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract a validated NBA game from the historical catalog."
    )

    parser.add_argument(
        "--season",
        type=int,
        default=2024,
        help="Season end year. Default: 2024.",
    )

    parser.add_argument(
        "--game-id",
        type=str,
        default=None,
        help="Extract a specific NBA game ID.",
    )

    parser.add_argument(
        "--require-overtime",
        action="store_true",
        help="Select only games containing at least one overtime period.",
    )

    return parser.parse_args()


def sha256_file(path: Path) -> str:
    """Calculate the SHA-256 checksum of a downloaded file."""

    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def select_sample_game(
    connection,
    season: int,
    require_overtime: bool = False,
    game_id: str | None = None,
):
    """Select a valid regular-season game with complete rotation records."""

    overtime_filter = ""

    if require_overtime:
        overtime_filter = """
          AND EXISTS (
              SELECT 1
              FROM nba.game_events AS ot
              WHERE ot.season = g.season
                AND ot.game_id = g.game_id
                AND TRY_CAST(ot.period AS INTEGER) > 4
          )
        """

    game_filter = ""
    query_params: list[object] = [season]

    if game_id is not None:
        game_filter = "AND g.game_id = ?"
        query_params.append(game_id)

    query = f"""
        SELECT
            g.season,
            g.game_id,
            g.game_date,
            g.game_type,
            g.home_team_id,
            g.away_team_id,
            g.neutral_site

        FROM nba.games AS g

        WHERE g.season = ?
          {game_filter}
          AND g.game_type = 'regular_season'
          AND g.home_team_id IS NOT NULL
          AND g.away_team_id IS NOT NULL

          AND EXISTS (
              SELECT 1
              FROM nba.game_events AS e
              WHERE e.season = g.season
                AND e.game_id = g.game_id
          )

          AND EXISTS (
              SELECT 1
              FROM nba.game_rotations AS r
              WHERE r.season = g.season
                AND r.game_id = g.game_id
              GROUP BY r.season, r.game_id
              HAVING BOOL_AND(r.matches_box_score)
          )

          {overtime_filter}

        ORDER BY g.game_date, g.game_id

        LIMIT 1
    """

    result = connection.execute(query, query_params).df()

    if result.empty:
        game_type = "overtime" if require_overtime else "valid"

        raise RuntimeError(f"No {game_type} regular-season game found for season {season}.")

    return result.iloc[0].to_dict()


def save_dataset(
    connection,
    dataset_name: str,
    season: int,
    game_id: str,
    output_dir: Path,
    order_by: str,
) -> dict:
    """Extract one dataset for a selected game and save as Parquet."""

    query = f"""
        SELECT *
        FROM nba.{dataset_name}
        WHERE season = ?
          AND game_id = ?
        ORDER BY {order_by}
    """

    frame = connection.execute(
        query,
        [season, game_id],
    ).df()

    if frame.empty:
        raise RuntimeError(f"No records returned for {dataset_name}, game {game_id}.")

    output_path = output_dir / f"{dataset_name}.parquet"

    frame.to_parquet(
        output_path,
        engine="pyarrow",
        compression="zstd",
        index=False,
    )

    return {
        "dataset": dataset_name,
        "rows": len(frame),
        "columns": list(frame.columns),
        "file": str(output_path.relative_to(PROJECT_ROOT)),
        "size_bytes": output_path.stat().st_size,
        "sha256": sha256_file(output_path),
    }


def main() -> None:
    args = parse_args()
    season = args.season
    require_overtime = args.require_overtime

    with CONFIG_PATH.open("rb") as file:
        config = tomllib.load(file)

    primary_source = config["primary"]
    catalog_url = primary_source["duckdb_catalog_url"]

    print("=" * 65)
    print("THE ANSWER - HISTORICAL GAME EXTRACTION")
    print("=" * 65)

    print(f"\nConnecting to: {catalog_url}")
    print(f"Season: {season}")
    print(f"Requested game ID: {args.game_id or 'Automatic selection'}")
    print(
        "Selection: regular-season game with overtime"
        if require_overtime
        else "Selection: earliest valid regular-season game"
    )

    connection = connect_to_nba_catalog(catalog_url)

    try:
        print("\nSelecting a valid game...")

        game = select_sample_game(
            connection=connection,
            season=season,
            require_overtime=require_overtime,
            game_id=args.game_id,
        )

        game_id = str(game["game_id"])

        overtime_rows = connection.execute(
            """
            SELECT DISTINCT TRY_CAST(period AS INTEGER)
            FROM nba.game_events
            WHERE season = ?
              AND game_id = ?
              AND TRY_CAST(period AS INTEGER) > 4
            ORDER BY 1
            """,
            [season, game_id],
        ).fetchall()

        overtime_periods = [row[0] for row in overtime_rows]

        print(f"\nSelected Game: {game_id}")
        print(f"Date: {game['game_date']}")
        print(f"Type: {game['game_type']}")
        print(f"Home team ID: {game['home_team_id']}")
        print(f"Away team ID: {game['away_team_id']}")
        print(f"Overtime periods: {overtime_periods or 'None'}")

        output_dir = RAW_DIR / f"season={season}" / f"game_id={game_id}"
        output_dir.mkdir(parents=True, exist_ok=True)

        datasets = (
            ("game_events", "action_id"),
            (
                "game_rotations",
                "team_id, player_id, in_time, out_time",
            ),
            (
                "player_game_logs",
                "team_id, player_id",
            ),
        )

        dataset_reports = []

        for dataset_name, order_by in datasets:
            print(f"\nExtracting {dataset_name}...")

            report = save_dataset(
                connection=connection,
                dataset_name=dataset_name,
                season=season,
                game_id=game_id,
                output_dir=output_dir,
                order_by=order_by,
            )

            dataset_reports.append(report)

            print(f"Rows: {report['rows']:,}")
            print(f"Columns: {len(report['columns'])}")
            print(f"File size: {report['size_bytes'] / 1024:.2f} KB")

        manifest = {
            "project": "THE ANSWER",
            "source": "billmill_nba_catalog",
            "catalog_url": catalog_url,
            "extracted_at_utc": datetime.now(UTC).isoformat(),
            "selection_criteria": {
                "season": season,
                "regular_season_only": True,
                "require_overtime": require_overtime,
            },
            "overtime_periods": overtime_periods,
            "game": game,
            "datasets": dataset_reports,
        }

        manifest_path = output_dir / "manifest.json"

        manifest_path.write_text(
            json.dumps(manifest, indent=2, default=str),
            encoding="utf-8",
        )

        print("\n" + "=" * 65)
        print("EXTRACTION COMPLETED SUCCESSFULLY")
        print(f"Output directory: {output_dir}")
        print(f"Manifest: {manifest_path}")
        print("=" * 65)

    finally:
        connection.close()


if __name__ == "__main__":
    main()
