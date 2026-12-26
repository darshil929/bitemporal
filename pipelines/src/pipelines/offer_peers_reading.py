"""The listed companies a prospectus compares its own to, with the earnings per share of each.

They stand in the section on the basis of the price, in a table whose columns differ by issuer, so
each cell is matched to its heading by its place. A peer is kept where its price over its earnings
makes the ratio printed beside them, which a figure read from another column does not.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from pdfplumber.page import Page
from pydantic import BaseModel

from pipelines.document_tables import Cell, Column, column_of, tables_of
from pipelines.offer_earnings_reading import EARNINGS
from pipelines.sources.bse.offer_documents import company_key

HEADINGS = {
    "name": re.compile(r"^(?:name of|compan(?:y|ies)\b|particulars\b)", re.IGNORECASE),
    "price": re.compile(r"\bclosin ?g\b|market price|\bCMP\b", re.IGNORECASE),
    "ratio": re.compile(r"\bP ?/ ?E|\bPE\b|\bprice ?/ ?earnings", re.IGNORECASE),
    "book_ratio": re.compile(r"\bP ?/ ?B(?:V\b|\b)|\bprice (?:to|/) ?book\b", re.IGNORECASE),
    "net_assets": re.compile(r"\bNAV\b|\bnet asset", re.IGNORECASE),
    "basic": re.compile(r"\bbasic\b", re.IGNORECASE),
    "diluted": re.compile(r"\bdilut", re.IGNORECASE),
}
FIGURES = ("price", "ratio", "basic", "diluted")
# Printed beside the others for a company whose price is compared by its net assets.
BOOK = ("book_ratio", "net_assets")
# Columns that can name a kind of earnings beside what they hold.
OTHERS = re.compile(
    r"\bNAV\b|net asset|net[\s-]*worth|\bRo\s?N\s?W\b|return on|\bP ?/ ?B|book value|revenue|\bPAT\b"
    r"|face value",
    re.IGNORECASE,
)
CURRENCY = re.compile(r"\b(?:USD|EUR|GBP|JPY)\b|US ?\$|\(\$\)|[€£¥]")
# The row above the peers, below that of the company itself.
PEERS_BEGIN = re.compile(
    r"\W*(?:(?:indian|domestic|listed|industry) )*peers?(?: group| companies)?\W*(?:consolidated\W*)?",
    re.IGNORECASE,
)
# A row across the table that opens no other group: what the figures are, or a note.
NOTE = re.compile(
    r"\W*consolidated\W*$|"
    r"[\s^*#@$\u2020\u2021]|source|notes?\b|as certified|\(?(?:[0-9]{1,2}|[ivx]{1,4}|[a-z])[.)]",
    re.IGNORECASE,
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
# What stands around a figure of a cell. A dollar before one is its currency, and after it a mark.
AROUND = re.compile(
    r"[\s^*#@\u2020\u2021]*(?:(?:₹|rs\.?) ?)?(?P<figure>.*?)x?[\s^*#@$\u2020\u2021]*", re.IGNORECASE
)
FOOTNOTE = re.compile(r"(?:\s*\((?:[0-9]{0,2}|[a-z]|[ivx]{1,4})\)|[\s,]+)+$")
# A narrow column breaks a name inside a word. One that begins with a small letter is the rest of the
# word before where the document prints the two as one, and otherwise a word of its own.
BROKEN_WORD = re.compile(
    r"(?P<begun>[A-Za-z]*[a-z]) (?P<rest>(?!(?:of|and|the|for|in|by|de|on|to|at)\b)[a-z]+)(?![\w.-])"
)
OWN_ROW = re.compile(r"\W*(?:our|the|issuer) company\b.*|\W*(?:the )?issuer\W*", re.IGNORECASE)
# What the parts of a broken figure make, always with its two decimals.
BROKEN = re.compile(r"\(?-?[0-9][0-9,]*\.[0-9]{2}\)?")
NOT_STATED = re.compile(
    r"n\.? ?/?a\.?|n\.?m\.?|nil|negative|not (?:applicable|meaningful)|[-\u2013\u2014]+",
    re.IGNORECASE,
)
# The ratio proves one kind of earnings, and the other is never this many times it.
FAR_APART = 2
# A note or a title spans at least this part of a table.
SPANNING = 0.9
# The first characters of one that name it.
NAMED = 60
# The boxes of a table that goes on over the next page stand within this distance of its headings.
ALIGNED = 8.0


class PrintedPeer(BaseModel, frozen=True):
    """A company as the table names it, with its figures as printed. One that made a loss has no
    ratio, and a table can print no price."""

    name: str
    price: str | None
    basic: str
    diluted: str
    ratio: str | None
    net_assets: str | None = None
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
    table = PeersTable(
        frozenset(word for words in texts for word in re.findall(r"[A-Za-z]+", words))
    )
    for page, words in zip(pages, texts, strict=True):
        if table.goes_on(page.page_number) or holds_peers(words):
            for rows in tables_of(page):
                table.read(rows, page.page_number)
            page.close()
    if table.rows:
        _refuse_halves(table.rows)
        return _reading(table.rows)
    if table.is_headed:
        raise UntrustedPeers("the rows of the peers are not drawn as a table")
    if any(holds_peers(words) and PEERS_NAMED.search(words) for words in texts):
        raise UntrustedPeers("the headings of the peers' table are not known")
    for number, words in enumerate(texts, 1):
        stated = NONE_LISTED.search(words)
        if stated and not QUALIFIED.search(words, stated.start(1), stated.end() + BESIDE_STATEMENT):
            return PeersReading(none_listed=(number, stated[1].strip()))
    raise UntrustedPeers("no table of listed peers was found")


class PeersTable:
    """The table of the peers, as far as it is read. Every row beneath its headings, and every table
    that can hold the rest of it, is read or named."""

    def __init__(self, printed: frozenset[str]) -> None:
        self.rows: list[Row] = []
        # Every word of the document, which tells a broken one from two.
        self._printed = printed
        self.is_headed = False
        self._columns: list[Column] = []
        # Peers of another kind, such as those abroad, whose figures are in another currency.
        self._group: str | None = None
        self._page: int | None = None

    def goes_on(self, page: int) -> bool:
        """Whether a table of this page can hold the rest."""
        return self._page is not None and page - self._page <= 1

    def read(self, rows: Sequence[Sequence[Cell]], page: int) -> None:
        columns, held = _headed(rows)
        if _is_whole(columns):
            _check_years(columns)
            self.is_headed, self._columns = True, columns
            at = next((at for at, row in enumerate(held) if _begins_peers(row)), None)
            if at is None and not self.rows and self._begins_unpriced(held, page):
                # The company, whose shares have no price yet, stands above its peers.
                at = 0
            if at is not None:
                self._pass_over(held[:at], page)
                self._group, held = None, held[at + 1 :]
            elif self._page != page - 1:
                # The company alone can stand on one page, and its peers on the next.
                if self.rows:
                    raise UntrustedPeers("a second table does not say where its peers begin")
                return
        elif not self.goes_on(page):
            return
        elif _is_aligned(rows, self._columns):
            held = list(rows)
        elif rest := self._rest_of_name(rows):
            self.rows.append(Row(rest, fault="its row holds no figures", is_loose=True))
            return
        else:
            if _is_measured(rows):
                named = f"a table on page {page}"
                self.rows.append(Row(named, fault="it can hold more peers and is not read"))
            return
        self._take(held, page)
        self._page = page

    def _take(self, rows: Sequence[Sequence[Cell]], page: int) -> None:
        width = max(each.right for each in self._columns) - min(each.left for each in self._columns)
        for row in rows:
            if not row:
                continue
            (left, _, right, _), text = row[0]
            is_across = len(row) == 1 and right - left >= SPANNING * width
            if len(row) == 1 and _begins_peers(row):
                self._group = None
                continue
            if is_across and NOTE.match(text):
                continue
            if is_across or (len(row) == 1 and re.search(r"\bpeers?\b", text, re.IGNORECASE)):
                self._group = text[:NAMED]
                self.rows.append(Row(self._group, fault="it stands across the table"))
                continue
            read = self._row(row, page)
            if OWN_ROW.fullmatch(read.name):
                continue
            if self._group is not None:
                read.fault = f"it stands under {self._group!r}"
            self.rows.append(read)
            if read.is_loose:
                # A heading of others, or half of a row.
                self._group = read.name

    def _pass_over(self, rows: Sequence[Sequence[Cell]], page: int) -> None:
        """Pass over the company's own row, the one above the peers."""
        above = [self._row(row, page) for row in rows if _is_measured([row])]
        for row in above[1:]:
            if company_key(row.name) != company_key(above[0].name):
                self.rows.append(Row(row.name, fault="it stands above the peers"))

    def _begins_unpriced(self, rows: Sequence[Sequence[Cell]], page: int) -> bool:
        """Whether rows begin with a company without a price, and go on with others that have one."""
        faults = [self._row(row, page).fault or "" for row in rows if len(row) > 1]
        return len(faults) > 1 and faults[0].startswith("its price") and "" in faults[1:]

    def _rest_of_name(self, rows: Sequence[Sequence[Cell]]) -> str | None:
        """The name in a table of one row that holds no figure, where its cells stand in the columns
        of the peers."""
        held = [row for row in rows if row]
        if len(held) != 1 or HEADINGS["name"].search(held[0][0][1]):
            return None
        cells = held[0]
        if any(_is_decimal(text) for _, text in cells) or not _is_aligned_row(cells, self._columns):
            return None
        return next((cell[1] for cell in cells if _stands_in(cell, self._columns, "name")), None)

    def _row(self, row: Sequence[Cell], page: int) -> Row:
        held: dict[str, str] = {}
        fault = None
        for (left, _, right, _), text in row:
            for heading in _names(column_of(Column(left, right, text), self._columns)):
                if heading in held and heading not in BOOK:
                    fault = f"two cells stand under its {heading}"
                held[heading] = _whole(text) if heading != "name" else self._name(text)
        name = held.get("name") or f"a row on page {page}"
        if not any(heading in held for heading in FIGURES):
            across = " ".join(text for _, text in row)
            return Row(
                (held.get("name") or across)[:NAMED],
                fault="its row holds no figures",
                is_loose=True,
            )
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
            net_assets=_net_assets(held),
            page=page,
            quote=" ".join(text for _, text in row),
        )
        return Row(name, peer)

    def _name(self, text: str) -> str:
        """A company's name without its footnotes, and without the break a narrow column puts in
        it."""
        name = FOOTNOTE.sub("", text.strip(MARKS)).strip(MARKS)
        return BROKEN_WORD.sub(
            lambda broken: (
                broken["begun"] + broken["rest"]
                if broken["begun"] + broken["rest"] in self._printed
                else broken[0]
            ),
            name,
        )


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
    """Whether a table without headings has the columns of the one before it."""
    row = next((row for row in rows if len(row) >= len(FIGURES)), ())
    return bool(row) and _is_aligned_row(row, columns)


