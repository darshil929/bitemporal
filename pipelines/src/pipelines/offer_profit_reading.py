"""The profit of the last three financial years a company prints, and its shares before the offer.

The profit stands in the note on the earnings per share, beside the shares it is divided by, and
total comprehensive income and the parts of other holders stand near it. A profit is kept where it,
over those shares, makes the earnings per share of each of three years, which no other figure does.
The words of a page are searched and not its tables, since the labels of a row can be printed apart
from its figures.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal

from pipelines.offer_earnings_reading import EARNINGS, YearEarnings, number_of
from pipelines.offer_parts_reading import GROUPED, PrintedValue

SHARES_BEFORE = re.compile(
    r"equity shares outstanding (?:prior to|before) the (?:offer|issue)"
    r"(?: ?\((?:as )?(?:at|on) [^)]{0,60}\)| as (?:at|on) the date of this [a-z ]{0,30}prospectus)?"
    rf"[:*^#]* ?(?P<count>{GROUPED})[*^#]* (?P<unit>equity shares)\b",
    re.IGNORECASE,
)

FIGURE = r"(?:\( ?[0-9][0-9,]*(?:\.[0-9]+)? ?\)|-?[0-9][0-9,]*(?:\.[0-9]+)?)"
# A row holds a figure or a dash for each period.
ROW = re.compile(rf"(?<!\S)(?:{FIGURE}|-)(?: (?:{FIGURE}|-))+(?!\S)")
CELL = re.compile(rf"{FIGURE}|-")
UNIT = re.compile(
    r"(?:₹|\brs\b\.?|\binr\b|\brupees\b|\bamounts?\b)[^.;0-9]{0,30}?\b(million|lakh|lac|crore|thousand)s?\b"
    r"|\b(million|lakh|lac|crore|thousand)s? of indian rupees\b",
    re.IGNORECASE,
)
RUPEES = {"million": 10**6, "crore": 10**7, "lakh": 10**5, "lac": 10**5}
# The shares a year's profit is divided by, against those before the offer: fewer where some were
# issued since, and more where some were bought back. Less than ten times apart, so that shares in
# one unit are not taken for shares in another.
LEAST_SHARES, MOST_SHARES = Decimal("0.2"), Decimal("1.9")
# Earnings per share are printed to two decimals.
HALF_A_PAISA = Decimal("0.005")
# The characters before a figure that name its row, where the two stand together.
BESIDE = 60


class UntrustedProfit(Exception):
    """A profit, or a count of shares, that is not found or can be read in more than one way."""


@dataclass(frozen=True)
class Window:
    """The figures of three years that stand side by side, with where they are printed."""

    numbers: tuple[Decimal, ...]
    # Half of the last decimal printed of each.
    rounding: tuple[Decimal, ...]
    printed: tuple[str, ...]
    page: int
    quote: str


def read_shares(texts: Sequence[str]) -> PrintedValue:
    """The shares outstanding before the offer."""
    found = [
        PrintedValue(
            field="shares_before_offer",
            value=stated["count"],
            unit=stated["unit"].lower(),
            page=page,
            quote=stated[0],
        )
        for page, words in enumerate(texts, 1)
        for stated in SHARES_BEFORE.finditer(words)
    ]
    if not found:
        raise UntrustedProfit("the shares before the offer were not found")
    if not all(number_of(each.value) for each in found):
        raise UntrustedProfit("the shares before the offer are none")
    if len({number_of(each.value) for each in found}) > 1:
        raise UntrustedProfit("the shares before the offer are stated in more than one way")
    return found[0]


def read_profit(
    texts: Sequence[str], years: Sequence[YearEarnings], shares: PrintedValue
) -> tuple[PrintedValue, ...]:
    """The profit of each of three years whose earnings per share are known, the latest first. The
    two before it are fields of their own."""
    earned = [number_of(year.basic) for year in years]
    outstanding = number_of(shares.value)
    proved: list[tuple[Window, str]] = []
    for page, words in enumerate(texts, 1):
        if not EARNINGS.search(words) or years[0].basic.strip("()") not in words:
            continue
        unit = unit_of(words)
        if unit is None:
            continue
        rows = list(_windows(words, page))
        # The shares can stand on the page after.
        divisors = [*rows, *_windows("".join(texts[page : page + 1]), page + 1)]
        proved += (
            (profit, unit)
            for profit in rows
            if "comprehensive" not in profit.quote.lower()
            and any(
                _makes(profit, divisor, scale, earned)
                for divisor in divisors
                for scale in _scales(divisor, RUPEES[unit], outstanding)
            )
        )
    if not proved:
        raise UntrustedProfit("no profit over its shares makes the earnings per share printed")
    if len({(profit.numbers[0], unit) for profit, unit in proved}) > 1:
        raise UntrustedProfit("more than one profit makes the earnings per share printed")
    profit, unit = proved[0]
    # Two rows can share the latest year alone.
    is_one_row = len({each.numbers for each, _ in proved}) == 1
    return tuple(
        PrintedValue(
            field="earlier_profit" if at else "profit",
            item=year.year_end.isoformat(),
            value=value,
            unit=f"₹ {unit}",
            page=profit.page,
            quote=profit.quote,
        )
        for at, (year, value) in enumerate(zip(years, profit.printed, strict=True))
        if at == 0 or is_one_row
    )


def unit_of(words: str) -> str | None:
    """The one unit of money a page names, or none where it names several or one not read."""
    units = {(named[1] or named[2]).lower() for named in UNIT.finditer(words)}
    return units.pop() if len(units) == 1 and units <= RUPEES.keys() else None


def _windows(words: str, page: int) -> Iterator[Window]:
    """Every three figures of a page that stand side by side."""
    for row in ROW.finditer(words):
        cells = [cell for cell in CELL.finditer(row[0]) if cell[0] != "-"]
        for at in range(len(cells) - 2):
            taken = cells[at : at + 3]
            printed = [plain(cell[0]) for cell in taken]
            begins, ends = row.start() + taken[0].start(), row.start() + taken[-1].end()
            before = words[max(0, begins - BESIDE) : begins]
            yield Window(
                numbers=tuple(number_of(each) for each in printed),
                rounding=tuple(_half_of_last(each) for each in printed),
                printed=tuple(printed),
                page=page,
                quote=(before.partition(" ")[2] + words[begins:ends]).strip(),
            )


def _scales(divisor: Window, unit: int, outstanding: Decimal) -> Iterator[int]:
    """What the profit over these shares is multiplied by: the shares are counted one by one, or in
    the unit of the profit."""
    if min(divisor.numbers) <= 0:
        return
    for counted_in, scale in ((1, unit), (unit, 1)):
        if LEAST_SHARES < divisor.numbers[0] * counted_in / outstanding < MOST_SHARES:
            yield scale


def _makes(profit: Window, divisor: Window, scale: int, earned: Sequence[Decimal]) -> bool:
    """Whether the profit of each year over its shares is what one share earned, as far as each is
    rounded."""
    for amount, about, shares, near, stated in zip(
        profit.numbers, profit.rounding, divisor.numbers, divisor.rounding, earned, strict=True
    ):
        if (amount < 0) != (stated < 0):
            return False
        least = (abs(amount) - about) * scale / (shares + near) - HALF_A_PAISA
        most = (abs(amount) + about) * scale / (shares - near) + HALF_A_PAISA
        if not least <= abs(stated) <= most:
            return False
    return True


def plain(cell: str) -> str:
    """A figure without the space that can stand inside its brackets."""
    return cell.replace(" ", "")


def _half_of_last(printed: str) -> Decimal:
    _, _, decimals = printed.strip("()").partition(".")
    return Decimal(5).scaleb(-len(decimals) - 1)
