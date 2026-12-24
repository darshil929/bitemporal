"""When the books of an issue taking bids are read: four times each weekday of its bidding.

The last is 19:15 in India, since the exchange's books of the last day are stamped as late as 19:00.
"""

from datetime import time

CAPTURE_TIMES = (time(11, 0), time(14, 0), time(17, 15), time(19, 15))

# The exchanges take no bids at a weekend.
WEEKDAYS = "1-5"

CAPTURE_CRONS = [f"{due.minute} {due.hour} * * {WEEKDAYS}" for due in CAPTURE_TIMES]
