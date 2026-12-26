"""The odds of one smallest application, held against six allotments as they were published."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

import psycopg
import pytest

from fixtures.public_issues import (
    ANJALI,
    APAR,
    ATOMBERG,
    TRANSLINE,
    add_recorded_books,
    add_recorded_issue,
)
from pipelines.india_clock import INDIA
from pipelines.ipo_subscription_capture import store_book
from pipelines.sources.bse.ipo_subscription import CategoryDemand, IssueBook

CLOSED_AT = datetime(2026, 12, 15, 17, 0, tzinfo=INDIA)


def odds(connection: psycopg.Connection, issue_id: int, columns: str) -> tuple[Any, ...]:
    """What the application's role reads of an issue's odds."""
    connection.execute("set local role bitemporal_api")
    row = connection.execute(
        f"select {columns} from mart_ipo_allotment_odds where issue_id = %s", (issue_id,)
    ).fetchone()
    connection.execute("reset role")
    assert row is not None
    return row


@pytest.mark.parametrize(
    ("number", "kind", "one_in"),
    [(ATOMBERG, "floor", 83), (ANJALI, "floor", 26), (APAR, "applications", 11)],
)
def test_a_recorded_book_states_its_odds_and_how_they_are_known(
    issue_models: psycopg.Connection, number: str, kind: str, one_in: int
) -> None:
    issue = add_recorded_issue(issue_models, number)
    add_recorded_books(issue_models, issue, number)

    assert odds(issue_models, issue, "kind, one_in, not_stated_reason") == (kind, one_in, None)


def test_an_issue_not_open_yet_says_so(issue_models: psycopg.Connection) -> None:
    issue = add_recorded_issue(issue_models, TRANSLINE)

    assert odds(issue_models, issue, "one_in, not_stated_reason") == (None, "bidding_not_opened")


@pytest.mark.parametrize(
    ("company", "times", "published"),
    [
        ("Bharat Coking Coal", "49.25", "0.0335"),
        ("Amagi Media Labs", "9.54", "0.1250"),
        ("Fractal Analytics", "1.08", "1.0000"),
        ("Atomberg Technologies", "82.16", "0.0161"),
        ("Sillverton Industries", "6.26", "0.1871"),
        ("E to E Transportation", "544.28", "0.00185"),
    ],
)
def test_the_odds_published_after_an_allotment_were_never_below_the_floor(
    issue_models: psycopg.Connection, company: str, times: str, published: str
) -> None:
    """The multiple is the retail one at the close; the share allotted is the registrar's."""
    issue = add_recorded_issue(issue_models, ATOMBERG)
    offered = 118 * 100_000
    book = IssueBook(
        book="consolidated",
        exchange_as_of=CLOSED_AT,
        categories=(
            CategoryDemand(
                category="retail",
                shares_offered=offered,
                shares_bid=int(offered * Decimal(times)),
                applications=None,
                times_printed=None,
            ),
        ),
    )
    store_book(issue_models, issue, book, CLOSED_AT)

    kind, floor = odds(issue_models, issue, "kind, probability")

    assert kind == "floor"
    assert floor <= Decimal(published), company
    assert floor > Decimal(published) * Decimal("0.6")


def test_the_odds_move_with_each_reading(issue_models: psycopg.Connection) -> None:
    """The models are views, so a capture shows with no model run after it."""
    issue = add_recorded_issue(issue_models, ATOMBERG)
    told = []
    for day, bid in ((11, 118 * 50), (14, 118 * 400)):
        at = datetime(2026, 12, day, 17, tzinfo=INDIA)
        demand = CategoryDemand(
            category="retail",
            shares_offered=118 * 100,
            shares_bid=bid,
            applications=None,
            times_printed=None,
        )
        book = IssueBook(book="consolidated", exchange_as_of=at, categories=(demand,))
        store_book(issue_models, issue, book, at)
        told.append(odds(issue_models, issue, "one_in, is_enough_for_all, exchange_as_of::date"))

    assert told == [(1, True, date(2026, 12, 11)), (4, False, date(2026, 12, 14))]
