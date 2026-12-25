"""An offer document is stored once, for the issue whose company it names."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import date

import psycopg
import pytest
from alembic.config import Config

from fixtures.database import MIGRATION_SCHEMA
from fixtures.offer_issue import PUBLISHED, READ_AT, add_issue, listed
from pipelines import offer_document_ingestion
from pipelines.offer_document_ingestion import RefusedDocument, read_documents, store_document
from pipelines.offer_document_reading import OfferReading
from pipelines.offer_parts_reading import PrintedValue

REGISTRATION = "U72900DL2001PLC109496"
SOLD = PrintedValue(
    field="offer_for_sale_shares",
    value="16,191,500",
    unit="equity shares",
    page=1,
    quote="Up to 16,191,500",
)
OPENING = "(Please scan this QR code)\nTRANSLINE TECHNOLOGIES LIMIT ED\nCorporate Identity Number"


@pytest.fixture
def schema(migrated: Config, postgres_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public"
    ) as connection:
        yield connection


def reading(registration: str | None = REGISTRATION, opening: str = OPENING) -> OfferReading:
    return OfferReading(
        pages=493, is_readable=True, registration=registration, opening=opening, values=(SOLD,)
    )


def test_a_document_is_stored_as_known_from_the_day_it_was_published(
    schema: psycopg.Connection,
) -> None:
    issue = add_issue(schema)

    assert store_document(schema, issue, listed(), b"%PDF", reading(), READ_AT)

    day = date(2026, 12, 23)
    assert schema.execute(
        "select kind, published_at, as_of_date, pages, is_readable from ipo_document"
    ).fetchall() == [("rhp", PUBLISHED, day, 493, True)]
    assert schema.execute(
        "select field, value, unit, page, quote, read_by, as_of_date from ipo_document_fact"
    ).fetchall() == [
        (SOLD.field, "16,191,500", "equity shares", 1, "Up to 16,191,500", "rule", day),
    ]
    assert schema.execute(
        "select value, as_of_date from ipo_issue_identifier where kind = 'cin'"
    ).fetchall() == [(REGISTRATION, day)]
    assert read_documents(schema) == {(issue.issue_id, PUBLISHED)}


def test_a_file_held_already_adds_nothing(schema: psycopg.Connection) -> None:
    """The exchange lists one file on two rows where a company's filing is repeated."""
    issue = add_issue(schema)
    store_document(schema, issue, listed(), b"%PDF", reading(), READ_AT)

    again = store_document(schema, issue, listed(kind="drhp"), b"%PDF", reading(), READ_AT)

    assert not again
    counts = "select (select count(*) from ipo_document), (select count(*) from ipo_document_fact)"
    assert schema.execute(counts).fetchone() == (1, 1)


def test_a_company_whose_registration_changed_its_type_is_the_same(
    schema: psycopg.Connection,
) -> None:
    """A private company becomes a public one between its draft and its prospectus."""
    issue = add_issue(schema)
    before = "U72900DL2001PTC109496"
    store_document(schema, issue, listed(kind="drhp"), b"%PDF 1", reading(before), READ_AT)
    store_document(schema, issue, listed(), b"%PDF 2", reading(), READ_AT)

    known = "select value from ipo_issue_identifier where kind = 'cin' order by value"
    assert schema.execute(known).fetchall() == [(REGISTRATION,), (before,)]


@pytest.mark.parametrize("other", ["U72900DL2001PLC109497", "U72900MH2001PLC109496"])
def test_a_document_of_another_company_is_refused(schema: psycopg.Connection, other: str) -> None:
    issue = add_issue(schema)
    store_document(schema, issue, listed(kind="drhp"), b"%PDF 1", reading(), READ_AT)

    with pytest.raises(RefusedDocument, match=other):
        store_document(schema, issue, listed(), b"%PDF 2", reading(other), READ_AT)


def test_a_document_whose_first_page_does_not_name_the_company_is_refused(
    schema: psycopg.Connection,
) -> None:
    """The first document of an issue has no registration to be held to."""
    issue = add_issue(schema)

    with pytest.raises(RefusedDocument, match="does not name the company"):
        store_document(
            schema, issue, listed(), b"%PDF", reading(opening="OSWAL CABLES LIMITED"), READ_AT
        )


def test_a_file_held_for_another_issue_of_the_company_is_refused(
    schema: psycopg.Connection,
) -> None:
    first, second = add_issue(schema), add_issue(schema, "8901")
    store_document(schema, first, listed(), b"%PDF", reading(), READ_AT)

    with pytest.raises(RefusedDocument, match=f"held for issue {first.issue_id}"):
        store_document(schema, second, listed(), b"%PDF", reading(), READ_AT)


def test_a_document_is_read_again_by_a_later_reader_and_where_nothing_was_read(
    schema: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(offer_document_ingestion, "READER_VERSION", "1")
    issue = add_issue(schema)
    unread = reading().model_copy(update={"values": ()})
    store_document(schema, issue, listed(), b"%PDF", unread, READ_AT)
    assert read_documents(schema) == set()

    store_document(schema, issue, listed(), b"%PDF", reading(), READ_AT)
    monkeypatch.setattr(offer_document_ingestion, "READER_VERSION", "2")
    assert read_documents(schema) == set()
    store_document(schema, issue, listed(), b"%PDF", reading(), READ_AT)

    versions = "select reader_version from ipo_document_fact order by 1"
    assert schema.execute(versions).fetchall() == [("1",), ("2",)]
    assert read_documents(schema) == {(issue.issue_id, PUBLISHED)}


def test_a_document_read_before_its_price_basis_was_is_read_again(
    schema: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    issue = add_issue(schema)
    with monkeypatch.context() as earlier:
        earlier.setattr(offer_document_ingestion, "READER_VERSION", "1")
        store_document(schema, issue, listed(), b"%PDF", reading(), READ_AT)

    assert read_documents(schema) == set()


def test_the_company_itself_is_not_stored_as_its_peer(schema: psycopg.Connection) -> None:
    peers = [
        PrintedValue(field="peer_price", item=name, value="90.00", unit="₹", page=9, quote=name)
        for name in ("Transline Technologies Ltd", "Nelco Limited")
    ]
    read = reading().model_copy(update={"values": (SOLD, *peers)})
    store_document(schema, add_issue(schema), listed(), b"%PDF", read, READ_AT)

    held = schema.execute("select item from ipo_document_fact where field = 'peer_price'")
    assert held.fetchall() == [("Nelco Limited",)]


def test_a_company_is_named_however_its_page_writes_an_ampersand(
    schema: psycopg.Connection,
) -> None:
    issue = replace(add_issue(schema), name="Foodlink F&B Holdings (India) Limited")
    opening = "FOODLINK F & B HOLDINGS (INDIA) LIMIT ED"

    assert store_document(schema, issue, listed(), b"%PDF", reading(opening=opening), READ_AT)


def test_a_scanned_document_is_held_though_it_names_no_one(schema: psycopg.Connection) -> None:
    scanned = OfferReading(pages=12, is_readable=False, fault="its pages hold no text")

    assert store_document(schema, add_issue(schema), listed(), b"%PDF", scanned, READ_AT)
    held = "select pages, is_readable from ipo_document"
    assert schema.execute(held).fetchall() == [(12, False)]
