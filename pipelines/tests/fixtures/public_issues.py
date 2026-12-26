"""Public issues written from the exchange's recorded answers, for the models that read them."""

from collections.abc import Mapping
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

import psycopg

from pipelines.india_clock import INDIA
from pipelines.ipo_bidding_states import open_bidding
from pipelines.ipo_issue_matching import store_issue
from pipelines.ipo_subscription_capture import store_book
from pipelines.sources.bse.ipo_subscription import BOOKS, parse_book
from pipelines.sources.bse.public_issues import PublicIssue, parse_issues, parse_terms

ANSWERS = Path(__file__).parent / "cassettes"
READ_AT = datetime(2026, 12, 21, 11, tzinfo=INDIA)

ATOMBERG = "8138"
APAR = "8156"
ANJALI = "8158"
TRANSLINE = "8172"

# The recorded list is of 21 Dec 2026, after Atomberg's bidding.
CLOSED = PublicIssue(
    issue_number=ATOMBERG,
    name="Atomberg Technologies Limited",
    board="mainboard",
    status="open",
    opens_on=date(2026, 12, 11),
    closes_on=date(2026, 12, 15),
    price_band=None,
)


def recorded_issue(number: str) -> PublicIssue:
    if number == ATOMBERG:
        return CLOSED
    listed = parse_issues((ANSWERS / "bse_public_issues" / "issues.json").read_bytes())
    return next(issue for issue in listed.issues if issue.issue_number == number)


def add_recorded_issue(
    connection: psycopg.Connection, number: str, read_at: datetime = READ_AT
) -> int:
    """Store an issue with its terms, and open its bidding where the list shows it open."""
    payload = (ANSWERS / "bse_public_issues" / f"terms_{number}.json").read_bytes()
    issue = recorded_issue(number)
    stored = store_issue(connection, issue, parse_terms(payload, number), read_at)
    open_bidding(connection, stored.issue_id, issue, read_at)
    return stored.issue_id


def add_recorded_books(connection: psycopg.Connection, issue_id: int, number: str) -> None:
    """Store the books of an issue as recorded at its close."""
    folder = ANSWERS / "bse_ipo_subscription"
    board = recorded_issue(number).board
    for endpoint in BOOKS[board]:
        kind = "sme" if board == "sme" else endpoint.book
        book = parse_book((folder / f"{number}_{kind}.json").read_bytes(), endpoint)
        store_book(connection, issue_id, book, book.exchange_as_of)


def add_offer_document(
    connection: psycopg.Connection,
    issue_id: int,
    kind: str,
    values: Mapping[str | tuple[str, str], tuple[str, str | None]],
) -> None:
    """Store an offer document with the values and units read from it, by field, or by field and
    item."""
    row = connection.execute(
        "insert into ipo_document (issue_id, kind, published_at, observed_at, as_of_date,"
        " source_id, sha256, pages, is_readable)"
        " values (%s, %s, %s, %s, %s, 'bse_offer_documents', %s, 500, true)"
        " returning document_id",
        (issue_id, kind, READ_AT, READ_AT, READ_AT.date(), sha256(kind.encode()).hexdigest()),
    ).fetchone()
    assert row is not None
    for named, (value, unit) in values.items():
        field, item = (named, "") if isinstance(named, str) else named
        connection.execute(
            "insert into ipo_document_fact (document_id, field, item, reader_version, value, unit,"
            " page, quote, read_by, as_of_date, read_at) values (%s, %s, %s, '2', %s, %s, 1, %s,"
            " 'rule', %s, %s)",
            (row[0], field, item, value, unit, value, READ_AT.date(), READ_AT),
        )
