"""Earnings per share are read where the years make the average printed beneath them."""

import io
from collections.abc import Sequence
from datetime import date

import pdfplumber
import pytest

from fixtures.pdf import pdf, prose, text
from pipelines.offer_earnings_reading import UntrustedEarnings, YearEarnings, read_earnings

COLUMNS = (36, 250, 350, 450)
TITLE = ("Basic and Diluted Earnings Per Equity Share",)
HEADING = ("Financial Year ended", "Basic EPS (in Rs.)", "Diluted EPS (in Rs.)", "Weight")
JOINT = ("Fiscal ended", "Basic & Diluted EPS (in Rs.)", "", "Weight")
YEARS = (
    ("March 31, 2026", "5.58", "5.48", "3"),
    ("March 31, 2025", "2.88", "2.83", "2"),
    ("March 31, 2024", "(3.10)", "(3.10)", "1"),
)
AVERAGE = ("Weighted Average", "3.23", "3.17", "-")
FISCALS = tuple((f"Fiscal {row[0][-4:]}", row[1], "", row[3]) for row in YEARS)
DEFINED = "Fiscal or FY: the period of 12 months ending March 31 of that particular year"
CALENDAR = "A fiscal is not a calendar year, the twelve-month period ending December 31"


def table(*rows: Sequence[str]) -> bytes:
    """Rows without a box around them, since not every issuer draws one."""
    return b"".join(
        text(words, left, 600 - 12 * at)
        for at, row in enumerate(rows)
        for left, words in zip(COLUMNS, row, strict=False)
        if words
    )


def read(*rows: Sequence[str], defined: str = "", then: bytes = b"") -> tuple[YearEarnings, ...]:
    document = pdf(prose(defined), prose() + table(*rows) + then)
    with pdfplumber.open(io.BytesIO(document)) as opened:
        return read_earnings(opened.pages, [page.extract_text() for page in opened.pages])


def test_each_year_is_read_with_its_page_and_line() -> None:
    latest, before, first = read(TITLE, HEADING, *YEARS, AVERAGE)

    assert latest == YearEarnings(
        year_end=date(2026, 3, 31),
        basic="5.58",
        diluted="5.48",
        page=2,
        quote="March 31, 2026 5.58 5.48 3",
    )
    assert (before.basic, first.basic, first.year_end) == ("2.88", "(3.10)", date(2024, 3, 31))


def test_the_latest_year_comes_first_whatever_the_order_printed() -> None:
    assert read(TITLE, HEADING, *reversed(YEARS), AVERAGE)[0].year_end == date(2026, 3, 31)


def test_one_figure_stands_for_both_kinds_where_the_heading_says_so() -> None:
    years = read(TITLE, JOINT, *FISCALS, ("Weighted Average", "3.23"), defined=DEFINED)

    assert [(year.basic, year.diluted) for year in years] == [(row[1], row[1]) for row in YEARS]


def test_a_year_without_a_date_ends_as_the_document_defines_its_years() -> None:
    december = DEFINED.replace("March", "December")

    def ends(defined: str) -> date:
        return read(TITLE, JOINT, *FISCALS, AVERAGE[:2], defined=defined)[0].year_end

    assert ends(DEFINED) == ends(f"{DEFINED}. {CALENDAR}") == date(2026, 3, 31)
    assert ends(december) == date(2026, 12, 31)


def test_the_return_on_net_worth_is_not_read_as_earnings() -> None:
    """Printed for the same years with the same weights, below the earnings or on a page alone."""
    worth = (("Fiscal ended", "RoNW (%)", "", "Weight"), *FISCALS, AVERAGE[:2])
    other = b"".join(text(" ".join(row), 36, 400 - 12 * at) for at, row in enumerate(worth))

    assert len(read(TITLE, HEADING, *YEARS, AVERAGE, defined=DEFINED, then=other)) == 3
    with pytest.raises(UntrustedEarnings, match="no table"):
        read(("Diluted EPS is adjusted",), *worth, defined=DEFINED)


@pytest.mark.parametrize(
    ("rows", "fault"),
    [
        ((HEADING, *YEARS, ("Weighted Average", "3.25", "3.17")), "average printed: 3.25"),
        ((HEADING, *YEARS, ("Weighted Average", "3.23", "3.19")), "average printed: 3.19"),
        ((HEADING, *YEARS, ("Weighted Average", "3.23")), "average printed: 3.23"),
        ((("Year", "Diluted EPS", "Basic EPS", "Weight"), *YEARS, AVERAGE), "not told apart"),
        ((("Year", "EPS (in Rs.)", "", "Weight"), *YEARS, AVERAGE), "not told apart"),
        ((("Year", "EPS (in Rs.)", "", "Weight"), *FISCALS, AVERAGE[:2]), "of a kind not named"),
        ((JOINT, *FISCALS[:2], YEARS[2], AVERAGE[:2]), "do not hold the same figures"),
        ((JOINT, *FISCALS, AVERAGE[:2]), "last day of a year is not known: 'Fiscal 2026'"),
        ((HEADING, YEARS[0], YEARS[0], YEARS[2], AVERAGE), "not weighted 3, 2 and 1"),
        ((HEADING, *YEARS[:2], ("March 31, 2023", *YEARS[2][1:]), AVERAGE), "follow each other"),
        ((HEADING, *YEARS), "no table"),
        ((HEADING, *YEARS[:2], ("Weighted Average", "4.50", "4.42")), "no table"),
    ],
)
def test_earnings_read_in_more_than_one_way_are_refused(
    rows: Sequence[Sequence[str]], fault: str
) -> None:
    with pytest.raises(UntrustedEarnings, match=fault):
        read(TITLE, *rows)


def test_two_tables_that_differ_are_refused() -> None:
    """Such as those of the company alone and of the group."""
    alone = (
        HEADING,
        ("March 31, 2026", "6.58", "6.48", "3"),
        *YEARS[1:],
        ("Weighted Average", "3.73", "3.67"),
    )

    def beneath(rows: Sequence[Sequence[str]]) -> bytes:
        return b"".join(
            text(words, left, 400 - 12 * at)
            for at, row in enumerate(rows)
            for left, words in zip(COLUMNS, row, strict=False)
        )

    again = beneath((HEADING, *YEARS, AVERAGE))
    assert len(read(TITLE, HEADING, *YEARS, AVERAGE, then=again)) == 3
    with pytest.raises(UntrustedEarnings, match="more than one way"):
        read(TITLE, HEADING, *YEARS, AVERAGE, then=beneath(alone))
