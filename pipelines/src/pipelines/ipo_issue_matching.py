"""Public issues matched to the exchange's list, with the names and terms it gives.

An issue is known by the number the exchange gives it. A number not seen before is another issue,
whatever its name, since a company that files again has a second one. A name, a symbol or a set of
terms is written when first read and when changed.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import psycopg

from pipelines.india_clock import INDIA
from pipelines.sources.bse.public_issues import SOURCE_ID, IssueTerms, PublicIssue

# Two readings of the list at once would each add an issue neither had seen.
HOLD_ISSUES = "select pg_advisory_xact_lock(hashtext('ipo_issue'))"
NUMBERED = "select issue_id from ipo_issue_identifier where kind = 'bse_ipo_no' and value = %s"
ADD_ISSUE = "insert into ipo_issue (board, first_seen_at) values (%s, %s) returning issue_id"

LATEST_IDENTIFIER = """
select value from ipo_issue_identifier
where issue_id = %s and kind = %s and source_id = %s
order by observed_at desc
limit 1
"""
ADD_IDENTIFIER = """
insert into ipo_issue_identifier (issue_id, kind, value, observed_at, as_of_date, source_id)
values (%s, %s, %s, %s, %s, %s)
"""

LATEST_TERMS = """
select opens_on, closes_on, price_low, price_high, lot_size, minimum_shares, shares_offered
from ipo_terms
where issue_id = %s and source_id = %s
order by observed_at desc
limit 1
"""
ADD_TERMS = """
insert into ipo_terms (
    issue_id, source_id, observed_at, as_of_date,
    opens_on, closes_on, price_low, price_high, lot_size, minimum_shares, shares_offered
) values (
    %(issue_id)s, %(source_id)s, %(observed_at)s, %(as_of_date)s,
    %(opens_on)s, %(closes_on)s, %(price_low)s, %(price_high)s, %(lot_size)s, %(minimum_shares)s,
    %(shares_offered)s
)
"""


@dataclass(frozen=True)
class StoredIssue:
    """What one reading of an issue added."""

    issue_id: int
    is_new: bool
    has_new_terms: bool
    # What the table refused the issue's own terms for, which were then left out.
    refused: str | None


def store_issue(
    connection: psycopg.Connection,
    issue: PublicIssue,
    terms: IssueTerms | None,
    observed_at: datetime,
) -> StoredIssue:
    """Write what a reading adds to an issue, creating the issue where its number is new.

    The list decides the bidding days, and the price band where it states one. Without the issue's
    own terms, which are a request of their own, the rest stands as last read. Terms the table
    refuses are left out, so the issue keeps the days its books are read on.
    """
    connection.execute(HOLD_ISSUES)
    held = connection.execute(NUMBERED, (issue.issue_number,)).fetchone()
    is_new = held is None
    if held is None:
        held = connection.execute(ADD_ISSUE, (issue.board, observed_at)).fetchone()
        assert held is not None
    issue_id = int(held[0])

    _add_identifier(connection, issue_id, "bse_ipo_no", issue.issue_number, observed_at)
    _add_identifier(connection, issue_id, "name", issue.name, observed_at)
    if terms is not None and terms.symbol is not None:
        _add_identifier(connection, issue_id, "exchange_symbol", terms.symbol, observed_at)
    refused = None
    try:
        with connection.transaction():
            changed = _add_terms(connection, issue_id, issue, terms, observed_at)
    except (psycopg.errors.CheckViolation, psycopg.DataError) as refusal:
        refused = refusal.diag.constraint_name or refusal.diag.message_primary
        changed = _add_terms(connection, issue_id, issue, None, observed_at)
    return StoredIssue(issue_id, is_new, changed, refused)


def _day_read(observed_at: datetime) -> date:
    return observed_at.astimezone(INDIA).date()


def _add_identifier(
    connection: psycopg.Connection, issue_id: int, kind: str, value: str, observed_at: datetime
) -> None:
    latest = connection.execute(LATEST_IDENTIFIER, (issue_id, kind, SOURCE_ID)).fetchone()
    if latest is None or latest[0] != value:
        connection.execute(
            ADD_IDENTIFIER,
            (issue_id, kind, value, observed_at, _day_read(observed_at), SOURCE_ID),
        )


def _add_terms(
    connection: psycopg.Connection,
    issue_id: int,
    issue: PublicIssue,
    terms: IssueTerms | None,
    observed_at: datetime,
) -> bool:
    latest = connection.execute(LATEST_TERMS, (issue_id, SOURCE_ID)).fetchone()
    band = issue.price_band or (terms.price_band if terms is not None else None)
    prices = (band.low, band.high) if band is not None else (None, None)
    if band is None and terms is None and latest is not None:
        prices = latest[2:4]
    stated: Mapping[str, Any] = {
        "opens_on": issue.opens_on,
        "closes_on": issue.closes_on,
        "price_low": prices[0],
        "price_high": prices[1],
    }
    rest = (
        (terms.market_lot, terms.minimum_bid_quantity, terms.shares_offered)
        if terms is not None
        else (latest[4:] if latest is not None else (None, None, None))
    )
    if latest is not None and latest == (*stated.values(), *rest):
        return False
    connection.execute(
        ADD_TERMS,
        {
            "issue_id": issue_id,
            "source_id": SOURCE_ID,
            "observed_at": observed_at,
            "as_of_date": _day_read(observed_at),
            **stated,
            **dict(zip(("lot_size", "minimum_shares", "shares_offered"), rest, strict=True)),
        },
    )
    return True
