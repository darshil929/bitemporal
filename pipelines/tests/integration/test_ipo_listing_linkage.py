"""An issue is linked to the instrument that listed under its symbol, where that is certain."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import psycopg
import pytest
from alembic.config import Config
from dagster import build_asset_context

from fixtures.database import MIGRATION_SCHEMA, PointedDatabase
from pipelines.assets.ipo.listing_linkage import ipo_listing_linkage
from pipelines.india_clock import INDIA
from pipelines.ipo_issue_matching import store_issue
from pipelines.ipo_listing_linkage import link_listings
from pipelines.sources.bse.public_issues import IssueTerms, PublicIssue

READ_AT = datetime(2026, 12, 10, 11, tzinfo=INDIA)
NOW = datetime(2026, 12, 21, 11, tzinfo=INDIA)

ATOMBERG = "INE0PF101013"
RELIANCE = "INE002A01018"
# An ISIN issued in place of an older one.
SPLIT = "INE002A01026"
FIRST_DAY = date(2026, 12, 18)


@pytest.fixture
def schema(migrated: Config, postgres_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public"
    ) as connection:
        for day in (15, 16, 17):
            answer(connection, date(2026, 12, day), "succeeded")
        yield connection


def answer(
    connection: psycopg.Connection, day: date, outcome: str, fetched_at: datetime = READ_AT
) -> None:
    connection.execute(
        "insert into ingestion_log (source_id, partition_key, schema_version, outcome, fetched_at,"
        " row_count) values ('bse_bhavcopy_equity', %s, 'udiff', %s, %s, %s)",
        (day.isoformat(), outcome, fetched_at, 1 if outcome == "succeeded" else None),
    )


def add_issue(
    connection: psycopg.Connection,
    number: str = "8138",
    closes: int = 15,
    symbol: str | None = "ATOMBERG",
    read_at: datetime = READ_AT,
) -> int:
    opens_on, closes_on = date(2026, 12, 11), date(2026, 12, closes)
    issue = PublicIssue(
        issue_number=number,
        name="Atomberg Technologies Limited",
        board="mainboard",
        status="forthcoming",
        opens_on=opens_on,
        closes_on=closes_on,
        price_band=None,
    )
    terms = IssueTerms(
        issue_number=number,
        symbol=symbol,
        opens_on=opens_on,
        closes_on=closes_on,
        shares_offered=None,
        price_band=None,
        market_lot=None,
        minimum_bid_quantity=None,
    )
    return store_issue(connection, issue, terms, read_at).issue_id


def list_instrument(
    connection: psycopg.Connection,
    isin: str,
    venue: str,
    symbol: str = "ATOMBERG",
    first_day: date = FIRST_DAY,
) -> None:
    connection.execute(
        "insert into instrument_master (isin, name, country, instrument_type)"
        " values (%s, %s, 'IN', 'equity') on conflict do nothing",
        (isin, symbol),
    )
    connection.execute(
        "insert into listing (isin, exchange, local_symbol, listing_date) values (%s, %s, %s, %s)",
        (isin, venue, symbol, first_day),
    )
    hold_bar(connection, isin, venue, symbol, first_day)


def hold_bar(connection: psycopg.Connection, isin: str, venue: str, symbol: str, day: date) -> None:
    connection.execute(
        "insert into price_daily (isin, venue, trade_date, as_of_date, open, high, low, close,"
        " volume, local_symbol) values (%s, %s, %s, %s, 1, 1, 1, 1, 1, %s)",
        (isin, venue, day, day, symbol),
    )


def links(connection: psycopg.Connection) -> list[tuple[object, ...]]:
    return connection.execute(
        "select reached.issue_id, isin.value, reached.as_of_date, isin.as_of_date, isin.source_id"
        " from ipo_state_transition as reached left join ipo_issue_identifier as isin"
        " on isin.issue_id = reached.issue_id and isin.kind = 'isin' where state = 'listed'"
        " order by reached.issue_id"
    ).fetchall()


def test_an_issue_is_linked_on_the_day_its_instrument_first_traded_at_bse(
    schema: psycopg.Connection,
) -> None:
    """NSE can list it some days before, and can hold the symbol for another company."""
    issue = add_issue(schema)
    list_instrument(schema, ATOMBERG, "NSE", first_day=date(2026, 12, 16))
    assert link_listings(schema, NOW).linked == []

    for first_day in (date(2026, 12, 21), FIRST_DAY):
        list_instrument(schema, ATOMBERG, "BSE", first_day=first_day)
    found = link_listings(schema, NOW)

    assert (found.linked, found.unlinked) == ([issue], [])
    assert links(schema) == [(issue, ATOMBERG, FIRST_DAY, FIRST_DAY, "bse_bhavcopy_equity")]
    assert link_listings(schema, NOW).linked == []


def test_a_symbol_two_instruments_listed_under_is_refused(schema: psycopg.Connection) -> None:
    issue = add_issue(schema)
    list_instrument(schema, ATOMBERG, "BSE")
    list_instrument(schema, RELIANCE, "NSE")

    found = link_listings(schema, NOW)

    assert found.unlinked == [f"issue {issue}: ATOMBERG leads to {RELIANCE}, {ATOMBERG}"]
    assert links(schema) == []


def test_an_instrument_two_issues_lead_to_is_refused(schema: psycopg.Connection) -> None:
    """A company whose first issue failed can file again and use the same symbol."""
    add_issue(schema, "8138", 14)
    list_instrument(schema, ATOMBERG, "BSE")
    assert len(link_listings(schema, NOW).linked) == 1

    add_issue(schema, "8901", 15)
    found = link_listings(schema, NOW)

    assert (found.linked, len(found.unlinked)) == ([], 1)


@pytest.mark.parametrize("first_day", [date(2024, 1, 2), date(2026, 12, 15), date(2027, 1, 15)])
def test_a_listing_opened_at_another_time_is_not_the_issues(
    schema: psycopg.Connection, first_day: date
) -> None:
    add_issue(schema)
    list_instrument(schema, RELIANCE, "BSE", first_day=first_day)

    assert link_listings(schema, NOW).linked == []


def test_an_instrument_that_traded_before_is_not_the_issues(schema: psycopg.Connection) -> None:
    """One is renamed to the symbol after years, the other changes its ISIN in a split."""
    add_issue(schema)
    list_instrument(schema, RELIANCE, "NSE", symbol="RELIANCE", first_day=date(2011, 6, 22))
    list_instrument(schema, RELIANCE, "BSE")
    list_instrument(schema, SPLIT, "BSE")
    schema.execute(
        "insert into instrument_succession values (%s, 'BSE', %s, %s)", (RELIANCE, SPLIT, FIRST_DAY)
    )

    assert link_listings(schema, NOW).linked == []


def test_the_symbol_and_the_last_day_read_most_recently_are_followed(
    schema: psycopg.Connection,
) -> None:
    add_issue(schema, closes=20, symbol="ATOMTECH")
    issue = add_issue(schema, closes=15, read_at=READ_AT + timedelta(days=1))
    list_instrument(schema, ATOMBERG, "BSE")

    assert link_listings(schema, NOW).linked == [issue]


def hold_prices(connection: psycopg.Connection, venue: str, days: int) -> None:
    """Prices held to a number of days after bidding closed on 15 December."""
    day = date(2026, 12, 15) + timedelta(days=days)
    connection.execute(
        "insert into trading_day (venue, trade_date, as_of_date, is_complete, bars,"
        " divergent_instruments) values (%s, %s, %s, true, 1, 0)",
        (venue, day, day),
    )


@pytest.mark.parametrize(("days", "named"), [(13, 1), (14, 2), (60, 2), (61, 0)])
def test_an_issue_not_linked_is_named_until_two_months_after_it_closed(
    schema: psycopg.Connection, days: int, named: int
) -> None:
    """One is not certain, and one has not listed, which is named once two weeks have passed. The
    days are counted to the last prices held for BSE, which stand still while no sync runs."""
    add_issue(schema, "8901", symbol=None)
    add_issue(schema)
    list_instrument(schema, ATOMBERG, "BSE")
    list_instrument(schema, RELIANCE, "NSE")
    hold_prices(schema, "NSE", 30)
    assert len(link_listings(schema, NOW).unlinked) == 1

    hold_prices(schema, "BSE", days)

    assert len(link_listings(schema, NOW).unlinked) == named


def test_an_issue_is_linked_however_late_its_listing_is_read(schema: psycopg.Connection) -> None:
    issue = add_issue(schema)
    hold_prices(schema, "BSE", 90)
    assert link_listings(schema, NOW).linked == []

    list_instrument(schema, ATOMBERG, "BSE")

    assert link_listings(schema, NOW).linked == [issue]


def test_a_listing_waits_for_the_days_before_it_to_be_read(schema: psycopg.Connection) -> None:
    """A sync reads seven days, so prices can be held from a day after the listing. A day answered
    as not published before its evening is not yet read."""
    issue = add_issue(schema)
    monday, tuesday = date(2026, 12, 21), date(2026, 12, 22)
    list_instrument(schema, ATOMBERG, "BSE", first_day=tuesday)
    answer(schema, FIRST_DAY, "not_published", datetime(2026, 12, 19, 8, tzinfo=INDIA))
    answer(schema, monday, "failed", datetime(2026, 12, 21, 21, tzinfo=INDIA))
    answer(schema, monday, "not_published", datetime(2026, 12, 21, 20, 29, tzinfo=INDIA))
    hold_prices(schema, "BSE", 14)
    later = NOW + timedelta(days=9)

    waiting = link_listings(schema, later)
    assert waiting.linked == []
    assert waiting.unlinked == [
        f"issue {issue}: ATOMBERG held from 2026-12-22, unread before: 2026-12-21"
    ]

    answer(schema, monday, "not_published", datetime(2026, 12, 21, 20, 30, tzinfo=INDIA))
    assert link_listings(schema, later).linked == [issue]


def test_a_day_filled_since_the_listings_were_derived_is_the_first_day(
    schema: psycopg.Connection,
) -> None:
    """A sync stores a day's prices some minutes before it derives the listings from them."""
    issue = add_issue(schema)
    list_instrument(schema, ATOMBERG, "BSE", first_day=date(2026, 12, 21))
    hold_bar(schema, ATOMBERG, "BSE", "ATOMBERG", FIRST_DAY)
    answer(schema, FIRST_DAY, "succeeded")

    assert link_listings(schema, NOW + timedelta(days=9)).linked == [issue]
    assert [row[2] for row in links(schema)] == [FIRST_DAY]


