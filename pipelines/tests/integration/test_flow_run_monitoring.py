"""Runs followed while they go and once they end: steps copied, requests finished, older years started."""

import subprocess
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from alembic.config import Config
from dagster import (
    DagsterEvent,
    DagsterEventType,
    DagsterInstance,
    DagsterRunStatus,
    MaterializeResult,
    SensorResult,
    asset,
    build_sensor_context,
    materialize,
)
from dagster._core.test_utils import create_run_for_test
from psycopg.types.json import Jsonb

from fixtures.database import MIGRATION_SCHEMA, PointedDatabase
from pipelines import flow_run_monitoring
from pipelines.flow_run_monitoring import (
    SCHEDULE_TAG,
    copy_steps,
    flow_run_sensor,
    follow_running,
    follow_runs,
)
from pipelines.flows import REQUEST_TAG, SCHEMA_TAG
from pipelines.jobs import FLOW_TAG, RANGE_END, RANGE_START, SYNC

STARTED = (
    "insert into flow_request (flow, first_day, last_day, requested_by, status, started_at)"
    " select %s, %s, %s, id, 'started', now() from app_user returning id"
)
RECORDED = (
    "insert into flow_run (run_id, flow, first_day, last_day, started_at, ended_at, outcome,"
    " checks_passed, failed_steps, request_id) values (%(run)s, %(flow)s, %(first)s, %(last)s,"
    " now(), now(), %(outcome)s, 0, %(steps)s, %(request)s)"
)
UNDER_WAY = "select run_id, started_by, started_at is not null from flow_run_under_way"
RECENT_YEARS = ("2024-11-11", "2026-11-10")
OLDER_YEARS = ("2011-06-22", "2024-11-10")


@pytest.fixture
def connection(migrated: Config, postgres_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public"
    ) as connection:
        connection.execute(
            "insert into app_user (username, display_name, role, password_hash)"
            " values ('admin', 'Admin', 'admin', 'unused')"
        )
        connection.commit()
        yield connection


@pytest.fixture
def instance() -> Iterator[DagsterInstance]:
    with DagsterInstance.ephemeral() as instance:
        yield instance


def started(connection: psycopg.Connection, flow: str, first: str, last: str) -> int:
    row = connection.execute(STARTED, (flow, first, last)).fetchone()
    connection.commit()
    assert row is not None
    return int(row[0])


def recorded(
    connection: psycopg.Connection, request: int, days: tuple[str, str], **changed: Any
) -> None:
    values = {
        "run": f"run-{days[0]}",
        "flow": "bootstrap",
        "first": days[0],
        "last": days[1],
        "outcome": "succeeded",
        "steps": Jsonb([]),
        "request": request,
    }
    connection.execute(RECORDED, values | changed)
    connection.commit()


def status_of(connection: psycopg.Connection, request: int) -> str:
    row = connection.execute("select status from flow_request where id = %s", (request,)).fetchone()
    assert row is not None
    return str(row[0])


def test_a_request_finishes_once_its_run_is_recorded(
    connection: psycopg.Connection, instance: DagsterInstance
) -> None:
    request = started(connection, SYNC, "2026-11-04", "2026-11-10")
    follow_runs(connection, instance)
    still_going = status_of(connection, request)
    recorded(connection, request, ("2026-11-04", "2026-11-10"), flow=SYNC)

    result = follow_runs(connection, instance)

    assert still_going == "started"
    assert status_of(connection, request) == "finished"
    assert result.run_requests == []


@pytest.mark.parametrize(
    ("changed", "continues"),
    [
        ({}, True),
        ({"outcome": "failed"}, True),
        ({"outcome": "failed", "steps": Jsonb(["dbt_models"])}, False),
        ({"outcome": "cancelled"}, False),
    ],
)
def test_a_bootstrap_takes_its_older_years_unless_a_step_failed_or_it_was_cancelled(
    connection: psycopg.Connection,
    instance: DagsterInstance,
    changed: dict[str, Any],
    continues: bool,
) -> None:
    """Failed days alone leave the models built, so the older years still load."""
    request = started(connection, "bootstrap", OLDER_YEARS[0], RECENT_YEARS[1])
    recorded(connection, request, RECENT_YEARS, **changed)

    result = follow_runs(connection, instance)

    assert status_of(connection, request) == ("started" if continues else "finished")
    assert [(run.run_key, run.job_name, run.tags) for run in result.run_requests or []] == (
        [
            (
                f"flow-request-{request}-older",
                "history_bootstrap",
                {
                    RANGE_START: OLDER_YEARS[0],
                    RANGE_END: OLDER_YEARS[1],
                    SCHEMA_TAG: MIGRATION_SCHEMA,
                    REQUEST_TAG: str(request),
                },
            )
        ]
        if continues
        else []
    )


