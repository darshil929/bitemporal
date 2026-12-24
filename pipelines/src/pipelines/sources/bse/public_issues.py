"""BSE's public issues: the initial public offers open or forthcoming, and one issue's terms."""

import json
import re
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel

from pipelines.sources.bse.api import REQUIRED_HEADERS
from pipelines.sources.cache import DiskCache
from pipelines.sources.client import ThrottledClient
from pipelines.sources.errors import MalformedRow, NotPublished, SchemaDrift
from pipelines.sources.payload import decoded

SOURCE_ID = "bse_public_issues"
CACHE_SUFFIX = ".json"

# Further public offers carry FPO, and rights, buybacks, offers, debt and trusts codes of their own.
INITIAL_PUBLIC_OFFER = "IPO"

Board = Literal["mainboard", "sme"]
IssueStatus = Literal["open", "forthcoming"]
BOARDS: dict[str, Board] = {"MainBoard": "mainboard", "SME": "sme"}
STATUSES: dict[str, IssueStatus] = {"L": "open", "F": "forthcoming"}

# The fields of an issue's terms that are held. The others carry the names, addresses, phone numbers
# and email addresses of the issue's bankers and registrar, or free text that can.
HELD_FIELDS = re.compile(
    "IPO_NO|ScripName|Symbol|Issue_Period|Issue_Size_No_of_shares|Price_Band|Market_Lot|Face_Value"
    "|Minimum_Bid_Quantity|Prospectus_GID|Price_Band_Advertisement|Corrigendum"
)

LISTED_DAY = "%Y-%m-%dT%H:%M:%S"
PERIOD_DAY = "%d %b %Y"
PRICE_BAND = re.compile(r"([0-9]+(?:\.[0-9]+)?)(?: ?- ?([0-9]+(?:\.[0-9]+)?))?")


class PriceBand(BaseModel, frozen=True):
    """The lowest and highest price of a share in rupees, equal where the issue has one price."""

    low: Decimal
    high: Decimal


class PublicIssue(BaseModel, frozen=True):
    """One initial public offer as the list gives it, without a band until one is announced."""

    issue_number: str
    name: str
    board: Board
    status: IssueStatus
    opens_on: date
    closes_on: date
    price_band: PriceBand | None


class PublicIssueList(BaseModel, frozen=True):
    """The initial public offers of one answer, and by issue number what of them is unreadable."""

    issues: tuple[PublicIssue, ...]
    unread: tuple[str, ...]


class IssueTerms(BaseModel, frozen=True):
    """One issue's terms, an empty one absent. The shares leave out the anchor investors' part once
    it is allotted, before bidding opens."""

    issue_number: str
    symbol: str | None
    opens_on: date | None
    closes_on: date | None
    shares_offered: int | None
    price_band: PriceBand | None
    market_lot: int | None
    minimum_bid_quantity: int | None


def parse_issues(payload: bytes) -> PublicIssueList:
    """Read the initial public offers of the list, leaving out every other kind of issue.

    A rights issue or a buyback runs for weeks, so a list holding nothing at all is no list. An
    issue whose price band is unreadable is kept without one.
    """
    rows = rows_of(payload, "Table")
    if not rows:
        raise NotPublished("public issue list holds no issue of any kind")
    issues, unread = [], []
    for row in rows:
        if text_of(row, "IR_flag") != INITIAL_PUBLIC_OFFER:
            continue
        number, band = text_of(row, "IPO_NO"), None
        try:
            band = price_band_of(row)
        except MalformedRow as error:
            unread.append(f"{number}: {error}")
        try:
            issues.append(issue_of(row, band))
        except MalformedRow as error:
            unread.append(f"{number}: {error}")
    return PublicIssueList(issues=tuple(issues), unread=tuple(unread))


def parse_terms(payload: bytes, issue_number: str) -> IssueTerms:
    """Read one issue's terms, refusing an answer that names another issue."""
    rows = rows_of(payload, "IPONO_0")
    if not rows or text_of(rows[0], "IPO_NO") != issue_number:
        raise SchemaDrift(f"public issue response is not the terms of issue {issue_number}")
    row = rows[0]
    first, _, last = text_of(row, "Issue_Period").partition(" to ")
    return IssueTerms(
        issue_number=issue_number,
        symbol=text_of(row, "Symbol") or None,
        opens_on=day_of(first, PERIOD_DAY) if first else None,
        closes_on=day_of(last, PERIOD_DAY) if first else None,
        shares_offered=quantity_of(row, "Issue_Size_No_of_shares"),
        price_band=price_band_of(row),
        market_lot=quantity_of(row, "Market_Lot"),
        minimum_bid_quantity=quantity_of(row, "Minimum_Bid_Quantity"),
    )


