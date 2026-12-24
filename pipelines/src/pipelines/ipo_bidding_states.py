"""When bidding for each public issue opened and closed, from the exchange's list and its terms.

Bidding opens on its first day and closes once its last has ended. Bidding extended after it closed
opens again on the day the extension is read.
"""

from datetime import datetime, time

import psycopg

from pipelines.india_clock import INDIA
from pipelines.sources.bse.public_issues import SOURCE_ID, PublicIssue

# The exchange's books of the last day are stamped as late as this time in India.
BIDDING_ENDS = time(19, 0)

BIDDING_STATES = """
select state from ipo_state_transition
where issue_id = %s and state in ('bidding_open', 'bidding_closed')
order by as_of_date desc, observed_at desc, state
"""
OPEN_BIDDING = """
insert into ipo_state_transition (issue_id, state, as_of_date, observed_at, source_id)
values (%s, 'bidding_open', %s, %s, %s)
on conflict (issue_id, state, as_of_date) do nothing
"""
# A last day moved back to one bidding has closed on before leaves the day it opened again.
CLOSE_BIDDING = """
with standing as (
    select distinct on (issue_id) issue_id, state, as_of_date
    from ipo_state_transition
    where state in ('bidding_open', 'bidding_closed')
    order by issue_id, as_of_date desc, observed_at desc, state
),

terms as (
    select distinct on (issue_id) issue_id, closes_on
    from ipo_terms
    where source_id = %(source_id)s
    order by issue_id, observed_at desc
)

insert into ipo_state_transition (issue_id, state, as_of_date, observed_at, source_id)
select
    standing.issue_id,
    'bidding_closed',
    greatest(terms.closes_on, standing.as_of_date),
    %(observed_at)s,
    %(source_id)s
from standing
inner join terms on standing.issue_id = terms.issue_id
where
    standing.state = 'bidding_open'
    and (terms.closes_on + %(bidding_ends)s) at time zone 'Asia/Kolkata' <= %(observed_at)s
on conflict (issue_id, state, as_of_date) do nothing
"""


def open_bidding(
    connection: psycopg.Connection, issue_id: int, issue: PublicIssue, observed_at: datetime
) -> None:
    """Open an issue the list shows open: from its first day, or from today where bidding had
    closed and its last day has since been moved."""
    today = observed_at.astimezone(INDIA).date()
    if issue.status != "open" or issue.opens_on > today:
        return
    states = [state for (state,) in connection.execute(BIDDING_STATES, (issue_id,))]
    ends = datetime.combine(issue.closes_on, BIDDING_ENDS, INDIA)
    if not states:
        known_on = issue.opens_on
    elif states[0] == "bidding_closed" and observed_at < ends:
        known_on = today
    else:
        return
    connection.execute(OPEN_BIDDING, (issue_id, known_on, observed_at, SOURCE_ID))


def close_finished_bidding(connection: psycopg.Connection, observed_at: datetime) -> int:
    """Close each issue open for bids whose last day has ended, and count them."""
    closed = connection.execute(
        CLOSE_BIDDING,
        {"source_id": SOURCE_ID, "observed_at": observed_at, "bidding_ends": BIDDING_ENDS},
    )
    return closed.rowcount
