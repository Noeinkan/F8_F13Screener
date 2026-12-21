"""Is the scheduled SEC poller keeping the data up to date?

The dashboard's "Last automatic update" line. It reads the health file that
``f8-screener`` writes and applies the same judgment as the Telegram alarms
(:func:`src.core.poll_schedule.judge_poller`), so the page and the chat cannot
disagree about whether a run was missed.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from typing import Optional

from src.core import notification_state
from src.core.poll_schedule import (
    DEFAULT_POLL_TIMES,
    DEFAULT_POLL_TIMEZONE,
    PollerView,
    PollSchedule,
    Verdict,
    judge_poller,
)

# Verdict -> (state the page colours by, what happened in plain words).
_OUTCOMES: dict[Verdict, tuple[str, str]] = {
    Verdict.OK: ("ok", "SEC was checked on schedule and every new filing was loaded."),
    Verdict.IN_PROGRESS: ("running", "The scheduled check of SEC is running now."),
    Verdict.DEGRADED: ("failed", "SEC could not be read for most funds. The next scheduled run tries again."),
    Verdict.FAILED: ("failed", "The last scheduled run stopped with an error. The next one tries again."),
    Verdict.MISSED: ("missed", "A scheduled run did not happen."),
    Verdict.DEAD: ("missed", "The program that checks SEC is not running (service f8-screener)."),
    Verdict.NEVER_STARTED: ("unknown", "No scheduled run has been recorded on this computer yet."),
}


def _minutes(name: str, default: int) -> timedelta:
    try:
        return timedelta(minutes=int(os.getenv(name) or default))
    except ValueError:
        return timedelta(minutes=default)


def _iso(moment: Optional[datetime], schedule: PollSchedule) -> Optional[str]:
    return schedule.to_zone(moment).isoformat() if moment else None


def data_updated_at() -> Optional[str]:
    """When the scheduled poller last finished a run (ISO time), or None if never recorded.

    The ``data_updated_at`` of the finance data contract (NOI-115 G4): the same
    moment the dashboard shows as "Last automatic update".
    """
    schedule = PollSchedule.parse(
        os.getenv("F13F_POLL_TIMES") or DEFAULT_POLL_TIMES,
        os.getenv("F13F_POLL_TIMEZONE") or DEFAULT_POLL_TIMEZONE,
    )
    return _iso(notification_state.read_health().last_cycle_at, schedule)


def status(now: Optional[datetime] = None) -> dict[str, object]:
    # Not Config.from_env(): that refuses to load without Telegram credentials,
    # which the API has no use for.
    schedule = PollSchedule.parse(
        os.getenv("F13F_POLL_TIMES") or DEFAULT_POLL_TIMES,
        os.getenv("F13F_POLL_TIMEZONE") or DEFAULT_POLL_TIMEZONE,
    )
    now = schedule.to_zone(now or datetime.now(schedule.zone))
    health = notification_state.read_health()
    verdict, _ = judge_poller(
        PollerView(
            alive_at=health.alive_at,
            last_cycle_at=health.last_cycle_at,
            last_attempt_at=health.last_attempt_at,
            run_started_at=health.run_started_at,
            consecutive_errors=health.consecutive_errors,
            last_attempt_kind=health.last_attempt_kind,
        ),
        now,
        schedule,
        _minutes("F13F_HEALTH_STALE_MINUTES", 30),
        _minutes("F13F_POLL_GRACE_MINUTES", 45),
    )
    state, detail = _OUTCOMES[verdict]
    return {
        "state": state,
        "detail": detail,
        "last_success_at": _iso(health.last_cycle_at, schedule),
        "last_attempt_at": _iso(health.last_attempt_at, schedule),
        # A stopped program has no next run to promise.
        "next_run_at": None
        if verdict in (Verdict.DEAD, Verdict.NEVER_STARTED)
        else _iso(schedule.next_slot(now), schedule),
    }
