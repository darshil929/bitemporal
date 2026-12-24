"""Issues of the exchange's list are matched by number, and written where something changed."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from alembic.config import Config

from fixtures.database import MIGRATION_SCHEMA
from pipelines.india_clock import INDIA
from pipelines.ipo_issue_matching import store_issue
from pipelines.sources.bse.public_issues import IssueTerms, PriceBand, PublicIssue

BAND = PriceBand(low=Decimal("120.00"), high=Decimal("127.00"))


def india(day: int, hour: int = 11, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=INDIA)


def listed(**changes: Any) -> PublicIssue:
    values: dict[str, Any] = {
        "issue_number": "8138",
        "name": "Atomberg Technologies Limited",
        "board": "mainboard",
        "status": "forthcoming",
        "opens_on": date(2026, 12, 11),
        "closes_on": date(2026, 12, 15),
        "price_band": BAND,
    }
    return PublicIssue(**{**values, **changes})


TERMS = IssueTerms(
    issue_number="8138",
    symbol="ATOMBERG",
    opens_on=date(2026, 12, 11),
    closes_on=date(2026, 12, 15),
    shares_offered=57_736_392,
    price_band=BAND,
    market_lot=118,
    minimum_bid_quantity=118,
)


@pytest.fixture
def schema(migrated: Config, postgres_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public"
    ) as connection:
        yield connection


def test_an_issue_is_created_once_with_its_names_and_terms(schema: psycopg.Connection) -> None:
    first = store_issue(schema, listed(), TERMS, india(9))
    again = store_issue(schema, listed(), TERMS, india(10))

    assert (first.is_new, first.has_new_terms) == (True, True)
    assert (again.is_new, again.has_new_terms) == (False, False)
    assert again.issue_id == first.issue_id
    assert schema.execute(
        "select kind, value, as_of_date from ipo_issue_identifier order by kind"
    ).fetchall() == [
        ("bse_ipo_no", "8138", date(2026, 12, 9)),
        ("exchange_symbol", "ATOMBERG", date(2026, 12, 9)),
        ("name", "Atomberg Technologies Limited", date(2026, 12, 9)),
    ]
    assert schema.execute(
        "select price_low, price_high, lot_size, minimum_shares, shares_offered from ipo_terms"
    ).fetchall() == [(Decimal(120), Decimal(127), 118, 118, 57_736_392)]


def test_two_filings_of_one_company_are_two_issues(schema: psycopg.Connection) -> None:
    first = store_issue(schema, listed(), TERMS, india(9))
    second = store_issue(schema, listed(issue_number="8901"), None, india(9))

    assert second.is_new and second.issue_id != first.issue_id


def test_changed_terms_and_names_are_written_beside_the_first(schema: psycopg.Connection) -> None:
    store_issue(schema, listed(price_band=None), None, india(8))
    announced = store_issue(schema, listed(price_band=None), TERMS, india(9))
    renamed = store_issue(schema, listed(name="Atomberg Limited"), TERMS, india(10))

    assert announced.has_new_terms and not renamed.has_new_terms
    assert schema.execute(
        "select price_low, lot_size from ipo_terms order by observed_at"
    ).fetchall() == [(None, None), (Decimal(120), 118)]
    names = schema.execute(
        "select value from ipo_issue_identifier where kind = 'name' order by observed_at"
    ).fetchall()
    assert names == [("Atomberg Technologies Limited",), ("Atomberg Limited",)]


def test_terms_that_could_not_be_read_stand_as_last_read(schema: psycopg.Connection) -> None:
    """The list still moves the last day, which decides whether the issue takes bids."""
    store_issue(schema, listed(), TERMS, india(9))
    unread = store_issue(schema, listed(), None, india(10))
    extended = store_issue(schema, listed(closes_on=date(2026, 12, 17)), None, india(11))

    assert not unread.has_new_terms and extended.has_new_terms
    assert schema.execute(
        "select closes_on, lot_size, shares_offered from ipo_terms order by observed_at desc"
    ).fetchone() == (date(2026, 12, 17), 118, 57_736_392)


def test_terms_the_table_refuses_leave_the_issue_its_days(schema: psycopg.Connection) -> None:
    """The exchange states a minimum below the lot."""
    misprinted = TERMS.model_copy(update={"minimum_bid_quantity": 11})

    stored = store_issue(schema, listed(), misprinted, india(9))

    assert (stored.is_new, stored.refused) == (True, "ck_ipo_terms_smallest_application")
    assert schema.execute("select opens_on, price_high, lot_size from ipo_terms").fetchall() == [
        (date(2026, 12, 11), Decimal(127), None)
    ]


def test_a_price_band_the_terms_alone_state_stands_while_they_cannot_be_read(
    schema: psycopg.Connection,
) -> None:
    store_issue(schema, listed(price_band=None), TERMS, india(9))

    unread = store_issue(schema, listed(price_band=None), None, india(10))

    assert not unread.has_new_terms


def test_a_new_issue_read_twice_at_once_is_one_issue(
    schema: psycopg.Connection, postgres_dsn: str
) -> None:
    """The second reading waits, then finds the issue the first one added."""
    first = store_issue(schema, listed(), TERMS, india(9))

    options = f"-csearch_path={MIGRATION_SCHEMA},public"
    with psycopg.connect(postgres_dsn, options=options) as second, ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(store_issue, second, listed(), TERMS, india(9))
        with pytest.raises(TimeoutError):
            waiting.result(timeout=0.3)
        schema.commit()
        found = waiting.result(timeout=10)

    assert (found.issue_id, found.is_new) == (first.issue_id, False)
