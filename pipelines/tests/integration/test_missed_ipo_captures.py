"""Times an issue's books were due and no capture was made, found by the next capture that runs."""

from collections.abc import Collection, Iterator
from datetime import date, datetime, timedelta

import psycopg
import pytest
from alembic.config import Config
from dagster import AssetKey, DagsterInstance, DagsterRunStatus, build_asset_context
from dagster._core.test_utils import create_run_for_test

from fixtures.database import MIGRATION_SCHEMA, PointedDatabase
from pipelines import india_clock
from pipelines.assets.ipo.missed_captures import captures_under_way, missed_ipo_captures
from pipelines.definitions import defs
from pipelines.india_clock import INDIA
from pipelines.ipo_issue_matching import store_issue
from pipelines.jobs import CAPTURE_TIME_TAG
from pipelines.missed_ipo_captures import record_missed_captures
from pipelines.sources.bse.public_issues import PublicIssue


def india(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=INDIA)


@pytest.fixture
def schema(migrated: Config, postgres_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public"
    ) as connection:
        yield connection


def add_issue(
    connection: psycopg.Connection, number: str, first: int, last: int, read_at: datetime
) -> int:
    issue = PublicIssue(
        issue_number=number,
        name=f"Issue {number}",
        board="mainboard",
        status="open",
        opens_on=date(2026, 12, first),
        closes_on=date(2026, 12, last),
        price_band=None,
    )
    return store_issue(connection, issue, None, read_at).issue_id


def captured(connection: psycopg.Connection, issue: int, *times: datetime) -> None:
    for due in times:
        connection.execute(
            "insert into ipo_capture_run (issue_id, scheduled_at, ran_at, outcome)"
            " values (%s, %s, %s, 'stored')",
            (issue, due, due),
        )


def missed(
    connection: psycopg.Connection, now: datetime, under_way: Collection[datetime] = ()
) -> list[datetime]:
    record_missed_captures(connection, now, under_way)
    found = connection.execute(
        "select scheduled_at from ipo_capture_run where outcome = 'missed' and ran_at is null"
        " order by scheduled_at"
    )
    return [due.astimezone(INDIA) for (due,) in found]


def test_a_machine_asleep_over_two_times_leaves_two_rows(schema: psycopg.Connection) -> None:
    issue = add_issue(schema, "8163", 22, 24, india(21, 11))
    captured(schema, issue, india(22, 11), india(22, 19, 15))

    now = india(22, 19, 16)

    assert missed(schema, now) == [india(22, 14), india(22, 17, 15)]
    assert record_missed_captures(schema, now, ()) == 0


def test_every_issue_taking_bids_misses_the_time(schema: psycopg.Connection) -> None:
    for number in ("8163", "8165"):
        add_issue(schema, number, 22, 24, india(21, 11))

    assert missed(schema, india(22, 14)) == [india(22, 11)] * 2


def test_no_capture_is_due_at_a_weekend_inside_the_bidding(schema: psycopg.Connection) -> None:
    """Anjali Labtech took bids from Friday 18 to Tuesday 22 December."""
    issue = add_issue(schema, "8158", 18, 22, india(17, 11))
    captured(schema, issue, *(india(18, *due) for due in ((11,), (14,), (17, 15), (19, 15))))

    assert missed(schema, india(21, 14)) == [india(21, 11)]


def test_the_close_of_the_last_day_is_missed_once_bidding_has_ended(
    schema: psycopg.Connection,
) -> None:
    issue = add_issue(schema, "8163", 24, 24, india(21, 11))
    captured(schema, issue, india(24, 11), india(24, 14), india(24, 17, 15))

    assert missed(schema, india(28, 11, 1)) == [india(24, 19, 15)]


def test_nothing_was_due_before_issues_were_first_read(schema: psycopg.Connection) -> None:
    """An issue found late is still missed for the times the platform was reading issues."""
    add_issue(schema, "8156", 18, 22, india(22, 13))
    assert missed(schema, india(22, 18)) == [india(22, 14)]

    add_issue(schema, "8162", 22, 23, india(22, 18))
    assert missed(schema, india(22, 19, 15)) == [india(22, 14)] * 2 + [india(22, 17, 15)] * 2


def test_a_time_that_can_still_be_captured_is_not_missed(schema: psycopg.Connection) -> None:
    """Dagster still runs the most recent time once it wakes, however late."""
    add_issue(schema, "8163", 22, 24, india(21, 11))

    assert missed(schema, india(22, 13, 59)) == []
    assert missed(schema, india(22, 14), under_way={india(22, 11)}) == []
    assert missed(schema, india(22, 14)) == [india(22, 11)]


@pytest.fixture
def instance() -> Iterator[DagsterInstance]:
    with DagsterInstance.ephemeral() as opened:
        yield opened


def start_run(
    instance: DagsterInstance, status: DagsterRunStatus, due: datetime | None = None
) -> None:
    tags = {CAPTURE_TIME_TAG: due.isoformat()} if due is not None else {}
    create_run_for_test(instance, job_name="ipo_capture", status=status, tags=tags)


def test_only_a_scheduled_capture_not_yet_finished_is_under_way(instance: DagsterInstance) -> None:
    start_run(instance, DagsterRunStatus.SUCCESS, india(22, 11))
    start_run(instance, DagsterRunStatus.STARTING, india(22, 14))
    start_run(instance, DagsterRunStatus.STARTED, india(22, 17))
    start_run(instance, DagsterRunStatus.STARTED)

    assert captures_under_way(instance, india_clock.now()) == {india(22, 14), india(22, 17)}


def test_a_capture_whose_process_died_is_no_longer_under_way_after_three_days(
    instance: DagsterInstance,
) -> None:
    """One held up from Friday evening to Monday morning still is."""
    start_run(instance, DagsterRunStatus.STARTED, india(22, 19, 15))

    held_up = captures_under_way(instance, india_clock.now() + timedelta(hours=64))
    assert held_up == {india(22, 19, 15)}
    assert captures_under_way(instance, india_clock.now() + timedelta(days=3, minutes=1)) == set()


def test_the_asset_records_what_was_missed_and_leaves_out_what_is_under_way(
    schema: psycopg.Connection,
    postgres_dsn: str,
    instance: DagsterInstance,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    add_issue(schema, "8163", 22, 24, india(21, 11))
    schema.commit()
    start_run(instance, DagsterRunStatus.STARTED, india(22, 14))
    monkeypatch.setattr(india_clock, "now", lambda: india(22, 19, 16))

    missed_ipo_captures(
        build_asset_context(instance=instance), database=PointedDatabase(dsn=postgres_dsn)
    )

    recorded = schema.execute("select scheduled_at from ipo_capture_run order by 1").fetchall()
    assert recorded == [(india(22, 11),), (india(22, 17, 15),)]


def test_missed_captures_are_looked_for_once_the_books_are_read() -> None:
    parents = defs.resolve_asset_graph().get(AssetKey("missed_ipo_captures")).parent_keys

    assert AssetKey("ipo_subscription") in parents
