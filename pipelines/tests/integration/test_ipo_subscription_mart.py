"""The demand for public issues as the application reads it, from the exchange's recorded books."""

from decimal import Decimal
from typing import Any

import psycopg
import pytest

from fixtures.public_issues import (
    ANJALI,
    APAR,
    ATOMBERG,
    add_recorded_books,
    add_recorded_issue,
)


def shown(
    connection: psycopg.Connection, issue_id: int, category: str, columns: str
) -> tuple[Any, ...]:
    """What the application's role reads of a category of the latest consolidated book."""
    connection.execute("set local role bitemporal_api")
    row = connection.execute(
        f"select {columns} from mart_ipo_subscription"
        " where issue_id = %s and category = %s and book = 'consolidated' and is_latest",
        (issue_id, category),
    ).fetchone()
    connection.execute("reset role")
    assert row is not None
    return row


@pytest.mark.parametrize(
    ("number", "offered", "bid", "times", "applications"),
    [
        (ATOMBERG, 10_435_892, 857_395_316, "82.1583", None),
        (ANJALI, 7_519_531, 189_487_647, "25.1994", None),
        (APAR, 835_200, 8_867_200, "10.6169", 2771),
    ],
)
def test_retail_demand_reads_as_the_exchange_states_it(
    issue_models: psycopg.Connection,
    number: str,
    offered: int,
    bid: int,
    times: str,
    applications: int | None,
) -> None:
    issue = add_recorded_issue(issue_models, number)
    add_recorded_books(issue_models, issue, number)

    assert shown(
        issue_models, issue, "retail", "shares_offered, shares_bid, times_subscribed, applications"
    ) == (offered, bid, Decimal(times), applications)
