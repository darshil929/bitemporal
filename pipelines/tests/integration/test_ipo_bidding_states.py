"""Bidding for an issue opens and closes with its days, and opens again where they are extended."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from typing import Any

import psycopg
import pytest
from alembic.config import Config

from fixtures.database import MIGRATION_SCHEMA
from pipelines.india_clock import INDIA
from pipelines.ipo_bidding_states import close_finished_bidding, open_bidding
from pipelines.ipo_issue_matching import store_issue
from pipelines.sources.bse.public_issues import PublicIssue


def india(day: int, hour: int = 11, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=INDIA)


@pytest.fixture
def schema(migrated: Config, postgres_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public"
    ) as connection:
        yield connection


def read(connection: psycopg.Connection, observed_at: datetime, **changes: Any) -> None:
    """One reading of the list, which shows the issue open unless told otherwise."""
    values: dict[str, Any] = {
        "issue_number": "8138",
        "name": "Atomberg Technologies Limited",
        "board": "mainboard",
        "status": "open",
        "opens_on": date(2026, 12, 11),
        "closes_on": date(2026, 12, 15),
        "price_band": None,
    }
    issue = PublicIssue(**{**values, **changes})
    issue_id = store_issue(connection, issue, None, observed_at).issue_id
    open_bidding(connection, issue_id, issue, observed_at)


def states(connection: psycopg.Connection) -> list[tuple[str, date]]:
    return connection.execute(
        "select state, as_of_date from ipo_state_transition"
        " order by as_of_date, observed_at, state desc"
    ).fetchall()


def test_bidding_opens_on_its_first_day_and_closes_once_its_last_has_ended(
    schema: psycopg.Connection,
) -> None:
    """It opens once both the list and its first day say so. The books of the last day are stamped as
    late as 19:00."""
    read(schema, india(10))
    read(schema, india(11), status="forthcoming")
    assert states(schema) == []

    for day in (14, 15):
        read(schema, india(day))
    assert states(schema) == [("bidding_open", date(2026, 12, 11))]

    assert close_finished_bidding(schema, india(15, 18, 59)) == 0
    assert close_finished_bidding(schema, india(15, 19)) == 1
    assert close_finished_bidding(schema, india(16)) == 0
    # The list of the last day still shows the issue open after its bidding has ended.
    read(schema, india(15, 19, 15))
    assert states(schema) == [
        ("bidding_open", date(2026, 12, 11)),
        ("bidding_closed", date(2026, 12, 15)),
    ]


def test_bidding_extended_after_it_closed_opens_again_and_closes_on_its_new_day(
    schema: psycopg.Connection,
) -> None:
    read(schema, india(15))
    close_finished_bidding(schema, india(15, 19, 15))
    read(schema, india(16), closes_on=date(2026, 12, 17))
    close_finished_bidding(schema, india(16, 19, 15))
    close_finished_bidding(schema, india(17, 19, 15))

    assert states(schema) == [
        ("bidding_open", date(2026, 12, 11)),
        ("bidding_closed", date(2026, 12, 15)),
        ("bidding_open", date(2026, 12, 16)),
        ("bidding_closed", date(2026, 12, 17)),
    ]


def test_an_extension_taken_back_closes_bidding_on_the_day_it_had_opened_again(
    schema: psycopg.Connection,
) -> None:
    read(schema, india(15))
    close_finished_bidding(schema, india(15, 19, 15))
    read(schema, india(16), closes_on=date(2026, 12, 17))
    read(schema, india(17))

    assert close_finished_bidding(schema, india(17)) == 1
    assert close_finished_bidding(schema, india(17, 14)) == 0
    assert states(schema)[-1] == ("bidding_closed", date(2026, 12, 16))


def test_an_issue_never_seen_open_is_never_closed(schema: psycopg.Connection) -> None:
    """An issue withdrawn before its first day leaves the list, and its days still pass."""
    read(schema, india(9), status="forthcoming")

    assert close_finished_bidding(schema, india(16)) == 0
    assert states(schema) == []


@pytest.mark.parametrize("opens_on", [date(2026, 12, 11), date(2026, 12, 15)])
def test_an_issue_first_read_after_its_last_bid_opened_and_closed(
    schema: psycopg.Connection, opens_on: date
) -> None:
    """Both states can be dated one day and read at one time."""
    read(schema, india(15, 19, 15), opens_on=opens_on)
    close_finished_bidding(schema, india(15, 19, 15))

    assert states(schema) == [("bidding_open", opens_on), ("bidding_closed", date(2026, 12, 15))]
    assert close_finished_bidding(schema, india(16)) == 0


def test_two_runs_closing_bidding_at_once_close_it_once(
    schema: psycopg.Connection, postgres_dsn: str
) -> None:
    read(schema, india(15))
    schema.commit()
    assert close_finished_bidding(schema, india(15, 19, 15)) == 1

    options = f"-csearch_path={MIGRATION_SCHEMA},public"
    with psycopg.connect(postgres_dsn, options=options) as second, ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(close_finished_bidding, second, india(15, 19, 15))
        with pytest.raises(TimeoutError):
            waiting.result(timeout=0.3)
        schema.commit()

        assert waiting.result(timeout=10) == 0
