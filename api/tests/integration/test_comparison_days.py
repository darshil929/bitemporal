"""The sessions a venue's daily figures measure from, named where the instrument skipped some of its
venue's sessions, read over the seed dataset."""

from collections.abc import AsyncIterator
from datetime import date

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from api.config import ApiSettings
from api.db.database import Database
from api.services.comparison_days import ComparisonDays, comparison_days
from api.services.market_reads import read_marts

pytestmark = pytest.mark.anyio

# Weekly sessions from July to December 2024, none from then to 14 Jul 2025, every session since.
BRIGHTCOM_GROUP = "INE425B01027"
HDFC_BANK = "INE040A01034"
BACK_AFTER_THE_GAP = date(2025, 7, 14)
A_MONTH_LATER = date(2025, 8, 11)
LAST_DAY = date(2025, 12, 31)
DAYS = (BACK_AFTER_THE_GAP, A_MONTH_LATER, LAST_DAY)
VENUES = ("BSE", "NSE")


@pytest.fixture
async def database(dataset_settings: ApiSettings) -> AsyncIterator[Database]:
    opened = Database(dataset_settings)
    yield opened
    await opened.close()


async def read(database: Database) -> dict[tuple[str, str, date], ComparisonDays]:
    async def reading(transaction: AsyncSession) -> dict[tuple[str, str, date], ComparisonDays]:
        return await comparison_days(transaction, (BRIGHTCOM_GROUP, HDFC_BANK), DAYS)

    return await read_marts(database, reading)


@pytest.mark.parametrize("venue", VENUES)
async def test_a_session_after_skipped_ones_names_the_bars_its_figures_measure_from(
    database: Database, venue: str
) -> None:
    days = await read(database)

    assert days[(BRIGHTCOM_GROUP, venue, BACK_AFTER_THE_GAP)] == ComparisonDays(
        change_since=date(2024, 12, 30), return_1m_since=date(2024, 8, 12)
    )


@pytest.mark.parametrize("venue", VENUES)
async def test_a_change_against_the_venue_s_previous_session_names_only_the_month_s_start(
    database: Database, venue: str
) -> None:
    days = await read(database)

    assert days[(BRIGHTCOM_GROUP, venue, A_MONTH_LATER)] == ComparisonDays(
        change_since=None, return_1m_since=date(2024, 12, 30)
    )


async def test_figures_over_the_venue_s_own_sessions_name_no_day(database: Database) -> None:
    days = await read(database)

    hdfc_bank = {days[(HDFC_BANK, venue, day)] for venue in VENUES for day in DAYS}
    brightcom_group = {days[(BRIGHTCOM_GROUP, venue, LAST_DAY)] for venue in VENUES}
    assert hdfc_bank | brightcom_group == {ComparisonDays(change_since=None, return_1m_since=None)}