def _is_aligned_row(row: Sequence[Cell], columns: Sequence[Column]) -> bool:
    return all(_stands_in(cell, columns) for cell in row)


def _stands_in(cell: Cell, columns: Sequence[Column], name: str | None = None) -> bool:
    """Whether the edges of a cell are those of a column, or of the one that has a name."""
    (left, _, right, _), text = cell
    column = column_of(Column(left, right, text), columns)
    return (
        column is not None
        and abs(left - column.left) <= ALIGNED
        and abs(right - column.right) <= ALIGNED
        and (name is None or name in _names(column))
    )


def _is_measured(rows: Sequence[Sequence[Cell]]) -> bool:
    """Whether a table begins with a row of figures, and so without headings of its own."""
    return bool(rows) and len(rows[0]) > 1 and any(_is_decimal(text) for _, text in rows[0])


def _begins_peers(row: Sequence[Cell]) -> bool:
    return len(row) == 1 and PEERS_BEGIN.fullmatch(row[0][1]) is not None


def _headed(rows: Sequence[Sequence[Cell]]) -> tuple[list[Column], list[Sequence[Cell]]]:
    """The columns of a table, and the rows beneath their headings. Those end with the first row of
    figures, or with the first that names a company once every heading is whole."""
    columns: list[Column] = []
    for at, row in enumerate(rows):
        cells = [Column(left, right, text) for (left, _, right, _), text in row]
        if (
            _begins_peers(row)
            or sum(_is_decimal(text) for _, text in row) > 1
            or (
                _is_whole(columns)
                and any("name" in _names(column_of(cell, columns)) for cell in cells)
            )
        ):
            return columns, list(rows[at:])
        _add_headings(columns, cells)
    return columns, []


