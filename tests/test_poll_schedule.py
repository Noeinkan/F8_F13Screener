"""The three New York runs, and the judgment that keeps the gap between them quiet."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.core.poll_schedule import (
    DEFAULT_POLL_TIMES,
    DEFAULT_POLL_TIMEZONE,
    PollSchedule,
    PollerView,
    Verdict,
    judge_poller,
)

NY = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")


def schedule(times: str = DEFAULT_POLL_TIMES, zone: str = DEFAULT_POLL_TIMEZONE) -> PollSchedule:
    return PollSchedule.parse(times, zone)


def test_defaults_are_the_three_new_york_clocks():
    parsed = schedule()
    assert parsed.label() == "09:00,12:00,18:00"
    assert parsed.timezone_name == "America/New_York"


def test_times_are_sorted_deduped_and_tolerant_of_spaces():
    parsed = PollSchedule.parse("18:00, 09:00, 12:00, 09:00", "America/New_York")
    assert parsed.label() == "09:00,12:00,18:00"


def test_rejects_a_bad_clock_or_zone():
    with pytest.raises(ValueError, match="F13F_POLL_TIMES"):
        PollSchedule.parse("09:00,25:00", "America/New_York")
    with pytest.raises(ValueError, match="F13F_POLL_TIMEZONE"):
        PollSchedule.parse("09:00", "Not/AZone")
    with pytest.raises(ValueError, match="vuoto"):
        PollSchedule.parse("  ", "America/New_York")


def test_winter_and_summer_offsets_differ():
    """DST is the zone's job. 09:00 New York is not a fixed UTC instant."""
    winter = schedule().next_slot(datetime(2026, 1, 15, 8, 0, tzinfo=NY))
    summer = schedule().next_slot(datetime(2026, 7, 15, 8, 0, tzinfo=NY))
    assert winter == datetime(2026, 1, 15, 9, 0, tzinfo=NY)
    assert summer == datetime(2026, 7, 15, 9, 0, tzinfo=NY)
    assert winter.utcoffset() == timedelta(hours=-5)
    assert summer.utcoffset() == timedelta(hours=-4)
    assert winter.astimezone(UTC) == datetime(2026, 1, 15, 14, 0, tzinfo=UTC)
    assert summer.astimezone(UTC) == datetime(2026, 7, 15, 13, 0, tzinfo=UTC)


def test_spring_forward_and_fall_back_still_hit_the_same_wall_times():
    # 2026-03-08 and 2026-11-01 are the US transition Sundays. 02:00 jumps;
    # 09:00, 12:00 and 18:00 exist on both sides.
    parsed = schedule()
    spring = datetime(2026, 3, 8, 8, 0, tzinfo=NY)
    fall = datetime(2026, 11, 1, 8, 0, tzinfo=NY)
    assert [parsed.next_slot(spring).strftime("%H:%M %Z")] == ["09:00 EDT"]
    assert [parsed.next_slot(fall).strftime("%H:%M %Z")] == ["09:00 EST"]
    assert parsed.next_slot(datetime(2026, 3, 8, 12, 0, tzinfo=NY)).hour == 18
    assert parsed.next_slot(datetime(2026, 11, 1, 18, 0, tzinfo=NY)).astimezone(UTC) == datetime(
        2026, 11, 2, 14, 0, tzinfo=UTC
    )


def test_an_aware_utc_instant_lands_on_the_new_york_slot_not_the_host_clock():
    parsed = schedule()
    # 13:30 UTC on a July afternoon is 09:30 EDT. The next run is 12:00 EDT
    # (16:00 UTC), not "three hours after whatever the server calls local".
    nxt = parsed.next_slot(datetime(2026, 7, 15, 13, 30, tzinfo=UTC))
    assert nxt == datetime(2026, 7, 15, 12, 0, tzinfo=NY)
    assert nxt.astimezone(UTC) == datetime(2026, 7, 15, 16, 0, tzinfo=UTC)


def test_next_slot_rolls_to_the_next_morning_after_the_evening_run():
    parsed = schedule()
    nxt = parsed.next_slot(datetime(2026, 1, 15, 18, 0, tzinfo=NY))
    assert nxt == datetime(2026, 1, 16, 9, 0, tzinfo=NY)


def test_should_poll_catches_up_a_missed_slot_and_does_not_repeat_a_finished_one():
    parsed = schedule()
    morning = datetime(2026, 9, 14, 9, 0, tzinfo=NY)
    assert parsed.should_poll_now(morning, None, None) is True
    finished = datetime(2026, 9, 14, 9, 4, tzinfo=NY)
    later = datetime(2026, 9, 14, 11, 0, tzinfo=NY)
    assert parsed.should_poll_now(later, finished, finished) is False
    # A failed attempt consumes the slot. The retry is 12:00, not immediately.
    assert parsed.should_poll_now(later, datetime(2026, 9, 13, 18, 2, tzinfo=NY), finished) is False
    assert parsed.should_poll_now(datetime(2026, 9, 14, 12, 0, tzinfo=NY), finished, finished) is True


