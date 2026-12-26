"""The price of an issue against the listed companies its prospectus names."""

from typing import Any

import psycopg
import pytest

from fixtures.ipo_valuation import (
    CABLES,
    LENDER,
    LENDERS,
    NETWORKS,
    OSWAL,
    SOLD,
    add_issue,
    read,
)


def scored(connection: psycopg.Connection, issue: int) -> tuple[Any, ...]:
    (row,) = read(
        connection,
        "select score, not_scored_reason, summary from mart_ipo_scorecard"
        " where component = 'valuation' and issue_id = %s",
        issue,
    )
    return row


def test_a_company_that_barely_earns_is_left_out(issue_models: psycopg.Connection) -> None:
    score, reason, summary = scored(issue_models, add_issue(issue_models, OSWAL, CABLES, "106"))

    assert (score, reason) == (27, None)
    assert summary == (
        "The issue costs 79.6 times its yearly profit, and the middle of the 4 companies compared"
        " 29.0 times. 1 of the 5 it names is left out."
    )


def test_a_lender_is_compared_by_its_net_assets(issue_models: psycopg.Connection) -> None:
    issue = add_issue(issue_models, LENDER, LENDERS, "110", "peer_net_asset_value")

    score, reason, summary = scored(issue_models, issue)
    assert (score, reason) == (37, None)
    assert summary == (
        "The issue costs 1.7 times its net assets, and the middle of the 3 companies compared"
        " 1.0 times."
    )


def test_fewer_than_three_companies_leave_no_score(issue_models: psycopg.Connection) -> None:
    """Of the three Transline names, two stand above 100 times their earnings."""
    issue = add_issue(issue_models, SOLD, NETWORKS, "265")

    assert scored(issue_models, issue) == (None, "fewer_than_three_peers", None)


@pytest.mark.parametrize(
    ("price", "score"), [("0.01", 99), ("1000000", 1)], ids=["nearly nothing", "far above"]
)
def test_neither_end_of_the_scale_is_reached(
    issue_models: psycopg.Connection, price: str, score: int
) -> None:
    assert scored(issue_models, add_issue(issue_models, SOLD, CABLES, price))[0] == score
