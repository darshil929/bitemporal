"""The schedules of the daily sync and the issue capture, stopped until a deployment starts them."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from dagster import DefaultScheduleStatus, RunRequest, build_schedule_context

from pipelines.definitions import defs
from pipelines.jobs import CAPTURE_TIME_TAG, RANGE_END, RANGE_START
from pipelines.schedules import daily_sync_schedule, ipo_capture_schedule

INDIA = ZoneInfo("Asia/Kolkata")


def test_the_daily_sync_runs_each_evening_and_morning_in_india_and_starts_stopped() -> None:
    scheduled = defs.resolve_schedule_def("daily_sync_schedule")

    assert scheduled.job_name == "daily_sync"
    assert scheduled.cron_schedule == ["30 20 * * *", "30 7 * * *"]
    assert scheduled.execution_timezone == "Asia/Kolkata"
    assert scheduled.default_status == DefaultScheduleStatus.STOPPED


@pytest.mark.parametrize(
    ("scheduled_at", "first", "last"),
    [
        (datetime(2026, 9, 28, 20, 30, tzinfo=INDIA), "2026-09-22", "2026-09-28"),
        (datetime(2026, 9, 29, 7, 30, tzinfo=INDIA), "2026-09-23", "2026-09-29"),
    ],
)
def test_a_scheduled_sync_reads_the_seven_days_ending_that_day_in_india(
    scheduled_at: datetime, first: str, last: str
) -> None:
    """A file published after the evening's run is read the next morning."""
    request = daily_sync_schedule(build_schedule_context(scheduled_execution_time=scheduled_at))

    assert isinstance(request, RunRequest)
    assert request.tags[RANGE_START] == first
    assert request.tags[RANGE_END] == last


def test_issues_are_captured_four_times_each_weekday_in_india_and_the_schedule_starts_stopped() -> (
    None
):
    scheduled = defs.resolve_schedule_def("ipo_capture_schedule")

    assert scheduled.job_name == "ipo_capture"
    assert scheduled.cron_schedule == [
        "0 11 * * 1-5",
        "0 14 * * 1-5",
        "15 17 * * 1-5",
        "15 19 * * 1-5",
    ]
    assert scheduled.execution_timezone == "Asia/Kolkata"
    assert scheduled.default_status == DefaultScheduleStatus.STOPPED


def test_a_capture_carries_the_time_it_was_due() -> None:
    """A machine that wakes late starts the run after its time."""
    due = datetime(2026, 12, 28, 11, 0, tzinfo=INDIA)

    request = ipo_capture_schedule(build_schedule_context(scheduled_execution_time=due))

    assert isinstance(request, RunRequest)
    assert request.tags == {CAPTURE_TIME_TAG: "2026-12-28T11:00:00+05:30"}


def test_documents_are_read_each_morning_in_india_and_the_schedule_starts_stopped() -> None:
    scheduled = defs.resolve_schedule_def("offer_document_schedule")

    assert (scheduled.job_name, scheduled.cron_schedule) == ("offer_document_reading", "0 9 * * *")
    assert scheduled.execution_timezone == "Asia/Kolkata"
    assert scheduled.default_status == DefaultScheduleStatus.STOPPED
