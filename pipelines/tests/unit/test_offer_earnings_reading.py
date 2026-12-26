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


def test_a_year_printed_from_its_first_day_ends_on_its_last() -> None:
    spans = [(f"April 1, {int(row[0][-4:]) - 1} to {row[0]}", *row[1:]) for row in YEARS]

    assert read(TITLE, HEADING, *spans, AVERAGE)[0].year_end == date(2026, 3, 31)


@pytest.mark.parametrize(
    "defined",
    [
        "The financial year of Holding Inc. is the twelve months ended December 31 of each year",
        "The financial year of our Promoter is the 12 months ended December 31 of each year",
        "The financial year of Holding S.p.A. is the twelve months ended December 31",
        f"{DEFINED}. {DEFINED.replace('March', 'June')}",
        DEFINED.replace("March 31", "February 30"),
    ],
)
def test_a_year_defined_for_another_company_or_in_two_ways_is_not_known(defined: str) -> None:
    with pytest.raises(UntrustedEarnings, match="last day of a year is not known"):
        read(TITLE, JOINT, *FISCALS, AVERAGE[:2], defined=defined)


@pytest.mark.parametrize("heading", ["RoNW (%)", "Return on Equity", "RoE", "Net-worth"])
def test_a_return_under_a_note_on_earnings_is_not_read_as_them(heading: str) -> None:
    with pytest.raises(UntrustedEarnings, match="no table"):
        read(
            ("Basic & Diluted EPS as restated",),
            ("Fiscal ended", heading, "", "Weight"),
            *FISCALS,
            AVERAGE[:2],
            defined=DEFINED,
        )


@pytest.mark.parametrize(
    "heading",
    [
        ("Year", "Company", "Group", "Weight"),
        ("Year", "Pre-bonus", "Post-bonus", "Weight"),
        ("Year", "Yield %", "", "Weight"),
    ],
)
def test_figures_under_a_heading_of_other_words_are_refused(heading: Sequence[str]) -> None:
    """The title above names both kinds, and not what stands beneath it."""
    for title in ("Basic EPS and Diluted EPS", "Basic, Diluted EPS"):
        with pytest.raises(UntrustedEarnings, match="a heading is not known"):
            read(("", title), heading, *YEARS, AVERAGE)


@pytest.mark.parametrize("label", ["31 March {}", "Financial Year ended March 31, {}(1)", "{}"])
def test_a_year_is_known_however_its_label_is_written(label: str) -> None:
    years = [(label.format(row[0][-4:]), *row[1:]) for row in YEARS]

    assert read(TITLE, HEADING, *years, AVERAGE, defined=DEFINED)[0].year_end == date(2026, 3, 31)


def test_a_year_named_by_the_two_it_spans_ends_in_the_second() -> None:
    def ends(*labels: str) -> date:
        years = [(label, *row[1:]) for label, row in zip(labels, YEARS, strict=True)]
        return read(TITLE, HEADING, *years, AVERAGE, defined=DEFINED)[0].year_end

    assert ends("FY 2025-26", "FY 2024-25", "FY 2023-24") == date(2026, 3, 31)
    with pytest.raises(UntrustedEarnings, match="not known: 'FY 2023-26'"):
        ends("FY 2023-26", "FY 2024-25", "FY 2023-24")


def test_another_weighted_average_below_is_not_taken_for_one_of_earnings() -> None:
    shares = text("Weighted average number of equity shares outstanding 85.30", 36, 520)

    assert len(read(TITLE, HEADING, *YEARS, AVERAGE, then=shares)) == 3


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
        ((("Year", "Basic EPS", "", "Weight"), *FISCALS, AVERAGE[:2]), "of a kind not named"),
        ((JOINT, *FISCALS[:2], YEARS[2], AVERAGE[:2]), "do not hold the same figures"),
        ((JOINT, *FISCALS, AVERAGE[:2]), "last day of a year is not known: 'Fiscal 2026'"),
        ((HEADING, YEARS[0], YEARS[0], YEARS[2], AVERAGE), "not weighted 3, 2 and 1"),
        ((HEADING, *YEARS[:2], ("March 31, 2023", *YEARS[2][1:]), AVERAGE), "follow each other"),
        ((HEADING, *YEARS), "no table"),
        ((HEADING, *YEARS[:2], ("Weighted Average", "4.50", "4.42")), "cannot be read"),
        (
            (HEADING, ("March 31, 2026", "5.581", "5.48", "3"), *YEARS[1:], AVERAGE),
            "cannot be read",
        ),
        ((HEADING, ("June 31, 2026", *YEARS[0][1:]), *YEARS[1:], AVERAGE), "not known: 'June 31"),
        ((HEADING, *YEARS[:2], ("March 30, 2024", *YEARS[2][1:]), AVERAGE), "follow each other"),
        (
            (HEADING, *YEARS[:2], ("Nine months to March 31, 2024", *YEARS[2][1:]), AVERAGE),
            "not known: 'Nine months",
        ),
        (
            (HEADING, *YEARS[:2], ("From July 5, 2023 to March 31, 2024", *YEARS[2][1:]), AVERAGE),
            "not known: 'From July",
        ),
        (
            (("Year", "Basic & Diluted EPS (in Rs.)", "", "Weight"), *YEARS, AVERAGE),
            "not told apart",
        ),
        (
            (("Year", "Standalone EPS", "Consolidated EPS", "Weight"), *YEARS, AVERAGE),
            "heading is not known",
        ),
        (
            (("Basic & Diluted EPS",), ("Year", "EPS (Diluted)", "EPS (Basic)", "Weight"))
            + (*YEARS, AVERAGE),
            "not told apart",
        ),
        (
            (("Basic & Diluted EPS",), ("Year", "Diluted EPS", "", "Weight"), *FISCALS)
            + (AVERAGE[:2],),
            "of a kind not named",
        ),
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


@pytest.mark.parametrize(
    ("title", "basic", "diluted", "weight"),
    [
        ("Earnings/(Loss) per share", "Basic EPS", "Diluted EPS", "Weights assigned"),
        ("Earning per share", "Restated basic EPS", "Restated diluted EPS", "Weight"),
        ("As restated", "Basic EPS (in Rupees)", "Diluted EPS (Rs.)", "Weightage"),
    ],
)
def test_the_headings_of_earnings_are_known_in_other_words(
    title: str, basic: str, diluted: str, weight: str
) -> None:
    assert len(read((title,), ("Year", basic, diluted, weight), *YEARS, AVERAGE)) == 3


def test_earnings_are_known_by_their_title_where_the_columns_name_the_kinds_alone() -> None:
    title = ("Earnings/(Loss) per share",)

    assert len(read(title, ("Year", "Basic", "Diluted", "Weight"), *YEARS, AVERAGE)) == 3


@pytest.mark.parametrize(
    "average",
    [
        "Weighted Average EPS (in Rs.)",
        "Weighted average of the above three years",
        "Total Weighted Average",
    ],
)
def test_the_average_is_known_in_other_words(average: str) -> None:
    assert len(read(TITLE, HEADING, *YEARS, (average, *AVERAGE[1:]))) == 3


@pytest.mark.parametrize(
    "ending", ["of such year", "of the relevant year", "of the particular year"]
)
def test_a_definition_of_the_year_can_end_in_other_words(ending: str) -> None:
    defined = f"Fiscal: the period of 12 months ending March 31 {ending}"

    assert read(TITLE, JOINT, *FISCALS, AVERAGE[:2], defined=defined)[0].year_end.month == 3
