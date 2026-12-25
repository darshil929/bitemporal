"""The table of an offer as prospectuses print it on their first page."""

from fixtures.pdf import Table, pdf, prose, ruled

WIDTHS = (70, 110, 110, 110, 130)
TITLE = ("DETAILS OF THE OFFER TO THE PUBLIC", None, None, None, None)
HEADINGS = ("TYPE", "FRESH ISSUE SIZE", "OFFER FOR SALE SIZE", "TOTAL OFFER", "ELIGIBILITY")
BOTH = "Fresh Issue and\nOffer for Sale"
IDENTITY = "Corporate Identity Number: U32112GJ2021PLC122609"


def stated(shares: str = "[-]", money: str = "[-]", unit: str = "million") -> str:
    return (
        f"{shares} Equity Shares\nof face value of Rs. 5\neach aggregating to\nRs. {money} {unit}"
    )


def offer(
    fresh: str,
    sale: str,
    total: str,
    kind: str = BOTH,
    headings: tuple[tuple[str | None, ...], ...] = (HEADINGS,),
    below: Table = (),
) -> bytes:
    rows: Table = (TITLE, *headings, (kind, fresh, sale, total, "Regulation 6(1)"), *below)
    return pdf(prose(IDENTITY) + ruled(rows, WIDTHS))
