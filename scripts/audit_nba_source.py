import json
import tomllib
from pathlib import Path

from nba_sim.ingestion.sources.catalog_metadata import (
    CORE_DATASETS,
    build_source_audit,
    fetch_catalog_metadata,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]

CONFIG_PATH = PROJECT_ROOT / "configs" / "data_sources" / "nba_sources.toml"

REPORT_PATH = PROJECT_ROOT / "artifacts" / "reports" / "nba_source_audit.json"


def main() -> None:
    with CONFIG_PATH.open("rb") as file:
        config = tomllib.load(file)

    coverage = config["coverage"]
    source = config["primary"]

    print("THE ANSWER - Historical Data Source Audit")
    print("=" * 55)

    print(f"Source: {source['name']}")
    print(f"Target: {coverage['first_season_end_year']}-{coverage['last_season_end_year']}")

    print("\nFetching catalog metadata...")

    metadata = fetch_catalog_metadata(
        metadata_url=source["metadata_url"],
    )

    report = build_source_audit(
        datasets=metadata,
        first_season=coverage["first_season_end_year"],
        last_season=coverage["last_season_end_year"],
    )

    print("\nCORE DATASETS")
    print("-" * 55)

    for name in CORE_DATASETS:
        item = report["datasets"][name]

        if not item["available"]:
            status = "MISSING"
            coverage_text = "not available"
        else:
            status = "AVAILABLE"
            coverage_text = f"{item['first_season']}-{item['last_season']}"

        print(f"{name:<22} {status:<12} {coverage_text}")

    print("\nSUPPORTING DATASETS")
    print("-" * 55)

    for name, item in report["datasets"].items():
        if item["tier"] != "supporting":
            continue

        if item["available"]:
            print(f"{name:<22} AVAILABLE     {item['first_season']}-{item['last_season']}")
        else:
            print(f"{name:<22} MISSING")

    REPORT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    REPORT_PATH.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print("\n" + "=" * 55)

    if report["primary_core_coverage_complete"]:
        print("SUCCESS: All core datasets cover the target range.")
    else:
        print("WARNING: Some core datasets have incomplete coverage.")

    print(f"Report saved to: {REPORT_PATH}")


if __name__ == "__main__":
    main()
