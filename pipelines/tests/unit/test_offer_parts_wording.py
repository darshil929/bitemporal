"""The words issuers vary in the table of an offer, none of which adds a figure to a cell."""

import pytest

from fixtures.offer_table import HEADINGS, WIDTHS, offer, stated
from fixtures.pdf import pdf, prose, ruled
from pipelines.offer_document_reading import read_offer

FRESH, SALE, TOTAL = stated("9,000,000"), stated("900,000"), stated("9,900,000")
FACE = "of face value of\nRs. 5 each"


@pytest.mark.parametrize(
    "fresh",
    [
        f"{FRESH}\n(Fresh Issue)",
        "A fresh issue of up to\n9,000,000(1) Equity\nShares(2) of face value\nof Rs. 5 each",
        "9,000,000 Equity Shares\nhaving face value of\nRe. 1 aggregating up\nto Rs. [-] million(1).",
        "9,000,000 Equity Shares\nbearing a face value of\nRs. 5 each",
    ],
)
def test_the_shares_of_a_fresh_issue_are_read_in_other_words(fresh: str) -> None:
    reading = read_offer(offer(fresh, f"{SALE}\n(Offered Shares)", TOTAL))

    assert [value.value for value in reading.values] == ["9,000,000", "900,000", "9,900,000"]


@pytest.mark.parametrize(
    "opening",
    ["Initial public issue of", "Initial public offering of", "Public Issue of", "Offer of"],
)
def test_a_total_opens_with_the_name_of_the_whole_offer(opening: str) -> None:
    total = f"{opening}\n9,900,000 Equity Shares\n{FACE}"

    assert len(read_offer(offer(FRESH, SALE, total)).values) == 3
    assert read_offer(offer(total, SALE, stated())).values == ()


@pytest.mark.parametrize("last", ["TOTAL SIZE", "SIZE OF THE OFFER", "SIZE OF THE ISSUE"])
def test_the_headings_of_an_offer_are_known_in_other_words(last: str) -> None:
    headings = ("TYPE", "FRESH ISSUE", "OFS SIZE", last, "REMARKS")
    reading = read_offer(offer(FRESH, SALE, TOTAL, "Fresh Issue\nand OFS", (headings,)))

    assert (reading.fault, len(reading.values)) == (None, 3)


def test_the_title_of_the_holders_table_is_not_that_of_the_offer() -> None:
    """Both can leave out "the", and the holders' own table can stand first."""
    offered = ("Offer for Sale", "Nil", SALE, SALE, "")
    holders = (("DETAILS OF OFFER FOR SALE", None, None, None, None), HEADINGS, offered)
    whole = (("DETAILS OF OFFER TO THE PUBLIC", None, None, None, None), *holders[1:])

    assert read_offer(pdf(prose() + ruled(holders, WIDTHS))).values == ()
    assert len(read_offer(pdf(prose() + ruled(whole, WIDTHS))).values) == 3
