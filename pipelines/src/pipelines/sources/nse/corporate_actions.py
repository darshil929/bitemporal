"""NSE corporate actions, served as JSON for a range of ex-dates across every listed security.

The venue answers the main board and its SME platform separately, and a range's answer holds both.

Each row names an ISIN, but for an instrument that has changed face value it can be one the
instrument carried years earlier, so a row is recorded under the ISIN that ISIN has since become.
"""

import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from pipelines.models.corporate_action import CorporateActionRecord
from pipelines.sources.bhavcopy import EQUITY_SERIES
from pipelines.sources.cache import DiskCache
from pipelines.sources.client import ThrottledClient
from pipelines.sources.errors import SchemaDrift, SourceUnavailable
from pipelines.sources.payload import decoded
from pipelines.sources.ranges import calendar_years, range_key

logger = logging.getLogger(__name__)

SOURCE_ID = "nse_corporate_actions"
CACHE_SUFFIX = ".json"
EX_DATE_FORMAT = "%d-%b-%Y"

# The venue records no action before 1995.
FIRST_YEAR = 1995

# Each market segment the endpoint answers for, and the first year it holds. The SME platform opened
# in 2012.
SEGMENTS = (("equities", FIRST_YEAR), ("sme", 2012))
MAIN_BOARD = SEGMENTS[0][0]

REQUIRED_FIELDS = frozenset({"symbol", "series", "isin", "exDate", "subject"})

# The venue can halt trading around a split, so the ISIN the split issued opens up to a week after
# its ex-date.
OPENING_WINDOW = timedelta(days=7)

# The part of an ISIN naming its issuer, the same on every ISIN one company's shares carry.
ISSUER = slice(0, 7)

# The endpoint answers only a session that has loaded the filings page, and only with it as referrer.
FILINGS_PAGE = "https://www.nseindia.com/companies-listing/corporate-filings-actions"
REQUIRED_HEADERS = {"Accept": "application/json, text/plain, */*", "Referer": FILINGS_PAGE}

DEFAULT_QUALIFIER = "ordinary"
EMPTY_SUBJECTS = frozenset({"", "nil", "na"})
QUALIFIER_LIMIT = 64

