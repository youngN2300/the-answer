import json
from pathlib import Path
from typing import Any

import polars as pl

PROJECT_ROOT = Path(__file__).resolve().parents[1]

SEASON = 2024

SAMPLE_ROOT = PROJECT_ROOT / "data" / "raw" / "nba_catalog" / f"season={SEASON}"

REPORT_PATH = PROJECT_ROOT / "artifacts" / "reports" / "sample_game_inspection.json"


def load_sample_directory() -> tuple[Path, dict[str, Any]]:
    """Locate the extracted game and read its source manifest."""

    manifests = sorted(SAMPLE_ROOT.glob("game_id=*/manifest.json"))

    if not manifests:
        raise FileNotFoundError(f"No extracted game found under {SAMPLE_ROOT}")

    if len(manifests) > 1:
        raise RuntimeError(
            "Multiple sample games found. Select one game explicitly before inspection."
        )

    manifest_path = manifests[0]
    game_dir = manifest_path.parent

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    return game_dir, manifest


def inspect_schema(df: pl.DataFrame) -> list[dict[str, Any]]:
    """Report columns, data types and missing values."""

    report = []

    for column, dtype in df.schema.items():
        null_count = df[column].null_count()

        report.append(
            {
                "column": column,
                "dtype": str(dtype),
                "null_count": null_count,
                "null_percentage": round(
                    null_count / max(df.height, 1) * 100,
                    2,
                ),
            }
        )

    return report


def frequency_report(
    df: pl.DataFrame,
    column: str,
    limit: int = 40,
) -> list[dict[str, Any]]:
    """Return the most frequent values of a column."""

    if column not in df.columns:
        return []

    return df.group_by(column).len().sort("len", descending=True).head(limit).to_dicts()


def time_summary(
    df: pl.DataFrame,
    column: str,
) -> dict[str, Any] | None:
    """Inspect a numeric time column without assuming its units."""

    if column not in df.columns:
        return None

    values = df[column].drop_nulls()

    if values.len() == 0:
        return {
            "dtype": str(df.schema[column]),
            "non_null_values": 0,
        }

    return {
        "dtype": str(df.schema[column]),
        "null_count": df[column].null_count(),
        "min": values.min(),
        "max": values.max(),
        "unique_non_null": values.n_unique(),
    }


def selected_sample(
    df: pl.DataFrame,
    columns: list[str],
    limit: int = 12,
    sort_by: str | None = None,
) -> list[dict[str, Any]]:
    """Return a small sample containing only available columns."""

    available = [column for column in columns if column in df.columns]

    sample = df

    if sort_by and sort_by in available:
        sample = sample.sort(sort_by)

    return sample.select(available).head(limit).to_dicts()


