"""The books of each issue taking bids, read at a set time and stored where they moved.

Each issue due at a time ends that capture with one row saying what came of it. An issue whose books
cannot be read costs itself alone. The exchange is asked before a transaction opens, so none waits
on it.
"""

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime

import psycopg

from pipelines.india_clock import INDIA
from pipelines.sources.bse import public_issues
from pipelines.sources.bse.ipo_subscription import (
    BOOKS,
    SOURCE_ID,
    Board,
    BseIpoSubscription,
    IssueBook,
)
from pipelines.sources.errors import SourceError

# The issues whose bidding days include a day, by the terms last read.
DUE = """
with terms as (
    select distinct on (issue_id) issue_id, opens_on, closes_on
    from ipo_terms
    where source_id = %(source_id)s
    order by issue_id, observed_at desc
)

select issue.issue_id, issue.board, number.value
from ipo_issue as issue
inner join terms on issue.issue_id = terms.issue_id
inner join ipo_issue_identifier as number
    on issue.issue_id = number.issue_id and number.kind = 'bse_ipo_no'
where %(day)s between terms.opens_on and terms.closes_on
order by terms.closes_on, issue.issue_id
"""

LAST_READING = """
select category, exchange_as_of, shares_offered, shares_bid, applications
from ipo_subscription
where
    issue_id = %(issue_id)s and source_id = %(source_id)s and book = %(book)s
    and observed_at = (
        select max(observed_at) from ipo_subscription
        where issue_id = %(issue_id)s and source_id = %(source_id)s and book = %(book)s
    )
"""
ADD_READING = """
insert into ipo_subscription (
    issue_id, source_id, book, observed_at, as_of_date,
    category, exchange_as_of, shares_offered, shares_bid, applications
) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
ADD_CAPTURE = """
insert into ipo_capture_run (issue_id, scheduled_at, ran_at, outcome, detail)
values (%s, %s, %s, %s, %s)
on conflict (issue_id, scheduled_at) do nothing
"""


@dataclass(frozen=True)
class DueIssue:
    issue_id: int
    board: Board
    issue_number: str


@dataclass(frozen=True)
class CapturedIssue:
    """What one capture of an issue came to."""

    issue_number: str
    outcome: str
    detail: str | None


def due_issues(connection: psycopg.Connection, scheduled_at: datetime) -> list[DueIssue]:
    day = scheduled_at.astimezone(INDIA).date()
    found = connection.execute(DUE, {"source_id": public_issues.SOURCE_ID, "day": day})
    return [DueIssue(*row) for row in found]


def store_book(
    connection: psycopg.Connection, issue_id: int, book: IssueBook, observed_at: datetime
) -> bool:
    """Write a reading of a book, unless its time and every figure are those last stored.

    Nothing the exchange states holds a book's figures still while its time does, so both are
    compared.
    """
    key = {"issue_id": issue_id, "source_id": SOURCE_ID, "book": book.book}
    held = set(connection.execute(LAST_READING, key).fetchall())
    read = {
        (row.category, book.exchange_as_of, row.shares_offered, row.shares_bid, row.applications)
        for row in book.categories
    }
    if read == held:
        return False
    day = observed_at.astimezone(INDIA).date()
    with connection.cursor() as cursor:
        cursor.executemany(
            ADD_READING,
            [(issue_id, SOURCE_ID, book.book, observed_at, day, *row) for row in sorted(read)],
        )
    return True


def read_books(
    adapter: BseIpoSubscription, issue: DueIssue, clock: Callable[[], datetime]
) -> tuple[list[tuple[IssueBook, datetime]], list[str]]:
    """Each book of an issue with the time its answer was read, and why any could not be."""
    books, faults = [], []
    for endpoint in BOOKS[issue.board]:
        try:
            payload = adapter.fetch(issue.issue_number, endpoint, clock())
            books.append((adapter.parse(payload, endpoint), clock()))
        except SourceError as failure:
            faults.append(f"{endpoint.book} book: {failure}")
    return books, faults


def capture(
    connect: Callable[[], AbstractContextManager[psycopg.Connection]],
    adapter: BseIpoSubscription,
    scheduled_at: datetime,
    clock: Callable[[], datetime],
) -> Sequence[CapturedIssue]:
    """Read and store the books of every issue due at a time, each committed on its own."""
    with connect() as connection:
        due = due_issues(connection, scheduled_at)

    captured = []
    for issue in due:
        ran_at = clock()
        books, faults = read_books(adapter, issue, clock)
        with connect() as connection:
            try:
                stored = [store_book(connection, issue.issue_id, *book) for book in books]
            except (psycopg.IntegrityError, psycopg.DataError) as refusal:
                connection.rollback()
                stored = []
                reason = refusal.diag.constraint_name or refusal.diag.message_primary
                faults.append(f"not stored: {reason}")
            outcome = "failed" if faults else "stored" if any(stored) else "unchanged"
            notes = [
                f"{book.book} book: {note}" for book, _ in books for note in book.disagreements
            ]
            detail = "; ".join([*faults, *notes]) or None
            connection.execute(ADD_CAPTURE, (issue.issue_id, scheduled_at, ran_at, outcome, detail))
        captured.append(CapturedIssue(issue.issue_number, outcome, detail))
    return captured
