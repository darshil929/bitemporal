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
from pipelines.sources.bse.offer_documents import company_key

HEADINGS = {
    "name": re.compile(r"^(?:name of|compan(?:y|ies)\b|particulars\b)", re.IGNORECASE),
    "price": re.compile(r"\bclosin ?g\b|market price|\bCMP\b", re.IGNORECASE),
    "ratio": re.compile(r"\bP ?/ ?E|\bPE\b|\bprice ?/ ?earnings", re.IGNORECASE),
    "basic": re.compile(r"\bbasic\b", re.IGNORECASE),
    "diluted": re.compile(r"\bdilut", re.IGNORECASE),
}
FIGURES = ("price", "ratio", "basic", "diluted")
EARNINGS = re.compile(r"\bEPS\b|\bearnings? ?(?:/ ?\(?loss(?:es)?\)?)? ?per\b", re.IGNORECASE)
# Columns that can name a kind of earnings beside what they hold.
OTHERS = re.compile(
    r"\bNAV\b|net asset|net[\s-]*worth|\bRo\s?N\s?W\b|return on|\bP ?/ ?B|book value|revenue|\bPAT\b"
    r"|face value",
    re.IGNORECASE,
)
CURRENCY = re.compile(r"\b(?:USD|EUR|GBP|JPY)\b|US ?\$|\(\$\)|[€£¥]")
# The row above the peers, below that of the company itself.
PEERS_BEGIN = re.compile(
    r"\W*(?:(?:indian|domestic|listed|industry) )*peers?(?: group| companies)?\W*", re.IGNORECASE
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
FOOTNOTE = re.compile(r"(?:\s*\((?:[0-9]{0,2}|[a-z]|[ivx]{1,4})\)|[\s,]+)+$")
# A narrow column breaks a name inside a word, and few words of a name begin with a small letter.
BROKEN_WORD = re.compile(
    r"(?<=[a-z]) (?=(?!(?:of|and|the|for|in|by|de|on|to|at)\b)[a-z]+(?![\w.-]))"
)
OWN_ROW = re.compile(r"\W*(?:our|the|issuer) company\b.*|\W*(?:the )?issuer\W*", re.IGNORECASE)
# What the parts of a broken figure make, always with its two decimals.
BROKEN = re.compile(r"\(?-?[0-9][0-9,]*\.[0-9]{2}\)?")
NOT_STATED = re.compile(r"n\.? ?/?a\.?|nil|not applicable|[-\u2013\u2014]+", re.IGNORECASE)
# Half of the last decimal printed.
ROUNDED = Decimal("0.005")
# The ratio proves one kind of earnings, and the other is never this many times it.
FAR_APART = 2
# A note or a title spans at least this part of a table.
SPANNING = 0.9
# The boxes of a table that goes on over the next page stand within this distance of its headings.
ALIGNED = 8.0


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
    refused: list[tuple[str, str]] = field(default_factory=list)
    none_listed: tuple[int, str] | None = None


@dataclass
class Row:
    """A row beneath the headings: a peer, or why it is not one. One without any figure can be half
    of a row beside it."""

    name: str
    peer: PrintedPeer | None = None
    fault: str | None = None
    is_loose: bool = False


def holds_peers(words: str) -> bool:
    """Whether a page can hold the table, told from its text alone."""
    return bool(
        HEADINGS["ratio"].search(words)
        and HEADINGS["basic"].search(words)
        and re.search(r"\bpeers?\b", words, re.IGNORECASE)
    )


def read_peers(pages: Sequence[Page], texts: Sequence[str]) -> PeersReading:
    """The peers of a document, whose table can run over several pages."""
    read: list[Row] = []
    columns: list[Column] = []
    is_headed, goes_on = False, False
    for page, words in zip(pages, texts, strict=True):
        went_on, goes_on = goes_on, False
        if not (went_on or holds_peers(words)):
            continue
        for number, rows in enumerate(tables_of(page)):
            continues = went_on and number == 0
            held: Sequence[Sequence[Cell]]
            found, held = _headed(rows)
            if {"ratio", "basic", "diluted"} <= _named(found):
                _check_years(found)
                is_headed, columns = True, found
            elif continues and _is_aligned(rows, columns):
                held = rows
            else:
                continue
            at = next((at for at, row in enumerate(held) if _begins_peers(row)), None)
            if at is None and not continues:
                # The company alone can stand on one page, and its peers on the next.
                if read:
                    raise UntrustedPeers("a second table does not say where its peers begin")
                continue
            read += _rows(held[0 if at is None else at + 1 :], columns, page.page_number)
            goes_on = True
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
    if not read:
        raise UntrustedPeers(
            "the rows of the peers are not drawn as a table"
            if is_headed
            else "no table of listed peers was found"
        )
    _refuse_halves(read)
    return _reading(read)


def _refuse_halves(read: Sequence[Row]) -> None:
    """Refuse the rows on either side of one without figures, whose name can be the rest of theirs.
    A row is broken so at the end of a page."""
    for at, row in enumerate(read):
        if row.is_loose:
            for beside in (*read[max(0, at - 1) : at], *read[at + 1 : at + 2]):
                beside.fault = beside.fault or f"its row can go on in that of {row.name!r}"


def _reading(read: Sequence[Row]) -> PeersReading:
    reading = PeersReading()
    first: dict[str, PrintedPeer] = {}
    for row in read:
        if row.fault is not None or row.peer is None:
            reading.refused.append((row.name, row.fault or "it is not read"))
            continue
        before = first.setdefault(company_key(row.name), row.peer)
        if _figures(before) != _figures(row.peer):
            raise UntrustedPeers(f"a peer is stated in more than one way: {row.name!r}")
    reading.peers = list(first.values())
    return reading


def _figures(peer: PrintedPeer) -> tuple[str | None, ...]:
    return peer.price, peer.basic, peer.diluted, peer.ratio


def _is_aligned(rows: Sequence[Sequence[Cell]], columns: Sequence[Column]) -> bool:
    """Whether a table without headings has the columns of the one on the page before."""
    row = next((row for row in rows if len(row) > len(FIGURES)), None)
    if row is None:
        return False
    matched = [(box, column_of(Column(box[0], box[2], text), columns)) for box, text in row]
    return all(
        column is not None
        and abs(box[0] - column.left) <= ALIGNED
        and abs(box[2] - column.right) <= ALIGNED
        for box, column in matched
    )


def _begins_peers(row: Sequence[Cell]) -> bool:
    return len(row) == 1 and PEERS_BEGIN.fullmatch(row[0][1]) is not None


def _headed(rows: Sequence[Sequence[Cell]]) -> tuple[list[Column], list[Sequence[Cell]]]:
    """The columns of a table, and the rows beneath their headings."""
    columns: list[Column] = []
    for at, row in enumerate(rows):
        if _begins_peers(row) or sum("." in text and _is_figure(text) for _, text in row) > 1:
            return columns, list(rows[at:])
        # The rest of a name broken over two pages stands alone beneath headings that are whole.
        if len(row) == 1 and {"ratio", "basic", "diluted"} <= _named(columns):
            (left, _, right, _), text = row[0]
            if _names(column_of(Column(left, right, text), columns)) == ("name",):
                return columns, list(rows[at:])
        _add_headings(columns, [Column(left, right, text) for (left, _, right, _), text in row])
    return columns, []


def _check_years(columns: Sequence[Column]) -> None:
    """Refuse the two kinds of earnings of different years."""
    years = [
        set(re.findall(r"\b20[0-9]{2}\b", column.text))
        for column in columns
        if {"basic", "diluted"} & set(_names(column))
    ]
    if len({frozenset(each) for each in years if each}) > 1:
        raise UntrustedPeers("the two kinds of earnings are of different years")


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


def _names(column: Column | None) -> tuple[str, ...]:
    """What a heading names, two for one that holds both kinds of earnings."""
    if column is None or CURRENCY.search(column.text):
        return ()
    named = tuple(name for name, fits in HEADINGS.items() if fits.search(column.text))
    # A ratio can say which earnings it is based on, and a price of what share it is.
    for name in ("ratio", "price"):
        if name in named:
            return (name,)
    if OTHERS.search(column.text):
        return ()
    is_earnings = EARNINGS.search(column.text) is not None
    return tuple(name for name in named if is_earnings or name not in ("basic", "diluted"))


def _named(columns: Sequence[Column]) -> set[str]:
    named = [name for column in columns for name in _names(column)]
    return {name for name in named if named.count(name) == 1}


def _is_figure(text: str) -> bool:
    return FIGURE.fullmatch(text.strip(MARKS).rstrip(" %")) is not None


def _whole(text: str) -> str:
    """A figure without the break a narrow column puts in it, such as `212.5 8`."""
    joined = "".join(text.split()).strip(MARKS)
    return joined if BROKEN.fullmatch(joined) else text.strip(MARKS)


def _rows(rows: Sequence[Sequence[Cell]], columns: Sequence[Column], page: int) -> Iterator[Row]:
    """The rows of the peers, each a peer or with why it is not."""
    edges = [edge for row in rows for (left, _, right, _), _ in row for edge in (left, right)]
    other: str | None = None
    for row in rows:
        if not row:
            continue
        (left, _, right, _), text = row[0]
        if len(row) == 1 and re.search(r"\bpeers?\b", text, re.IGNORECASE):
            # Such as peers abroad, whose figures are in another currency.
            other = None if _begins_peers(row) else text
        elif len(row) > 1 or right - left < SPANNING * (max(edges) - min(edges)):
            read = _row(row, columns, page)
            if OWN_ROW.fullmatch(read.name):
                continue
            if other is not None:
                read.fault = f"it stands under {other!r}"
            yield read


def _row(row: Sequence[Cell], columns: Sequence[Column], page: int) -> Row:
    held: dict[str, str] = {}
    fault = None
    for (left, _, right, _), text in row:
        for heading in _names(column_of(Column(left, right, text), columns)):
            if heading in held:
                fault = f"two cells stand under its {heading}"
            held[heading] = _whole(text) if heading in FIGURES else _name(text)
    name = held.get("name") or f"a row on page {page}"
    if not any(heading in held for heading in FIGURES):
        return Row(name, fault="its row holds no figures", is_loose=True)
    fault = fault or _fault(held) or (None if held.get("name") else "it names no company")
    if fault is not None:
        return Row(name, fault=fault)
    ratio = held.get("ratio", "")
    peer = PrintedPeer(
        name=name,
        price=held["price"],
        basic=held["basic"],
        diluted=held["diluted"],
        ratio=ratio if _is_figure(ratio) else None,
        page=page,
        quote=" ".join(text for _, text in row),
    )
    return Row(name, peer)


def _name(text: str) -> str:
    """A company's name without its footnotes, and without the break a narrow column puts in it."""
    return BROKEN_WORD.sub("", FOOTNOTE.sub("", text.strip(MARKS)).strip(MARKS))


def _fault(held: dict[str, str]) -> str | None:
    """Why a peer is not kept, or none where its figures agree."""
    for name in ("price", "basic", "diluted"):
        if not _is_figure(held.get(name, "")):
            return f"its {name} is not printed: {held.get(name, '')!r}"
    price, basic, diluted = (number_of(held[name]) for name in ("price", "basic", "diluted"))
    ratio = held.get("ratio", "")
    if not _is_figure(ratio):
        # A loss has no ratio, which nothing but a loss explains.
        is_loss = (not ratio or NOT_STATED.fullmatch(ratio)) and basic < 0 and diluted < 0
        return None if is_loss else f"its ratio is not printed: {ratio!r}"
    proved = [each for each in (basic, diluted) if _makes(price, each, number_of(ratio))]
    if not proved:
        return f"its price over its earnings does not make the ratio printed: {ratio}"
    if any(
        each * FAR_APART < proved[0] or each > proved[0] * FAR_APART for each in (basic, diluted)
    ):
        return "its basic and its diluted earnings are too far apart"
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
