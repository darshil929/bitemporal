"""The listed peers of a comparison whose table is not drawn, read from the rows of its words.

Each row is a name and the same count of cells. The row of the company itself stands first, and its
earnings, known from another page, prove which cells hold those of its peers. Where a price is
printed, the ratio beside it proves the same cells again. One row's own ratio can be a little apart,
as where it is worked out on other earnings, once two others are exact. A comparison printed twice, alone and with the
subsidiaries, is read where the company's own earnings are the ones known.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal

from pdfplumber.page import Page

from pipelines.offer_earnings_reading import DATED, YearEarnings, number_of
from pipelines.offer_peers_reading import (
    CURRENCY,
    HEADINGS,
    PeersReading,
    PrintedPeer,
    UntrustedPeers,
    makes_ratio,
    number_or_none,
    read_peers,
)
from pipelines.sources.bse.offer_documents import company_key

MARKS = r"[\s*^#@$\u2020\u2021]*"
CELL = (
    r"(?:\(?-?[0-9][0-9,]*(?:\.[0-9]+)?\)?%?|N\.? ?/?A\b\.?|N\.?M\.?|\[[^\]]{0,3}\]|[-\u2013\u2014]"
    r"|(?i:nil|negative|not (?:applicable|meaningful))\b)"
    r"[*^#@$\u2020\u2021]*"
)
CELLS = rf"{CELL}(?: {CELL}){{3,}}"
# One company alone: the words of a heading, and a company whose cells are not read, are no part of
# the name after them.
NAME = r"[A-Z](?:(?!\b(?i:limited|ltd|peers?)\b)[^0-9\[\]%:;]){2,80}?\b(?i:limited|ltd)\b\.?"
BEGIN = (
    r"(?:(?:indian|domestic|listed|industry) )*(?:peers?(?: group| companies)?|industry peers)"
    rf"{MARKS}:?{MARKS}"
)
# The company's own row and the words that open its peers.
OWN = re.compile(rf"(?<!\S)(?P<cells>{CELLS}) (?i:{BEGIN})(?=[A-Z])")
PEER = re.compile(rf"{MARKS}(?P<name>{NAME}){MARKS}(?P<cells>{CELLS})(?= |$)")
HEADINGS_BEGIN = re.compile(r"\bname of (?:the )?compan(?:y|ies)\b", re.IGNORECASE)
PRICE = re.compile(r"\bprice\b(?! ?(?:/|to) ?earning)", re.IGNORECASE)
# Two cells side by side, where another row would stand. A date is written so too.
BESIDE = re.compile(rf"(?<!\S){CELL} {CELL}(?!\S)")
# The characters above the company's row that hold the headings, those below the last peer that would
# hold another one, and those of the next page that would, beneath the headings printed again.
ABOVE, BELOW, NEXT = 450, 300, 600
# A ratio can be printed on other earnings than those beside it, a little apart from them.
NEAR = Decimal("0.05")


@dataclass(frozen=True)
class Places:
    """Which cell of a row holds each figure. A comparison can print no price."""

    basic: int
    diluted: int
    ratio: int
    price: int | None


def read_named_peers(
    pages: Sequence[Page], texts: Sequence[str], latest: YearEarnings | None
) -> PeersReading:
    """The peers of a document from its table as drawn, or from the rows of its words where that is
    not read whole. Those have to hold every peer of the table, read or refused."""
    drawn, refusal = None, None
    try:
        drawn = read_peers(pages, texts)
    except UntrustedPeers as error:
        refusal = error
    if latest is not None and (drawn is None or drawn.refused):
        try:
            rows = read_peer_rows(texts, latest)
        except UntrustedPeers:
            rows = None
        if rows is not None and (drawn is None or _holds(rows.peers, drawn)):
            return rows
    if drawn is None:
        raise refusal or UntrustedPeers("the peers were not read")
    return drawn


def _holds(rows: Sequence[PrintedPeer], drawn: PeersReading) -> bool:
    """Whether every peer of the table stands among the rows, with the same earnings where they were
    read."""
    held = {company_key(peer.name): (peer.basic, peer.diluted) for peer in rows}
    return all(
        held.get(company_key(peer.name)) == (peer.basic, peer.diluted) for peer in drawn.peers
    ) and all(company_key(name) in held for name, _ in drawn.refused)


def read_peer_rows(texts: Sequence[str], latest: YearEarnings) -> PeersReading:
    """The peers of the one comparison that states the company's own earnings of its latest year."""
    found = [
        _peers(words, own, page, latest, "".join(texts[page : page + 1]))
        for page, words in enumerate(texts, 1)
        for own in OWN.finditer(words)
        if _earnings_at(_cells(own["cells"]), latest)
    ]
    if len(found) != 1:
        raise UntrustedPeers(f"{len(found)} comparisons state the company's own earnings in a row")
    return PeersReading(peers=found[0])


