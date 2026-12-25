"""How the money raised divides between the company, through a fresh issue, and the holders who sell.

The division stands in a table on the first pages, whose columns differ by issuer and whose cells
split and shift, so each cell is matched to its heading by its place on the page. A cell is read
where the whole of it is the sentence an offer is stated in, and not searched for a figure, since
others can stand beside the offer's own. A table that can be read in two ways, or that contradicts
itself, is refused whole: a wrong figure cannot be told from a right one afterwards.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal

from pdfplumber.page import Page
from pydantic import BaseModel

TABLE_TITLE = re.compile(
    r"details of (?:the )?(?:public )?(?:offer|issue)\b(?! for sale)", re.IGNORECASE
)
HEADINGS = {
    "kind": re.compile(r"^type", re.IGNORECASE),
    "fresh_issue": re.compile(r"\bfresh\b", re.IGNORECASE),
    "offer_for_sale": re.compile(r"\bsale\b|\bofs\b", re.IGNORECASE),
    "total": re.compile(
        r"^total|^(?:offer|issue) size|^size of the (?:offer|issue)\W*$", re.IGNORECASE
    ),
    "reservation": re.compile(r"eligib|reserv|qib|remark", re.IGNORECASE),
}
PARTS = ("fresh_issue", "offer_for_sale")
# Each of two parts and their total is rounded to two decimals.
ROUNDED = Decimal("0.02")
# Two cells stand in one column where they share more than this part of the narrower of the two.
OVERLAP = 0.5

FIGURES_BEGIN = re.compile(r"equity shares|not applicable", re.IGNORECASE)
FIGURE = re.compile(r"[0-9]|\bnil\b|not applicable", re.IGNORECASE)
# The next table of the page can be joined to this one, under a title across its whole width.
NEXT_TITLE = re.compile(
    r"^(?:details of|offer for sale|selling shareholders?|(?:general )?risks?)\b", re.IGNORECASE
)
NO_PART = re.compile(r"(?:not applicable|nil|n\.?/?a\.?|[-\u2013\u2014])\W*", re.IGNORECASE)

# A figure not yet known is printed as a mark between brackets.
BLANK = r"\[ ?[^\]\d\s]{0,2} ?\]"
# Grouped by thousands or by lakhs. A digit split from its number, or a footnote joined to it, leaves
# one that is not.
GROUPED = r"[0-9]{1,3}(?:,[0-9]{2,3})*,[0-9]{3}"
MONEY = rf"{GROUPED}(?:\.[0-9]{{1,2}})?|[0-9]{{1,3}}\.[0-9]{{1,2}}"
# Footnotes, by a mark or by a number between brackets.
MARKS = r" ?[\^*#@$\u2020\u2021]* ?(?:\([0-9]\) ?)*"
RUPEES = r"(?:₹|rs\.?|re\.?) ?"
# What a cell can open with and end on, each under its own heading alone.
OPENINGS = {
    "fresh_issue": "fresh issue",
    "offer_for_sale": "offer for sale",
    "total": "initial public (?:offer|offering|issue)|public (?:offer|issue)|offer|issue",
}
ENDINGS = {
    "fresh_issue": "fresh issue",
    "offer_for_sale": "offer for sale|offered shares",
    "total": "offer|issue",
}
SENTENCES = {
    name: re.compile(
        rf"(?:(?:an? )?(?:{opening}) of )?(?:up ?to )?"
        rf"(?:(?P<shares>{GROUPED})|{BLANK}){MARKS}equity shares{MARKS}"
        rf"(?:(?:of|having|bearing) (?:a )?face value (?:of )?{RUPEES}[0-9]+(?:\.[0-9]+)?(?:/-)?(?: each)?)?"
        r"(?: \(\W?equity shares\W?\))?,? ?"
        rf"(?:aggregating (?:up ?)?(?:to )?{RUPEES}(?:(?P<amount>{MONEY})|{BLANK}){MARKS}"
        rf"(?P<unit>million|crore|lakh|lac)s?)?{MARKS}(?:\(\W?(?:{ENDINGS[name]})\W?\))?\.?",
        re.IGNORECASE,
    )
    for name, opening in OPENINGS.items()
}
# The kinds of offer, by the parts each has. A digit in the cell was lost by the one beside it.
KINDS = {
    "freshissue": (True, False),
    "offerforsale": (False, True),
    "ofs": (False, True),
    "freshissueandofferforsale": (True, True),
    "freshissueandofs": (True, True),
    "freshissue&offerforsale": (True, True),
}
# A note or a title under the table spans at least this part of its width.
SPANNING = 0.9


class PrintedValue(BaseModel, frozen=True):
    """A value as a document prints it, with its page and the words it stands in."""

    field: str
    value: str
    unit: str | None
    page: int
    quote: str


class UntrustedTable(Exception):
    """A table whose figures can be read in more than one way, or contradict each other."""


type Cell = tuple[tuple[float, float, float, float], str]


@dataclass(frozen=True)
class Column:
    """Words of a table with the left and right edge they stand between."""

    left: float
    right: float
    text: str

    def shared_with(self, other: "Column") -> float:
        return min(self.right, other.right) - max(self.left, other.left)

    def holds(self, other: "Column") -> bool:
        narrower = min(self.right - self.left, other.right - other.left)
        return self.shared_with(other) > OVERLAP * narrower


@dataclass(frozen=True)
class Part:
    """One part of an offer, or its total, as its cell states it."""

    words: str
    shares: str | None = None
    amount: str | None = None
    unit: str | None = None

    @property
    def is_none(self) -> bool:
        return NO_PART.fullmatch(self.words) is not None


def read_parts(page: Page) -> tuple[PrintedValue, ...] | None:
    """The figures of the offer's table, or None where the page has none."""
    for rows in _tables(page):
        title = next(
            (at for at, row in enumerate(rows) if any(TABLE_TITLE.search(text) for _, text in row)),
            None,
        )
        if title is None:
            continue
        columns: list[Column] = []
        for at, row in enumerate(rows[title + 1 :], title + 2):
            if any(FIGURES_BEGIN.search(text) for _, text in row):
                cells = _under_headings(row, columns)
                parts = {name: _part(name, words) for name, words in cells.items()}
                _check_agreement(
                    parts, has_total=any(_names(column)[:1] == ["total"] for column in columns)
                )
                edges = [
                    edge
                    for each in rows
                    for (left, _, right, _), _ in each
                    for edge in (left, right)
                ]
                _check_one_row(rows[at:], max(edges) - min(edges))
                return tuple(_printed(parts, page.page_number))
            for (left, _, right, _), text in row:
                _add_heading(columns, Column(left, right, text))
    return None


