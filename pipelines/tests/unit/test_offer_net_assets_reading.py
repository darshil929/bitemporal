"""A lender and an insurer are told by what they measure, and their net assets are read."""

from datetime import date

import pytest

from pipelines.offer_net_assets_reading import (
    UntrustedNetAssets,
    read_business,
    read_net_assets,
)

YEAR = date(2026, 3, 31)
TABLE = (
    "Net Asset Value (“NAV”) per Equity Share NAV per Equity Share Amount (in ₹) "
    "As at September 30, 2026 67.76 As at March 31, 2026 58.82 After completion of the Offer [●]"
)
AGAIN = "Net Asset Value per Equity Share (₹) 67.76 52.52 58.82 50.27 40.65"


@pytest.mark.parametrize(
    ("words", "business"),
    [
        ("Our GNPA was 1.12%", "lender"),
        ("Net Interest Margin", "lender"),
        ("our CRAR is above that required", "lender"),
        ("the solvency ratio of our Company", "insurer"),
        ("Gross Written Premium", "insurer"),
    ],
)
def test_a_business_is_told_by_its_measures(words: str, business: str) -> None:
    read = read_business(["Cover", words, words])

    assert read is not None
    assert (read.field, read.value, read.page) == ("business", business, 2)


def test_a_company_that_names_its_lenders_measure_is_no_lender() -> None:
    assert read_business(["Our bank reported its gross NPA", *["Revenue"] * 19]) is None


def test_the_net_assets_at_the_end_of_the_year_are_read() -> None:
    read = read_net_assets([TABLE, AGAIN], YEAR)

    assert (read.field, read.item, read.value, read.unit, read.page) == (
        "net_asset_value",
        "2026-03-31",
        "58.82",
        "₹",
        1,
    )


def test_the_measures_of_a_lender_stand_on_a_tenth_of_its_pages() -> None:
    assert read_business([*["Our GNPA was 1.12%"] * 2, *["Revenue"] * 18]) is not None


@pytest.mark.parametrize(
    "table",
    [
        TABLE.replace("58.82", "₹ 58.82"),
        TABLE.replace("September 30, 2026", "September 31, 2026"),
        f"{TABLE} Return on Net Worth As at March 31, 2026 15.63%",
    ],
    ids=["with its currency", "a day no month has", "another measure beneath"],
)
def test_the_net_assets_alone_are_read(table: str) -> None:
    again = f"{AGAIN} Return on Net Worth 15.63"

    assert read_net_assets([table, again], YEAR).value == "58.82"


@pytest.mark.parametrize(
    ("texts", "why"),
    [
        ([AGAIN], "not found"),
        ([TABLE.replace("March 31, 2026", "March 31, 2025"), AGAIN], "not found"),
        ([TABLE, TABLE.replace("58.82", "57.82"), AGAIN], "more than one way"),
        ([TABLE], "printed once"),
        ([TABLE, AGAIN.replace("58.82", "158.82")], "printed once"),
        ([TABLE, "Revenue 58.82"], "printed once"),
        ([TABLE, "NAV per share is shown. Return on Net Worth 58.82"], "printed once"),
        ([TABLE.replace("58.82", "58.827"), AGAIN], "not found"),
        ([TABLE.replace("58.82", "58.82%"), AGAIN], "not found"),
    ],
)
def test_net_assets_that_are_not_proved_are_refused(texts: list[str], why: str) -> None:
    with pytest.raises(UntrustedNetAssets, match=why):
        read_net_assets(texts, YEAR)
