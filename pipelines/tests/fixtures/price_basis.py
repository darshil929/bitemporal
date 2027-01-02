"""What a prospectus bases its price on: its earnings per share, and those of its listed peers."""

from fixtures.pdf import Table, prose, ruled, text

PEER_WIDTHS = (150, 70, 60, 70, 80)
PEERS: Table = (
    ("Name of the company", "Closing price", "P/E ratio", "Basic EPS", "Diluted EPS"),
    ("Our Company", "NA", "NA", "7.84", "7.84"),
    ("Listed peers", None, None, None, None),
    ("Nelco Limited", "717.50", "494.83", "1.45", "1.45"),
    ("Allied Digital Services Ltd", "102.56", "16.41", "6.30", "6.25"),
)
EARNINGS = (
    ("Financial Year ended", "Basic EPS", "Diluted EPS", "Weight"),
    ("March 31, 2026", "7.84", "7.84", "3"),
    ("March 31, 2025", "5.44", "5.44", "2"),
    ("March 31, 2024", "4.51", "4.51", "1"),
    ("Weighted Average", "6.49", "6.49", "-"),
)

SHARES = "Equity Shares outstanding prior to the Offer 89,675,000 Equity Shares of Rs. 2 each"
NOTE = (
    "Earnings per share (Rs. in million)",
    "Profit after taxation 702.77 483.33 354.67",
    "Number of shares 89,675,000 88,780,155 78,642,687",
)

YEARS = "(Rs. in million) Particulars Period ended June 30, 2026 Fiscal 2026 2025 2024"
CASH = "Net cash used in operating activities 1.65 (75.64) (802.17) (377.35)"
CASH_FLOW = (
    "Income tax paid",
    CASH,
    "Net cash used in investing activities",
    "Net cash from financing activities",
)


def price_basis(peers: Table = PEERS) -> bytes:
    """A page of both tables, the first without a box around it, and of what the earnings are of."""
    earnings = b"".join(
        text(words, left, 400 - 12 * at)
        for at, row in enumerate(EARNINGS)
        for left, words in zip((36, 250, 350, 450), row, strict=True)
    )
    note = b"".join(
        text(line, 36, 300 - 12 * at) for at, line in enumerate((SHARES, *NOTE, YEARS, CASH))
    )
    return prose() + ruled(peers, PEER_WIDTHS) + earnings + note


def cash_flow_statement() -> bytes:
    """A page of the statement that holds the cash printed beneath its years."""
    return prose(*CASH_FLOW)
