import pytest

from nba_sim.ingestion.sources.catalog_metadata import (
    CORE_DATASETS,
    build_source_audit,
)


def make_complete_metadata():
    return {
        name: {
            "source": "stats",
            "first_season": 1997,
            "last_season": 2027,
            "seasons": 31,
            "updated": "2026-12-08T04:37:12Z",
        }
        for name in CORE_DATASETS
    }


def test_complete_core_coverage():
    report = build_source_audit(
        datasets=make_complete_metadata(),
        first_season=2008,
        last_season=2027,
    )

    assert report["primary_core_coverage_complete"] is True


def test_incomplete_core_coverage():
    metadata = make_complete_metadata()
    metadata["game_events"]["last_season"] = 2025

    report = build_source_audit(
        datasets=metadata,
        first_season=2008,
        last_season=2027,
    )

    assert report["primary_core_coverage_complete"] is False


def test_missing_dataset_is_detected():
    metadata = make_complete_metadata()
    del metadata["game_rotations"]

    report = build_source_audit(
        datasets=metadata,
        first_season=2008,
        last_season=2027,
    )

    assert report["datasets"]["game_rotations"]["available"] is False
    assert report["primary_core_coverage_complete"] is False


def test_invalid_season_range():
    with pytest.raises(ValueError):
        build_source_audit(
            datasets=make_complete_metadata(),
            first_season=2027,
            last_season=2008,
        )