def _peers(
    words: str, own: re.Match[str], page: int, latest: YearEarnings, following: str
) -> list[PrintedPeer]:
    above = words[max(0, own.start() - ABOVE) : own.start()]
    headings = [begun.start() for begun in HEADINGS_BEGIN.finditer(above)]
    if not headings:
        raise UntrustedPeers("the headings above the company's own row are not known")
    cells = _cells(own["cells"])
    rows = list(_rows(words, own.end(), len(cells)))
    if not rows:
        raise UntrustedPeers("no row of a peer holds the cells of the company's own")
    # A row that is not read would leave the comparison short of a company.
    beneath = DATED.sub("", words[rows[-1].end() :][:BELOW])
    if BESIDE.search(beneath) or any(
        len(_cells(run[0])) >= len(cells) for run in re.finditer(CELLS, following[:NEXT])
    ):
        raise UntrustedPeers("a row beneath the peers read is not one of theirs")
    above = above[headings[-1] :]
    places = _places(above, cells, [_cells(row["cells"]) for row in rows], latest)
    return [_peer(row, places, page) for row in rows]


def _rows(words: str, begins: int, count: int) -> Iterator[re.Match[str]]:
    """The rows that follow each other, each of the same count of cells."""
    while (row := PEER.match(words, begins)) and len(_cells(row["cells"])) == count:
        yield row
        begins = row.end()


def _cells(printed: str) -> list[str]:
    return [cell.rstrip("*^#@$\u2020\u2021") for cell in re.findall(CELL, printed)]


def _earnings_at(cells: Sequence[str], latest: YearEarnings) -> list[int]:
    """Where a row holds the earnings of the company, the diluted ones next to the basic."""
    return [
        at
        for at in range(len(cells) - 1)
        if (cells[at], cells[at + 1]) == (latest.basic, latest.diluted)
    ]


def _places(
    above: str, own: Sequence[str], rows: Sequence[Sequence[str]], latest: YearEarnings
) -> Places:
    basic, diluted, ratio = (HEADINGS[name].search(above) for name in ("basic", "diluted", "ratio"))
    if not (basic and diluted and ratio) or CURRENCY.search(above):
        raise UntrustedPeers("the headings above the company's own row are not known")
    at = _earnings_at(own, latest)
    if len(at) != 1 or basic.start() > diluted.start():
        raise UntrustedPeers("the basic and the diluted earnings are not told apart")
    first, second = at[0], at[0] + 1
    if not HEADINGS["price"].search(above):
        if PRICE.search(above):
            raise UntrustedPeers("the heading of the price is not known")
        # The company has no price yet, and so no ratio.
        blank = [place for place, cell in enumerate(own) if not re.search(r"[0-9]", cell)]
        if len(blank) != 1:
            raise UntrustedPeers("the cell of the ratio is not known")
        return Places(first, second, blank[0], None)
    proved = [
        Places(first, second, ratio_at, price_at)
        for price_at in range(len(own))
        for ratio_at in range(len(own))
        if len({price_at, ratio_at, first, second}) == 4
        and _prove(rows, Places(first, second, ratio_at, price_at))
    ]
    if len(proved) != 1:
        raise UntrustedPeers("the prices over the earnings do not make the ratios printed")
    return proved[0]


def _prove(rows: Sequence[Sequence[str]], places: Places) -> bool:
    """Whether the price of each row over its earnings makes its ratio, but for one near it where two
    others do. A loss has no ratio, and proves nothing."""
    assert places.price is not None
    exact, apart = 0, 0
    for row in rows:
        price, ratio = row[places.price], row[places.ratio]
        earnings = (row[places.basic], row[places.diluted])
        if number_or_none(price) is None or any(number_or_none(each) is None for each in earnings):
            return False
        if number_or_none(ratio) is None:
            continue
        if any(makes_ratio(price, each, ratio) for each in earnings):
            exact += 1
        elif any(_is_near(price, each, ratio) for each in earnings):
            apart += 1
        else:
            return False
    return exact > 0 and (apart == 0 or (apart == 1 and exact > 1))


def _is_near(price: str, earnings: str, ratio: str) -> bool:
    earned, stated = number_of(earnings), number_of(ratio)
    return earned > 0 and abs(number_of(price) / earned - stated) <= NEAR * stated


def _peer(row: re.Match[str], places: Places, page: int) -> PrintedPeer:
    cells = _cells(row["cells"])
    if any(number_or_none(cells[at]) is None for at in (places.basic, places.diluted)):
        raise UntrustedPeers(f"the earnings of a peer are not printed: {row['name']!r}")
    ratio = cells[places.ratio]
    if number_or_none(ratio) is None and number_of(cells[places.diluted]) >= 0:
        raise UntrustedPeers(f"a peer that made no loss has no ratio: {row['name']!r}")
    return PrintedPeer(
        name=row["name"],
        price=cells[places.price] if places.price is not None else None,
        basic=cells[places.basic],
        diluted=cells[places.diluted],
        ratio=ratio if number_or_none(ratio) is not None else None,
        page=page,
        quote=row[0].strip(),
    )
