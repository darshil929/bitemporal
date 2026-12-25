"""The ISIN of an issue that has listed, found through the symbol BSE gave it.

BSE names an issue's symbol while it takes bids, and the instrument lists there under it within
days. NSE can hold the same symbol for another company, so a link waits for BSE's own listing. A
link shows an instrument's prices beside the issue, so one that is not certain is refused: a symbol
another instrument listed under over the same days, or an instrument two issues lead to.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import psycopg

from pipelines.ipo_issue_matching import HOLD_ISSUES
from pipelines.resources import BHAVCOPY_SOURCES
from pipelines.sources.bse import public_issues

SYMBOL_VENUE = "BSE"
# An issue lists three working days after bidding closes. A delayed listing takes longer.
LISTS_WITHIN = timedelta(days=30)
# How many days before the last day of BSE's prices held an issue with no listing closed to be named,
# and the most any issue not linked did.
UNLISTED_FROM = 14
NAMED_UNTIL = 60

# The issues not yet linked, by the symbol and the terms last read, with the days from the close of
# bidding to the last day of prices held.
UNLINKED = """
select
    issue.issue_id,
    symbol.value,
    terms.closes_on,
    (select max(trade_date) from trading_day where venue = %(venue)s) - terms.closes_on
from ipo_issue as issue
inner join lateral (
    select closes_on from ipo_terms
    where issue_id = issue.issue_id and source_id = %(source_id)s
    order by observed_at desc
    limit 1
) as terms on true
left join lateral (
    select value from ipo_issue_identifier
    where issue_id = issue.issue_id and kind = 'exchange_symbol'
    order by observed_at desc
    limit 1
) as symbol on true
where not exists (
    select from ipo_state_transition as reached
    where reached.issue_id = issue.issue_id and reached.state = 'listed'
)
order by issue.issue_id
"""
# The listings opened under a symbol within days of a close. An instrument a venue had listed before
# is not a new one, nor is an ISIN issued in place of an older one, as a split does.
OPENED = """
select listing.isin, listing.exchange, listing.listing_date
from listing
where
    listing.local_symbol = %(symbol)s
    and listing.listing_date > %(closes_on)s
    and listing.listing_date <= %(closes_on)s + %(lists_within)s
    and not exists (
        select from listing as earlier
        where earlier.isin = listing.isin and earlier.listing_date <= %(closes_on)s
    )
    and not exists (
        select from instrument_succession as change where change.successor_isin = listing.isin
    )
"""
LINKED = """
select isin.value from ipo_issue_identifier as isin
inner join ipo_state_transition as reached on isin.issue_id = reached.issue_id
where isin.kind = 'isin' and reached.state = 'listed'
"""
ADD_ISIN = """
insert into ipo_issue_identifier (issue_id, kind, value, observed_at, as_of_date, source_id)
values (%s, 'isin', %s, %s, %s, %s)
"""
ADD_LISTED = """
insert into ipo_state_transition (issue_id, state, as_of_date, observed_at, source_id)
values (%s, 'listed', %s, %s, %s)
"""


@dataclass(frozen=True)
class Listed:
    """The day a symbol listed at BSE, and every ISIN that listed under it at either venue."""

    listed_on: date
    isins: frozenset[str]


@dataclass(frozen=True)
class Linkage:
    """The issues linked by one run, and why each that closed lately was not."""

    linked: Sequence[int]
    unlinked: Sequence[str]


def find_listing(
    connection: psycopg.Connection, symbol: str | None, closes_on: date
) -> Listed | None:
    """What listed under a symbol within days of a close, or None until BSE has listed it."""
    values = {"symbol": symbol, "closes_on": closes_on, "lists_within": LISTS_WITHIN}
    opened = connection.execute(OPENED, values).fetchall()
    days = [day for _, exchange, day in opened if exchange == SYMBOL_VENUE]
    return Listed(min(days), frozenset(isin for isin, *_ in opened)) if days else None


def link_listings(connection: psycopg.Connection, observed_at: datetime) -> Linkage:
    """Link each issue whose instrument has listed at BSE, dated the first day it traded there."""
    connection.execute(HOLD_ISSUES)
    found: dict[int, Listed] = {}
    issues = connection.execute(
        UNLINKED, {"venue": SYMBOL_VENUE, "source_id": public_issues.SOURCE_ID}
    ).fetchall()
    for issue_id, symbol, closes_on, _ in issues:
        listing = find_listing(connection, symbol, closes_on)
        if listing is not None:
            found[issue_id] = listing

    claims = Counter(isin for (isin,) in connection.execute(LINKED))
    claims.update(isin for listing in found.values() for isin in listing.isins)
    source_id = BHAVCOPY_SOURCES[SYMBOL_VENUE]
    linked, unlinked = [], []
    for issue_id, symbol, _, days in issues:
        listing = found.get(issue_id)
        if listing is None:
            if days is not None and UNLISTED_FROM <= days <= NAMED_UNTIL:
                sought = f"as {symbol}" if symbol else "under a symbol not known"
                unlinked.append(
                    f"issue {issue_id}: no listing at BSE {sought} found within"
                    f" {LISTS_WITHIN.days} days of its close"
                )
            continue
        isin, *others = sorted(listing.isins)
        if others or claims[isin] > 1:
            if days is None or days <= NAMED_UNTIL:
                leads = ", ".join([isin, *others]) if others else f"{isin}, as another issue does"
                unlinked.append(f"issue {issue_id}: {symbol} leads to {leads}")
            continue
        day = listing.listed_on
        connection.execute(ADD_ISIN, (issue_id, isin, observed_at, day, source_id))
        connection.execute(ADD_LISTED, (issue_id, day, observed_at, source_id))
        linked.append(issue_id)
    return Linkage(linked=linked, unlinked=unlinked)
