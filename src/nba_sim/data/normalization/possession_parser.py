from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from nba_sim.data.contracts.enums import EventType, PossessionOutcome
from nba_sim.data.contracts.events import PlayByPlayEvent
from nba_sim.data.contracts.possessions import PossessionRecord


@dataclass(frozen=True)
class PossessionDiagnostic:
    event_sequence: int
    code: str
    message: str


@dataclass(frozen=True)
class PossessionParseResult:
    possessions: tuple[PossessionRecord, ...]
    administrative_points_by_team: dict[str, int]
    administrative_free_throw_sequences: tuple[int, ...]
    diagnostics: tuple[PossessionDiagnostic, ...]


@dataclass
class _PendingStart:
    event: PlayByPlayEvent
    offense_team_id: str | None


@dataclass
class _ActivePossession:
    start_event: PlayByPlayEvent
    offense_team_id: str
    defense_team_id: str

    points_scored: int = 0
    is_second_chance: bool = False

    missed_field_goal_pending: bool = False
    awaiting_nonfinal_free_throw: bool = False
    awaiting_final_free_throw_rebound: bool = False

    last_free_throw_event: PlayByPlayEvent | None = None


def _normalize(value: str | None) -> str:
    return (value or "").strip().casefold()


def _is_technical_free_throw(event: PlayByPlayEvent) -> bool:
    text = " ".join(
        filter(
            None,
            [event.source_sub_type, event.description],
        )
    )
    return "technical" in text.casefold()


def _is_technical_foul(event: PlayByPlayEvent) -> bool:
    subtype = _normalize(event.source_sub_type)
    description = _normalize(event.description)

    return subtype == "technical" or "t.foul" in description


def _is_away_from_play_foul(event: PlayByPlayEvent) -> bool:
    subtype = _normalize(event.source_sub_type)
    description = _normalize(event.description)

    return (
        "away from play" in subtype
        or "away from play" in description
        or "away.from.play" in description
    )


def _is_shooting_foul(event: PlayByPlayEvent) -> bool:
    subtype = _normalize(event.source_sub_type)
    description = _normalize(event.description)

    return subtype == "shooting" or "s.foul" in description


def _is_offensive_foul(event: PlayByPlayEvent) -> bool:
    subtype = _normalize(event.source_sub_type)
    description = _normalize(event.description)

    return "offensive" in subtype or "offensive charge" in description or "off.foul" in description


def _free_throw_attempt(
    event: PlayByPlayEvent,
) -> tuple[int, int] | None:
    text = " ".join(
        filter(
            None,
            [event.source_sub_type, event.description],
        )
    )

    match = re.search(
        r"free\s*throw\s+(\d+)\s+of\s+(\d+)",
        text,
        re.IGNORECASE,
    )

    if match is None:
        return None

    attempt = int(match.group(1))
    total = int(match.group(2))

    if total < 1 or attempt < 1 or attempt > total:
        return None

    return attempt, total


def _find_and_one_sequences(
    events: Sequence[PlayByPlayEvent],
) -> set[int]:
    """
    Find made field goals followed by a shooting foul and a
    regular free throw by the same scoring team.

    Administrative events and technical free throws may occur
    between the shooting foul and the regular free throw.
    """

    and_one_sequences: set[int] = set()

    ignored_events = {
        EventType.SUBSTITUTION,
        EventType.TIMEOUT,
        EventType.INSTANT_REPLAY,
        EventType.VIOLATION,
    }

    for index, shot in enumerate(events):
        if shot.event_type != EventType.SHOT_MADE:
            continue

        if shot.team_id is None:
            continue

        shooting_foul_found = False
        technical_ft_seen = False

        following_events = events[index + 1 : index + 13]

        for candidate in following_events:
            if candidate.period != shot.period:
                break

            if candidate.event_type in ignored_events:
                continue

            if candidate.event_type == EventType.FOUL:
                if _is_shooting_foul(candidate):
                    if candidate.team_id is None or candidate.team_id != shot.team_id:
                        shooting_foul_found = True
                        continue

                if shooting_foul_found and _is_technical_foul(candidate):
                    continue

                if shooting_foul_found:
                    break

                continue

            if candidate.event_type == EventType.FREE_THROW:
                if _is_technical_free_throw(candidate):
                    technical_ft_seen = True
                    continue

                if shooting_foul_found and candidate.team_id == shot.team_id:
                    and_one_sequences.add(shot.event_sequence)

                break

            if candidate.event_type == EventType.REBOUND and technical_ft_seen:
                continue

            if candidate.event_type in {
                EventType.SHOT_MADE,
                EventType.SHOT_MISSED,
                EventType.REBOUND,
                EventType.TURNOVER,
                EventType.JUMP_BALL,
                EventType.PERIOD_END,
            }:
                break

    return and_one_sequences


