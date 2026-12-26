"""Public issues as the application reads them, from the exchange's recorded answers."""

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
    add_recorded_issue,
    recorded_issue,
)
from pipelines.india_clock import INDIA
from pipelines.ipo_bidding_states import close_finished_bidding
from pipelines.ipo_issue_matching import store_issue


def shown(connection: psycopg.Connection, issue_id: int, columns: str) -> tuple[Any, ...]:
    """What the application's role reads of an issue."""
    connection.execute("set local role bitemporal_api")
    row = connection.execute(
        f"select {columns} from mart_ipo_issues where issue_id = %s", (issue_id,)
    ).fetchone()
    connection.execute("reset role")
    assert row is not None
    return row


@pytest.mark.parametrize(
    ("number", "board", "shares", "amount"),
    [
        (ATOMBERG, "mainboard", 118, "14986"),
        (ANJALI, "mainboard", 27, "14553"),
        (APAR, "sme", 3200, "240000"),
    ],
)
def test_an_issue_shows_the_smallest_application_and_what_it_blocks(
    issue_models: psycopg.Connection, number: str, board: str, shares: int, amount: str
) -> None:
    """Two lots are the smallest application on the platform for smaller companies."""
    issue = add_recorded_issue(issue_models, number)

    assert shown(issue_models, issue, "board, minimum_shares, application_amount") == (
        board,
        shares,
        Decimal(amount),
    )


def test_an_issue_reads_from_announced_through_bidding_to_its_listing(
    issue_models: psycopg.Connection,
) -> None:
    announced = add_recorded_issue(issue_models, TRANSLINE)
    issue = add_recorded_issue(issue_models, ATOMBERG, datetime(2026, 12, 11, 11, tzinfo=INDIA))
    states = [shown(issue_models, issue, "state, state_as_of_date, isin")]
    close_finished_bidding(issue_models, datetime(2026, 12, 15, 19, 15, tzinfo=INDIA))
    states.append(shown(issue_models, issue, "state, state_as_of_date, isin"))
    listed_at = datetime(2026, 12, 18, 21, tzinfo=INDIA)
    issue_models.execute(
        "insert into ipo_state_transition values (%s, %s, '2026-12-18', 'test', 'listed')",
        (issue, listed_at),
    )
    issue_models.execute(
        "insert into ipo_issue_identifier (issue_id, kind, value, observed_at, as_of_date,"
        " source_id) values (%s, 'isin', 'INE0PF101013', %s, '2026-12-18', 'test')",
        (issue, listed_at),
    )
    states.append(shown(issue_models, issue, "state, state_as_of_date, isin"))

    assert shown(issue_models, announced, "company_name, state, opens_on, isin") == (
        "Transline Technologies Limited",
        None,
        date(2026, 12, 28),
        None,
    )
    assert states == [
        ("bidding_open", date(2026, 12, 11), None),
        ("bidding_closed", date(2026, 12, 15), None),
        ("listed", date(2026, 12, 18), "INE0PF101013"),
    ]


def test_a_last_day_moved_while_bidding_is_open_is_shown_at_once(
    issue_models: psycopg.Connection,
) -> None:
    """The models are views, so a reading shows with no model run after it."""
    issue = add_recorded_issue(issue_models, ANJALI)
    extended = recorded_issue(ANJALI).model_copy(update={"closes_on": date(2026, 12, 23)})
    store_issue(issue_models, extended, None, datetime(2026, 12, 22, 17, 15, tzinfo=INDIA))

    assert shown(issue_models, issue, "closes_on, minimum_shares") == (date(2026, 12, 23), 27)
