"""The run of a flow waiting or running now, however it was started."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# The flows mark each unfinished run about every 30 seconds. A mark older than this was left by a
# daemon that has stopped, and says nothing of the run now.
SEEN_WITHIN = timedelta(minutes=5)

# A run the launcher recorded as finished keeps its mark until the daemon's next look. One flow runs
# at a time, so any other waits behind the one started.
UNDER_WAY = text(
    "select run_id, flow, first_day, last_day, started_by, queued_at, started_at"
    " from flow_run_under_way as marked where seen_at > now() - cast(:seen_within as interval)"
    " and not exists (select from flow_run where flow_run.run_id = marked.run_id)"
    " order by started_at nulls last, queued_at limit 1"
)


@dataclass(frozen=True)
class RunUnderWay:
    run_id: str
    flow: str
    first_day: date
    last_day: date
    started_by: str
    queued_at: datetime
    started_at: datetime | None


async def run_under_way(transaction: AsyncSession) -> RunUnderWay | None:
    row = (await transaction.execute(UNDER_WAY, {"seen_within": SEEN_WITHIN})).one_or_none()
    return RunUnderWay(**row._asdict()) if row is not None else None
