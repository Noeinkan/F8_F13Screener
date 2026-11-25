"""Wall-clock schedule for the SEC poller.

The three daily runs are civil times in an IANA timezone (default
America/New_York). They do not follow the server's local zone. ZoneInfo
applies the Eastern Time daylight-saving rules, so 09:00 is UTC-5 in winter
and UTC-4 in summer without a second configuration.

Naive datetimes are read as already being in that zone. That keeps tests
independent of the host clock. A real UTC or host-local instant must be
passed timezone-aware; ``datetime.now(schedule.zone)`` is the production clock.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from enum import Enum
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_POLL_TIMES = "09:00,12:00,18:00"
DEFAULT_POLL_TIMEZONE = "America/New_York"


class Verdict(Enum):
    """What the reporter should do about the poller right now."""

    OK = "ok"
    IN_PROGRESS = "in_progress"
    DEGRADED = "degraded"
    DEAD = "dead"
    MISSED = "missed"
    FAILED = "failed"
    NEVER_STARTED = "never_started"


@dataclass(frozen=True)
class PollerView:
    """The health-file fields the schedule judgment needs. Duck-typed on Health."""

    alive_at: Optional[datetime] = None
    last_cycle_at: Optional[datetime] = None
    last_attempt_at: Optional[datetime] = None
    run_started_at: Optional[datetime] = None
    consecutive_errors: int = 0
    last_attempt_kind: Optional[str] = None


@dataclass(frozen=True)
class PollSchedule:
    times: tuple[time, ...]
    zone: ZoneInfo

    @classmethod
    def parse(cls, times_raw: str, timezone_name: str) -> "PollSchedule":
        name = (timezone_name or "").strip()
        if not name:
            raise ValueError("F13F_POLL_TIMEZONE è vuoto")
        try:
            zone = ZoneInfo(name)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Fuso orario sconosciuto in F13F_POLL_TIMEZONE: {name}") from exc

        parts = [part.strip() for part in (times_raw or "").split(",") if part.strip()]
        if not parts:
            raise ValueError("F13F_POLL_TIMES è vuoto")
        parsed: list[time] = []
        for part in parts:
            try:
                parsed.append(datetime.strptime(part, "%H:%M").time())
            except ValueError as exc:
                raise ValueError(
                    f"Orario non valido in F13F_POLL_TIMES: {part!r} (atteso HH:MM)"
                ) from exc
        times = tuple(sorted(set(parsed)))
        return cls(times=times, zone=zone)

    @property
    def timezone_name(self) -> str:
        return getattr(self.zone, "key", None) or str(self.zone)

    def label(self) -> str:
        return ",".join(moment.strftime("%H:%M") for moment in self.times)

    def to_zone(self, moment: datetime) -> datetime:
        if moment.tzinfo is None:
            return moment.replace(tzinfo=self.zone)
        return moment.astimezone(self.zone)

    def _on(self, day, clock: time) -> datetime:
        return datetime.combine(day, clock, tzinfo=self.zone)

    def latest_slot(self, now: datetime) -> datetime:
        """Most recent scheduled instant at or before ``now``."""
        local = self.to_zone(now)
        done = [self._on(local.date(), clock) for clock in self.times if self._on(local.date(), clock) <= local]
        if done:
            return done[-1]
        yesterday = local.date() - timedelta(days=1)
        return self._on(yesterday, self.times[-1])

    def next_slot(self, now: datetime) -> datetime:
        """Next scheduled instant strictly after ``now``."""
        local = self.to_zone(now)
        for clock in self.times:
            slot = self._on(local.date(), clock)
            if slot > local:
                return slot
        tomorrow = local.date() + timedelta(days=1)
        return self._on(tomorrow, self.times[0])

    def due_slot(self, now: datetime, grace: timedelta) -> datetime:
        """Latest slot whose run should already have finished.

        A slot is still in progress until ``grace`` has elapsed, so the slot
        that must already be on disk is the one before it.
        """
        local = self.to_zone(now)
        latest = self.latest_slot(local)
        if local < latest + grace:
            return self.latest_slot(latest - timedelta(microseconds=1))
        return latest

    def should_poll_now(
        self,
        now: datetime,
        last_cycle_at: Optional[datetime],
        last_attempt_at: Optional[datetime],
    ) -> bool:
        """True when this slot has not been attempted yet.

        A degraded or crashed attempt counts: the next try is the next slot,
        not an immediate retry. No attempt at all (a fresh install, or a
        reboot that killed a run before it recorded one) means run now, which
        is the catch-up after downtime.
        """
        moments = [
            self.to_zone(moment)
            for moment in (last_cycle_at, last_attempt_at)
            if moment is not None
        ]
        if not moments:
            return True
        return max(moments) < self.latest_slot(now)


def _as_zone(schedule: PollSchedule, moment: Optional[datetime]) -> Optional[datetime]:
    if moment is None:
        return None
    return schedule.to_zone(moment)


def _outcome_kind(view: PollerView, cycle: Optional[datetime], attempt: Optional[datetime]) -> str:
    """How the newest finished run ended.

    Files written before ``last_attempt_kind`` existed treated a positive
    error streak plus an attempt timestamp as a SEC outage. Keep that reading
    so a reporter upgrade does not forget an outage already on disk.
    """
    kind = view.last_attempt_kind
    if cycle is not None and (attempt is None or cycle > attempt):
        return "ok"
    if kind in ("ok", "degraded", "error"):
        return kind
    if view.consecutive_errors > 0 and attempt is not None:
        return "degraded"
    return "ok"


def judge_poller(
    view: PollerView,
    now: datetime,
    schedule: PollSchedule,
    stale: timedelta,
    grace: timedelta,
) -> tuple[Verdict, Optional[datetime]]:
    """Decide whether silence is the schedule, a SEC outage, or a dead process.

    Liveness (``alive_at``, refreshed while the process waits) is what catches
    a crash between slots. The age of the last SEC cycle is not: that age is
    hours by design. A slot with no finished run after ``grace`` is a missed
    run even if the process is still heartbeating.
    """
    now_z = schedule.to_zone(now)
    alive = _as_zone(schedule, view.alive_at)
    cycle = _as_zone(schedule, view.last_cycle_at)
    attempt = _as_zone(schedule, view.last_attempt_at)
    started = _as_zone(schedule, view.run_started_at)

    if cycle is None and attempt is None and started is None and alive is None:
        return Verdict.NEVER_STARTED, None

    beats = [moment for moment in (alive, cycle, attempt, started) if moment is not None]
    beat = max(beats) if beats else None
    process_alive = beat is not None and (now_z - beat).total_seconds() <= stale.total_seconds()

    running = (
        process_alive
        and started is not None
        and (cycle is None or started >= cycle)
        and (attempt is None or started >= attempt)
        and (now_z - started).total_seconds() <= stale.total_seconds()
    )
    if running:
        return Verdict.IN_PROGRESS, schedule.latest_slot(now_z)

    if cycle is None and attempt is None:
        return Verdict.NEVER_STARTED, None

    if not process_alive:
        return Verdict.DEAD, schedule.due_slot(now_z, grace)

    kind = _outcome_kind(view, cycle, attempt)
    finish = attempt if attempt is not None and (cycle is None or attempt >= cycle) else cycle

    def outcome_at(slot: datetime) -> Optional[str]:
        if finish is not None and finish >= slot:
            return kind
        return None

    due = schedule.due_slot(now_z, grace)
    latest = schedule.latest_slot(now_z)
    current = outcome_at(latest)
    if current == "ok":
        return Verdict.OK, latest
    if current == "degraded":
        return Verdict.DEGRADED, latest
    if current == "error":
        return Verdict.FAILED, latest

    if latest != due and now_z < latest + grace:
        previous = outcome_at(due)
        if previous == "ok":
            return Verdict.OK, due
        if previous == "degraded":
            return Verdict.DEGRADED, due
        if previous == "error":
            return Verdict.FAILED, due
        return Verdict.MISSED, due

    previous = outcome_at(due)
    if previous == "ok":
        return Verdict.OK, due
    if previous == "degraded":
        return Verdict.DEGRADED, due
    if previous == "error":
        return Verdict.FAILED, due
    return Verdict.MISSED, due
