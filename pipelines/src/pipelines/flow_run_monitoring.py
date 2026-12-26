"""The runs of the flows followed while they go and once they end.

Every run waiting or running is recorded as under way, however it was started, until it ends. Its
finished steps are copied as they finish, and the run is named on its request and cancelled when its
request is. A run left behind by its processes is ended; a finished run is recorded with its report;
a request finishes once its last run is recorded; and a bootstrap's older years start once its recent
years finished without a failed step or a cancel, failed days alone not stopping it. Every evaluation
reads the runs as they stand, so one missed while the daemon was down is caught up on the next.
"""

import logging
from collections.abc import Mapping, Sequence
from datetime import date

import psycopg
from dagster import (
    DagsterInstance,
    DefaultSensorStatus,
    RunRecord,
    RunRequest,
    RunsFilter,
    SensorEvaluationContext,
    SensorResult,
    sensor,
)

from pipelines.flow_requests import request_windows
from pipelines.flow_run_recovery import end_runs_left_behind
from pipelines.flows import (
    RECORD_STEP,
    REQUEST_TAG,
    SCHEMA_TAG,
    UNENDED,
    UNFINISHED,
    record_finished_runs,
    steps_of,
)
from pipelines.jobs import BOOTSTRAP, FLOW_TAG, RANGE_END, RANGE_START, SYNC, history_bootstrap
from pipelines.resources import Database

logger = logging.getLogger(__name__)

MONITOR_INTERVAL_SECONDS = 30

# Dagster tags a run its schedule started with the schedule's name.
SCHEDULE_TAG = "dagster/schedule_name"

UNDER_WAY = """
insert into flow_run_under_way (
    run_id, flow, first_day, last_day, started_by, queued_at, started_at
) values (%s, %s, %s, %s, %s, %s, to_timestamp(%s))
on conflict (run_id) do update set started_at = excluded.started_at, seen_at = now()
"""
ENDED = "delete from flow_run_under_way where run_id <> all(%s)"

STARTED_REQUESTS = """
select id, flow, first_day, last_day, cancel_requested_at from flow_request
where status = 'started'
order by id
"""
NEWEST_RUN = """
select first_day, last_day, outcome, failed_steps from flow_run
where request_id = %s
order by started_at desc
limit 1
"""
FINISH = "update flow_request set status = 'finished', finished_at = now() where id = %s"
CARRIED = "update flow_request set run_id = %s where id = %s and run_id is distinct from %s"
CANCEL_ASKED = (
    "select id from flow_request where status = 'started' and cancel_requested_at is not null"
)


def started_by(tags: Mapping[str, str]) -> str:
    if REQUEST_TAG in tags:
        return "request"
    return "schedule" if SCHEDULE_TAG in tags else "command_line"


def mark_under_way(connection: psycopg.Connection, runs: Sequence[RunRecord]) -> None:
    """Mark each run waiting or running as seen now."""
    for record in runs:
        run = record.dagster_run
        first, last = run.tags.get(RANGE_START), run.tags.get(RANGE_END)
        if first is None or last is None or first > last:
            logger.warning(
                "flow run under way names no range of days",
                extra={"run_id": run.run_id, "first_day": first, "last_day": last},
            )
            continue
        connection.execute(
            UNDER_WAY,
            (
                run.run_id,
                run.tags[FLOW_TAG],
                first,
                last,
                started_by(run.tags),
                record.create_timestamp,
                record.start_time,
            ),
        )
    connection.commit()


def unmark_ended(connection: psycopg.Connection, unended: Sequence[RunRecord]) -> None:
    connection.execute(ENDED, ([record.dagster_run.run_id for record in unended],))
    connection.commit()


def copy_steps(
    instance: DagsterInstance, connection: psycopg.Connection, run_ids: Sequence[str]
) -> None:
    """Copy each run's finished steps that are not yet copied."""
    for run_id in run_ids:
        for step in steps_of(instance.all_logs(run_id)):
            connection.execute(RECORD_STEP, (run_id, *step))
    connection.commit()


def follow_running(
    instance: DagsterInstance, connection: psycopg.Connection, running: Sequence[RunRecord]
) -> None:
    """Name the run carrying each request, and cancel a run whose request a cancel was asked for:
    a queued run is cancelled, a running one stopped, and the days it stored stay."""
    carried = {}
    for record in sorted(running, key=lambda record: record.create_timestamp):
        request = record.dagster_run.tags.get(REQUEST_TAG)
        if request is not None:
            carried[int(request)] = record.dagster_run.run_id
    for request_id, run_id in carried.items():
        connection.execute(CARRIED, (run_id, request_id, run_id))
    for (request_id,) in connection.execute(CANCEL_ASKED).fetchall():
        if request_id in carried:
            instance.run_coordinator.cancel_run(carried[request_id])
    connection.commit()


def follow_requests(connection: psycopg.Connection) -> list[tuple[int, date, date]]:
    """Finish each started request whose last run is recorded, and return the bootstrap requests
    whose older years are to start, with those days."""
    to_start = []
    for request_id, flow, first_day, last_day, cancel_requested in connection.execute(
        STARTED_REQUESTS
    ).fetchall():
        newest = connection.execute(NEWEST_RUN, (request_id,)).fetchone()
        if newest is None:
            continue
        windows = request_windows(flow, first_day, last_day)
        run_first, run_last, outcome, failed_steps = newest
        stopped = outcome == "cancelled" or failed_steps or cancel_requested is not None
        if (run_first, run_last) == windows[-1] or stopped:
            connection.execute(FINISH, (request_id,))
        else:
            to_start.append((request_id, *windows[-1]))
    connection.commit()
    return to_start


def follow_runs(connection: psycopg.Connection, instance: DagsterInstance) -> SensorResult:
    schema_row = connection.execute("select current_schema()").fetchone()
    assert schema_row is not None
    schema = schema_row[0]
    end_runs_left_behind(instance)
    # A scheduled run carries no schema and writes where the instance's settings point.
    unended = [
        record
        for record in instance.get_run_records(
            RunsFilter(tags={FLOW_TAG: [BOOTSTRAP, SYNC]}, statuses=UNENDED)
        )
        if record.dagster_run.tags.get(SCHEMA_TAG, schema) == schema
    ]
    running = [record for record in unended if record.dagster_run.status in UNFINISHED]
    mark_under_way(connection, unended)
    copy_steps(instance, connection, [record.dagster_run.run_id for record in running])
    follow_running(instance, connection, running)
    record_finished_runs(instance, connection, schema)
    # A run that ended keeps its mark until its record stands, so at no moment has it neither.
    unmark_ended(connection, unended)
    return SensorResult(
        run_requests=[
            RunRequest(
                run_key=f"flow-request-{request_id}-older",
                job_name=history_bootstrap.name,
                tags={
                    RANGE_START: first.isoformat(),
                    RANGE_END: last.isoformat(),
                    SCHEMA_TAG: schema,
                    REQUEST_TAG: str(request_id),
                },
            )
            for request_id, first, last in follow_requests(connection)
        ]
    )


@sensor(
    jobs=[history_bootstrap],
    minimum_interval_seconds=MONITOR_INTERVAL_SECONDS,
    default_status=DefaultSensorStatus.RUNNING,
    description="Records each run under way and its progress, records each finished run and finishes its request.",
)
def flow_run_sensor(context: SensorEvaluationContext, database: Database) -> SensorResult:
    with database.connect() as connection:
        return follow_runs(connection, context.instance)