def main() -> None:
    game_dir, manifest = load_sample_directory()

    print("=" * 70)
    print("THE ANSWER - RAW DATA INSPECTION")
    print("=" * 70)

    game = manifest["game"]
    game_id = str(game["game_id"])

    print(f"\nGame ID: {game_id}")
    print(f"Date: {game['game_date']}")
    print(f"Season: {game['season']}")
    print(f"Game type: {game['game_type']}")

    datasets = {
        "game_events": pl.read_parquet(game_dir / "game_events.parquet"),
        "game_rotations": pl.read_parquet(game_dir / "game_rotations.parquet"),
        "player_game_logs": pl.read_parquet(game_dir / "player_game_logs.parquet"),
    }

    report: dict[str, Any] = {
        "game": game,
        "datasets": {},
    }

    for name, df in datasets.items():
        print(f"\n{'=' * 70}")
        print(f"DATASET: {name}")
        print("=" * 70)

        print(f"Rows: {df.height:,}")
        print(f"Columns: {len(df.columns)}")

        schema = inspect_schema(df)

        print("\nSCHEMA:")
        for column in schema:
            print(
                f"  {column['column']:<25} "
                f"{column['dtype']:<12} "
                f"nulls={column['null_count']:<5} "
                f"({column['null_percentage']}%)"
            )

        report["datasets"][name] = {
            "rows": df.height,
            "columns": len(df.columns),
            "schema": schema,
        }

    events = datasets["game_events"]

    print("\n" + "=" * 70)
    print("EVENT ANALYSIS")
    print("=" * 70)

    event_analysis = {
        "action_type_counts": frequency_report(
            events,
            "action_type",
        ),
        "sub_type_counts": frequency_report(
            events,
            "sub_type",
        ),
        "shot_result_counts": frequency_report(
            events,
            "shot_result",
        ),
        "event_time": time_summary(events, "time"),
        "action_id_unique_count": (
            events["action_id"].n_unique() if "action_id" in events.columns else None
        ),
        "action_number_unique_count": (
            events["action_number"].n_unique() if "action_number" in events.columns else None
        ),
        "action_id_duplicates": (
            events.height - events["action_id"].n_unique()
            if "action_id" in events.columns
            else None
        ),
        "sample": selected_sample(
            events,
            [
                "action_id",
                "action_number",
                "period",
                "time",
                "team_id",
                "person_id",
                "action_type",
                "sub_type",
                "shot_result",
                "shot_value",
                "pts",
                "home_score",
                "away_score",
            ],
            limit=15,
            sort_by="action_id",
        ),
    }

    report["datasets"]["game_events"]["analysis"] = event_analysis

    print("\nACTION TYPES:")
    for item in event_analysis["action_type_counts"]:
        print(f"  {str(item.get('action_type')):<25} {item['len']}")

    print("\nSUB TYPES:")
    for item in event_analysis["sub_type_counts"]:
        print(f"  {str(item.get('sub_type')):<35} {item['len']}")

    print("\nEVENT TIME:")
    print(json.dumps(event_analysis["event_time"], indent=2, default=str))

    print("\nROTATION ANALYSIS")

    rotations = datasets["game_rotations"]

    rotation_analysis = {
        "in_time": time_summary(rotations, "in_time"),
        "out_time": time_summary(rotations, "out_time"),
        "matches_box_score": frequency_report(
            rotations,
            "matches_box_score",
        ),
        "team_stint_counts": (
            rotations.group_by("team_id")
            .agg(
                pl.len().alias("stint_rows"),
                pl.col("player_id").n_unique().alias("unique_players"),
            )
            .sort("team_id")
            .to_dicts()
        ),
        "sample": selected_sample(
            rotations,
            [
                "team_id",
                "player_id",
                "period",
                "in_time",
                "out_time",
                "pts",
                "plus_minus",
                "matches_box_score",
            ],
            limit=15,
            sort_by="in_time",
        ),
    }

    report["datasets"]["game_rotations"]["analysis"] = rotation_analysis

    print("\nIN TIME:")
    print(json.dumps(rotation_analysis["in_time"], indent=2, default=str))

    print("\nOUT TIME:")
    print(json.dumps(rotation_analysis["out_time"], indent=2, default=str))

    print("\nMATCHES BOX SCORE:")
    print(
        json.dumps(
            rotation_analysis["matches_box_score"],
            indent=2,
            default=str,
        )
    )

    print("\nSTINTS PER TEAM:")
    print(
        json.dumps(
            rotation_analysis["team_stint_counts"],
            indent=2,
            default=str,
        )
    )

    print("\nPLAYER GAME LOGS ANALYSIS")

    logs = datasets["player_game_logs"]

    logs_analysis = {
        "minutes": time_summary(logs, "min"),
        "player_count": (logs["player_id"].n_unique() if "player_id" in logs.columns else None),
        "team_player_counts": (
            logs.group_by("team_id")
            .agg(
                pl.len().alias("players_in_game_logs"),
                pl.col("player_id").n_unique().alias("unique_players"),
            )
            .sort("team_id")
            .to_dicts()
        ),
        "sample": selected_sample(
            logs,
            [
                "player_id",
                "team_id",
                "min",
                "pts",
                "reb",
                "ast",
                "tov",
                "plus_minus",
                "usg_pct",
                "poss",
            ],
            limit=15,
            sort_by="team_id",
        ),
    }

    report["datasets"]["player_game_logs"]["analysis"] = logs_analysis

    print("\nMINUTES COLUMN:")
    print(
        json.dumps(
            logs_analysis["minutes"],
            indent=2,
            default=str,
        )
    )

    print("\nPLAYER COUNTS:")
    print(
        json.dumps(
            logs_analysis["team_player_counts"],
            indent=2,
            default=str,
        )
    )

    REPORT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    REPORT_PATH.write_text(
        json.dumps(report, indent=2, default=str),
        encoding="utf-8",
    )

    print("\n" + "=" * 70)
    print("RAW DATA INSPECTION COMPLETED")
    print(f"Report: {REPORT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
