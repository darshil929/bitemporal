"""Reading how an offer divides between the company and the holders who sell."""

import pytest

from fixtures.offer_table import BOTH, HEADINGS, IDENTITY, TITLE, WIDTHS, offer, stated
from fixtures.pdf import pdf, prose, ruled
from pipelines.offer_document_reading import OfferReading, read_offer


def printed(reading: OfferReading) -> dict[str, tuple[str, str | None]]:
    return {value.field: (value.value, value.unit) for value in reading.values}


def test_the_parts_of_an_offer_are_read_as_printed_with_their_page_and_words() -> None:
    reading = read_offer(
        offer(
            stated("17,161,410", "9,250.01"),
            stated("3,246,751", "1,750.01"),
            stated("20,408,161", "11,000.00"),
        )
    )

    assert (reading.fault, reading.registration) == (None, "U32112GJ2021PLC122609")
    assert printed(reading) == {
        "fresh_issue_shares": ("17,161,410", "equity shares"),
        "fresh_issue_amount": ("9,250.01", "₹ million"),
        "offer_for_sale_shares": ("3,246,751", "equity shares"),
        "offer_for_sale_amount": ("1,750.01", "₹ million"),
        "total_shares": ("20,408,161", "equity shares"),
        "total_amount": ("11,000.00", "₹ million"),
    }
    words = "17,161,410 Equity Shares of face value of Rs. 5 each aggregating to"
    assert (reading.values[0].page, reading.values[0].quote) == (1, f"{words} Rs. 9,250.01 million")


def test_a_figure_left_blank_until_the_price_is_set_is_absent() -> None:
    """Before bidding the fresh issue is often stated in money and the sale in shares."""
    reading = read_offer(offer(stated(money="4,250.00"), stated("71,225,656"), stated()))

    assert printed(reading) == {
        "fresh_issue_amount": ("4,250.00", "₹ million"),
        "offer_for_sale_shares": ("71,225,656", "equity shares"),
    }


@pytest.mark.parametrize(
    "headings",
    [
        (
            ("TYPE", "FRESH ISSUE", "SIZE OF THE OFFER FOR", "OFFER SIZE", "ELIGIBILITY AND"),
            ("", "SIZE", "SALE", "", "RESERVATION AMONG QIBs"),
        ),
        (
            ("TYPE", "FRESH", "SIZE OF THE OFFER", "TOTAL OFFER SIZE", "ELIGIBILITY"),
            ("", "ISSUE SIZE", "FOR SALE", "", "AMONG QIBs"),
        ),
    ],
)
def test_a_heading_split_over_rows_still_names_its_column(
    headings: tuple[tuple[str | None, ...], ...],
) -> None:
    """A line of a heading read alone can name another column, as "issue size" names the total."""
    cells = stated("21,200,000"), stated("5,200,000"), stated("26,400,000")
    reading = read_offer(offer(*cells, headings=headings))

    assert [value.value for value in reading.values] == ["21,200,000", "5,200,000", "26,400,000"]


def test_a_figure_is_matched_to_its_heading_by_its_place() -> None:
    """The cells of the figures start before their headings and are not as many."""
    figures = ("Offer for Sale", "Not Applicable", stated("16,191,500"), stated("16,191,500"))
    table = ruled((TITLE, HEADINGS, figures), (*WIDTHS[:3], 240))

    reading = read_offer(pdf(prose(IDENTITY) + table))

    assert [value.value for value in reading.values] == ["Not Applicable", *["16,191,500"] * 2]


def test_a_figure_that_only_touches_a_heading_is_not_taken_for_its_part() -> None:
    """The shares reserved reach a little under the heading of the sale, left blank."""
    rows = (TITLE, ("TYPE", "FRESH ISSUE", "OFFER FOR SALE", "RESERVATION", "TOTAL OFFER"))
    figures = ((BOTH, stated("21,200,000"), "", stated("300,000"), stated("21,500,000")),)
    page = ruled(rows, WIDTHS), ruled(figures, (70, 110, 90, 130, 130), below=rows)

    reading = read_offer(pdf(prose() + b"".join(page)))

    assert reading.fault == "the offer for sale states neither shares nor money: ''"


FRESH_ISSUE_OF = """Fresh issue of up to
9,000,000* Equity Shares
of face value Rs. 10/- each,
aggregating up to
Rs. [-] million"""
OFFER_OF = """Initial public offer of
up to 9,000,000 equity
shares of face value of
Rs. 2 each
(Equity Shares)
aggregating up to
Rs. [-] million (Offer)"""


@pytest.mark.parametrize(
    ("fresh", "total"),
    [
        (FRESH_ISSUE_OF, stated("9,000,000")),
        (stated("9,000,000"), OFFER_OF),
        ("9,000,000^ Equity Shares^", "9,000,000^ Equity Shares^"),
    ],
)
def test_the_sentence_of_an_offer_is_read_however_an_issuer_varies_it(
    fresh: str, total: str
) -> None:
    reading = read_offer(offer(fresh, "Not applicable", total, "Fresh Issue"))

    assert [value.value for value in reading.values] == ["9,000,000", "Not applicable", "9,000,000"]


@pytest.mark.parametrize("title", ["DETAILS OF THE ISSUE TO PUBLIC", "DETAILS OF THE PUBLIC OFFER"])
def test_the_table_is_known_by_its_title(title: str) -> None:
    figures = ("Fresh Issue", stated("9,000,000"), "Nil", stated("9,000,000"), "")
    table = ruled(((title, None, None, None, None), HEADINGS, figures), WIDTHS)

    assert len(read_offer(pdf(prose() + table)).values) == 3


def test_the_table_is_found_past_the_first_page_or_named_as_absent() -> None:
    figures = ("Fresh Issue", stated("9,000,000"), "Nil", stated("9,000,000"), "")
    table = ruled((TITLE, HEADINGS, figures), WIDTHS)

    found = read_offer(pdf(prose(IDENTITY), prose() + table))

    assert {value.page for value in found.values} == {2}
    assert read_offer(pdf(prose())).fault == "no table of the offer was found"
