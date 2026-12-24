"""BSE's books of a public issue: the shares each category had bid for, served as JSON.

A mainboard issue has two books, BSE's own and the consolidated one of both venues. A book changes
every few minutes while bidding is open, so each reading is held under the time it was made.
"""

import json
from contextlib import suppress
from datetime import datetime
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
Board = Literal["mainboard"]


class Endpoint(BaseModel):
    """An address serving one kind of book, with the table it answers in."""

    model_config = ConfigDict(frozen=True)

    path: str
    table: str
    book: Book


BOOKS: dict[Board, tuple[Endpoint, ...]] = {
    "mainboard": (
        Endpoint(path="Pubissues_GetBkbldgCatdem_ng", table="table2", book="bse"),
        Endpoint(path="Pubissues_BBS_CumultveCatdem_ng", table="Table", book="consolidated"),
    ),
}

TIME_FORMATS = ("%m/%d/%Y %I:%M:%S %p", "%Y-%m-%dT%H:%M:%S")

# What the first row names each column.
HEADINGS = {
    "col2": "category",
    "col3": "no.of shares offered/reserved",
    "col4": "no. of shares bid for",
}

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


class CategoryDemand(BaseModel):
    """The shares one category was offered and had bid for."""

    model_config = ConfigDict(frozen=True)

    category: str
    shares_offered: int | None
    shares_bid: int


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
    for column, words in HEADINGS.items():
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
        categories[category] = CategoryDemand(
            category=category, shares_offered=offered, shares_bid=bid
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
