"""Which offer documents an issue has.

BSE's list names a company and no issue, so a document is an issue's where the names agree and it
was published around the issue's bidding. A company that files again has an earlier issue's
documents under the same name.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import psycopg

from pipelines.india_clock import INDIA
from pipelines.sources.bse import public_issues
from pipelines.sources.bse.offer_documents import DocumentKind, OfferDocument, company_key

# The prospectus follows within days of the close, once the price is set.
FOLLOWED_FOR = timedelta(days=30)
# How long before bidding opens a document of the issue can be published. The longest a draft of 2026
# stood before its red herring prospectus is 687 days.
PUBLISHED_WITHIN: dict[DocumentKind, timedelta] = {
    "drhp": timedelta(days=730),
    "rhp": timedelta(days=60),
    "prospectus": timedelta(days=60),
}

FOLLOWED = """
select issue.issue_id, named.value, terms.opens_on, terms.closes_on
from ipo_issue as issue
inner join lateral (
    select value from ipo_issue_identifier
    where issue_id = issue.issue_id and kind = 'name'
    order by observed_at desc
    limit 1
) as named on true
inner join lateral (
    select opens_on, closes_on from ipo_terms
    where issue_id = issue.issue_id and source_id = %(source_id)s
    order by observed_at desc
    limit 1
) as terms on true
where issue.board = 'mainboard' and terms.closes_on >= %(day)s - %(followed_for)s
order by terms.opens_on, issue.issue_id
"""


@dataclass(frozen=True)
class FollowedIssue:
    issue_id: int
    name: str
    opens_on: date
    closes_on: date


def followed_issues(connection: psycopg.Connection, day: date) -> list[FollowedIssue]:
    """The mainboard issues forthcoming, taking bids or lately closed. The list holds no other."""
    values = {"source_id": public_issues.SOURCE_ID, "day": day, "followed_for": FOLLOWED_FOR}
    return [FollowedIssue(*row) for row in connection.execute(FOLLOWED, values)]


def documents_of(
    issue: FollowedIssue, listed: Iterable[OfferDocument], asked_at: datetime
) -> Sequence[tuple[OfferDocument, datetime]]:
    """The latest document of each kind published for an issue, with the time it was. A time still
    to come is no time of publication."""
    latest: dict[DocumentKind, tuple[OfferDocument, datetime]] = {}
    for document in listed:
        at = document.published_at
        if at is None or at > asked_at or company_key(document.company) != company_key(issue.name):
            continue
        published_on = at.astimezone(INDIA).date()
        first = issue.opens_on - PUBLISHED_WITHIN[document.kind]
        if not first <= published_on <= issue.closes_on + FOLLOWED_FOR:
            continue
        if document.kind not in latest or at > latest[document.kind][1]:
            latest[document.kind] = (document, at)
    return list(latest.values())
