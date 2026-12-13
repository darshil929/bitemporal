"""The sessions a venue's daily figures measure from, named only where the instrument skipped some of
its venue's sessions in between."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Every session counts whatever its checks found, since the figures run over every bar stored. Each
# day is judged against its own venue's sessions, so a row older than the published day is judged
# against the session before its own day.
COMPARISON_DAYS = text(
    """
    select
        figures.isin, figures.venue, figures.trade_date,
        nullif(figures.previous_bar_date, sessions.previous_session) as change_since,
        nullif(figures.month_bar_date, sessions.month_session) as return_1m_since
    from mart_venue_daily_figures as figures
    inner join (
        select
            venue, trade_date,
            lag(trade_date) over venue_sessions as previous_session,
            lag(trade_date, 21) over venue_sessions as month_session
        from mart_trading_days
        window venue_sessions as (partition by venue order by trade_date)
    ) as sessions using (venue, trade_date)
    where figures.isin = any(:currents) and figures.trade_date = any(:days)
    """
)


@dataclass(frozen=True)
class ComparisonDays:
    """The session a change and its 1D return are measured from, and the one the 1M return is, each
    given only where it is not the venue's previous session or its 21st session back."""

    change_since: date | None
    return_1m_since: date | None


NO_DAYS = ComparisonDays(change_since=None, return_1m_since=None)


async def comparison_days(
    transaction: AsyncSession, currents: Iterable[str], days: Iterable[date]
) -> dict[tuple[str, str, date], ComparisonDays]:
    """The days of each series on each day it traded, keyed by the series' current ISIN, the venue
    and the day, as the figures are."""
    scope = {"currents": sorted(set(currents)), "days": sorted(set(days))}
    return {
        (row.isin, row.venue, row.trade_date): ComparisonDays(row.change_since, row.return_1m_since)
        for row in await transaction.execute(COMPARISON_DAYS, scope)
    }
