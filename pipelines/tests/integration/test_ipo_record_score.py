"""How often the last three years of a company brought a profit and cash, from what real
prospectuses print."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import psycopg
import pytest

from fixtures.ipo_valuation import Printed, read
from fixtures.public_issues import READ_AT, TRANSLINE, add_offer_document, add_recorded_issue

MILLION = "₹ million"
ENDS = ("2026-03-31", "2025-03-31", "2024-03-31")


REASONS = """
    select distinct missing_reason from mart_ipo_scorecard_evidence
    where component = 'financial_record' and issue_id = %s
"""


def record(profits: str, cash: str, earned: str = "1.00 1.00 1.00") -> Printed:
    """Three years of each, the latest first, as they are read."""
    printed: Printed = {("basic_eps", end): (each, "₹") for end, each in zip(ENDS, earned.split(), strict=True)}  # fmt: skip
    for at, (end, each) in enumerate(zip(ENDS, profits.split(), strict=False)):
        printed["earlier_profit" if at else "profit", end] = (each, MILLION)
    for end, each in zip(ENDS, cash.split(), strict=False):
        printed["cash_from_operations", end] = (each, MILLION)
    return printed


def scored(connection: psycopg.Connection, issue: int) -> tuple[Any, ...]:
    (row,) = read(
        connection,
        "select score, not_scored_reason, summary from mart_ipo_scorecard"
        " where component = 'financial_record' and issue_id = %s",
        issue,
    )
    return row


@pytest.mark.parametrize(
    ("printed", "score", "summary"),
    [
        (
            record("2,010.52 1,468.24 900.57", "3,069.53 496.21 1,081.51"),
            100,
            "A profit in 3 of the last 3 financial years, and cash from operations in 3.",
        ),
        (
            record("702.77 483.33 354.67", "(75.64) (802.17) (377.35)"),
            50,
            "A profit in 3 of the last 3 financial years, and cash from operations in 0.",
        ),
        (
            record("(687.14) (2,450.01) (3,212.68)", "335.74 (1,829.90) (2,452.36)"),
            17,
            "A profit in 0 of the last 3 financial years, and cash from operations in 1.",
        ),
        (
            record("", "299.07 439.93 233.52", "5.58 2.88 (3.10)"),
            83,
            "A profit in 2 of the last 3 financial years, and cash from operations in 3.",
        ),
        (
            record("(1.00) (1.00) (1.00)", "(1.00) (1.00) (1.00)"),
            0,
            "A profit in 0 of the last 3 financial years, and cash from operations in 0.",
        ),
    ],
    ids=["every year", "no cash", "losses", "profit by the share", "neither"],
)
def test_the_score_is_the_part_of_six_questions_answered_yes(
    issue_models: psycopg.Connection, printed: Printed, score: int, summary: str
) -> None:
    issue = add_recorded_issue(issue_models, TRANSLINE)
    add_offer_document(issue_models, issue, "rhp", printed)

    assert scored(issue_models, issue) == (score, None, summary)


@pytest.mark.parametrize(
    ("kind", "printed", "reason"),
    [
        ("rhp", record("1.00 1.00 1.00", "1.00 1.00"), "figures_not_read"),
        ("drhp", record("1.00 1.00 1.00", "1.00 1.00 1.00"), "draft_alone"),
        ("rhp", {**record("1.00 1.00 1.00", ""), "business": ("lender", None)}, "lender_or_insurer"),
        ("rhp", {**record("", "", "0.00 1.00 1.00"), "business": ("insurer", None)},
         "lender_or_insurer"),
        (None, {}, "no_offer_document"),
    ],
    ids=["a year of cash", "a draft", "a lender", "an insurer", "no document"],
)  # fmt: skip
def test_a_question_without_an_answer_leaves_no_score(
    issue_models: psycopg.Connection, kind: str | None, printed: Printed, reason: str
) -> None:
    issue = add_recorded_issue(issue_models, TRANSLINE)
    if kind is not None:
        add_offer_document(issue_models, issue, kind, printed)

    assert scored(issue_models, issue) == (None, reason, None)
    answers = """
        select input, missing_reason is null, value is null, as_of_timestamp
        from mart_ipo_scorecard_evidence where component = 'financial_record' and issue_id = %s
    """
    rows = read(issue_models, answers, issue)
    assert sorted(row[0] for row in rows) == ["cash_from_operations"] * 3 + ["profit"] * 3
    assert all(is_answered != is_absent for _, is_answered, is_absent, _ in rows)
    assert reason in {each for (each,) in read(issue_models, REASONS, issue)}


def test_a_refusal_is_dated_by_the_document_it_is_of(issue_models: psycopg.Connection) -> None:
    issue = add_recorded_issue(issue_models, TRANSLINE)
    add_offer_document(issue_models, issue, "rhp", {})
    later = READ_AT + timedelta(days=3)
    issue_models.execute("set local session_replication_role = replica")
    issue_models.execute("update ipo_document set observed_at = %s where issue_id = %s", (later, issue))  # fmt: skip

    dated = """
        select as_of_timestamp from mart_ipo_scorecard
        where component = 'financial_record' and issue_id = %s
    """
    assert read(issue_models, dated, issue) == [(later,)]


def test_each_answer_shows_its_amount_its_year_and_its_page(
    issue_models: psycopg.Connection,
) -> None:
    issue = add_recorded_issue(issue_models, TRANSLINE)
    printed = record("702.77 483.33 354.67", "(75.64) (802.17) (377.35)")
    add_offer_document(issue_models, issue, "rhp", printed)

    query = """
        select input, item, value, unit, period_date, document_kind, document_page, quote
        from mart_ipo_scorecard_evidence where component = 'financial_record' and issue_id = %s
        order by input, item desc
    """
    rows = read(issue_models, query, issue)
    assert len(rows) == 6
    assert rows[0] == (
        "cash_from_operations",
        "2026-03-31",
        Decimal(-75_640_000),
        "rupees",
        date(2026, 3, 31),
        "rhp",
        1,
        "(75.64)",
    )
    assert rows[5][:3] == ("profit", "2024-03-31", Decimal(354_670_000))