def rows_of(payload: bytes, table: str) -> list[dict[str, Any]]:
    try:
        document = json.loads(decoded(payload, "public issue"))
    except json.JSONDecodeError as error:
        raise SchemaDrift("public issue response is not json") from error
    rows = document.get(table) if isinstance(document, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise SchemaDrift(f"public issue response holds no {table} of records")
    return rows


def text_of(row: Mapping[str, Any], field: str) -> str:
    """The field up to a note set off by a bar, its spaces collapsed, empty where it holds null."""
    if field not in row:
        raise SchemaDrift(f"public issue record is missing {field}")
    return "" if row[field] is None else " ".join(str(row[field]).partition("|")[0].split())


def held_terms(payload: bytes) -> bytes:
    """One issue's terms with the fields that are held, and nothing else of the answer."""
    rows = rows_of(payload, "IPONO_0")
    held = [{name: row[name] for name in row if HELD_FIELDS.fullmatch(name)} for row in rows]
    return json.dumps({"IPONO_0": held}).encode()


def issue_of(row: Mapping[str, Any], price_band: PriceBand | None) -> PublicIssue:
    number, name = text_of(row, "IPO_NO"), text_of(row, "Scrip_Name")
    if not number.isdecimal() or not name:
        raise MalformedRow(f"issue {number!r} named {name!r} lacks a number or a name")
    board, status = text_of(row, "eXCHANGE_PLATFORM"), text_of(row, "Status")
    if board not in BOARDS or status not in STATUSES:
        raise MalformedRow(f"board {board!r} or status {status!r} is unknown")
    return PublicIssue(
        issue_number=number,
        name=name,
        board=BOARDS[board],
        status=STATUSES[status],
        opens_on=day_of(text_of(row, "Start_Dt"), LISTED_DAY),
        closes_on=day_of(text_of(row, "End_Dt"), LISTED_DAY),
        price_band=price_band,
    )


def day_of(text: str, written: str) -> date:
    try:
        return datetime.strptime(text, written).date()  # noqa: DTZ007
    except ValueError as error:
        raise MalformedRow(f"bidding day is not a date: {text!r}") from error


def price_band_of(row: Mapping[str, Any]) -> PriceBand | None:
    """The band stated as `512.00 - 539.00`, `120.00-127.00` or a single `84.00`."""
    text = text_of(row, "Price_Band")
    if not text:
        return None
    prices = PRICE_BAND.fullmatch(text)
    if prices:
        band = PriceBand(low=Decimal(prices[1]), high=Decimal(prices[2] or prices[1]))
        if 0 < band.low <= band.high:
            return band
    raise MalformedRow(f"price band is not one price or two rising ones: {text!r}")


def quantity_of(row: Mapping[str, Any], field: str) -> int | None:
    """A count of shares, absent where the field is empty or states none."""
    text = text_of(row, field)
    if text and not text.isdecimal():
        raise MalformedRow(f"{field} is not a count of shares: {text!r}")
    return int(text or 0) or None


class BsePublicIssues:
    """Reads the venue's public issues: the list each time it is asked for, since a last day can
    move on the day itself, and an issue's terms once a day."""

    source_id = SOURCE_ID

    def __init__(self, client: ThrottledClient, cache: DiskCache, base_url: str) -> None:
        self._client = client
        self._cache = cache
        self._base_url = base_url.rstrip("/")

    def fetch_issues(self, asked_at: datetime) -> bytes:
        payload = self._client.get(f"{self._base_url}/GetPublicIssue_par/w", REQUIRED_HEADERS)
        # A page served in place of the list is never held.
        parse_issues(payload)
        key = f"issues-{asked_at:%Y%m%dT%H%M%S}"
        self._cache.write(SOURCE_ID, key, CACHE_SUFFIX, payload)
        return payload

    def fetch_terms(self, issue_number: str, collected_on: date) -> bytes:
        key = f"terms-{issue_number}-as-of-{collected_on:%Y%m%d}"
        cached = self._cache.read(SOURCE_ID, key, CACHE_SUFFIX)
        if cached is not None:
            return cached

        url = f"{self._base_url}/GetMkt_ISSUE_BBS_IPO/w?IPO_NO={issue_number}"
        payload = held_terms(self._client.get(url, REQUIRED_HEADERS))
        parse_terms(payload, issue_number)
        self._cache.write(SOURCE_ID, key, CACHE_SUFFIX, payload)
        return payload
