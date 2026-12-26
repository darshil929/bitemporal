"""The earnings per share a company prints for its last three financial years.

They stand in the section on the basis of the price, each year with a weight of 3, 2 or 1 and their
weighted average beneath. The boxes of the table are not always drawn, so its lines are read. The
years are kept where they make the average printed, which a misread figure does not.
"""

import calendar
import re
from collections.abc import Iterator, Sequence
from datetime import date
from decimal import Decimal
from itertools import pairwise
from typing import Any

from pdfplumber.page import Page
from pydantic import BaseModel

WEIGHTS = (3, 2, 1)
# Each year's figure and their average are rounded to two decimals.
ROUNDED = Decimal("0.01")

# A loss is printed between brackets.
FIGURE = r"\(?-?[0-9][0-9,]*\.[0-9]{1,2}\)?"
MARKS = r"[\^*#@$]*"
YEAR_ROW = re.compile(
    rf"(?P<label>.*?20[0-9]{{2}}){MARKS}\s+(?P<first>{FIGURE}){MARKS}"
    rf"(?:\s+(?P<second>{FIGURE}){MARKS})?\s+(?P<weight>[123])"
)
AVERAGE_ROW = re.compile(
    rf"weighted average\D*?(?P<first>{FIGURE}){MARKS}(?:\s+(?P<second>{FIGURE}){MARKS})?[\s\-\u2013]*",
    re.IGNORECASE,
)
EARNINGS = re.compile(r"\bEPS\b|earnings per", re.IGNORECASE)
# Printed for the same years, with the same weights.
NET_WORTH = re.compile(r"\bRo\s?NW\b|net\s?worth", re.IGNORECASE)
BOTH_KINDS = re.compile(r"\bbasic\s*(?:&|and|/)\s*diluted\s+EPS\b", re.IGNORECASE)
# The lines above the first year that hold the headings of its columns.
HEADING_LINES = 3

MONTHS = {name.lower(): at for at, name in enumerate(calendar.month_name) if name}
DATED = re.compile(rf"({'|'.join(MONTHS)}) ([0-9]{{1,2}}), ?(20[0-9]{{2}})", re.IGNORECASE)
YEARLY = re.compile(r"(?:fiscal|financial year|fy)? ?(20[0-9]{2})", re.IGNORECASE)
YEAR_DEFINED = re.compile(
    r"(?:fiscal|financial year|\bFY\b)(?:(?!calendar).){0,160}?(?:12|twelve)[- ]*months?(?: period)?"
    rf" end(?:ed|ing)(?: on)? ({'|'.join(MONTHS)}) ([0-9]{{1,2}})",
    re.IGNORECASE,
)


class YearEarnings(BaseModel, frozen=True):
    """The earnings per share of one financial year, as printed."""

    year_end: date
    basic: str
    diluted: str
    page: int
    quote: str


class UntrustedEarnings(Exception):
    """Earnings that can be read in more than one way, or contradict each other."""


def holds_earnings(words: str) -> bool:
    """Whether a page can hold the table, told from its text alone."""
    return bool(
        EARNINGS.search(words)
        and re.search(r"weighted\s+average", words, re.IGNORECASE)
        and re.search(r"\bweight(?:age|s)?\b", words, re.IGNORECASE)
    )


def read_earnings(pages: Sequence[Page], texts: Sequence[str]) -> tuple[YearEarnings, ...]:
    """The earnings of the last three financial years, the latest first."""
    found = []
    for page, words in zip(pages, texts, strict=True):
        if holds_earnings(words):
            found += list(_tables(page, texts))
            page.close()
    if not found:
        raise UntrustedEarnings("no table of the earnings per share was found")
    if (
        len({tuple((year.year_end, year.basic, year.diluted) for year in table) for table in found})
        > 1
    ):
        raise UntrustedEarnings("the earnings per share are stated in more than one way")
    return found[0]


