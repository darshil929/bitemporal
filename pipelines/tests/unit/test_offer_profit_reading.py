"""A profit is kept where, over the shares printed beside it, it makes the earnings per share."""

from datetime import date

import pytest

from pipelines.offer_earnings_reading import YearEarnings
from pipelines.offer_parts_reading import PrintedValue
from pipelines.offer_profit_reading import UntrustedProfit, read_profit, read_shares

BEFORE = "Equity Shares outstanding prior to the Offer (as at the date of this Prospectus) "
NOTE = (
    "(Amount in ₹ Millions, unless otherwise stated) 50. Earnings Per Share (EPS) "
    "Profit attributable to equity holders 135.57 244.79 148.83 110.90 "
)
SHARES = "Weighted average number of shares 30,450,621 29,524,608 29,000,000 29,000,000 "
EARNED = "Basic earnings per share 4.45 8.29 5.13 3.82"


def years(*basic: str) -> tuple[YearEarnings, ...]:
    return tuple(
        YearEarnings(year_end=date(2026 - at, 3, 31), basic=each, diluted=each, page=1, quote="")
        for at, each in enumerate(basic)
    )


def outstanding(count: str = "30,450,621") -> PrintedValue:
    return read_shares([f"{BEFORE}{count} Equity Shares of face value of ₹10 each"])


@pytest.mark.parametrize(
    ("words", "count"),
    [
        (f"{BEFORE}189,000,000 Equity Shares of face value", "189,000,000"),
        (
            BEFORE.translate({ord("("): None, ord(")"): None}) + "2,084,731,257 Equity Shares",
            "2,084,731,257",
        ),
        ("Equity shares outstanding prior to the Issue 40,500,091 Equity Shares", "40,500,091"),
        (f"{BEFORE}8,40,00,070 Equity Shares", "8,40,00,070"),
    ],
)
def test_the_shares_before_the_offer_are_read(words: str, count: str) -> None:
    read = read_shares(["Another page", words])

    assert (read.field, read.value, read.unit, read.page) == (
        "shares_before_offer",
        count,
        "equity shares",
        2,
    )


@pytest.mark.parametrize(
    ("texts", "why"),
    [
        (["Equity Shares outstanding after the Offer 100,000 Equity Shares"], "not found"),
        ([f"{BEFORE}[●] Equity Shares"], "not found"),
        ([f"{BEFORE}000,000 Equity Shares"], "are none"),
        (
            [f"{BEFORE}100,000 Equity Shares", f"{BEFORE}200,000 Equity Shares"],
            "more than one way",
        ),
    ],
)
def test_shares_that_are_not_stated_once_are_refused(texts: list[str], why: str) -> None:
    with pytest.raises(UntrustedProfit, match=why):
        read_shares(texts)


def test_the_profit_of_each_year_is_read_with_its_unit_and_page() -> None:
    profit, *earlier = read_profit(
        [NOTE + SHARES + EARNED], years("8.29", "5.13", "3.82"), outstanding()
    )

    assert [(each.field, each.item, each.value) for each in earlier] == [
        ("earlier_profit", "2025-03-31", "148.83"),
        ("earlier_profit", "2024-03-31", "110.90"),
    ]
    assert (profit.field, profit.item, profit.value, profit.unit, profit.page) == (
        "profit",
        "2026-03-31",
        "244.79",
        "₹ million",
        1,
    )
    assert profit.quote.endswith("135.57 244.79 148.83 110.90")


def test_the_profit_of_all_holders_is_not_taken_for_that_of_the_shareholders() -> None:
    """Two rupees in a hundred apart, the part of other holders among it."""
    whole = "Profit for the year 141.56 250.78 150.02 110.90 "

    profit, *_ = read_profit(
        [NOTE + whole + SHARES + EARNED], years("8.29", "5.13", "3.82"), outstanding()
    )
    assert profit.value == "244.79"


def test_comprehensive_income_is_no_profit() -> None:
    """Within what the earnings per share are rounded by."""
    words = NOTE.replace("Profit attributable to equity holders", "Total comprehensive income")

    with pytest.raises(UntrustedProfit, match="no profit over its shares"):
        read_profit([words + SHARES + EARNED], years("8.29", "5.13", "3.82"), outstanding())


