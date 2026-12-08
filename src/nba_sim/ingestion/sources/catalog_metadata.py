from typing import Any

import httpx

CORE_DATASETS = (
    "game_events",
    "game_rotations",
    "games",
    "player_game_logs",
    "schedule",
)

SUPPORTING_DATASETS = (
    "player_game_status",
    "injury_report",
    "rosters_daily",
    "betting_lines",
    "player_season_stats",
    "team_game_logs",
)


def fetch_catalog_metadata(
    metadata_url: str,
    timeout_seconds: float = 30.0,
) -> dict[str, dict[str, Any]]:
    """Fetch and validate the public NBA catalog metadata."""

    try:
        response = httpx.get(
            metadata_url,
            timeout=httpx.Timeout(
                timeout_seconds,
                connect=10.0,
            ),
            follow_redirects=True,
        )
        response.raise_for_status()
        payload = response.json()

    except (httpx.HTTPError, ValueError) as error:
        raise RuntimeError(f"Could not retrieve NBA catalog metadata: {error}") from error

    datasets = payload.get("datasets")

    if not isinstance(datasets, dict):
        raise ValueError("Invalid catalog metadata: missing datasets object.")

    return datasets


def build_source_audit(
    datasets: dict[str, dict[str, Any]],
    first_season: int,
    last_season: int,
) -> dict[str, Any]:
    """Check historical coverage of the required datasets."""

    if first_season > last_season:
        raise ValueError("First season cannot exceed last season.")

    audited_datasets = {}

    for tier, dataset_names in (
        ("core", CORE_DATASETS),
        ("supporting", SUPPORTING_DATASETS),
    ):
        for name in dataset_names:
            metadata = datasets.get(name)

            if metadata is None:
                audited_datasets[name] = {
                    "tier": tier,
                    "available": False,
                    "covers_full_target_range": False,
                }
                continue

            source_first = int(metadata["first_season"])
            source_last = int(metadata["last_season"])

            covers_full_range = source_first <= first_season and source_last >= last_season

            audited_datasets[name] = {
                "tier": tier,
                "available": True,
                "source": metadata.get("source"),
                "first_season": source_first,
                "last_season": source_last,
                "seasons": metadata.get("seasons"),
                "updated": metadata.get("updated"),
                "covers_full_target_range": covers_full_range,
            }

    core_complete = all(
        audited_datasets[name]["available"] and audited_datasets[name]["covers_full_target_range"]
        for name in CORE_DATASETS
    )

    return {
        "target_range": {
            "first_season_end_year": first_season,
            "last_season_end_year": last_season,
        },
        "primary_core_coverage_complete": core_complete,
        "datasets": audited_datasets,
    }
