"""The captures of public issues that were due and never ran."""

from datetime import UTC, datetime, timedelta

from dagster import (
    AssetExecutionContext,
    DagsterInstance,
    MaterializeResult,
    RunsFilter,
    asset,
)

from pipelines import india_clock
from pipelines.assets.ipo.issues import GROUP
from pipelines.assets.ipo.subscription import SUBSCRIPTION
from pipelines.flows import UNFINISHED
from pipelines.jobs import CAPTURE_TIME_TAG, ipo_capture
from pipelines.missed_ipo_captures import record_missed_captures
from pipelines.resources import Database

# A run whose process died is left unfinished for good, while one held up by a weekend's sleep ends
# within this.
RUNS_WITHIN = timedelta(days=3)


def captures_under_way(instance: DagsterInstance, now: datetime) -> set[datetime]:
    """The times of the scheduled captures queued or running.

    Dagster compares the time a run was created in UTC, whatever zone it is asked in.
    """
    runs = instance.get_runs(
        RunsFilter(
            job_name=ipo_capture.name,
            statuses=UNFINISHED,
            created_after=now.astimezone(UTC) - RUNS_WITHIN,
        )
    )
    return {
        datetime.fromisoformat(run.tags[CAPTURE_TIME_TAG])
        for run in runs
        if CAPTURE_TIME_TAG in run.tags
    }


@asset(
    deps=[SUBSCRIPTION],
    group_name=GROUP,
    description="Each time an issue's books were due to be read and no capture was made.",
)
def missed_ipo_captures(
    context: AssetExecutionContext, database: Database
) -> MaterializeResult[None]:
    now = india_clock.now()
    under_way = captures_under_way(context.instance, now)
    with database.connect() as connection:
        missed = record_missed_captures(connection, now, under_way)
        connection.commit()

    if missed:
        context.log.warning("issue captures missed", extra={"count": missed})
    return MaterializeResult(metadata={"missed": missed})
