"""Cash from operations is read beneath its years, where the company's own statement holds it."""

from datetime import date

import pytest

from pipelines.offer_cash_flow_reading import UntrustedCashFlow, read_cash_flow

YEARS = [date(2026, 3, 31), date(2025, 3, 31), date(2024, 3, 31)]
HEADING = (
    "(in ₹ million) Particulars Six months period ended September 30, 2026 Fiscal 2026 "
    "Fiscal 2025 Fiscal 2024 "
)
ROW = "Net cash flow from/ (used in) Operating Activities (A) (85.74) (16.00) 2.94 (97.33) "
STATEMENT = (
    "Cash flow from operating activities Profit before tax 190.10 330.20 201.40 150.60 "
    "Cash generated from / (used in) operating activities 52.87 57.79 50.95 (62.92) "
    "Income tax paid (138.61) (73.79) (48.01) (34.41) "
    f"{ROW}Net cash used in investing activities (B) (1.00) (2.00) (3.00) (4.00) "
    "Net cash from financing activities (C) 9.00 8.00 7.00 6.00 "
)


def test_the_cash_of_each_year_is_read_with_its_page_and_words() -> None:
    read = read_cash_flow(["Cover", HEADING + ROW, STATEMENT], YEARS)

    assert [(each.item, each.value, each.unit, each.page) for each in read] == [
        ("2026-03-31", "(16.00)", "₹ million", 2),
        ("2025-03-31", "2.94", "₹ million", 2),
        ("2024-03-31", "(97.33)", "₹ million", 2),
    ]
    assert {each.field for each in read} == {"cash_from_operations"}
    assert read[0].quote == ROW.strip()


@pytest.mark.parametrize(
    "label",
    [
        "Net cashflows generated from operating activities (A) ",
        "Net cash inflow/ (outflow) from operating activities# ",
        "Net Cash generated from/ used in Operating Activities ₹ in million ",
        "Cash flow (used in)/ generated from Operating Activities [A] ",
    ],
)
def test_the_row_is_read_however_it_is_worded(label: str) -> None:
    row = f"{label}(85.74) (16.00) 2.94 (97.33) "

    read = read_cash_flow([HEADING + row, STATEMENT.replace(ROW, row)], YEARS)
    assert read[0].value == "(16.00)"


def test_the_cash_of_a_company_it_owns_is_not_taken() -> None:
    """Its three kinds of cash can stand together, without the tax it paid."""
    row = "Net cash flows from operating activities 43.37 75.30 144.50 34.05 "
    owned = f"{row}Net cash from investing activities 1.00 Net cash from financing activities 2.00 "

    texts = [HEADING + row, owned, HEADING + ROW, STATEMENT]
    assert read_cash_flow(texts, YEARS)[0].value == "(16.00)"
    with pytest.raises(UntrustedCashFlow, match="no cash"):
        read_cash_flow(texts[:2], YEARS)


def test_the_cash_before_the_tax_paid_is_not_taken() -> None:
    before_tax = "Cash generated from / (used in) operating activities 52.87 57.79 50.95 (62.92) "

    texts = [HEADING + before_tax + "Tax", HEADING + ROW, STATEMENT]
    assert read_cash_flow(texts, YEARS)[0].value == "(16.00)"
    with pytest.raises(UntrustedCashFlow, match="no cash"):
        read_cash_flow([texts[0], STATEMENT], YEARS)


@pytest.mark.parametrize("kind", ["discontinued", "pro forma", "before tax from"])
def test_cash_of_another_kind_is_not_taken(kind: str) -> None:
    row = ROW.replace("Operating", f"{kind} operating")

    with pytest.raises(UntrustedCashFlow, match="no cash"):
        read_cash_flow([HEADING + row, STATEMENT.replace(ROW, row)], YEARS)


@pytest.mark.parametrize(
    "last", ["\u2013", "(97.33)*", "(97.33)(1)", "Nil", "N.A.", "(97.33", "(97 .33)", "(97.33) –"]
)
def test_a_row_with_a_cell_that_is_not_read_is_refused(last: str) -> None:
    """The others would stand under the headings of the years beside theirs."""
    row = ROW.replace("(97.33)", last)

    with pytest.raises(UntrustedCashFlow, match="no cash"):
        read_cash_flow([HEADING + row, STATEMENT.replace(ROW, row)], YEARS)


@pytest.mark.parametrize(
    "heading",
    [
        "For fiscals 2026, 2026, 2025 and 2024: Particulars H1 FY27 FY24 FY25 FY26 ",
        "Six months 2026 Fiscal 2026 2025 2024 ",
        HEADING + "As at March 31, 2023 ",
        HEADING.replace("Six months", "June 30, 2025 Six months"),
    ],
    ids=["years above the headings", "no headings", "a year too many", "a year before the others"],
)
def test_years_that_are_not_the_headings_of_the_row_are_not_taken(heading: str) -> None:
    with pytest.raises(UntrustedCashFlow, match="no cash"):
        read_cash_flow([heading + ROW, STATEMENT], YEARS)


def test_a_part_of_each_year_is_no_year() -> None:
    row = "Net cash from operating activities 1.00 2.00 3.00 "
    parts = "(in ₹ million) Particulars Six months ended September 30, 2026 2025 2024 "

    with pytest.raises(UntrustedCashFlow, match="no cash"):
        read_cash_flow([parts + row, STATEMENT.replace(ROW, row)], YEARS)
    years = parts.replace("Six months ended September 30,", "Fiscal")
    assert read_cash_flow([years + row, STATEMENT.replace(ROW, row)], YEARS)[2].value == "3.00"


def test_a_year_of_two_ends_in_the_second() -> None:
    row = "Net cash from operating activities 1.00 2.00 3.00 "
    heading = "(in ₹ million) Particulars FY 2025-26 FY 2024-25 FY 2023-24 "

    texts = [heading + row, STATEMENT.replace(ROW, row)]
    assert read_cash_flow(texts, YEARS)[0].item == "2026-03-31"


@pytest.mark.parametrize(
    ("texts", "why"),
    [
        ([STATEMENT], "no cash from operations"),
        ([HEADING + ROW], "no cash from operations"),
        ([HEADING + ROW + STATEMENT.replace(ROW, "")], "no cash from operations"),
        ([HEADING + ROW.replace("(97.33) ", ""), STATEMENT], "no cash from operations"),
        ([HEADING.replace("Fiscal 2025", "Fiscal 2023") + ROW, STATEMENT], "no cash"),
        ([HEADING.replace("September 30, 2026", "") + ROW, STATEMENT], "no cash"),
        ([HEADING + ROW.replace("(16.00)", "16.00"), STATEMENT], "no cash"),
        ([HEADING + ROW.replace("2.94", "-"), STATEMENT.replace("2.94", "-")], "not printed"),
        ([(HEADING + ROW).replace("million", "units"), STATEMENT], "unit"),
        (
            [HEADING + ROW, HEADING + ROW.replace("2.94", "3.94"), STATEMENT]
            + [STATEMENT.replace("2.94", "3.94")],
            "more than one way",
        ),
    ],
    ids=["no heading", "no statement", "one page of both", "a blank",
         "other years", "a year too few", "another sign", "a dash",
         "no unit", "two statements"],
)  # fmt: skip
def test_cash_that_is_not_proved_is_refused(texts: list[str], why: str) -> None:
    with pytest.raises(UntrustedCashFlow, match=why):
        read_cash_flow(texts, YEARS)