def _tables(page: Page, texts: Sequence[str]) -> Iterator[tuple[YearEarnings, ...]]:
    lines = page.extract_text_lines(return_chars=False)
    for at, line in enumerate(lines):
        average = AVERAGE_ROW.fullmatch(line["text"].strip())
        rows = [YEAR_ROW.fullmatch(above["text"].strip()) for above in lines[max(0, at - 3) : at]]
        if average is None or len(rows) != len(WEIGHTS) or None in rows:
            continue
        heading = lines[max(0, at - 3 - HEADING_LINES) : at - 3]
        words = " ".join(above["text"] for above in heading)
        if NET_WORTH.search(words) or not EARNINGS.search(words):
            continue
        years = [row for row in rows if row is not None]
        is_joint = _is_joint(page, words, [*heading, lines[at - 3]], years)
        _check_average(years, average, is_joint=is_joint)
        read = [
            YearEarnings(
                year_end=_year_end(row["label"], texts),
                basic=row["first"],
                diluted=row["first"] if is_joint else row["second"],
                page=page.page_number,
                quote=" ".join(row[0].split()),
            )
            for row in sorted(years, key=lambda row: row["weight"], reverse=True)
        ]
        _check_years(read)
        yield tuple(read)


def _is_joint(
    page: Page, words: str, lines: Sequence[dict[str, Any]], years: Sequence[re.Match[str]]
) -> bool:
    """Whether one figure stands for both kinds, each year holding the same count of figures."""
    counts = {row["second"] is None for row in years}
    if len(counts) > 1:
        raise UntrustedEarnings("the years do not hold the same figures")
    if counts == {True}:
        if BOTH_KINDS.search(words) is None:
            raise UntrustedEarnings("one figure stands for each year, of a kind not named")
        return True
    *heading, first_year = lines
    *_, basic, diluted, _ = _words_between(page, first_year, first_year)
    starts = {
        word["text"].lower(): word["x0"] for word in _words_between(page, heading[0], heading[-1])
    }
    # A figure stands anywhere under its heading, which begins its column. The title of the section
    # names both kinds too, above neither.
    if not (
        "basic" in starts
        and "diluted" in starts
        and starts["basic"] <= _middle(basic) < starts["diluted"] <= _middle(diluted)
    ):
        raise UntrustedEarnings("the basic and the diluted figure are not told apart")
    return False


def _words_between(page: Page, first: dict[str, Any], last: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        word
        for word in page.extract_words()
        if first["top"] - 1 <= word["top"] and word["bottom"] <= last["bottom"] + 1
    ]


def _middle(word: dict[str, Any]) -> float:
    return float(word["x0"] + word["x1"]) / 2


def _check_average(
    years: Sequence[re.Match[str]], average: re.Match[str], *, is_joint: bool
) -> None:
    if sorted((int(row["weight"]) for row in years), reverse=True) != list(WEIGHTS):
        raise UntrustedEarnings("the years are not weighted 3, 2 and 1")
    # One average is printed where both kinds have the same.
    kinds = [("first", average["first"])]
    if not is_joint:
        kinds.append(("second", average["second"] or average["first"]))
    for kind, printed in kinds:
        made = sum(number_of(row[kind]) * int(row["weight"]) for row in years) / Decimal(
            sum(WEIGHTS)
        )
        if abs(made - number_of(printed)) > ROUNDED:
            raise UntrustedEarnings(f"the years do not make the average printed: {printed}")


def _check_years(years: Sequence[YearEarnings]) -> None:
    ends = [year.year_end for year in years]
    if any(
        (later.year - earlier.year, later.month) != (1, earlier.month)
        for later, earlier in pairwise(ends)
    ):
        raise UntrustedEarnings("the years do not follow each other")


def _year_end(label: str, texts: Sequence[str]) -> date:
    """The last day of a year, from its own label or from how the document defines its years."""
    if stated := DATED.search(label):
        return date(int(stated[3]), MONTHS[stated[1].lower()], int(stated[2]))
    named = YEARLY.fullmatch(label.strip())
    defined = {
        (MONTHS[month.lower()], int(day))
        for words in texts
        for month, day in YEAR_DEFINED.findall(words)
    }
    if named is None or len(defined) != 1:
        raise UntrustedEarnings(f"the last day of a year is not known: {label!r}")
    ((month, day),) = defined
    return date(int(named[1]), month, day)


def number_of(value: str) -> Decimal:
    number = Decimal(value.strip("()").replace(",", ""))
    return -number if value.startswith("(") else number
