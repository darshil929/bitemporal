"""BSE's books of a public issue: the shares each category had bid for, served as JSON.

A mainboard issue has two books, BSE's own and the consolidated one of both venues. An SME issue has
one, which also counts applications. A book changes every few minutes while bidding is open, so each
reading is held under the time it was made.
"""

import json
import re
from collections.abc import Sequence
from contextlib import suppress
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict

from pipelines.sources.bse.api import REQUIRED_HEADERS
from pipelines.sources.cache import DiskCache
from pipelines.sources.client import ThrottledClient
from pipelines.sources.errors import NotPublished, SchemaDrift
from pipelines.sources.payload import decoded

SOURCE_ID = "bse_ipo_subscription"
CACHE_SUFFIX = ".json"
INDIA = ZoneInfo("Asia/Kolkata")

Book = Literal["bse", "consolidated"]
Board = Literal["mainboard", "sme"]


class Endpoint(BaseModel):
    """An address serving one kind of book, with the table it answers in."""

    model_config = ConfigDict(frozen=True)

    path: str
    table: str
    book: Book
    counts_applications: bool = False


# The SME address counts every bid for an issue only BSE takes bids for, so its book is the whole.
BOOKS: dict[Board, tuple[Endpoint, ...]] = {
    "mainboard": (
        Endpoint(path="Pubissues_GetBkbldgCatdem_ng", table="table2", book="bse"),
        Endpoint(path="Pubissues_BBS_CumultveCatdem_ng", table="Table", book="consolidated"),
    ),
    "sme": (
        Endpoint(
            path="Pubissues_GetBkbldgCatdem_PAR_bbnew_ng",
            table="table1",
            book="consolidated",
            counts_applications=True,
        ),
    ),
}

TIME_FORMATS = ("%m/%d/%Y %I:%M:%S %p", "%Y-%m-%dT%H:%M:%S")

# What the first row names each column. The SME book heads its count of applications as shares.
HEADINGS = {
    "col2": "category",
    "col3": "no.of shares offered/reserved",
    "col4": "no. of shares bid for",
}
APPLICATIONS_HEADING = {"col8": "no. of shares app for"}

# Each numbered row's category, with the words its label carries under that number.
CATEGORIES = {
    "1": ("institutions", "qualified institutional"),
    "1(a)": ("foreign_institutions", "foreign"),
    "1(b)": ("domestic_institutions", "domestic"),
    "1(c)": ("mutual_funds", "mutual"),
    "1(d)": ("other_institutions", "others"),
    "2": ("non_institutional", "non institutional"),
    "2.1": ("non_institutional_above_10_lakh", "more than ten lakh"),
    "2.2": ("non_institutional_up_to_10_lakh", "upto"),
    "3": ("retail", "individual investors"),
    "4": ("employees", "employee"),
    "5": ("shareholders", "share"),
    "6": ("policy_holders", "policy"),
    "": ("total", "total"),
}
# Rows splitting a category by the kind of investor or by bids at the cut-off price.
SPLITS = frozenset(
    f"{category}({part})" for category in ("2.1", "2.2", "3", "4", "5", "6") for part in "abc"
)

# The categories that make up the total. The other rows are parts of one of these.
WHOLE = (
    "institutions",
    "non_institutional",
    "retail",
    "employees",
    "shareholders",
    "policy_holders",
)
HALVES = ("non_institutional_above_10_lakh", "non_institutional_up_to_10_lakh")
# The exchange prints how many times a category is covered to four decimals.
PRINTED_TO = Decimal("0.0001")
TIMES = re.compile(r"[0-9]+\.[0-9]+")


class CategoryDemand(BaseModel):
    """The shares one category was offered and had bid for."""

    model_config = ConfigDict(frozen=True)

    category: str
    shares_offered: int | None
    shares_bid: int
    applications: int | None
    # How many times the bids cover the shares offered, as the exchange prints it.
    times_printed: Decimal | None


class IssueBook(BaseModel):
    """One book of an issue at the time the exchange states for it."""

    model_config = ConfigDict(frozen=True)

    book: Book
    exchange_as_of: datetime
    categories: tuple[CategoryDemand, ...]
    # Rows that name no known category, or reserve shares and state no bids, by number and label.
    unread: tuple[str, ...] = ()

    def demand(self, category: str) -> CategoryDemand | None:
        return next((row for row in self.categories if row.category == category), None)

    @property
    def halves_add_up(self) -> bool | None:
        """Whether the two sizes of non-institutional bid make up their parent, absent where the
        book does not state all three."""
        parent = self.demand("non_institutional")
        halves = [half for half in map(self.demand, HALVES) if half is not None]
        if parent is None or len(halves) < len(HALVES):
            return None
        return _counted(halves) == _counted([parent])

    @property
    def disagreements(self) -> tuple[str, ...]:
        """Where the book does not agree with itself, and what of it was not read."""
        found = []
        whole = [row for row in map(self.demand, WHOLE) if row is not None]
        total = [row for row in (self.demand("total"),) if row is not None]
        if _counted(whole) != _counted(total):
            found.append("the categories do not add up to the total")
        if self.halves_add_up is False:
            found.append("the non-institutional halves do not add up to their category")
        found += [
            f"the shares of {row.category} do not make the times printed"
            for row in self.categories
            if row.shares_offered is not None
            and row.times_printed is not None
            and abs(Decimal(row.shares_bid) / row.shares_offered - row.times_printed) > PRINTED_TO
        ]
        found += [f"row not read: {label}" for label in self.unread]
        return tuple(found)


