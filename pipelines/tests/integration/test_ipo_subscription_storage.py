"""An issue's books are stored each time they are read, and each time they were due to be."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import psycopg
import pytest
from alembic.config import Config

from fixtures.database import MIGRATION_SCHEMA

DAY = date(2026, 12, 24)
# 14:00 and 17:15 in India.
AFTERNOON = datetime(2026, 12, 24, 8, 30, tzinfo=UTC)
CLOSE = datetime(2026, 12, 24, 11, 45, tzinfo=UTC)

BOOK_ROW = (
    "insert into ipo_subscription (issue_id, source_id, book, category, observed_at, as_of_date,"
    " exchange_as_of, shares_offered, shares_bid, applications)"
    " values (%(issue)s, 'bse_ipo_subscription', %(book)s, %(category)s, %(observed_at)s,"
    " %(as_of_date)s, %(exchange_as_of)s, %(offered)s, %(bid)s, %(applications)s)"
)
CAPTURE_ROW = (
    "insert into ipo_capture_run (issue_id, scheduled_at, ran_at, outcome, detail)"
    " values (%s, %s, %s, %s, %s)"
)


@pytest.fixture
def schema(migrated: Config, postgres_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public"
    ) as connection:
        yield connection


@pytest.fixture
def issue(schema: psycopg.Connection) -> int:
    row = schema.execute(
        "insert into ipo_issue (board, first_seen_at) values ('mainboard', %s) returning issue_id",
        (AFTERNOON,),
    ).fetchone()
    assert row is not None
    return int(row[0])


def reading(issue: int, observed_at: datetime = AFTERNOON, **values: object) -> dict[str, object]:
    return {
        "issue": issue,
        "book": "consolidated",
        "category": "retail",
        "observed_at": observed_at,
        "as_of_date": DAY,
        "exchange_as_of": observed_at - timedelta(minutes=1),
        "offered": 3_465_000,
        "bid": 14_067_680,
        "applications": None,
        **values,
    }


def test_every_reading_of_a_day_is_kept_with_the_books_own_time(
    schema: psycopg.Connection, issue: int
) -> None:
    schema.execute(BOOK_ROW, reading(issue))
    schema.execute(BOOK_ROW, reading(issue, CLOSE, bid=20_000_000))

    kept = schema.execute(
        "select exchange_as_of, shares_bid from ipo_subscription order by observed_at"
    ).fetchall()

    assert kept == [
        (AFTERNOON - timedelta(minutes=1), 14_067_680),
        (CLOSE - timedelta(minutes=1), 20_000_000),
    ]


def test_the_books_and_categories_of_one_reading_stand_apart(
    schema: psycopg.Connection, issue: int
) -> None:
    schema.execute(BOOK_ROW, reading(issue))
    schema.execute(BOOK_ROW, reading(issue, category="total", bid=21_451_210))
    schema.execute(BOOK_ROW, reading(issue, book="bse", bid=5_601_310))

    assert schema.execute(
        "select book, category, shares_bid from ipo_subscription order by book, category"
    ).fetchall() == [
        ("bse", "retail", 5_601_310),
        ("consolidated", "retail", 14_067_680),
        ("consolidated", "total", 21_451_210),
    ]


def test_a_reading_written_again_stores_nothing(schema: psycopg.Connection, issue: int) -> None:
    schema.execute(BOOK_ROW, reading(issue))

    again = schema.execute(f"{BOOK_ROW} on conflict do nothing", reading(issue))

    assert again.rowcount == 0


@pytest.mark.parametrize(
    "values",
    [
        {"exchange_as_of": None},
        {"bid": None},
    ],
)
def test_a_missing_book_is_not_stored_as_an_empty_one(
    schema: psycopg.Connection, issue: int, values: dict[str, object]
) -> None:
    with pytest.raises(psycopg.errors.NotNullViolation):
        schema.execute(BOOK_ROW, reading(issue, **values))


@pytest.mark.parametrize(
    "values",
    [
        {"book": "nse"},
        {"category": "1(a)"},
        {"offered": 0},
        {"bid": -1},
        {"applications": -1},
        {"as_of_date": DAY + timedelta(days=1)},
    ],
)
def test_a_row_no_book_can_hold_is_refused(
    schema: psycopg.Connection, issue: int, values: dict[str, object]
) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        schema.execute(BOOK_ROW, reading(issue, **values))


def test_a_capture_that_never_ran_is_recorded_beside_one_that_did(
    schema: psycopg.Connection, issue: int
) -> None:
    schema.execute(CAPTURE_ROW, (issue, AFTERNOON, None, "missed", None))
    schema.execute(CAPTURE_ROW, (issue, CLOSE, CLOSE + timedelta(seconds=9), "stored", None))

    with pytest.raises(psycopg.errors.UniqueViolation):
        schema.execute(CAPTURE_ROW, (issue, AFTERNOON, None, "missed", None))


@pytest.mark.parametrize(
    ("ran_at", "outcome", "detail"),
    [
        (None, "stored", None),
        (CLOSE, "missed", None),
        (CLOSE, "failed", None),
        (AFTERNOON, "stored", None),
        (CLOSE, "skipped", None),
    ],
)
def test_a_capture_whose_outcome_does_not_match_what_happened_is_refused(
    schema: psycopg.Connection,
    issue: int,
    ran_at: datetime | None,
    outcome: str,
    detail: str | None,
) -> None:
    """A capture stored without a run, missed with one, failed without a reason, or run early."""
    with pytest.raises(psycopg.errors.CheckViolation):
        schema.execute(CAPTURE_ROW, (issue, CLOSE, ran_at, outcome, detail))


@pytest.mark.parametrize("table", ["ipo_subscription", "ipo_capture_run"])
def test_neither_a_reading_nor_a_capture_can_be_changed(
    schema: psycopg.Connection, issue: int, table: str
) -> None:
    schema.execute(BOOK_ROW, reading(issue))
    schema.execute(CAPTURE_ROW, (issue, CLOSE, CLOSE, "stored", None))

    with pytest.raises(psycopg.errors.RestrictViolation):
        schema.execute(f"update {table} set issue_id = issue_id")
