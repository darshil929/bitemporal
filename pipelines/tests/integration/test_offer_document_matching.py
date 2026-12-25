"""An issue's documents are found by its company's name and its days."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta

import psycopg
import pytest
from alembic.config import Config

from fixtures.database import MIGRATION_SCHEMA
from fixtures.offer_issue import CLOSES, OPENS, PUBLISHED, READ_AT, add_issue, listed
from pipelines.india_clock import INDIA
from pipelines.ipo_issue_matching import store_issue
from pipelines.offer_document_matching import FollowedIssue, documents_of, followed_issues
from pipelines.sources.bse.offer_documents import DocumentKind
from pipelines.sources.bse.public_issues import PublicIssue

ISSUE = FollowedIssue(1, "Transline Technologies Limited", OPENS, CLOSES)
AFTER = READ_AT + timedelta(days=90)


@pytest.fixture
def schema(migrated: Config, postgres_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public"
    ) as connection:
        yield connection


def test_a_document_is_an_issues_by_its_company_and_its_days() -> None:
    draft = listed(datetime(2025, 8, 7, 17, 35, tzinfo=INDIA), "drhp")
    final = listed(datetime(2026, 12, 31, 20, tzinfo=INDIA), "prospectus")

    others = listed(company="Oswal Cables Limited"), listed(None)
    found = documents_of(ISSUE, [draft, listed(), final, *others], AFTER)

    assert [document for document, _ in found] == [draft, listed(), final]


@pytest.mark.parametrize(
    ("kind", "published_on", "is_the_issues"),
    [
        ("drhp", OPENS - timedelta(days=730), True),
        ("drhp", OPENS - timedelta(days=731), False),
        ("rhp", OPENS - timedelta(days=60), True),
        ("rhp", OPENS - timedelta(days=61), False),
        ("prospectus", CLOSES + timedelta(days=30), True),
        ("prospectus", CLOSES + timedelta(days=31), False),
    ],
)
def test_a_document_of_an_earlier_or_later_issue_of_the_company_is_left_out(
    kind: DocumentKind, published_on: date, is_the_issues: bool
) -> None:
    at = datetime.combine(published_on, datetime.min.time(), INDIA)

    assert bool(documents_of(ISSUE, [listed(at, kind)], AFTER)) == is_the_issues


def test_the_latest_document_of_a_kind_stands() -> None:
    """A draft is filed again where it is updated, on a row of its own. A file named for a time
    still to come does not stand before the others."""
    later = PUBLISHED + timedelta(hours=5)

    for order in ([listed(), listed(later)], [listed(later), listed()]):
        assert documents_of(ISSUE, order, AFTER) == [(listed(later), later)]
        assert documents_of(ISSUE, order, PUBLISHED) == [(listed(), PUBLISHED)]


def test_the_mainboard_issues_not_long_closed_are_followed(schema: psycopg.Connection) -> None:
    issue = add_issue(schema)
    add_issue(schema, "8162", board="sme")

    assert followed_issues(schema, READ_AT.date()) == [issue]
    assert followed_issues(schema, CLOSES + timedelta(days=30)) == [issue]
    assert followed_issues(schema, CLOSES + timedelta(days=31)) == []


def test_the_name_and_the_days_read_last_are_followed(schema: psycopg.Connection) -> None:
    add_issue(schema)
    renamed = PublicIssue(
        issue_number="8172",
        name="Transline Limited",
        board="mainboard",
        status="open",
        opens_on=OPENS,
        closes_on=CLOSES + timedelta(days=1),
        price_band=None,
    )
    store_issue(schema, renamed, None, READ_AT + timedelta(hours=1))

    [followed] = followed_issues(schema, READ_AT.date())

    assert (followed.name, followed.closes_on) == ("Transline Limited", date(2026, 12, 31))