def test_a_bootstrap_finishes_once_its_older_years_are_recorded(
    connection: psycopg.Connection, instance: DagsterInstance
) -> None:
    request = started(connection, "bootstrap", OLDER_YEARS[0], RECENT_YEARS[1])
    recorded(connection, request, RECENT_YEARS)
    recorded(connection, request, OLDER_YEARS)

    follow_runs(connection, instance)

    assert status_of(connection, request) == "finished"


def test_a_run_s_finished_steps_are_copied_once(
    connection: psycopg.Connection, instance: DagsterInstance
) -> None:
    @asset(name="bse_bhavcopy")
    def prices() -> MaterializeResult:
        return MaterializeResult(metadata={"published": 1})

    run_id = materialize([prices], instance=instance).run_id

    copy_steps(instance, connection, [run_id])
    copy_steps(instance, connection, [run_id])

    assert connection.execute("select run_id, step, outcome from flow_run_step").fetchall() == [
        (run_id, "bse_bhavcopy", "succeeded")
    ]


def test_the_sensor_records_a_finished_run_of_its_schema(
    migrated: Config, postgres_dsn: str, instance: DagsterInstance
) -> None:
    @asset(name="bse_bhavcopy")
    def prices() -> MaterializeResult:
        return MaterializeResult(metadata={"published": 1})

    tags = {FLOW_TAG: SYNC, RANGE_START: "2026-11-04", RANGE_END: "2026-11-10"}
    run_id = materialize(
        [prices], instance=instance, tags=tags | {SCHEMA_TAG: MIGRATION_SCHEMA}
    ).run_id
    context = build_sensor_context(
        instance=instance, resources={"database": PointedDatabase(dsn=postgres_dsn)}
    )

    assert isinstance(flow_run_sensor(context), SensorResult)
    with psycopg.connect(postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as check:
        assert check.execute("select run_id from flow_run").fetchall() == [(run_id,)]


class Coordinator:
    """The run coordinator, keeping the runs it was asked to cancel."""

    def __init__(self) -> None:
        self.cancelled: list[str] = []

    def cancel_run(self, run_id: str) -> bool:
        self.cancelled.append(run_id)
        return True


@pytest.mark.parametrize("cancel", [False, True])
def test_a_request_names_its_run_and_a_cancel_stops_it(
    connection: psycopg.Connection, instance: DagsterInstance, cancel: bool
) -> None:
    request = started(connection, SYNC, "2026-11-04", "2026-11-10")
    if cancel:
        connection.execute("update flow_request set cancel_requested_at = now()")
        connection.commit()
    run = create_run_for_test(
        instance,
        job_name="daily_sync",
        status=DagsterRunStatus.STARTED,
        tags={FLOW_TAG: SYNC, SCHEMA_TAG: MIGRATION_SCHEMA, REQUEST_TAG: str(request)},
    )
    record = instance.get_run_record_by_id(run.run_id)
    coordinator = Coordinator()

    follow_running(SimpleNamespace(run_coordinator=coordinator), connection, [record])

    assert coordinator.cancelled == ([run.run_id] if cancel else [])
    assert connection.execute("select run_id from flow_request").fetchone() == (run.run_id,)


def launched(
    instance: DagsterInstance,
    status: DagsterRunStatus = DagsterRunStatus.STARTED,
    schema: str = MIGRATION_SCHEMA,
    **tags: str | None,
) -> str:
    """A sync of 4 to 10 Nov, tagged as whatever started it tags it."""
    days = {RANGE_START: "2026-11-04", RANGE_END: "2026-11-10"}
    run = create_run_for_test(
        instance,
        job_name="daily_sync",
        status=DagsterRunStatus.STARTING,
        tags={
            name: value
            for name, value in {FLOW_TAG: SYNC, SCHEMA_TAG: schema, **days, **tags}.items()
            if value is not None
        },
    )
    moved_to(instance, run.run_id, status)
    return run.run_id


def moved_to(
    instance: DagsterInstance, run_id: str, status: DagsterRunStatus, process: int | None = None
) -> None:
    """The events Dagster stores as a run takes each status, the run's times read from them."""
    run = instance.get_run_by_id(run_id)
    assert run is not None
    if status == DagsterRunStatus.STARTED:
        instance.report_dagster_event(
            DagsterEvent(DagsterEventType.RUN_START.value, run.job_name, pid=process), run_id
        )
    elif status == DagsterRunStatus.CANCELING:
        instance.report_run_canceling(run)
    elif status == DagsterRunStatus.CANCELED:
        instance.report_run_canceled(run)


@pytest.mark.parametrize(
    ("tags", "started_by"),
    [
        ({}, "command_line"),
        ({SCHEDULE_TAG: "daily_sync_schedule"}, "schedule"),
        ({REQUEST_TAG: "1"}, "request"),
    ],
)
def test_a_run_is_under_way_whoever_started_it(
    connection: psycopg.Connection,
    instance: DagsterInstance,
    tags: dict[str, str],
    started_by: str,
) -> None:
    if REQUEST_TAG in tags:
        tags = {REQUEST_TAG: str(started(connection, SYNC, "2026-11-04", "2026-11-10"))}
    run_id = launched(instance, **tags)

    follow_runs(connection, instance)

    assert connection.execute(UNDER_WAY).fetchall() == [(run_id, started_by, True)]
    assert connection.execute(
        "select flow, first_day::text, last_day::text,"
        " abs(extract(epoch from now() - queued_at)) < 60,"
        " abs(extract(epoch from now() - started_at)) < 60 from flow_run_under_way"
    ).fetchone() == (SYNC, "2026-11-04", "2026-11-10", True, True)


def test_a_run_is_under_way_from_its_queue_until_it_ends(
    connection: psycopg.Connection, instance: DagsterInstance
) -> None:
    run_id = launched(instance, status=DagsterRunStatus.STARTING)
    seen = []
    for status in (
        None,
        DagsterRunStatus.STARTED,
        DagsterRunStatus.CANCELING,
        DagsterRunStatus.CANCELED,
    ):
        if status is not None:
            moved_to(instance, run_id, status)
        connection.execute("update flow_run_under_way set seen_at = '2026-11-10'")
        follow_runs(connection, instance)
        seen.append(
            connection.execute(
                "select started_at is not null, seen_at > now() - interval '1 minute'"
                " from flow_run_under_way"
            ).fetchall()
        )

    assert seen == [[(False, True)], [(True, True)], [(True, True)], []]


@pytest.mark.parametrize("days", [{RANGE_START: "2026-11-11"}, {RANGE_START: None}])
def test_a_run_naming_no_range_of_days_holds_up_no_other(
    connection: psycopg.Connection, instance: DagsterInstance, days: dict[str, str | None]
) -> None:
    launched(instance, **days)
    good = launched(instance)

    follow_runs(connection, instance)

    assert connection.execute(UNDER_WAY).fetchall() == [(good, "command_line", True)]


def test_a_killed_run_is_recorded_as_cancelled_and_its_request_finishes(
    connection: psycopg.Connection, instance: DagsterInstance
) -> None:
    """A history load that was killed goes on to no older years."""
    request = started(connection, "bootstrap", OLDER_YEARS[0], RECENT_YEARS[1])
    run_id = launched(instance, DagsterRunStatus.STARTING, **{REQUEST_TAG: str(request)})
    follow_runs(connection, instance)
    process = subprocess.Popen(["true"])
    process.wait()
    moved_to(instance, run_id, DagsterRunStatus.STARTED, process.pid)

    result = follow_runs(connection, instance)

    assert connection.execute("select run_id, outcome from flow_run").fetchall() == [
        (run_id, "cancelled")
    ]
    assert connection.execute(UNDER_WAY).fetchall() == []
    assert (status_of(connection, request), result.run_requests) == ("finished", [])


def test_a_run_that_ended_keeps_its_mark_until_it_is_recorded(
    connection: psycopg.Connection, instance: DagsterInstance, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id = launched(instance)
    follow_runs(connection, instance)
    moved_to(instance, run_id, DagsterRunStatus.CANCELED)
    marked: list[str] = []

    def recording(*_: object) -> list[str]:
        rows = connection.execute("select run_id from flow_run_under_way").fetchall()
        marked.extend(run for (run,) in rows)
        return []

    monkeypatch.setattr(flow_run_monitoring, "record_finished_runs", recording)
    follow_runs(connection, instance)

    assert marked == [run_id]
    assert connection.execute(UNDER_WAY).fetchall() == []


def test_a_run_writing_another_schema_is_not_under_way_here(
    connection: psycopg.Connection, instance: DagsterInstance
) -> None:
    launched(instance, schema="elsewhere")

    follow_runs(connection, instance)

    assert connection.execute(UNDER_WAY).fetchall() == []
