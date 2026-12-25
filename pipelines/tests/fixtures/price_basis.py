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


def price_basis(peers: Table = PEERS) -> bytes:
    """A page of both tables, the first without a box around it."""
    earnings = b"".join(
        text(words, left, 400 - 12 * at)
        for at, row in enumerate(EARNINGS)
        for left, words in zip((36, 250, 350, 450), row, strict=True)
    )
    return prose() + ruled(peers, PEER_WIDTHS) + earnings
