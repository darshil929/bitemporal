"""The offer documents of an issue, stored with what was read of each.

A document has to name its issue's company, since its figures would stand beside another company's
bids for good.
"""

import hashlib
import re
from datetime import date, datetime

import psycopg

from pipelines.india_clock import INDIA
from pipelines.offer_document_matching import FollowedIssue
from pipelines.offer_document_reading import READER_VERSION, OfferReading
from pipelines.offer_parts_reading import PrintedValue
from pipelines.sources.bse.offer_documents import SOURCE_ID, OfferDocument, company_key

# A document this reader has not read the offer's parts of is read again, so what is wrong with it is
# named each day.
READ = """
select document.issue_id, document.published_at
from ipo_document as document
where
    document.source_id = %s
    and exists (
        select from ipo_document_fact as fact
        where
            fact.document_id = document.document_id
            and fact.reader_version = %s
            and fact.field ~ '^(fresh_issue|offer_for_sale)_'
    )
"""
HELD_BY = "select document_id, issue_id from ipo_document where sha256 = %s"
REGISTRATIONS = "select value from ipo_issue_identifier where issue_id = %s and kind = 'cin'"
ADD_REGISTRATION = """
insert into ipo_issue_identifier (issue_id, kind, value, observed_at, as_of_date, source_id)
values (%s, 'cin', %s, %s, %s, %s)
"""
ADD_DOCUMENT = """
insert into ipo_document (
    issue_id, kind, published_at, observed_at, as_of_date, source_id, sha256, pages, is_readable
) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
on conflict (sha256) do nothing
returning document_id
"""
ADD_VALUE = """
insert into ipo_document_fact (
    document_id, field, item, reader_version, value, unit, page, quote, as_of_date, read_at, read_by
) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'rule')
on conflict (document_id, field, item, reader_version) do nothing
"""


class RefusedDocument(Exception):
    """A document that is not the issue's: another company's, or one held for another issue."""


def read_documents(connection: psycopg.Connection) -> set[tuple[int, datetime]]:
    """The issue and the time of publication of each document whose offer this reader has read."""
    return {(issue, at) for issue, at in connection.execute(READ, (SOURCE_ID, READER_VERSION))}


def store_document(
    connection: psycopg.Connection,
    issue: FollowedIssue,
    document: OfferDocument,
    payload: bytes,
    reading: OfferReading,
    observed_at: datetime,
) -> bool:
    """Write a document with what was read of it, each known from the day it was published.

    A file held already gains the values this reader has not written, and stays as it was.
    """
    known_on = (document.published_at or observed_at).astimezone(INDIA).date()
    if reading.is_readable and not _names(reading.opening, issue.name):
        raise RefusedDocument("its first page does not name the company")
    if reading.registration is not None:
        _check_registration(connection, issue, reading.registration, observed_at, known_on)
    digest = hashlib.sha256(payload).hexdigest()
    added = connection.execute(
        ADD_DOCUMENT,
        (
            issue.issue_id,
            document.kind,
            document.published_at,
            observed_at,
            known_on,
            SOURCE_ID,
            digest,
            reading.pages,
            reading.is_readable,
        ),
    ).fetchone()
    held = added or connection.execute(HELD_BY, (digest,)).fetchone()
    assert held is not None
    if added is None and held[1] != issue.issue_id:
        raise RefusedDocument(f"its file is held for issue {held[1]}")
    with connection.cursor() as cursor:
        cursor.executemany(
            ADD_VALUE,
            [
                (held[0], read.field, read.item, READER_VERSION, read.value, read.unit, read.page)
                + (read.quote, known_on, observed_at)
                for read in reading.values
                if not _is_of_its_own(read, issue)
            ],
        )
    return added is not None


def _is_of_its_own(read: PrintedValue, issue: FollowedIssue) -> bool:
    """Whether a value read as a peer's is that of the company itself, which stands among them."""
    return read.field.startswith("peer_") and company_key(read.item) == company_key(issue.name)


def _names(opening: str, company: str) -> bool:
    """Whether a page names a company, however its letters are spaced."""
    squeezed = re.sub(r"[^a-z0-9]", "", opening.lower().replace("&", "and"))
    return company_key(company).replace(" ", "") in squeezed


def _check_registration(
    connection: psycopg.Connection,
    issue: FollowedIssue,
    registration: str,
    observed_at: datetime,
    known_on: date,
) -> None:
    """Hold an issue to one company. Its registration's first letter, industry and type can change
    between a draft and a prospectus, and its number does not."""
    known = [value for (value,) in connection.execute(REGISTRATIONS, (issue.issue_id,))]
    if any(_company(value) != _company(registration) for value in known):
        raise RefusedDocument(f"it is registered as {registration}, and the issue as {known[0]}")
    if registration not in known:
        connection.execute(
            ADD_REGISTRATION, (issue.issue_id, registration, observed_at, known_on, SOURCE_ID)
        )


def _company(registration: str) -> tuple[str, str]:
    """The state and the number of a registration."""
    return registration[6:8], registration[-6:]