def test_an_instrument_renamed_to_the_symbol_is_dated_its_first_day(
    schema: psycopg.Connection,
) -> None:
    issue = add_issue(schema)
    list_instrument(schema, ATOMBERG, "BSE", symbol="ATOMTECH")
    list_instrument(schema, ATOMBERG, "BSE", first_day=date(2026, 12, 23))

    assert link_listings(schema, NOW + timedelta(days=9)).linked == [issue]
    assert [row[2] for row in links(schema)] == [FIRST_DAY]


def test_two_runs_at_once_link_an_issue_once(schema: psycopg.Connection, postgres_dsn: str) -> None:
    issue = add_issue(schema)
    list_instrument(schema, ATOMBERG, "BSE")
    schema.commit()
    assert link_listings(schema, NOW).linked == [issue]

    options = f"-csearch_path={MIGRATION_SCHEMA},public"
    with psycopg.connect(postgres_dsn, options=options) as second, ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(link_listings, second, NOW)
        with pytest.raises(TimeoutError):
            waiting.result(timeout=0.3)
        schema.commit()

        assert waiting.result(timeout=10).linked == []


def test_a_link_that_is_not_certain_fails_the_check(
    schema: psycopg.Connection, postgres_dsn: str
) -> None:
    add_issue(schema)
    list_instrument(schema, ATOMBERG, "BSE")
    list_instrument(schema, RELIANCE, "NSE")
    schema.commit()

    result = ipo_listing_linkage(build_asset_context(), PointedDatabase(dsn=postgres_dsn))

    assert result.check_results[0].passed is False