def _words(text: str | None) -> str:
    return " ".join((text or "").split())


def _tables(page: Page) -> Iterator[list[list[Cell]]]:
    """Each table of a page as rows of the cells that hold words."""
    for table in page.find_tables():
        yield [
            [
                (box, _words(text))
                for box, text in zip(row.cells, texts, strict=False)
                if box is not None and _words(text)
            ]
            for row, texts in zip(table.rows, table.extract(), strict=True)
        ]


def _column_of(cell: Column, columns: Sequence[Column]) -> Column | None:
    """The column a cell stands in, or none where it lies mostly outside every one."""
    column = max(columns, key=cell.shared_with, default=None)
    return column if column is not None and column.holds(cell) else None


def _names(column: Column | None) -> list[str]:
    """The parts a heading can name, one where it is clear."""
    return [name for name, fits in HEADINGS.items() if column and fits.search(column.text)]


def _add_heading(columns: list[Column], added: Column) -> None:
    """Join a line of a heading to the lines above it, since one can stand in several rows."""
    column = _column_of(added, columns)
    if column is None:
        columns.append(added)
        return
    left, right = min(column.left, added.left), max(column.right, added.right)
    columns[columns.index(column)] = Column(left, right, f"{column.text} {added.text}")


def _under_headings(row: Sequence[Cell], columns: Sequence[Column]) -> dict[str, str]:
    """The words of the one cell under each heading."""
    held: dict[str, str] = {}
    for (left, _, right, _), text in row:
        column = _column_of(Column(left, right, text), columns)
        names = _names(column)
        if len(names) > 1:
            raise UntrustedTable(f"one heading names two parts: {column.text if column else ''!r}")
        if not names and FIGURE.search(text):
            raise UntrustedTable(f"a figure stands under no known heading: {text!r}")
        if names and names[0] in held:
            raise UntrustedTable(f"two cells stand under {column.text if column else ''!r}")
        if names:
            held[names[0]] = text
    return held


