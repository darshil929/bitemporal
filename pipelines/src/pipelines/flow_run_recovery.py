"""Flow runs left behind by their processes, ended so that the next run can start.

A run whose terminal was closed, or whose machine lost power, stays started in Dagster for good, and
one flow runs at a time. Once none of its processes is left the run can do nothing more, and it is
ended as cancelled: it judged nothing, and the days it stored stay.
"""

import logging

from dagster import (
    DagsterError,
    DagsterEvent,
    DagsterEventType,
    DagsterInstance,
    DagsterRunStatus,
    RunsFilter,
)
from sqlalchemy.exc import SQLAlchemyError

from pipelines.flow_run_processes import left_behind_at
from pipelines.jobs import BOOTSTRAP, FLOW_TAG, SYNC

logger = logging.getLogger(__name__)

# A run told to stop goes on until the step under way ends.
WITH_PROCESSES = [
    DagsterRunStatus.STARTING,
    DagsterRunStatus.STARTED,
    DagsterRunStatus.CANCELING,
]

ENDED = "The run's processes ended before it did, as when its terminal is closed."


def end_runs_left_behind(instance: DagsterInstance) -> list[str]:
    """End each flow run none of whose processes is left, as of its last event, and return the runs
    ended."""
    ended = []
    for record in instance.get_run_records(
        RunsFilter(tags={FLOW_TAG: [BOOTSTRAP, SYNC]}, statuses=WITH_PROCESSES)
    ):
        run_id = record.dagster_run.run_id
        try:
            ended_at = left_behind_at(instance, record.dagster_run)
        except (DagsterError, SQLAlchemyError):
            logger.warning("flow run events cannot be read", extra={"run_id": run_id})
            continue
        # A run writes its last status before its process goes, so one that ended meanwhile says so.
        run = instance.get_run_by_id(run_id)
        if ended_at is None or run is None or run.status not in WITH_PROCESSES:
            continue
        cancelled = DagsterEvent(
            DagsterEventType.RUN_CANCELED.value, job_name=run.job_name, message=ENDED
        )
        instance.report_dagster_event(cancelled, run_id, logging.ERROR, timestamp=ended_at)
        logger.warning("flow run cancelled after its processes ended", extra={"run_id": run_id})
        ended.append(run_id)
    return ended