def _is_whole(columns: Sequence[Column]) -> bool:
    return {"ratio", "basic", "diluted"} <= _named(columns)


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
    for name in ("ratio", "price", *BOOK):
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
    return FIGURE.fullmatch(text) is not None


def _is_decimal(text: str) -> bool:
    """Whether a cell holds a figure with decimals, a percentage among them."""
    return "." in text and _is_figure(_whole(text).rstrip(" %"))


def _whole(text: str) -> str:
    """A figure without what stands around it, and without the break a narrow column puts in it, such
    as `212.5 8`."""
    around = AROUND.fullmatch(text)
    figure = around["figure"] if around else text
    joined = "".join(figure.split())
    return joined if BROKEN.fullmatch(joined) else figure


def _fault(held: dict[str, str]) -> str | None:
    """Why a peer is not kept, or none where its figures agree."""
    for name in ("price", "basic", "diluted"):
        if not _is_figure(held.get(name, "")):
            return f"its {name} is not printed: {held.get(name, '')!r}"
    basic, diluted, ratio = held["basic"], held["diluted"], held.get("ratio", "")
    if not _is_figure(ratio):
        # A loss has no ratio, which nothing but a loss explains.
        is_unstated = not ratio or NOT_STATED.fullmatch(ratio) is not None
        is_loss = number_of(basic) < 0 and number_of(diluted) < 0
        return None if is_unstated and is_loss else f"its ratio is not printed: {ratio!r}"
    proved = [each for each in (basic, diluted) if makes_ratio(held["price"], each, ratio)]
    if not proved:
        return f"its price over its earnings does not make the ratio printed: {ratio}"
    times = [number_of(each) / number_of(proved[0]) for each in (basic, diluted)]
    if any(each * FAR_APART < 1 or each > FAR_APART for each in times):
        return "its basic and its diluted earnings are too far apart"
    return None