# The subject is free text, worded one way since about 2019 and several ways before. A bonus and a
# split can share one subject, and a dividend is sometimes stated as a percentage of face value,
# which is left as text. A bonus of debentures, preference shares or shares with other voting rights
# issues no equity shares, and names its instrument between the word and the ratio. Subjects from
# about 2016 abbreviate a face value split as "Fv Splt Frm Rs 2 To Re 1", and older ones abbreviate a
# bonus as "Bon 1:1" and a dividend as "1st Int Div-Rs.2/- Per Sh", sometimes with a second kind
# after a plus or an "and", "Div - Fin Rs.3 + Spl Rs.5". A split can name its face values without a
# currency, "Face Value Split From 10/- To Face Value 2/-".
RATIO = r"(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)"
BONUS = re.compile(
    r"\bbon(?:us)?(?![a-z])(?![^0-9]*debenture)"
    rf"(?:\s+issue|\s+shares\s+in\s+the\s+ratio\s+of)?\s*-?\s*{RATIO}",
    re.IGNORECASE,
)
FACE_VALUE_CHANGE = re.compile(
    r"(split|splt|sub-division|consolidation)[^0-9]*?(?:from|frm)\s*(?:r[es]\.?\s*)?([\d.]+)"
    r"[^0-9]*?to\s*(?:face\s+value\s*)?(?:r[es]\.?\s*)?([\d.]+)",
    re.IGNORECASE,
)
# "Iinterim" is a misspelling the venue has used, as are the forms of the word dividend below.
KIND = r"i?interim|int|final|fin|f|special|spl"
AMOUNT = r"\s*(?:of|@)?\s*[-:]?\s*r[es]\.?\s*-?\s*(?P<amount>\d+(?:\.\d+)?)"
# A stored dividend keeps the kind it was read with, since an answer that reads a stored action under
# another kind lacks it and the year check refuses the range. The whole word therefore takes its kind
# only from a whole word before it, and "Int Dividend" reads as ordinary.
WHOLE_WORD = r"(?P<word_kind>i?interim|final|special)?\s*div(?!is|est)[a-z]+"
SHORTHAND = rf"(?:\b(?P<short_kind>{KIND})\.?\s*|\b)div\b"
AFTER_KIND = rf"(?:\s*-?\s*(?P<after_kind>{KIND})\b\.?)?"
DIVIDEND = re.compile(rf"(?:{WHOLE_WORD}|{SHORTHAND})\.?{AFTER_KIND}{AMOUNT}", re.IGNORECASE)
# A further kind's amount sometimes comes without the currency.
FURTHER_DIVIDEND = re.compile(
    r"(?:\s*(?:/-|per\s+(?:equity\s+)?sh(?:are)?|each))*\s*(?:\+|\band\b)"
    rf"\s*(?P<kind>{KIND})\b\.?\s*(?:of|@)?\s*[-:]?\s*(?:r[es]\.?\s*-?\s*)?"
    r"(?P<amount>\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
KINDS = {"iinterim": "interim", "int": "interim", "fin": "final", "f": "final", "spl": "special"}
# A dividend the subject names but states in no parsable amount, such as a percentage of face value.
UNSTATED_DIVIDEND = re.compile(r"\b(?:int|fin|final|spl)?div(?!is)", re.IGNORECASE)
# A face value split the subject names in words not read as terms.
NAMED_SPLIT = re.compile(r"\bfv\b|split|splt|sub-?div", re.IGNORECASE)
# A subject naming only a meeting or a book closure, or nothing at all, announces no action.
NOTICE = re.compile(
    r"\b(agm|egm|general meeting|book closure|election|postal ballot)\b", re.IGNORECASE
)

type Terms = tuple[str, str, Decimal | None, Decimal | None, Decimal | None]


def _number(text: str) -> Decimal | None:
    try:
        value = Decimal(text.rstrip("."))
    except InvalidOperation:
        return None
    return value if value > 0 else None


def parse_subject(subject: str) -> list[Terms]:
    """Read every action and its terms out of one subject.

    Each is a type, a qualifier naming the kind of dividend, the share count before and after, and
    a dividend amount. A subject naming an action whose terms it does not carry reads as one
    `unhandled` action, and one naming no action at all reads as none.
    """
    text = " ".join(subject.split())
    found: list[Terms] = []

    for match in BONUS.finditer(text):
        received, held = _number(match.group(1)), _number(match.group(2))
        if received and held:
            found.append(("bonus", DEFAULT_QUALIFIER, held, held + received, None))

    for match in FACE_VALUE_CHANGE.finditer(text):
        old_face, new_face = _number(match.group(2)), _number(match.group(3))
        if not (old_face and new_face) or old_face == new_face:
            continue
        if new_face > old_face:
            found.append(
                ("consolidation", DEFAULT_QUALIFIER, new_face / old_face, Decimal(1), None)
            )
        else:
            found.append(("split", DEFAULT_QUALIFIER, Decimal(1), old_face / new_face, None))

    for match in DIVIDEND.finditer(text):
        kind = match["word_kind"] or match["short_kind"] or match["after_kind"]
        clauses = [(kind, match["amount"])]
        position = match.end()
        while further := FURTHER_DIVIDEND.match(text, position):
            clauses.append((further["kind"], further["amount"]))
            position = further.end()
        for kind, amount in clauses:
            value = _number(amount)
            if value:
                named = (kind or DEFAULT_QUALIFIER).lower()
                found.append(("dividend", KINDS.get(named, named), None, None, value))

    unhandled: Terms = ("unhandled", text.lower()[:QUALIFIER_LIMIT], None, None, None)
    if found:
        kinds = {item[0] for item in found}
        unread_dividend = UNSTATED_DIVIDEND.search(text) and "dividend" not in kinds
        unread_split = NAMED_SPLIT.search(text) and not kinds & {"split", "consolidation"}
        if unread_dividend or unread_split:
            found.append(unhandled)
        return found
    if NOTICE.search(text) or text.strip("-. ").lower() in EMPTY_SUBJECTS:
        return []
    return [unhandled]


def parse_actions(payload: bytes) -> tuple[dict[str, str], ...]:
    """Read the response into raw records, performing no interpretation."""
    try:
        document = json.loads(decoded(payload, "nse corporate actions"))
    except json.JSONDecodeError as error:
        raise SchemaDrift("nse corporate actions response is not json") from error
    if not isinstance(document, list):
        raise SchemaDrift("nse corporate actions response is not a list")

    for entry in document:
        missing = REQUIRED_FIELDS - set(entry)
        if missing:
            raise SchemaDrift(f"nse corporate action is missing {sorted(missing)}")

    return tuple(document)


@dataclass(frozen=True)
class IsinResolver:
    """Finds the ISIN an NSE row belongs to now.

    The row's own ISIN is followed onto the one it has become where it is one the history holds.
    NSE sometimes names an ISIN from before the history begins, or another security's, and then the
    row is placed by the ticker NSE listed on its ex-date. It also goes on naming an ISIN a company
    traded under before a suspension, and the ticker again places the row where it was listed under
    another ISIN of that company. On a split's ex-date that is the listing the new ISIN opened, and
    an ex-date falling while trading was halted belongs to the listing that opens within a week
    after it.
    """

    isin_now: dict[str, str]
    listed: dict[str, tuple[tuple[date, date | None, str], ...]] = field(default_factory=dict)

    def resolve(self, isin: str, symbol: str, on: date) -> str | None:
        named, listed = self.isin_now.get(isin), self._listed_on(symbol, on)
        if named is None or (listed is not None and listed[ISSUER] == named[ISSUER]):
            return listed
        return named

    def _listed_on(self, symbol: str, on: date) -> str | None:
        stretches = self.listed.get(symbol, ())
        for first, last, held in stretches:
            if first <= on and (last is None or on <= last):
                return self.isin_now.get(held, held)
        for first, _, held in stretches:
            if on < first <= on + OPENING_WINDOW:
                return self.isin_now.get(held, held)
        return None


def normalize(
    records: Sequence[dict[str, str]], resolver: IsinResolver, as_of_date: date
) -> tuple[CorporateActionRecord, ...]:
    """Map raw equity records onto canonical actions, under the ISIN each instrument carries now.

    A record the resolver cannot place is left out and counted.
    """
    equity = EQUITY_SERIES["NSE"]
    actions: list[CorporateActionRecord] = []
    seen: set[tuple[str, str, date, str]] = set()
    outside: set[str] = set()

    for record in records:
        if record["series"] not in equity:
            continue
        ex_date = datetime.strptime(record["exDate"], EX_DATE_FORMAT).date()  # noqa: DTZ007
        isin = resolver.resolve(record["isin"], record["symbol"], ex_date)
        if isin is None:
            outside.add(record["isin"])
            continue
        subject = " ".join(record["subject"].split())

        for action_type, qualifier, ratio_from, ratio_to, amount in parse_subject(subject):
            seal = (isin, action_type, ex_date, qualifier)
            if seal in seen:
                continue
            seen.add(seal)
            actions.append(
                CorporateActionRecord(
                    isin=isin,
                    action_type=action_type,
                    ex_date=ex_date,
                    source_id=SOURCE_ID,
                    as_of_date=as_of_date,
                    qualifier=qualifier,
                    ratio_from=ratio_from,
                    ratio_to=ratio_to,
                    dividend_amount=amount,
                    purpose=subject if action_type == "unhandled" else None,
                )
            )

    if outside:
        logger.info(
            "nse corporate actions for instruments outside the tracked universe",
            extra={"source_id": SOURCE_ID, "isins": len(outside), "kept": len(actions)},
        )
    return tuple(actions)


def years(collected_on: date) -> list[tuple[date, date]]:
    """Every calendar year of ex-dates the venue has recorded or announced."""
    return calendar_years(FIRST_YEAR, collected_on)


class NseCorporateActions:
    """Reads every action the venue recorded with an ex-date inside a range, for every security."""

    source_id = SOURCE_ID

    def __init__(self, client: ThrottledClient, cache: DiskCache, base_url: str) -> None:
        self._client = client
        self._cache = cache
        self._base_url = base_url.rstrip("/")
        self._holds_cookie = False

    def url_for(self, first: date, last: date, segment: str = MAIN_BOARD) -> str:
        return (
            f"{self._base_url}/corporates-corporateActions?index={segment}"
            f"&from_date={first:%d-%m-%Y}&to_date={last:%d-%m-%Y}"
        )

    def fetch(self, first: date, last: date, collected_on: date) -> bytes:
        """Every segment's actions for the range, each segment's answer cached as it was served."""
        records = [
            record
            for segment, first_year in SEGMENTS
            if last.year >= first_year
            for record in parse_actions(self._segment(segment, first, last, collected_on))
        ]
        return json.dumps(records).encode()

    def set_aside(self, first: date, last: date, collected_on: date) -> None:
        """Keeps every segment's refused answer for a range still open apart, so it is asked again."""
        if last >= collected_on:
            for segment, _ in SEGMENTS:
                key = self._key(segment, first, last, collected_on)
                self._cache.set_aside(SOURCE_ID, key, CACHE_SUFFIX)

    @staticmethod
    def _key(segment: str, first: date, last: date, collected_on: date) -> str:
        key = range_key(first, last, collected_on)
        return key if segment == MAIN_BOARD else f"{segment}-{key}"

    def _segment(self, segment: str, first: date, last: date, collected_on: date) -> bytes:
        key = self._key(segment, first, last, collected_on)
        cached = self._cache.read(SOURCE_ID, key, CACHE_SUFFIX)
        if cached is not None:
            return cached

        payload = self._read(self.url_for(first, last, segment))
        # A response that is not the answer, such as a page served in its place, is never held.
        parse_actions(payload)
        self._cache.write(SOURCE_ID, key, CACHE_SUFFIX, payload)
        return payload

    def parse(self, payload: bytes) -> tuple[dict[str, str], ...]:
        return parse_actions(payload)

    def normalize(
        self, records: Sequence[dict[str, str]], resolver: IsinResolver, as_of_date: date
    ) -> tuple[CorporateActionRecord, ...]:
        return normalize(records, resolver, as_of_date)

    def _read(self, url: str) -> bytes:
        self._obtain_cookie()
        try:
            return self._client.get(url, REQUIRED_HEADERS)
        except SourceUnavailable:
            self._holds_cookie = False
            self._obtain_cookie()
            return self._client.get(url, REQUIRED_HEADERS)

    def _obtain_cookie(self) -> None:
        if self._holds_cookie:
            return
        self._client.get(FILINGS_PAGE)
        self._holds_cookie = True
