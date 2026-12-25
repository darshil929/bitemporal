"""An issue forthcoming on 28 December 2026, and its documents as BSE lists them."""

from datetime import date, datetime, timedelta

import psycopg

from pipelines.india_clock import INDIA
from pipelines.ipo_issue_matching import store_issue
from pipelines.offer_document_matching import FollowedIssue
from pipelines.sources.bse.offer_documents import DocumentKind, OfferDocument
from pipelines.sources.bse.public_issues import Board, PublicIssue

OPENS, CLOSES = date(2026, 12, 28), date(2026, 12, 30)
READ_AT = datetime(2026, 12, 25, 9, 0, tzinfo=INDIA)
PUBLISHED = datetime(2026, 12, 23, 22, 42, 38, tzinfo=INDIA)


def add_issue(
    connection: psycopg.Connection,
    number: str = "8172",
    board: Board = "mainboard",
    closes_on: date = CLOSES,
) -> FollowedIssue:
    name = "Transline Technologies Limited"
    opens_on = closes_on - timedelta(days=2)
    issue = PublicIssue(
        issue_number=number,
        name=name,
        board=board,
        status="forthcoming",
        opens_on=opens_on,
        closes_on=closes_on,
        price_band=None,
    )
    stored = store_issue(connection, issue, None, READ_AT)
    return FollowedIssue(stored.issue_id, name, opens_on, closes_on)


def listed(
    published_at: datetime | None = PUBLISHED,
    kind: DocumentKind = "rhp",
    company: str = "Transline Technologies Ltd.",
) -> OfferDocument:
    path = f"1/IPO Open/{kind}-{published_at}.pdf"
    return OfferDocument(company=company, kind=kind, path=path, published_at=published_at)