def _net_assets(held: dict[str, str]) -> str | None:
    """The net assets of a share where the price over them makes the ratio printed beside them."""
    ratio, value = (held.get(name, "") for name in BOOK)
    if not _is_figure(ratio) or not _is_figure(value):
        return None
    return value if makes_ratio(held["price"], value, ratio) else None


def makes_ratio(price: str, earnings: str, ratio: str) -> bool:
    """Whether the ratio is that of the two, each of which is rounded to its last decimal. A loss
    makes one below zero."""
    (cost, up), (earned, by), (stated, about) = map(_rounded, (price, earnings, ratio))
    if (earned < 0) != (stated < 0) or abs(earned) <= by:
        return False
    least, most = (cost - up) / (abs(earned) + by), (cost + up) / (abs(earned) - by)
    return least - about <= abs(stated) <= most + about


def _rounded(value: str) -> tuple[Decimal, Decimal]:
    """A figure, and half of its last decimal."""
    _, _, decimals = value.strip("()").partition(".")
    return number_of(value), Decimal(5).scaleb(-len(decimals) - 1)


def number_or_none(value: str) -> Decimal | None:
    return number_of(value) if _is_figure(value) else None


def number_of(value: str) -> Decimal:
    number = Decimal(value.strip("()").replace(",", ""))
    return -number if value.startswith("(") else number
