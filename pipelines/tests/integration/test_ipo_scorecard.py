"""Where the money of an issue goes, scored from what real offer documents print."""

from decimal import Decimal
from typing import Any

import psycopg
import pytest

from fixtures.public_issues import (
    ANJALI,
    ATOMBERG,
    TRANSLINE,
    add_offer_document,
    add_recorded_issue,
)

SHARES = "equity shares"
MILLION = "₹ million"
CRORE = 10_000_000


def read(connection: psycopg.Connection, query: str, issue_id: int) -> list[tuple[Any, ...]]:
    """Rows as the application's role reads them."""
    connection.execute("set local role bitemporal_api")
    rows = connection.execute(query, (issue_id,)).fetchall()
    connection.execute("reset role")
    return rows


def scored(connection: psycopg.Connection, issue_id: int) -> tuple[Any, ...]:
    ((score, reason, summary),) = read(
        connection,
        "select score, not_scored_reason, summary from mart_ipo_scorecard"
        " where component = 'proceeds' and issue_id = %s",
        issue_id,
    )
    return score, reason, summary


@pytest.mark.parametrize(
    ("number", "kind", "printed", "score", "summary"),
    [
        (
            TRANSLINE,
            "rhp",
            {
                "fresh_issue_shares": ("Not Applicable", None),
                "offer_for_sale_shares": ("16,191,500", SHARES),
            },
            0,
            "The company receives none of the money: it goes to holders selling their shares.",
        ),
        (
            ATOMBERG,
            "rhp",
            {
                "fresh_issue_amount": ("4,250.00", MILLION),
                "offer_for_sale_shares": ("71,225,656", SHARES),
            },
            32,
            "32% of the money goes to the company and 68% to holders selling their shares.",
        ),
        (
            ANJALI,
            "prospectus",
            {
                "fresh_issue_amount": ("9,250.00", MILLION),
                "fresh_issue_shares": ("17,161,410", SHARES),
                "offer_for_sale_amount": ("1,750.00", MILLION),
                "offer_for_sale_shares": ("3,246,751", SHARES),
            },
            84,
            "84% of the money goes to the company and 16% to holders selling their shares.",
        ),
        (
            ANJALI,
            "rhp",
            {
                "fresh_issue_shares": ("6,396,000", SHARES),
                "offer_for_sale_shares": ("Not applicable", None),
            },
            100,
            "The company receives all of the money.",
        ),
        (
            ANJALI,
            "rhp",
            {
                "fresh_issue_shares": ("9,990,000", SHARES),
                "offer_for_sale_shares": ("10,000", SHARES),
            },
            99,
            "99% of the money goes to the company and 1% to holders selling their shares.",
        ),
        (
            ANJALI,
            "rhp",
            {
                "fresh_issue_shares": ("10,000", SHARES),
                "offer_for_sale_shares": ("9,990,000", SHARES),
            },
            1,
            "1% of the money goes to the company and 99% to holders selling their shares.",
        ),
    ],
    ids=[
        "transline",
        "atomberg_at_a_price",
        "anjali_in_rupees",
        "all_new",
        "nearly_all",
        "a_little",
    ],
)
def test_the_score_is_the_company_s_part_of_the_money(
    issue_models: psycopg.Connection,
    number: str,
    kind: str,
    printed: dict[str | tuple[str, str], tuple[str, str | None]],
    score: int,
    summary: str,
) -> None:
    issue = add_recorded_issue(issue_models, number)
    add_offer_document(issue_models, issue, kind, printed)

    assert scored(issue_models, issue) == (score, None, summary)


def test_a_score_opens_to_each_input_with_its_page_and_words(
    issue_models: psycopg.Connection,
) -> None:
    issue = add_recorded_issue(issue_models, ATOMBERG)
    printed = {
        "fresh_issue_amount": ("4,250.00", MILLION),
        "offer_for_sale_shares": ("71,225,656", SHARES),
    }
    add_offer_document(issue_models, issue, "rhp", printed)

    assert read(
        issue_models,
        "select input, value, unit, source_id, document_kind, document_page, quote"
        " from mart_ipo_scorecard_evidence where component = 'proceeds' and issue_id = %s"
        " order by input",
        issue,
    ) == [
        (
            "fresh_issue",
            Decimal(425 * CRORE),
            "rupees",
            "bse_offer_documents",
            "rhp",
            1,
            "4,250.00",
        ),
        (
            "offer_for_sale",
            Decimal(71_225_656),
            "shares",
            "bse_offer_documents",
            "rhp",
            1,
            "71,225,656",
        ),
        ("price", Decimal(127), "rupees_per_share", "bse_public_issues", None, None, None),
    ]


def test_the_evidence_shows_the_measure_the_score_was_worked_out_in(
    issue_models: psycopg.Connection,
) -> None:
    issue = add_recorded_issue(issue_models, ANJALI)
    printed = {
        "fresh_issue_amount": ("9,250.00", MILLION),
        "fresh_issue_shares": ("30,000", SHARES),
        "offer_for_sale_shares": ("10,000", SHARES),
    }
    add_offer_document(issue_models, issue, "rhp", printed)

    assert scored(issue_models, issue)[0] == 75
    assert read(
        issue_models,
        "select input, value, unit from mart_ipo_scorecard_evidence"
        " where component = 'proceeds' and issue_id = %s"
        " order by input",
        issue,
    ) == [
        ("fresh_issue", Decimal(30_000), "shares"),
        ("offer_for_sale", Decimal(10_000), "shares"),
    ]


@pytest.mark.parametrize(
    ("printed", "has_price", "reason", "missing"),
    [
        (None, True, "no_offer_document", ["fresh_issue", "offer_for_sale"]),
        ({"basic_eps": ("3.09", "₹")}, True, "offer_not_read", ["fresh_issue", "offer_for_sale"]),
        (
            {
                "fresh_issue_amount": ("4,250.00", MILLION),
                "offer_for_sale_shares": ("71,225,656", SHARES),
            },
            False,
            "price_not_announced",
            ["price"],
        ),
    ],
)
def test_an_input_missing_leaves_the_issue_not_scored_and_is_named(
    issue_models: psycopg.Connection,
    printed: dict[str | tuple[str, str], tuple[str, str | None]] | None,
    has_price: bool,
    reason: str,
    missing: list[str],
) -> None:
    issue = add_recorded_issue(issue_models, ATOMBERG)
    if not has_price:
        issue_models.execute(
            "insert into ipo_terms (issue_id, source_id, observed_at, as_of_date) select issue_id,"
            " source_id, observed_at + interval '1 hour', as_of_date from ipo_terms"
        )
    if printed is not None:
        add_offer_document(issue_models, issue, "rhp", printed)

    assert scored(issue_models, issue) == (None, reason, None)
    assert read(
        issue_models,
        "select input, missing_reason from mart_ipo_scorecard_evidence"
        " where component = 'proceeds' and issue_id = %s and value is null order by input",
        issue,
    ) == [(name, reason) for name in missing]
