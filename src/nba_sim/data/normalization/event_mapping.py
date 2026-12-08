import re

from nba_sim.data.contracts.enums import EventType, ShotOutcome

ACTION_TYPE_MAP = {
    "made shot": EventType.SHOT_MADE,
    "missed shot": EventType.SHOT_MISSED,
    "free throw": EventType.FREE_THROW,
    "rebound": EventType.REBOUND,
    "turnover": EventType.TURNOVER,
    "foul": EventType.FOUL,
    "substitution": EventType.SUBSTITUTION,
    "timeout": EventType.TIMEOUT,
    "jump ball": EventType.JUMP_BALL,
    "violation": EventType.VIOLATION,
    "ejection": EventType.EJECTION,
    "instant replay": EventType.INSTANT_REPLAY,
    "heave": EventType.HEAVE,
}


def normalize_text(value: str | None) -> str:
    """Normalize source text without changing its stored raw value."""

    if value is None:
        return ""

    return value.strip().casefold()


def classify_event_type(
    action_type: str | None,
    sub_type: str | None,
    description: str | None,
) -> EventType:
    """
    Convert the source action_type into a canonical EventType.

    For events without action_type, use explicit description
    markers for steals and blocks.
    """

    action = normalize_text(action_type)
    subtype = normalize_text(sub_type)
    description_text = description or ""

    if action == "period":
        if subtype == "start":
            return EventType.PERIOD_START

        if subtype == "end":
            return EventType.PERIOD_END

        return EventType.OTHER

    if action in ACTION_TYPE_MAP:
        return ACTION_TYPE_MAP[action]

    if not action:
        if re.search(r"\bSTEAL\b", description_text, re.IGNORECASE):
            return EventType.STEAL

        if re.search(r"\bBLOCK\b", description_text, re.IGNORECASE):
            return EventType.BLOCK

    return EventType.OTHER


def normalize_shot_outcome(
    action_type: str | None,
    shot_result: str | None,
) -> ShotOutcome | None:
    """
    Normalize an explicitly known shooting outcome.

    Do not infer a missed free throw only because points are zero.
    The original source result is preserved separately.
    """

    result = normalize_text(shot_result)
    action = normalize_text(action_type)

    if result == "made":
        return ShotOutcome.MADE

    if result == "missed":
        return ShotOutcome.MISSED

    if action == "made shot":
        return ShotOutcome.MADE

    if action == "missed shot":
        return ShotOutcome.MISSED

    return None
