"""When the daily sync, the capture of public issues and the reading of their documents run. Each
schedule is stopped until a deployment starts it.

The sync runs each evening once both venues have published, and each morning. Both runs read the
seven days ending that day in India, so a file published after the evening run is read the next
morning. The capture runs four times each weekday. Documents are read each morning, since most are
published in the evening, some days before bidding opens.
"""

from dagster import (
    DefaultScheduleStatus,
    RunRequest,
    ScheduleEvaluationContext,
    schedule,
)

from pipelines.assets.ingestion.corporate_actions import VENUE_TIME
from pipelines.ipo_capture_times import CAPTURE_CRONS
from pipelines.jobs import (
    CAPTURE_TIME_TAG,
    RANGE_END,
    RANGE_START,
    daily_sync,
    ipo_capture,
    offer_document_reading,
    sync_window,
)

EVENING_AND_MORNING = ["30 20 * * *", "30 7 * * *"]


@schedule(
    job=daily_sync,
    cron_schedule=EVENING_AND_MORNING,
    execution_timezone=VENUE_TIME.key,
    default_status=DefaultScheduleStatus.STOPPED,
    description="The daily sync at 20:30 and 07:30 in India, over the seven days ending that day.",
)
def daily_sync_schedule(context: ScheduleEvaluationContext) -> RunRequest:
    day = context.scheduled_execution_time.astimezone(VENUE_TIME).date()
    first, last = sync_window(day)
    return RunRequest(tags={RANGE_START: first.isoformat(), RANGE_END: last.isoformat()})


@schedule(
    job=ipo_capture,
    cron_schedule=CAPTURE_CRONS,
    execution_timezone=VENUE_TIME.key,
    default_status=DefaultScheduleStatus.STOPPED,
    description="The books of public issues at 11:00, 14:00, 17:15 and 19:15 in India, on weekdays.",
)
def ipo_capture_schedule(context: ScheduleEvaluationContext) -> RunRequest:
    due = context.scheduled_execution_time.astimezone(VENUE_TIME)
    return RunRequest(tags={CAPTURE_TIME_TAG: due.isoformat()})


@schedule(
    job=offer_document_reading,
    cron_schedule="0 9 * * *",
    execution_timezone=VENUE_TIME.key,
    default_status=DefaultScheduleStatus.STOPPED,
    description="The offer documents of public issues at 09:00 in India.",
)
def offer_document_schedule() -> RunRequest:
    return RunRequest()