def _counted(rows: Sequence[CategoryDemand]) -> tuple[int, int, int]:
    """The shares offered, the shares bid for and the applications of the rows together."""
    return (
        sum(row.shares_offered or 0 for row in rows),
        sum(row.shares_bid for row in rows),
        sum(row.applications or 0 for row in rows),
    )


def _table(payload: bytes, endpoint: Endpoint) -> list[dict[str, Any]]:
    try:
        document = json.loads(decoded(payload, "issue book"))
    except json.JSONDecodeError as error:
        raise SchemaDrift("issue book response is not json") from error
    if not isinstance(document, dict):
        raise SchemaDrift("issue book response is not an object")
    rows = document.get(endpoint.table)
    if not document or rows == []:
        raise NotPublished("the exchange holds no such book for the issue")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise SchemaDrift("issue book table is not a list of records")
    return rows


def _words(value: object) -> str:
    words = " ".join(str(value or "").replace("-", " ").lower().split())
    return words.replace("10 lakh", "ten lakh")


def _count(row: dict[str, Any], column: str) -> int | None:
    """A count as stated, absent where the row states none."""
    held = row.get(column)
    stated = "" if held is None else str(held).replace(",", "").strip()
    if not stated:
        return None
    if not stated.isdecimal():
        raise SchemaDrift(f"issue book {column} holds {stated!r} in place of a count")
    return int(stated)


def _exchange_time(rows: list[dict[str, Any]]) -> datetime:
    """The book's own time. The exchange answers an issue it no longer holds the bids of with
    zeros and no time, which is a missing book rather than an empty one."""
    stated = {str(row.get("Maxdt") or "").strip() for row in rows}
    if stated <= {""}:
        raise NotPublished("the exchange states no time for the book")
    if len(stated) > 1:
        raise SchemaDrift("issue book states more than one time")
    text = stated.pop()
    for form in TIME_FORMATS:
        with suppress(ValueError):
            return datetime.strptime(text, form).replace(tzinfo=INDIA)
    raise SchemaDrift(f"issue book states its time as {text!r}")


def parse_book(payload: bytes, endpoint: Endpoint) -> IssueBook:
    """Read one book. A category the issue reserves nothing for and nobody bid in is left out."""
    heading, *rows = _table(payload, endpoint)
    expected = HEADINGS | (APPLICATIONS_HEADING if endpoint.counts_applications else {})
    for column, words in expected.items():
        if _words(heading.get(column)) != words:
            raise SchemaDrift(f"issue book {column} is headed {heading.get(column)!r}")
    exchange_as_of = _exchange_time(rows)

    categories: dict[str, CategoryDemand] = {}
    unread = []
    for row in rows:
        number = str(row.get("SRNo") or "").strip().lower()
        label = _words(row.get("col2"))
        if number in SPLITS:
            continue
        if number not in CATEGORIES:
            unread.append(f"{number} {label}")
            continue
        category, words = CATEGORIES[number]
        if words not in label or category in categories:
            raise SchemaDrift(f"issue book row {number!r} is labelled {label!r}, or repeated")
        offered = _count(row, "col3") or None
        bid = _count(row, "col4")
        if bid is None and offered is not None:
            unread.append(f"{number} {label} states no bids")
        if bid is None or (offered is None and bid == 0):
            continue
        printed = str(row.get("col5") or "").strip()
        categories[category] = CategoryDemand(
            category=category,
            shares_offered=offered,
            shares_bid=bid,
            applications=_count(row, "col8") if endpoint.counts_applications else None,
            times_printed=Decimal(printed) if TIMES.fullmatch(printed) else None,
        )

    if "total" not in categories:
        raise SchemaDrift("issue book states no total")
    return IssueBook(
        book=endpoint.book,
        exchange_as_of=exchange_as_of,
        categories=tuple(categories.values()),
        unread=tuple(unread),
    )


class BseIpoSubscription:
    """Reads the books of one issue, asking the exchange each time."""

    source_id = SOURCE_ID

    def __init__(self, client: ThrottledClient, cache: DiskCache, base_url: str) -> None:
        self._client = client
        self._cache = cache
        self._base_url = base_url.rstrip("/")

    def url_for(self, ipo_no: str, endpoint: Endpoint) -> str:
        return f"{self._base_url}/{endpoint.path}/w?IPO_NO={ipo_no}"

    def fetch(self, ipo_no: str, endpoint: Endpoint, observed_at: datetime) -> bytes:
        payload = self._client.get(self.url_for(ipo_no, endpoint), REQUIRED_HEADERS)
        # An answer that is no book, such as a page served in its place, is never held.
        parse_book(payload, endpoint)
        read_at = observed_at.astimezone(INDIA)
        key = f"{ipo_no}-{endpoint.book}-{read_at:%Y%m%dT%H%M%S}"
        self._cache.write(SOURCE_ID, key, CACHE_SUFFIX, payload)
        return payload

    def parse(self, payload: bytes, endpoint: Endpoint) -> IssueBook:
        return parse_book(payload, endpoint)
