"""When the books of an issue taking bids are read: four times each weekday of its bidding.

The last is 19:15 in India, since the exchange's books of the last day are stamped as late as 19:00.
"""

from collections.abc import Iterator
from datetime import date, datetime, time, timedelta

from pipelines.india_clock import INDIA

CAPTURE_TIMES = (time(11, 0), time(14, 0), time(17, 15), time(19, 15))

# The exchanges take no bids at a weekend.
WEEKDAYS = "1-5"
LAST_WEEKDAY = 5

CAPTURE_CRONS = [f"{due.minute} {due.hour} * * {WEEKDAYS}" for due in CAPTURE_TIMES]


def times_due(opens_on: date, closes_on: date) -> Iterator[datetime]:
    """Every time the books of an issue with these bidding days are due to be read."""
    for offset in range((closes_on - opens_on).days + 1):
        day = opens_on + timedelta(days=offset)
        if day.isoweekday() <= LAST_WEEKDAY:
            yield from (datetime.combine(day, due, INDIA) for due in CAPTURE_TIMES)


def last_due(now: datetime) -> datetime:
    """The most recent time any issue's books were due to be read."""
    today = now.astimezone(INDIA).date()
    # A weekend holds none, so the week before today always holds one.
    return max(due for due in times_due(today - timedelta(days=7), today) if due <= now)
