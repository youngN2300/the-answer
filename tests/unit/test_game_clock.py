import pytest

from nba_sim.data.normalization.game_clock import (
    elapsed_seconds_to_ms,
    period_clock_remaining_ms,
)


def test_elapsed_seconds_to_ms():
    assert elapsed_seconds_to_ms(12.5) == 12_500


def test_first_quarter_remaining():
    assert period_clock_remaining_ms(1, 600.0) == 120_000


def test_first_quarter_end():
    assert period_clock_remaining_ms(1, 720.0) == 0


def test_second_quarter_start():
    assert period_clock_remaining_ms(2, 720.0) == 720_000


def test_first_overtime_start():
    assert period_clock_remaining_ms(5, 2880.0) == 300_000


def test_overtime_clock():
    assert period_clock_remaining_ms(5, 2885.0) == 295_000


def test_missing_game_clock():
    assert period_clock_remaining_ms(1, None) is None


def test_negative_elapsed_time_is_invalid():
    with pytest.raises(ValueError):
        elapsed_seconds_to_ms(-1.0)


def test_elapsed_time_outside_period_is_invalid():
    with pytest.raises(ValueError):
        period_clock_remaining_ms(1, 800.0)