def reconstruct_possessions(
    events: Sequence[PlayByPlayEvent],
    *,
    home_team_id: str,
    away_team_id: str,
) -> PossessionParseResult:
    """
    Reconstruct offensive possessions from canonical play-by-play.

    Important rules:
    - Made field goals normally end a possession.
    - And-one sequences end after the associated free throw.
    - Offensive rebounds retain the current possession.
    - Defensive rebounds end the current possession.
    - Turnovers end the current possession.
    - Intermediate free throws do not end a possession.
    - A missed final free throw waits for its rebound.
    - Technical free throws are recorded separately.
    - Period endings close any active possession.

    Possession boundaries may share an event sequence because
    made shots, turnovers and defensive rebounds establish the
    transition to the next team's possession.
    """

    if home_team_id == away_team_id:
        raise ValueError("Home and away team IDs must be different.")

    if not events:
        return PossessionParseResult(
            possessions=(),
            administrative_points_by_team={},
            administrative_free_throw_sequences=(),
            diagnostics=(),
        )

    game_ids = {event.game_id for event in events}

    if len(game_ids) != 1:
        raise ValueError("Expected events from exactly one game.")

    ordered_events = sorted(
        events,
        key=lambda event: event.event_sequence,
    )

    sequences = [event.event_sequence for event in ordered_events]

    if len(sequences) != len(set(sequences)):
        raise ValueError("Duplicate event sequences detected.")

    and_one_sequences = _find_and_one_sequences(ordered_events)

    possessions: list[PossessionRecord] = []
    diagnostics: list[PossessionDiagnostic] = []

    administrative_points: defaultdict[str, int] = defaultdict(int)
    administrative_ft_sequences: list[int] = []

    active: _ActivePossession | None = None
    pending_start: _PendingStart | None = None
    pending_jump_ball: PlayByPlayEvent | None = None

    def add_diagnostic(
        event: PlayByPlayEvent,
        code: str,
        message: str,
    ) -> None:
        diagnostics.append(
            PossessionDiagnostic(
                event_sequence=event.event_sequence,
                code=code,
                message=message,
            )
        )

    def other_team(team_id: str) -> str | None:
        if team_id == home_team_id:
            return away_team_id

        if team_id == away_team_id:
            return home_team_id

        return None

    def start_active(
        event: PlayByPlayEvent,
        offense_team_id: str,
        *,
        use_pending: bool = True,
    ) -> None:
        nonlocal active, pending_start

        defense_team_id = other_team(offense_team_id)

        if defense_team_id is None:
            add_diagnostic(
                event,
                "unknown_offense_team",
                f"Unknown offense team ID: {offense_team_id}",
            )
            return

        start_event = event

        if use_pending and pending_start is not None:
            expected = pending_start.offense_team_id

            if expected is None or expected == offense_team_id:
                start_event = pending_start.event
            else:
                add_diagnostic(
                    event,
                    "pending_team_mismatch",
                    (f"Expected offense {expected}, but observed {offense_team_id}."),
                )

            pending_start = None

        active = _ActivePossession(
            start_event=start_event,
            offense_team_id=offense_team_id,
            defense_team_id=defense_team_id,
        )

    def close_active(
        event: PlayByPlayEvent,
        outcome: PossessionOutcome,
    ) -> None:
        nonlocal active

        if active is None:
            return

        if event.event_sequence < active.start_event.event_sequence:
            add_diagnostic(
                event,
                "invalid_possession_boundary",
                "Possession end precedes possession start.",
            )
            active = None
            return

        possessions.append(
            PossessionRecord(
                game_id=event.game_id,
                possession_sequence=len(possessions) + 1,
                offense_team_id=active.offense_team_id,
                defense_team_id=active.defense_team_id,
                start_period=active.start_event.period,
                end_period=event.period,
                start_event_sequence=active.start_event.event_sequence,
                end_event_sequence=event.event_sequence,
                start_clock_remaining_ms=(active.start_event.period_clock_remaining_ms),
                end_clock_remaining_ms=event.period_clock_remaining_ms,
                points_scored=active.points_scored,
                outcome=outcome,
                is_second_chance=active.is_second_chance,
            )
        )

        active = None

    def resolve_pending_jump_ball(
        offense_team_id: str,
        event: PlayByPlayEvent,
    ) -> None:
        nonlocal active, pending_start, pending_jump_ball

        if pending_jump_ball is None or active is None:
            return

        jump_ball_event = pending_jump_ball

        if offense_team_id == active.offense_team_id:
            # The offense retained possession after the jump ball.
            pending_jump_ball = None
            return

        if offense_team_id == active.defense_team_id:
            # The opposing team won the jump ball.
            close_active(
                jump_ball_event,
                PossessionOutcome.OTHER,
            )

            pending_start = _PendingStart(
                event=jump_ball_event,
                offense_team_id=offense_team_id,
            )

            pending_jump_ball = None
            return

        add_diagnostic(
            event,
            "jump_ball_team_unresolved",
            f"Could not resolve jump-ball possession for team {offense_team_id}.",
        )

    def activate_for_control_event(event: PlayByPlayEvent) -> bool:
        """
        Make sure a team-controlled event belongs to an active
        possession. Resolve missing final-FT rebounds conservatively.
        """

        nonlocal active, pending_start

        if event.team_id is None:
            add_diagnostic(
                event,
                "missing_event_team",
                "Possession-related event has no team ID.",
            )
            return False

        resolve_pending_jump_ball(event.team_id, event)

        if active is not None:
            if active.awaiting_final_free_throw_rebound:
                if event.team_id == active.offense_team_id:
                    active.awaiting_final_free_throw_rebound = False
                    active.is_second_chance = True

                    add_diagnostic(
                        event,
                        "missing_offensive_ft_rebound",
                        (
                            "The offense continued after a missed final "
                            "free throw without a recorded rebound event."
                        ),
                    )
                else:
                    last_ft = active.last_free_throw_event or event
                    previous_offense = active.offense_team_id

                    close_active(
                        last_ft,
                        PossessionOutcome.FREE_THROWS,
                    )

                    pending_start = _PendingStart(
                        event=last_ft,
                        offense_team_id=other_team(previous_offense),
                    )

            if active is not None and active.awaiting_nonfinal_free_throw:
                active.awaiting_nonfinal_free_throw = False

            if active is not None and event.team_id != active.offense_team_id:
                add_diagnostic(
                    event,
                    "unexpected_team_change",
                    (
                        "Possession changed without a recognized terminal "
                        "event. The previous possession is marked OTHER."
                    ),
                )

                close_active(event, PossessionOutcome.OTHER)

                pending_start = _PendingStart(
                    event=event,
                    offense_team_id=event.team_id,
                )

                start_active(
                    event,
                    event.team_id,
                    use_pending=False,
                )

            return active is not None

        expected_team = pending_start.offense_team_id if pending_start is not None else None

        if expected_team is not None and expected_team != event.team_id:
            add_diagnostic(
                event,
                "pending_team_mismatch",
                (f"Expected offense {expected_team}, but observed {event.team_id}."),
            )

            start_active(
                event,
                event.team_id,
                use_pending=False,
            )
        else:
            start_active(
                event,
                expected_team or event.team_id,
            )

        return active is not None

    def activate_for_foul(event: PlayByPlayEvent) -> None:
        """
        A foul's team ID normally identifies the fouling team,
        not the offensive team.
        """

        nonlocal active

        if _is_technical_foul(event):
            return

        if active is not None and pending_jump_ball is not None and event.team_id is not None:
            if _is_offensive_foul(event):
                inferred_offense = event.team_id
            else:
                inferred_offense = other_team(event.team_id)

            if inferred_offense is not None:
                resolve_pending_jump_ball(inferred_offense, event)

        if active is not None:
            return

        if pending_start is not None:
            expected_team = pending_start.offense_team_id

            if expected_team is not None:
                start_active(event, expected_team)
                return

        if event.team_id is None:
            add_diagnostic(
                event,
                "unresolved_foul_team",
                "Cannot infer possession from foul without a team ID.",
            )
            return

        if _is_offensive_foul(event):
            offense_team_id = event.team_id
        else:
            offense_team_id = other_team(event.team_id)

        if offense_team_id is None:
            add_diagnostic(
                event,
                "unresolved_foul_offense",
                "Cannot infer the offensive team from the foul.",
            )
            return

        start_active(event, offense_team_id)

    skip_administrative_rebound = False
    pending_away_from_play_ft = False
    pending_away_from_play_ft_team_id: str | None = None
    last_event: PlayByPlayEvent | None = None

    for event in ordered_events:
        last_event = event

        if skip_administrative_rebound:
            if event.event_type == EventType.REBOUND:
                skip_administrative_rebound = False
                continue

            if event.event_type not in {
                EventType.SUBSTITUTION,
                EventType.TIMEOUT,
                EventType.VIOLATION,
                EventType.INSTANT_REPLAY,
            }:
                skip_administrative_rebound = False

        if event.event_type == EventType.PERIOD_START:
            if active is not None:
                close_active(event, PossessionOutcome.PERIOD_END)

            pending_jump_ball = None
            pending_start = _PendingStart(
                event=event,
                offense_team_id=None,
            )
            continue

        if event.event_type == EventType.PERIOD_END:
            close_active(event, PossessionOutcome.PERIOD_END)
            pending_start = None
            pending_jump_ball = None
            continue

        if event.event_type == EventType.JUMP_BALL:
            if active is not None:
                # Wait for the next event that identifies the team
                # that actually gained control of the ball.
                pending_jump_ball = event
            else:
                # Opening tip or period-start jump ball.
                pending_jump_ball = None
                pending_start = _PendingStart(
                    event=event,
                    offense_team_id=None,
                )
            continue
        if event.event_type == EventType.FOUL:
            if _is_away_from_play_foul(event):
                pending_away_from_play_ft = True
                pending_away_from_play_ft_team_id = (
                    other_team(event.team_id) if event.team_id is not None else None
                )
                continue

            activate_for_foul(event)
            continue

        if event.event_type == EventType.SHOT_MADE:
            if not activate_for_control_event(event):
                continue

            assert active is not None

            active.points_scored += event.points_scored
            active.missed_field_goal_pending = False

            if event.event_sequence in and_one_sequences:
                continue

            offense_team_id = active.offense_team_id

            close_active(
                event,
                PossessionOutcome.MADE_FIELD_GOAL,
            )

            pending_start = _PendingStart(
                event=event,
                offense_team_id=other_team(offense_team_id),
            )
            continue

        if event.event_type == EventType.SHOT_MISSED:
            if not activate_for_control_event(event):
                continue

            assert active is not None
            active.missed_field_goal_pending = True
            continue

        if event.event_type == EventType.TURNOVER:
            if not activate_for_control_event(event):
                continue

            assert active is not None

            defense_team_id = active.defense_team_id

            close_active(
                event,
                PossessionOutcome.TURNOVER,
            )

            pending_start = _PendingStart(
                event=event,
                offense_team_id=defense_team_id,
            )
            continue

        if event.event_type == EventType.FREE_THROW:
            if pending_away_from_play_ft and not _is_technical_free_throw(event):
                expected_team = pending_away_from_play_ft_team_id

                pending_away_from_play_ft = False
                pending_away_from_play_ft_team_id = None

                if event.team_id is None:
                    add_diagnostic(
                        event,
                        "away_from_play_ft_missing_team",
                        "Away-from-play free throw has no team ID.",
                    )
                    administrative_ft_sequences.append(event.event_sequence)
                    skip_administrative_rebound = True
                    continue

                if expected_team is not None and event.team_id != expected_team:
                    add_diagnostic(
                        event,
                        "away_from_play_ft_team_mismatch",
                        (
                            f"Expected away-from-play free throw team "
                            f"{expected_team}, observed {event.team_id}."
                        ),
                    )
                else:
                    administrative_ft_sequences.append(event.event_sequence)
                    administrative_points[event.team_id] += event.points_scored
                    skip_administrative_rebound = True
                    continue

            if _is_technical_free_throw(event):
                administrative_ft_sequences.append(event.event_sequence)

                if event.team_id is None:
                    add_diagnostic(
                        event,
                        "technical_ft_missing_team",
                        "Technical free throw has no team ID.",
                    )
                else:
                    administrative_points[event.team_id] += event.points_scored

                skip_administrative_rebound = True
                continue

            if (
                active is not None
                and active.awaiting_final_free_throw_rebound
                and event.team_id == active.offense_team_id
            ):
                # A further free throw by the same team may be a retake.
                active.awaiting_final_free_throw_rebound = False

            if not activate_for_control_event(event):
                continue

            assert active is not None

            active.points_scored += event.points_scored

            attempt_info = _free_throw_attempt(event)

            if attempt_info is None:
                add_diagnostic(
                    event,
                    "unclassified_free_throw",
                    "Could not parse the free-throw attempt number.",
                )
                continue

            attempt, total_attempts = attempt_info
            active.last_free_throw_event = event

            if attempt < total_attempts:
                active.awaiting_nonfinal_free_throw = True
                active.awaiting_final_free_throw_rebound = False
                continue

            active.awaiting_nonfinal_free_throw = False

            if event.points_scored > 0:
                offense_team_id = active.offense_team_id

                close_active(
                    event,
                    PossessionOutcome.FREE_THROWS,
                )

                pending_start = _PendingStart(
                    event=event,
                    offense_team_id=other_team(offense_team_id),
                )
            else:
                active.awaiting_final_free_throw_rebound = True

            continue

        if event.event_type == EventType.REBOUND:
            if event.team_id is None:
                add_diagnostic(
                    event,
                    "rebound_missing_team",
                    "Cannot classify rebound without team ID.",
                )
                continue

            resolve_pending_jump_ball(event.team_id, event)

            if active is None:
                if pending_start is None:
                    add_diagnostic(
                        event,
                        "orphan_rebound",
                        "Rebound occurred without an active possession.",
                    )

                start_active(
                    event,
                    event.team_id,
                )
                continue

            if active.awaiting_nonfinal_free_throw:
                # The sample contains rebound rows between attempts.
                # Do not treat these as live-ball possession changes.
                continue

            if active.awaiting_final_free_throw_rebound:
                if event.team_id == active.offense_team_id:
                    active.is_second_chance = True
                    active.awaiting_final_free_throw_rebound = False
                    active.missed_field_goal_pending = False
                    continue

                if event.team_id == active.defense_team_id:
                    close_active(
                        event,
                        PossessionOutcome.DEFENSIVE_REBOUND,
                    )

                    start_active(
                        event,
                        event.team_id,
                        use_pending=False,
                    )
                    continue

                add_diagnostic(
                    event,
                    "unknown_final_ft_rebound_team",
                    "Rebound team is neither offense nor defense.",
                )
                continue

            if event.team_id == active.offense_team_id:
                if active.missed_field_goal_pending:
                    active.is_second_chance = True

                active.missed_field_goal_pending = False
                continue

            if event.team_id == active.defense_team_id:
                close_active(
                    event,
                    PossessionOutcome.DEFENSIVE_REBOUND,
                )

                start_active(
                    event,
                    event.team_id,
                    use_pending=False,
                )
                continue

            add_diagnostic(
                event,
                "unknown_rebound_team",
                "Rebound team is neither offense nor defense.",
            )
            continue

        # Substitutions, timeouts, steals, blocks, violations and
        # other administrative events do not independently end a
        # possession in this first parser version.

    if active is not None and last_event is not None:
        add_diagnostic(
            last_event,
            "unterminated_possession",
            "Input ended while a possession was still active.",
        )

        close_active(
            last_event,
            PossessionOutcome.OTHER,
        )

    return PossessionParseResult(
        possessions=tuple(possessions),
        administrative_points_by_team=dict(administrative_points),
        administrative_free_throw_sequences=tuple(administrative_ft_sequences),
        diagnostics=tuple(diagnostics),
    )
