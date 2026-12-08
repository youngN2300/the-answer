from enum import StrEnum


class SeasonType(StrEnum):
    PRESEASON = "preseason"
    REGULAR_SEASON = "regular_season"
    PLAY_IN = "play_in"
    PLAYOFFS = "playoffs"
    OTHER = "other"


class GameStatus(StrEnum):
    SCHEDULED = "scheduled"
    LIVE = "live"
    FINAL = "final"
    POSTPONED = "postponed"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


class EventType(StrEnum):
    PERIOD_START = "period_start"
    PERIOD_END = "period_end"

    SHOT_MADE = "shot_made"
    SHOT_MISSED = "shot_missed"
    FREE_THROW = "free_throw"

    REBOUND = "rebound"
    TURNOVER = "turnover"
    STEAL = "steal"
    BLOCK = "block"
    FOUL = "foul"

    SUBSTITUTION = "substitution"
    TIMEOUT = "timeout"
    JUMP_BALL = "jump_ball"
    VIOLATION = "violation"

    EJECTION = "ejection"
    INSTANT_REPLAY = "instant_replay"
    HEAVE = "heave"

    OTHER = "other"


class ShotOutcome(StrEnum):
    MADE = "made"
    MISSED = "missed"


class PossessionOutcome(StrEnum):
    MADE_FIELD_GOAL = "made_field_goal"
    DEFENSIVE_REBOUND = "defensive_rebound"
    TURNOVER = "turnover"
    FREE_THROWS = "free_throws"
    PERIOD_END = "period_end"
    OTHER = "other"
