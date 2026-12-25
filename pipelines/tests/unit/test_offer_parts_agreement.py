"""A table that can be read in two ways, or that contradicts itself, gives no figure at all."""

import pytest

from fixtures.offer_table import BOTH, HEADINGS, offer, stated
from pipelines.offer_document_reading import read_offer

FRESH, SALE, TOTAL = stated("9,000,000"), stated("900,000"), stated("9,900,000")
MONEY = stated(money="4,250.00")
NOT_THE_KIND = "not those of the kind of offer named"
WHOLE_OFFER = ("TYPE", "FRESH ISSUE", "OFFER FOR SALE", "TOTAL (FRESH ISSUE AND SALE)", "")
SPANNING = ("TYPE", "FRESH ISSUE", "OFFER FOR SALE", None, "ELIGIBILITY")
UNKNOWN = (*HEADINGS[:3], "AGGREGATE SIZE", "ELIGIBILITY")
BY_PART = (
    ("Offer for Sale", "Nil", "900,000", "9,900,000", "For details of reservation see page 4"),
)
# A row of its own for the sale, whose other cells are left blank.
ALONE = (("", "", SALE, "", ""),)


@pytest.mark.parametrize(
    ("document", "fault"),
    [
        (offer(FRESH, SALE, stated("9,900,001")), "do not make its total in shares"),
        (offer(FRESH, SALE, stated("9,899,999")), "do not make its total in shares"),
        (offer("Nil", SALE, TOTAL, "Offer for Sale"), "do not make its total in shares"),
        (
            offer(MONEY, stated(money="1,750.00"), stated(money="6,000.03")),
            "do not make its total in money",
        ),
        (offer(MONEY, SALE, stated(money="425.00")), "do not make its total in money"),
        (offer(MONEY, SALE, MONEY), "do not make its total in money"),
        (offer(MONEY, stated(money="92.50", unit="crore"), stated()), "more than one unit"),
        (offer(FRESH, "Nil", TOTAL, BOTH), NOT_THE_KIND),
        (offer("Nil", SALE, SALE, "Fresh Issue"), NOT_THE_KIND),
        (offer(FRESH, SALE, TOTAL, ""), NOT_THE_KIND),
        (offer("Not Applicable", "Nil", "Nil", ""), NOT_THE_KIND),
        (offer("", SALE, TOTAL), "the fresh issue states neither shares nor money"),
        (offer(FRESH, SALE, ""), "no total stands under its heading"),
        (offer(FRESH, SALE, "Not Applicable"), "no total stands under its heading"),
        (offer("Nil", SALE, SALE, "Offer for Sale", (WHOLE_OFFER,)), "one heading names two parts"),
        (offer(FRESH, "Nil", FRESH, "Fresh Issue", (SPANNING,)), "two cells stand under"),
        (offer(FRESH, SALE, TOTAL, headings=(UNKNOWN,)), "a figure stands under no known heading"),
        (offer(FRESH, "Nil", FRESH, "Fresh Issue", below=BY_PART), "in more than one row"),
        (offer(FRESH, "Nil", FRESH, "Fresh Issue", below=ALONE), "in more than one row"),
        (offer(FRESH, SALE, stated(), "Fresh Issue and 1\nOffer for Sale"), NOT_THE_KIND),
        (offer(f"Offer for Sale of\n{SALE}", SALE, stated()), "is not stated as an offer is"),
        (offer(FRESH, f"Fresh Issue of\n{FRESH}", stated()), "is not stated as an offer is"),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_a_table_that_contradicts_itself_is_refused(document: bytes, fault: str) -> None:
    reading = read_offer(document)

    assert reading.values == ()
    assert fault in str(reading.fault)


KEPT = "\n(with 100,000 Equity Shares\nkept for employees)"
PLACED = "\n(with Rs. 300.00 million\nplaced before)"


@pytest.mark.parametrize(
    "cell",
    [
        stated() + KEPT,
        stated("9,000,000") + PLACED,
        "9,000,000 fully paid Equity Shares" + KEPT,
        "\u2022 Equity Shares" + KEPT,
        stated(money="\u2022") + PLACED,
        "Up to 9,000,000 shares" + KEPT,
        stated("9, 000,000"),
        stated("9 ,000,000", "4,250.00"),
        stated("1 9,000,000"),
        stated("9000000"),
        stated("9,00,00"),
        stated(money="4 ,250.00"),
        stated(money="4,250.001"),
        stated(money="501"),
    ],
)
def test_a_cell_of_other_words_than_an_offers_is_refused(cell: str) -> None:
    """Another figure stands beside the offer's own, a digit splits from its number, or a footnote
    joins it."""
    reading = read_offer(offer(cell, SALE, stated()))

    assert reading.values == ()
    assert "the fresh issue is not stated as an offer is" in str(reading.fault)


@pytest.mark.parametrize("blank", ["[-]", "[ - ]", "[]"])
def test_a_blank_is_no_number(blank: str) -> None:
    reading = read_offer(offer(stated(blank, "425.00", "crore"), "N/A", stated(), "Fresh Issue"))

    assert [(value.field, value.value) for value in reading.values] == [
        ("fresh_issue_amount", "425.00"),
        ("offer_for_sale_shares", "N/A"),
    ]


@pytest.mark.parametrize(
    "note",
    [
        ("DETAILS OF THE OFFER FOR SALE", None, None, None, None),
        ("RISKS IN RELATION TO THE FIRST ISSUE", None, None, None, None),
    ],
)
def test_the_table_below_is_not_a_second_row_of_the_offer(note: tuple[str | None, ...]) -> None:
    """It follows under a title of its own, after the notes to this one."""
    placed = ("*A placement of up to Rs. 300.00 million may precede it", None, None, None, None)
    holder = ("A holder", "Promoter", "900,000 Equity Shares", "", "")

    assert read_offer(offer(FRESH, SALE, TOTAL, below=(placed, note, holder))).fault is None


def test_an_offer_with_no_column_for_its_total_is_read() -> None:
    headings = (*HEADINGS[:3], "RESERVATION", "ELIGIBILITY")

    reading = read_offer(offer(FRESH, "Not applicable", "", "Fresh Issue", (headings,)))

    assert (reading.fault, len(reading.values)) == (None, 2)