def _view(**kwargs) -> PollerView:
    return PollerView(**kwargs)


def _judge(view: PollerView, now: datetime, grace_min: int = 45, stale_min: int = 30):
    return judge_poller(
        view,
        now,
        schedule(),
        timedelta(minutes=stale_min),
        timedelta(minutes=grace_min),
    )


def test_waiting_between_slots_is_healthy_when_the_process_is_alive():
    now = datetime(2026, 9, 14, 11, 0, tzinfo=NY)
    view = _view(
        alive_at=now,
        last_cycle_at=datetime(2026, 9, 14, 9, 6, tzinfo=NY),
        last_attempt_at=datetime(2026, 9, 14, 9, 6, tzinfo=NY),
        last_attempt_kind="ok",
    )
    verdict, slot = _judge(view, now)
    assert verdict is Verdict.OK
    assert slot.hour == 9


def test_a_silent_sleeper_is_dead_even_though_the_last_slot_succeeded():
    """The crash we still have to hear about: the process died between runs."""
    last = datetime(2026, 9, 14, 9, 6, tzinfo=NY)
    now = datetime(2026, 9, 14, 11, 0, tzinfo=NY)
    view = _view(alive_at=last, last_cycle_at=last, last_attempt_at=last, last_attempt_kind="ok")
    verdict, _slot = _judge(view, now)
    assert verdict is Verdict.DEAD


def test_grace_covers_a_slot_that_has_started_but_not_finished():
    now = datetime(2026, 9, 14, 9, 20, tzinfo=NY)
    yesterday = datetime(2026, 9, 13, 18, 4, tzinfo=NY)
    view = _view(alive_at=now, last_cycle_at=yesterday, last_attempt_at=yesterday, last_attempt_kind="ok")
    assert _judge(view, now)[0] is Verdict.OK


def test_grace_does_not_cover_a_slot_that_never_started():
    now = datetime(2026, 9, 14, 10, 0, tzinfo=NY)
    yesterday = datetime(2026, 9, 13, 18, 4, tzinfo=NY)
    view = _view(alive_at=now, last_cycle_at=yesterday, last_attempt_at=yesterday, last_attempt_kind="ok")
    verdict, slot = _judge(view, now)
    assert verdict is Verdict.MISSED
    assert slot == datetime(2026, 9, 14, 9, 0, tzinfo=NY)


def test_a_degraded_slot_is_an_outage_and_a_later_success_clears_it():
    failed = datetime(2026, 9, 14, 12, 2, tzinfo=NY)
    outage = _view(
        alive_at=failed,
        last_cycle_at=datetime(2026, 9, 14, 9, 4, tzinfo=NY),
        last_attempt_at=failed,
        last_attempt_kind="degraded",
        consecutive_errors=1,
    )
    assert _judge(outage, failed + timedelta(minutes=5))[0] is Verdict.DEGRADED

    recovered_at = datetime(2026, 9, 14, 12, 8, tzinfo=NY)
    recovered = _view(
        alive_at=recovered_at,
        last_cycle_at=recovered_at,
        last_attempt_at=recovered_at,
        last_attempt_kind="ok",
    )
    assert _judge(recovered, recovered_at + timedelta(minutes=2))[0] is Verdict.OK


def test_a_crashed_cycle_is_a_failed_run_not_a_dead_process():
    failed = datetime(2026, 9, 14, 18, 3, tzinfo=NY)
    view = _view(
        alive_at=failed + timedelta(minutes=2),
        last_cycle_at=datetime(2026, 9, 14, 12, 4, tzinfo=NY),
        last_attempt_at=failed,
        last_attempt_kind="error",
        consecutive_errors=1,
    )
    assert _judge(view, failed + timedelta(minutes=2))[0] is Verdict.FAILED


def test_an_in_progress_run_is_not_a_miss():
    started = datetime(2026, 9, 14, 9, 0, 30, tzinfo=NY)
    view = _view(
        alive_at=started,
        run_started_at=started,
        last_cycle_at=datetime(2026, 9, 13, 18, 4, tzinfo=NY),
        last_attempt_at=datetime(2026, 9, 13, 18, 4, tzinfo=NY),
        last_attempt_kind="ok",
    )
    assert _judge(view, started + timedelta(minutes=10))[0] is Verdict.IN_PROGRESS


def test_nothing_on_disk_has_never_started():
    verdict, slot = _judge(_view(), datetime(2026, 9, 14, 11, 0, tzinfo=NY))
    assert verdict is Verdict.NEVER_STARTED
    assert slot is None


def test_naive_clocks_are_read_as_new_york_so_the_host_zone_cannot_shift_them():
    """A naive 11:00 is 11:00 in the schedule zone, on UTC and on UTC+9 alike."""
    now = datetime(2026, 9, 14, 11, 0)
    last = datetime(2026, 9, 14, 9, 6)
    view = _view(alive_at=now, last_cycle_at=last, last_attempt_at=last, last_attempt_kind="ok")
    assert _judge(view, now)[0] is Verdict.OK