def test_the_shares_can_stand_on_the_next_page() -> None:
    profit, *_ = read_profit([NOTE + EARNED, SHARES], years("8.29", "5.13", "3.82"), outstanding())

    assert (profit.value, profit.page) == ("244.79", 1)


def test_figures_are_read_where_their_labels_stand_apart() -> None:
    words = (
        "(Rs. in Million) Earning per share (22.70) 702.77 483.33 354.67 "
        "89,675,000 89,675,000 88,780,155 78,642,687 -0.25 7.84 5.44 4.51 Profit after taxation"
    )

    profit, *_ = read_profit([words], years("7.84", "5.44", "4.51"), outstanding("89,675,000"))
    assert profit.value == "702.77"


def test_shares_are_counted_in_the_unit_of_the_profit() -> None:
    """Both in lakhs, which the shares before the offer tell from shares counted one by one."""
    words = (
        "(All amounts in ₹ Lakhs) Earnings per share 1,376.45 3,235.11 4,276.11 1,447.87 "
        "Weighted average number of shares 840.00 840.00 840.00 840.00 1.64 3.85 5.09 1.72"
    )
    earned = years("3.85", "5.09", "1.72")

    profit, *_ = read_profit([words], earned, outstanding("8,40,00,070"))
    assert (profit.value, profit.unit) == ("3,235.11", "₹ lakh")
    for far_apart in ("84,00,007", "84,00,00,700"):
        with pytest.raises(UntrustedProfit):
            read_profit([words], earned, outstanding(far_apart))


def test_a_loss_is_read_as_it_is_printed() -> None:
    words = (
        "All amounts are in INR millions. Earnings per share ( 1,262.08) ( 1,038.29) ( 1,990.80) "
        "40,90,58,390 39,62,17,004 39,28,15,214 (3.09) (2.62) (5.07)"
    )

    profit, *_ = read_profit(
        [words], years("(3.09)", "(2.62)", "(5.07)"), outstanding("515,251,381")
    )
    assert profit.value == "(1,262.08)"


@pytest.mark.parametrize(
    "words",
    [
        NOTE.replace("148.83", "149.83") + SHARES + EARNED,
        NOTE.replace("244.79", "(244.79)") + SHARES + EARNED,
        NOTE + SHARES.replace("29,524,608", "2,952,460") + EARNED,
        NOTE + EARNED,
        NOTE.replace("(Amount in ₹ Millions, unless otherwise stated)", "") + SHARES + EARNED,
        NOTE + "Rs. in lakhs " + SHARES + EARNED,
    ],
    ids=["one year apart", "a loss", "shares far apart", "no shares", "no unit", "two units"],
)
def test_a_profit_that_does_not_make_the_earnings_is_refused(words: str) -> None:
    with pytest.raises(UntrustedProfit, match="no profit over its shares"):
        read_profit([words], years("8.29", "5.13", "3.82"), outstanding())


def test_two_profits_that_make_the_same_earnings_are_refused() -> None:
    words = NOTE + "Profit for the year 135.57 244.80 148.83 110.90 " + SHARES + EARNED

    with pytest.raises(UntrustedProfit, match="more than one profit"):
        read_profit([words], years("8.29", "5.13", "3.82"), outstanding())


def test_two_rows_that_share_the_latest_year_alone_give_that_year() -> None:
    words = NOTE + "Profit for the year 135.57 244.79 148.84 110.90 " + SHARES + EARNED

    read = read_profit([words], years("8.29", "5.13", "3.82"), outstanding())
    assert [(each.field, each.value) for each in read] == [("profit", "244.79")]


def test_a_unit_that_is_not_read_is_none_of_the_others() -> None:
    words = NOTE.replace("₹ Millions", "₹ thousands") + SHARES + EARNED

    for also in ("", " (₹ in million)"):
        with pytest.raises(UntrustedProfit, match="no profit over its shares"):
            read_profit([words + also], years("8.29", "5.13", "3.82"), outstanding())
