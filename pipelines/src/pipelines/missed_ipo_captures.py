"""The times an issue's books were due to be read and no capture was made.

After a machine sleeps through several scheduled times, Dagster runs the most recent alone and keeps
no record of the others. Each is recorded here as a capture that never ran. A capture's first record
stands, so a time counts as missed only once nothing can capture it any more: a later time has come
due, and no run for it is under way.
"""

from collections.abc import Collection
from datetime import datetime

import psycopg

from pipelines.ipo_capture_times import last_due, times_due
from pipelines.sources.bse.public_issues import SOURCE_ID

# Issues were first read at this time, before which no capture was due.
FIRST_READ = "select min(first_seen_at) from ipo_issue"
BIDDING_DAYS = """
select distinct on (issue_id) issue_id, opens_on, closes_on
from ipo_terms
where source_id = %s
order by issue_id, observed_at desc
"""
RECORDED = "select issue_id, scheduled_at from ipo_capture_run"
ADD_MISSED = """
insert into ipo_capture_run (issue_id, scheduled_at, outcome) values (%s, %s, 'missed')
on conflict (issue_id, scheduled_at) do nothing
"""


def record_missed_captures(
    connection: psycopg.Connection, now: datetime, under_way: Collection[datetime]
) -> int:
    """Record each time that passed with no capture, leaving out those a run is under way for."""
    first_read = connection.execute(FIRST_READ).fetchone()
    if first_read is None or first_read[0] is None:
        return 0
    newest = last_due(now)
    recorded = set(connection.execute(RECORDED).fetchall())
    missed = [
        (issue_id, due)
        for issue_id, opens_on, closes_on in connection.execute(BIDDING_DAYS, (SOURCE_ID,))
        for due in times_due(opens_on, closes_on)
        if first_read[0] <= due < newest
        and due not in under_way
        and (issue_id, due) not in recorded
    ]
    if missed:
        with connection.cursor() as cursor:
            cursor.executemany(ADD_MISSED, missed)
    return len(missed)
