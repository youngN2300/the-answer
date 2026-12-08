import math

REGULATION_PERIOD_SECONDS = 12 * 60
OVERTIME_PERIOD_SECONDS = 5 * 60

SOURCE_TIME_TOLERANCE_SECONDS = 0.11


def period_duration_seconds(period: int) -> int:
    if period < 1:
        raise ValueError("Period must be >= 1.")

    if period <= 4:
        return REGULATION_PERIOD_SECONDS

    return OVERTIME_PERIOD_SECONDS


def period_start_elapsed_seconds(period: int) -> int:
    if period < 1:
        raise ValueError("Period must be >= 1.")

    if period <= 4:
        return (period - 1) * REGULATION_PERIOD_SECONDS

    return 4 * REGULATION_PERIOD_SECONDS + (period - 5) * OVERTIME_PERIOD_SECONDS


def elapsed_seconds_to_ms(
    elapsed_seconds: float | None,
) -> int | None:
    if elapsed_seconds is None:
        return None

    if not math.isfinite(elapsed_seconds):
        raise ValueError("Elapsed time must be finite.")

    if elapsed_seconds < 0:
        raise ValueError("Elapsed time cannot be negative.")

    return round(elapsed_seconds * 1000)


def period_clock_remaining_ms(
    period: int,
    elapsed_game_seconds: float | None,
) -> int | None:
    """
    Convert cumulative game-clock seconds into period clock remaining.

    Supports four 12-minute regulation periods and 5-minute
    overtime periods.
    """

    if elapsed_game_seconds is None:
        return None

    if not math.isfinite(elapsed_game_seconds):
        raise ValueError("Elapsed time must be finite.")

    if elapsed_game_seconds < 0:
        raise ValueError("Elapsed time cannot be negative.")

    duration = period_duration_seconds(period)
    period_start = period_start_elapsed_seconds(period)

    elapsed_in_period = elapsed_game_seconds - period_start

    if elapsed_in_period < -SOURCE_TIME_TOLERANCE_SECONDS:
        raise ValueError("Elapsed game time is before the selected period.")

    if elapsed_in_period > duration + SOURCE_TIME_TOLERANCE_SECONDS:
        raise ValueError("Elapsed game time exceeds the selected period.")

    elapsed_ms = round(elapsed_in_period * 1000)
    duration_ms = duration * 1000

    remaining_ms = duration_ms - elapsed_ms

    return max(0, min(duration_ms, remaining_ms))
