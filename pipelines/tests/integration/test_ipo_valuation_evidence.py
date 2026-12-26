"""The figures behind the price of an issue, read as the application reads them."""

from datetime import date
from decimal import Decimal

import psycopg
import pytest

from fixtures.ipo_valuation import (
    CABLES,
    CLOSED_ON,
    NETWORKS,
    OSWAL,
    SOLD,
    Printed,
    add_issue,
    read,
)
from fixtures.public_issues import TRANSLINE, add_recorded_issue


def test_every_figure_shows_its_source_and_a_company_left_out_its_reason(
    issue_models: psycopg.Connection,
) -> None:
    issue = add_issue(issue_models, SOLD, NETWORKS, "265")
    evidence = """
        select input, item, round(value, 2), unit, period_date, missing_reason, left_out_reason,
            source_id, document_page
        from mart_ipo_scorecard_evidence
        where component = 'valuation' and issue_id = %s and item in ('', 'Nelco Limited')
        order by item, input
    """
    document = "bse_offer_documents"
    year = date(2026, 3, 31)
    assert read(issue_models, evidence, issue) == [
        ("company_ratio", "", Decimal("33.81"), "times", None, None, None, None, None),
        ("fresh_issue", "", Decimal(0), "shares", None, None, None, document, 1),
        ("middle_ratio", "", None, "times", None, "fewer_than_three_peers", None, None, None),
        ("price", "", Decimal(265), "rupees_per_share", None, None, None, "bse_public_issues", None),
        ("profit", "", Decimal(702_770_000), "rupees", year, None, None, document, 1),
        ("shares_before_offer", "", Decimal(89_675_000), "shares", None, None, None, document, 1),
        ("peer_close", "Nelco Limited", Decimal("673.80"), "rupees_per_share", CLOSED_ON, None,
         None, "nse_bhavcopy_equity", None),
        ("peer_earnings", "Nelco Limited", Decimal("1.45"), "rupees_per_share", None, None, None,
         document, 1),
        ("peer_ratio", "Nelco Limited", Decimal("464.69"), "times", CLOSED_ON, None,
         "above_100_times_earnings", None, None),
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("printed", "missing"),
    [
        (None, ["company_ratio", "fresh_issue", "middle_ratio", "profit", "shares_before_offer"]),
        (OSWAL, []),
    ],
    ids=["no document", "whole"],
)
def test_no_value_is_absent_without_a_reason(
    issue_models: psycopg.Connection, printed: Printed | None, missing: list[str]
) -> None:
    if printed is None:
        issue = add_recorded_issue(issue_models, TRANSLINE)
    else:
        issue = add_issue(issue_models, printed, CABLES, "106")

    assert read(
        issue_models,
        "select input, missing_reason from mart_ipo_scorecard_evidence where component ="
        " 'valuation' and issue_id = %s and value is null order by input",
        issue,
    ) == [(name, "no_offer_document") for name in missing]