def _part(name: str, words: str) -> Part:
    if name not in SENTENCES or NO_PART.fullmatch(words):
        return Part(words)
    stated = SENTENCES[name].fullmatch(words)
    if stated is None:
        raise UntrustedTable(
            f"the {name.replace('_', ' ')} is not stated as an offer is: {words!r}"
        )
    amount = stated["amount"]
    return Part(words, stated["shares"], amount, stated["unit"].lower() if amount else None)


def _check_one_row(rows: Sequence[Sequence[Cell]], width: float) -> None:
    """Refuse an offer stated over several rows, such as one for each part. A note under the table
    is one cell as wide as the table, and so is the title of the one that follows."""
    for row in rows:
        if not row:
            continue
        (left, _, right, _), text = row[0]
        if len(row) > 1 or right - left < SPANNING * width:
            raise UntrustedTable("the offer is stated in more than one row")
        if NEXT_TITLE.search(text):
            return


def _check_agreement(parts: dict[str, Part], *, has_total: bool) -> None:
    """Hold the parts to the kind of offer the table names, and to their total."""
    fresh, sale = (parts.get(name, Part("")) for name in PARTS)
    kind = parts["kind"].words if "kind" in parts else ""
    named = KINDS.get("".join(kind.lower().split()))
    if named != (not fresh.is_none, not sale.is_none):
        raise UntrustedTable(f"the parts are not those of the kind of offer named: {kind!r}")
    total = parts.get("total")
    if has_total and (total is None or total.is_none):
        raise UntrustedTable("no total stands under its heading")
    if len({part.unit for part in parts.values() if part.unit}) > 1:
        raise UntrustedTable("the offer is stated in more than one unit of money")
    if total is None:
        return
    for name, whole, stated, rounding in (
        ("shares", total.shares, (fresh.shares, sale.shares), Decimal(0)),
        ("money", total.amount, (fresh.amount, sale.amount), ROUNDED),
    ):
        if whole is None:
            continue
        known = [number_of(value) for value in stated if value is not None]
        over = sum(known) - number_of(whole)
        # A part whose own figure is not printed is still some of the total.
        is_whole = len(known) == sum(named)
        if abs(over) > rounding if is_whole else over >= 0:
            raise UntrustedTable(f"the parts of the offer do not make its total in {name}")


def _printed(parts: dict[str, Part], page: int) -> Iterator[PrintedValue]:
    for name in (*PARTS, "total"):
        part = parts.get(name)
        if name != "total" and (part is None or not (part.is_none or part.shares or part.amount)):
            words = part.words if part is not None else ""
            raise UntrustedTable(
                f"the {name.replace('_', ' ')} states neither shares nor money: {words!r}"
            )
        if part is None:
            continue
        if part.is_none:
            yield PrintedValue(
                field=f"{name}_shares", value=part.words, unit=None, page=page, quote=part.words
            )
        for kind, value, unit in (
            ("shares", part.shares, "equity shares"),
            ("amount", part.amount, f"₹ {part.unit}"),
        ):
            if value is not None:
                yield PrintedValue(
                    field=f"{name}_{kind}", value=value, unit=unit, page=page, quote=part.words
                )


def number_of(value: str) -> Decimal:
    return Decimal(value.replace(",", ""))
