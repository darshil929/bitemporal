"""An offer document is held once, and every value read from it with the page it stands on."""

from collections.abc import Iterator
from datetime import UTC, date, datetime

import psycopg
import pytest
from alembic.config import Config

from fixtures.database import MIGRATION_SCHEMA

READ_AT = datetime(2026, 12, 9, 13, 30, tzinfo=UTC)
FILE = "a" * 64


@pytest.fixture
def schema(migrated: Config, postgres_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public"
    ) as connection:
        yield connection


def insert(connection: psycopg.Connection, table: str, row: dict[str, object], key: str) -> int:
    written = connection.execute(
        f"insert into {table} ({', '.join(row)}) values ({', '.join(['%s'] * len(row))})"
        f" returning {key}",
        list(row.values()),
    ).fetchone()
    assert written is not None
    return int(written[0])


def add_document(connection: psycopg.Connection, **values: object) -> int:
    issue = insert(
        connection, "ipo_issue", {"board": "mainboard", "first_seen_at": READ_AT}, "issue_id"
    )
    row = {
        "issue_id": issue,
        "kind": "rhp",
        "document_date": date(2026, 12, 8),
        "published_at": datetime(2026, 12, 9, 13, 26, tzinfo=UTC),
        "observed_at": READ_AT,
        "as_of_date": date(2026, 12, 9),
        "source_id": "bse_offer_documents",
        "sha256": FILE,
        "pages": 581,
        "is_readable": True,
        **values,
    }
    return insert(connection, "ipo_document", row, "document_id")


def add_fact(connection: psycopg.Connection, document: int, **values: object) -> int:
    row = {
        "document_id": document,
        "field": "fresh_issue_amount",
        "reader_version": "1",
        "value": "4,250.00",
        "unit": "₹ million",
        "page": 1,
        "quote": "a fresh issue aggregating up to ₹ 4,250.00 million",
        "read_by": "rule",
        "as_of_date": date(2026, 12, 9),
        "read_at": READ_AT,
        **values,
    }
    return insert(connection, "ipo_document_fact", row, "document_id")


def test_a_file_is_held_once_for_every_issue(schema: psycopg.Connection) -> None:
    """The exchange lists one file on two rows where a company's filing is repeated."""
    add_document(schema)

    with pytest.raises(psycopg.errors.UniqueViolation):
        add_document(schema, kind="drhp")


def test_a_document_whose_source_states_no_publication_time_is_held(
    schema: psycopg.Connection,
) -> None:
    add_document(schema, published_at=None, document_date=None)

    assert schema.execute("select count(*) from ipo_document").fetchone() == (1,)


@pytest.mark.parametrize(
    "values",
    [
        {"kind": "brochure"},
        {"sha256": "A" * 64},
        {"pages": 0},
        {"as_of_date": date(2026, 12, 10)},
        {"published_at": datetime(2026, 12, 9, 13, 31, tzinfo=UTC)},
    ],
)
def test_a_document_no_source_can_serve_is_refused(
    schema: psycopg.Connection, values: dict[str, object]
) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        add_document(schema, **values)


def test_a_later_reader_writes_beside_the_first_and_never_over_it(
    schema: psycopg.Connection,
) -> None:
    document = add_document(schema)
    add_fact(schema, document)
    add_fact(schema, document, item="general corporate purposes", value="600.00")
    add_fact(schema, document, reader_version="2", value="4,250.50")

    assert schema.execute("select count(*) from ipo_document_fact").fetchone() == (3,)
    with pytest.raises(psycopg.errors.UniqueViolation):
        add_fact(schema, document, value="1.00")


@pytest.mark.parametrize(
    "values",
    [
        {"page": 0},
        {"quote": " "},
        {"value": ""},
        {"unit": ""},
        {"field": ""},
        {"reader_version": ""},
        {"read_by": "person"},
        {"as_of_date": date(2026, 12, 10)},
    ],
)
def test_a_value_without_its_page_words_reader_or_day_is_refused(
    schema: psycopg.Connection, values: dict[str, object]
) -> None:
    document = add_document(schema)

    with pytest.raises(psycopg.errors.CheckViolation):
        add_fact(schema, document, **values)


@pytest.mark.parametrize(
    ("table", "column"), [("ipo_document", "pages"), ("ipo_document_fact", "page")]
)
def test_neither_a_document_nor_a_value_can_be_changed(
    schema: psycopg.Connection, table: str, column: str
) -> None:
    add_fact(schema, add_document(schema))

    with pytest.raises(psycopg.errors.RestrictViolation):
        schema.execute(f"update {table} set {column} = 2")
