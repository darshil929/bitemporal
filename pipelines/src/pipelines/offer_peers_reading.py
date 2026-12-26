"""The listed companies a prospectus compares its own to, with the earnings per share of each.

They stand in the section on the basis of the price, in a table whose columns differ by issuer, so
each cell is matched to its heading by its place. A peer is kept where its price over its earnings
makes the ratio printed beside them, which a figure read from another column does not.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from pdfplumber.page import Page
from pydantic import BaseModel

from pipelines.document_tables import Cell, Column, column_of, tables_of

HEADINGS = {
    "name": re.compile(r"^name of", re.IGNORECASE),
    "price": re.compile(r"\bclosin ?g\b|market price|\bCMP\b", re.IGNORECASE),
    "ratio": re.compile(r"\bP ?/ ?E|\bprice ?/ ?earnings", re.IGNORECASE),
    "basic": re.compile(r"\bbasic\b", re.IGNORECASE),
    "diluted": re.compile(r"\bdilut", re.IGNORECASE),
}
FIGURES = ("price", "ratio", "basic", "diluted")
# The row above the peers, below that of the company itself.
PEERS_BEGIN = re.compile(
    r"\W*(?:indian )?(?:listed|industry|peer)\s+(?:peers?|group)\W*", re.IGNORECASE
)

# Stated under the heading its peers would stand under, since other sentences of a prospectus say it
# of a group or of one line of business.
NONE_LISTED = re.compile(
    r"(?:industry (?:peer group )?p ?/ ?e(?: ratio)?|comparison (?:of [a-z ]{0,40})?with (?:listed )?"
    r"(?:industry )?peers|listed industry peers)\W(?:(?!name of).){0,300}?"
    r"((?:there (?:are|is) no|(?:we do|our company does) not have any) (?:comparable )?"
    r"listed (?:compan(?:y|ies)|peers?|players?)\b[^.]{0,30}\b(?:india|globally)\b[^.]{0,200})",
    re.IGNORECASE,
)
# Beside the statement, words that take some of it back.
QUALIFIED = re.compile(
    r"\b(?:exactly|directly|except|however|following|other than|although|but)\b", re.IGNORECASE
)
BESIDE_STATEMENT = 150
PEERS_NAMED = re.compile(r"\bname of (?:the )?(?:compan|peer|entit)", re.IGNORECASE)

MARKS = " ^*#@$\u2020\u2021"
FIGURE = re.compile(r"\(?-?[0-9][0-9,]*(?:\.[0-9]{1,2})?\)?")
# What the parts of a broken figure make, always with its two decimals.
BROKEN = re.compile(r"\(?-?[0-9][0-9,]*\.[0-9]{2}\)?")
NOT_STATED = re.compile(r"n\.? ?/?a\.?|nil|not applicable|[-\u2013\u2014]+", re.IGNORECASE)
# Half of the last decimal printed.
ROUNDED = Decimal("0.005")


class PrintedPeer(BaseModel, frozen=True):
    """A company as the table names it, with its figures as printed. One that made a loss has no
    ratio."""

    name: str
    price: str
    basic: str
    diluted: str
    ratio: str | None
    page: int
    quote: str


class UntrustedPeers(Exception):
    """Peers that can be read in more than one way."""


@dataclass
class PeersReading:
    """The peers read, and why each of the others was not. A company can state that it has none, on
    a page and in words of its own."""

    peers: list[PrintedPeer] = field(default_factory=list)
    refused: dict[str, str] = field(default_factory=dict)
    none_listed: tuple[int, str] | None = None


def holds_peers(words: str, *, goes_on: bool = False) -> bool:
    """Whether a page can hold the table, told from its text alone. One that goes on from the page
    before does not name the peers again."""
    return bool(
        HEADINGS["ratio"].search(words)
        and HEADINGS["basic"].search(words)
        and (goes_on or re.search(r"\bpeers?\b", words, re.IGNORECASE))
    )


def read_peers(pages: Sequence[Page], texts: Sequence[str]) -> PeersReading:
    """The peers of a document, whose table can run over several pages."""
    reading, begun, is_headed = PeersReading(), False, False
    for page, words in zip(pages, texts, strict=True):
        if not holds_peers(words, goes_on=begun):
            begun = False
            continue
        for rows in tables_of(page):
            columns, held = _headed(rows)
            if not {"ratio", "basic", "diluted"} <= _named(columns):
                continue
            is_headed = True
            at = next((at for at, row in enumerate(held) if _begins_peers(row)), None)
            # A table without that row goes on from the page before.
            if at is None and not begun:
                continue
            begun = True
            for row in held[0 if at is None else at + 1 :]:
                _read_row(row, columns, page.page_number, reading)
        page.close()
    if not is_headed:
        if any(holds_peers(words) and PEERS_NAMED.search(words) for words in texts):
            raise UntrustedPeers("the headings of the peers' table are not known")
        for number, words in enumerate(texts, 1):
            stated = NONE_LISTED.search(words)
            if stated and not QUALIFIED.search(
                words, stated.start(1), stated.end() + BESIDE_STATEMENT
            ):
                return PeersReading(none_listed=(number, stated[1].strip()))
    if not (reading.peers or reading.refused):
        raise UntrustedPeers(
            "the rows of the peers are not drawn as a table"
            if is_headed
            else "no table of listed peers was found"
        )
    first: dict[str, PrintedPeer] = {}
    for peer in reading.peers:
        held_before = first.setdefault(peer.name.lower(), peer)
        if (held_before.basic, held_before.diluted) != (peer.basic, peer.diluted):
            raise UntrustedPeers(f"a peer is stated in more than one way: {peer.name!r}")
    reading.peers = list(first.values())
    return reading


def _begins_peers(row: Sequence[Cell]) -> bool:
    return len(row) == 1 and PEERS_BEGIN.fullmatch(row[0][1]) is not None


def _headed(rows: Sequence[Sequence[Cell]]) -> tuple[list[Column], list[Sequence[Cell]]]:
    """The columns of a table, and the rows beneath their headings."""
    columns: list[Column] = []
    for at, row in enumerate(rows):
        if _begins_peers(row) or sum(_is_figure(text) for _, text in row) >= len(FIGURES):
            return columns, list(rows[at:])
        _add_headings(columns, [Column(left, right, text) for (left, _, right, _), text in row])
    return columns, []


def _add_headings(columns: list[Column], row: Sequence[Column]) -> None:
    """Join a line of the headings to the lines above it. One that stands over several, such as
    `EPS` over `Basic` and `Diluted`, is parted among them."""
    beneath: dict[Column | None, list[Column]] = {}
    for cell in row:
        beneath.setdefault(column_of(cell, columns), []).append(cell)
    for above, cells in beneath.items():
        if above is None:
            columns += cells
            continue
        at = columns.index(above)
        columns[at : at + 1] = [
            Column(
                cell.left if len(cells) > 1 else min(above.left, cell.left),
                cell.right if len(cells) > 1 else max(above.right, cell.right),
                f"{above.text} {cell.text}",
            )
            for cell in cells
        ]


def _names(column: Column | None) -> Iterator[str]:
    """What a heading names, two for one that holds both kinds of earnings."""
    return (name for name, fits in HEADINGS.items() if column and fits.search(column.text))


def _named(columns: Sequence[Column]) -> set[str]:
    named = [name for column in columns for name in _names(column)]
    return {name for name in named if named.count(name) == 1}


def _is_figure(text: str) -> bool:
    return FIGURE.fullmatch(text.strip(MARKS).rstrip(" %")) is not None


def _whole(text: str) -> str:
    """A figure without the break a narrow column puts in it, such as `212.5 8`."""
    joined = "".join(text.split()).strip(MARKS)
    return joined if BROKEN.fullmatch(joined) else text.strip(MARKS)


def _read_row(
    row: Sequence[Cell], columns: Sequence[Column], page: int, reading: PeersReading
) -> None:
    # A note beneath the table is one cell across it.
    if len(row) <= len(FIGURES):
        return
    held: dict[str, str] = {}
    fault = None
    for (left, _, right, _), text in row:
        for heading in _names(column_of(Column(left, right, text), columns)):
            if heading in held:
                fault = f"two cells stand under its {heading}"
            held[heading] = _whole(text) if heading in FIGURES else text.strip(MARKS)
    name = held.get("name") or f"on page {page} without a name"
    fault = fault or _fault(held)
    if fault is None and "name" not in held:
        fault = "its row names no company"
    if fault is not None:
        reading.refused[name] = fault
        return
    ratio = held["ratio"]
    reading.peers.append(
        PrintedPeer(
            name=name,
            price=held["price"],
            basic=held["basic"],
            diluted=held["diluted"],
            ratio=ratio if _is_figure(ratio) else None,
            page=page,
            quote=" ".join(text for _, text in row),
        )
    )


def _fault(held: dict[str, str]) -> str | None:
    """Why a peer is not kept, or none where its figures agree."""
    for name in ("price", "basic", "diluted"):
        if not _is_figure(held.get(name, "")):
            return f"its {name} is not printed: {held.get(name, '')!r}"
    price, basic, diluted = (number_of(held[name]) for name in ("price", "basic", "diluted"))
    ratio = held.get("ratio", "")
    if not _is_figure(ratio):
        # A loss has no ratio, which nothing but a loss explains.
        is_loss = NOT_STATED.fullmatch(ratio) and basic < 0 and diluted < 0
        return None if is_loss else f"its ratio is not printed: {ratio!r}"
    if not any(_makes(price, earnings, number_of(ratio)) for earnings in (basic, diluted)):
        return f"its price over its earnings does not make the ratio printed: {ratio}"
    return None


def _makes(price: Decimal, earnings: Decimal, ratio: Decimal) -> bool:
    """Whether the ratio is that of the two, each of which is rounded to two decimals."""
    if earnings <= ROUNDED:
        return False
    return (
        (price - ROUNDED) / (earnings + ROUNDED) - ROUNDED
        <= ratio
        <= (price + ROUNDED) / (earnings - ROUNDED) + ROUNDED
    )


def number_of(value: str) -> Decimal:
    number = Decimal(value.strip("()").replace(",", ""))
    return -number if value.startswith("(") else number
