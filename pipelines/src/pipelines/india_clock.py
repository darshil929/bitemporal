"""The time in India, in which the bidding days of public issues and their captures are told."""

from datetime import datetime
from zoneinfo import ZoneInfo

INDIA = ZoneInfo("Asia/Kolkata")


def now() -> datetime:
    return datetime.now(INDIA)
