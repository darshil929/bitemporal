"""The cash the operations of a company brought in, for each of its last three financial years.

It is printed in the cash flow statement, and again beneath a heading that names its years. The
second is read, since the headings of the statement can stand pages above it, and is kept where the
statement holds the same figures on another page. A document can also print the cash of a company it
bought or owns, cash before the tax paid, and cash of part of a year: each row has to hold one
figure for each year its heading names, and the last of its kind in a statement is the one meant.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date

from pipelines.offer_parts_reading import PrintedValue
from pipelines.offer_profit_reading import CELL, ROW, plain, unit_of

LABEL = re.compile(
    r"(?:\bnet )?\bcash(?:flows?)?\b(?:(?!\bcash)[^0-9.;]){0,70}?\boperating activit(?:y|ies)\b",
    re.IGNORECASE,
)
OF_ANOTHER_KIND = re.compile(r"\b(?:before|discontinu|pro[ -]?forma|adjusted)", re.IGNORECASE)
# What can stand between a label and its figures: the letter of its part, a mark or its unit.
BETWEEN = re.compile(
    r"[\s:#*^]*(?:[(\[]?(?:[A-Z]|[ivx]{1,4}|(?:in )?(?:₹|rs\.?|inr)(?: in)? ?[a-z]+)[)\]]?[\s:#*^]*)?"
    rf"(?P<row>{ROW.pattern})",
    re.IGNORECASE,
)
# A word after the last cell ends a row. A mark, a dash or a figure there is a cell that is not read,
# which would leave the others a year apart from their headings.
ENDED = re.compile(r"\s*(?:$|(?!n\.?a\b|nil\b)[(\[“\"]?[a-z])", re.IGNORECASE)

# The characters above a row that hold the headings of its columns, which this word begins.
ABOVE = 330
HEADINGS_BEGIN = re.compile(r"\bparticulars\b", re.IGNORECASE)
# A year printed with the one after it, such as 2025-26, ends in the second.
YEAR = re.compile(r"\b20(?P<year>[0-9]{2})(?:-(?P<ended>[0-9]{2}))?\b")
PART_OF_YEAR = re.compile(r"\bmonths?\b|\bquarter|\bhalf\b|\bperiod", re.IGNORECASE)
# What a statement of cash goes on to, and the tax its operations paid.
STATEMENT = (
    re.compile(r"\binvesting activit", re.IGNORECASE),
    re.compile(r"\bfinancing activit", re.IGNORECASE),
    re.compile(r"\btax(?:es)?\b", re.IGNORECASE),
)


class UntrustedCashFlow(Exception):
    """Cash that is not found, or can be read in more than one way."""


@dataclass(frozen=True)
class Row:
    """A row of cash from operations, with the words of its headings."""

    page: int
    cells: tuple[str, ...]
    headings: str
    quote: str


def read_cash_flow(texts: Sequence[str], years: Sequence[date]) -> tuple[PrintedValue, ...]:
    """The cash of three years, the latest first."""
    rows = list(_rows(texts))
    last = {row.page: row.cells[-len(years) :] for row in rows}
    stated = {
        page: cells
        for page, cells in last.items()
        if all(part.search(texts[page - 1]) for part in STATEMENT)
    }
    found: dict[tuple[str, ...], Row] = {}
    for row in rows:
        cells = row.cells[-len(years) :]
        # A page of both would prove its own misprint.
        if _names_years(row, years) and any(
            page != row.page and held == cells for page, held in stated.items()
        ):
            found.setdefault(cells, row)
    if not found:
        raise UntrustedCashFlow("no cash from operations was found beneath its years")
    if len(found) > 1:
        raise UntrustedCashFlow("the cash from operations is stated in more than one way")
    ((cells, row),) = found.items()
    if "-" in cells:
        raise UntrustedCashFlow("the cash from operations is not printed for each year")
    unit = unit_of(texts[row.page - 1])
    if unit is None:
        raise UntrustedCashFlow("the unit of the cash from operations is not known")
    return tuple(
        PrintedValue(
            field="cash_from_operations",
            item=year.isoformat(),
            value=value,
            unit=f"₹ {unit}",
            page=row.page,
            quote=row.quote,
        )
        for year, value in zip(years, cells, strict=True)
    )


def _rows(texts: Sequence[str]) -> Iterator[Row]:
    for page, words in enumerate(texts, 1):
        for named in LABEL.finditer(words):
            figures = BETWEEN.match(words, named.end())
            if (
                figures is None
                or OF_ANOTHER_KIND.search(named[0])
                or not ENDED.match(words, figures.end())
            ):
                continue
            above = words[max(0, named.start() - ABOVE) : named.start()]
            yield Row(
                page=page,
                cells=tuple(plain(cell[0]) for cell in CELL.finditer(figures["row"])),
                headings=HEADINGS_BEGIN.split(above)[-1] if HEADINGS_BEGIN.search(above) else "",
                quote=words[named.start() : figures.end()],
            )


def _names_years(row: Row, years: Sequence[date]) -> bool:
    """Whether the headings name one year for each cell, the financial years last."""
    named = [2000 + int(year["ended"] or year["year"]) for year in YEAR.finditer(row.headings)]
    is_of_parts = len(named) == len(years) and PART_OF_YEAR.search(row.headings) is not None
    return (
        len(named) == len(row.cells)
        and named[-len(years) :] == [year.year for year in years]
        and not is_of_parts
    )
