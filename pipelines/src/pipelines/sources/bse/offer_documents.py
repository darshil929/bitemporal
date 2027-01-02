"""BSE's list of offer documents, and the files it names.

The list gives each company's draft, red herring prospectus and prospectus, by the company's name
alone. It holds mainboard issues; those of the SME platform are absent. Each day's list is held, so
one that cannot be asked gives way to the newest held from a day before.
"""

import hashlib
import json
import re
from datetime import date, datetime
from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel

from pipelines.india_clock import INDIA
from pipelines.sources.bse.api import REQUIRED_HEADERS
from pipelines.sources.cache import DiskCache
from pipelines.sources.client import ThrottledClient
from pipelines.sources.errors import NotPublished, SchemaDrift
from pipelines.sources.payload import decoded

SOURCE_ID = "bse_offer_documents"
FILES_URL = "https://www.bseindia.com/corporates/download"
# The host of the files answers any client, so it is told only that a program asks.
FILE_HEADERS = {"User-Agent": "document-reader/1.0"}
# The largest seen is 25 MB, sent without a pause of its own.
FILE_TIMEOUT_SECONDS = 120.0

# A whole PDF names its end within its last bytes. One cut short can still open, with fewer pages.
END_WITHIN = 2048

DocumentKind = Literal["drhp", "rhp", "prospectus"]
COLUMNS: dict[str, DocumentKind] = {
    "DRHP_Doc": "drhp",
    "Red_Herring_Prospectus": "rhp",
    "Prospectus": "prospectus",
}
# The time in India a file was put on the exchange's site ends its name. Older names carry none.
UPLOADED = re.compile(r"_([0-9]{14})\.pdf", re.IGNORECASE)
# The key a day's list is held under.
HELD_LIST = re.compile(r"list-as-of-([0-9]{4})([0-9]{2})([0-9]{2})")
# The issue list and the document list write a company's form differently.
COMPANY_FORMS = frozenset({"limited", "ltd", "private", "pvt"})


class OfferDocument(BaseModel, frozen=True):
    """One document of a company, with the time it was published where its name states one."""

    company: str
    kind: DocumentKind
    path: str
    published_at: datetime | None


def company_key(name: str) -> str:
    """A company's name without its case, its punctuation and its legal form."""
    words = re.sub(r"[^a-z0-9]+", " ", name.lower().replace("&", " and ")).split()
    return " ".join(word for word in words if word not in COMPANY_FORMS)


def parse_documents(payload: bytes) -> tuple[OfferDocument, ...]:
    """Read every document of the list. One served as an archive in place of a PDF is left out."""
    try:
        document = json.loads(decoded(payload, "offer document list"))
    except json.JSONDecodeError as error:
        raise SchemaDrift("offer document list is not json") from error
    rows = document.get("table") if isinstance(document, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise SchemaDrift("offer document list holds no table of records")
    if not rows:
        raise NotPublished("offer document list names no company")
    missing = {name for row in rows for name in ("Scrip_Name", *COLUMNS) if name not in row}
    if missing:
        raise SchemaDrift(f"offer document list is missing {', '.join(sorted(missing))}")
    return tuple(
        OfferDocument(
            company=" ".join(str(row["Scrip_Name"]).split()),
            kind=kind,
            path=path,
            published_at=_published_at(path),
        )
        for row in rows
        for column, kind in COLUMNS.items()
        if (path := str(row[column] or "").strip()).lower().endswith(".pdf")
    )


def _published_at(path: str) -> datetime | None:
    stated = UPLOADED.search(path)
    if stated is None:
        return None
    try:
        return datetime.strptime(stated[1], "%Y%m%d%H%M%S").replace(tzinfo=INDIA)
    except ValueError:
        return None


def _file_key(document: OfferDocument) -> str:
    return hashlib.sha256(document.path.encode()).hexdigest()


class BseOfferDocuments:
    """Reads the list once a day, and each file once."""

    source_id = SOURCE_ID

    def __init__(self, client: ThrottledClient, cache: DiskCache, base_url: str) -> None:
        self._client = client
        self._cache = cache
        self._base_url = base_url.rstrip("/")

    def fetch_list(self, asked_on: date) -> bytes:
        key = f"list-as-of-{asked_on:%Y%m%d}"
        cached = self._cache.read(SOURCE_ID, key, ".json")
        if cached is not None:
            return cached
        payload = self._client.get(f"{self._base_url}/Pubissues_IPODRHP_par_ng/w", REQUIRED_HEADERS)
        # A page served in place of the list is never held.
        parse_documents(payload)
        self._cache.write(SOURCE_ID, key, ".json", payload)
        return payload

    def held_list(self, asked_on: date) -> tuple[date, tuple[OfferDocument, ...]] | None:
        """The newest list held from a day before, with its day; none where no list is held."""
        days = [
            date(*(int(part) for part in found.groups()))
            for key in self._cache.partitions(SOURCE_ID, ".json")
            if (found := HELD_LIST.fullmatch(key))
        ]
        earlier = [day for day in days if day < asked_on]
        if not earlier:
            return None
        day = max(earlier)
        payload = self._cache.read(SOURCE_ID, f"list-as-of-{day:%Y%m%d}", ".json")
        return None if payload is None else (day, parse_documents(payload))

    def set_aside(self, document: OfferDocument) -> None:
        """Keep a file that could not be read under another name, so it is fetched again. The second
        copy stands, since a file served twice alike is the exchange's own."""
        key = _file_key(document)
        if not self._cache.path_for(SOURCE_ID, f"{key}.refused-1", ".pdf").is_file():
            self._cache.set_aside(SOURCE_ID, key, ".pdf")

    def fetch_file(self, document: OfferDocument) -> bytes:
        key = _file_key(document)
        cached = self._cache.read(SOURCE_ID, key, ".pdf")
        if cached is not None:
            return cached
        url = f"{FILES_URL}/{quote(document.path)}"
        payload = self._client.get(url, FILE_HEADERS, read_timeout_seconds=FILE_TIMEOUT_SECONDS)
        # The exchange answers a missing file with its home page under HTTP 200.
        if not payload.startswith(b"%PDF"):
            raise SchemaDrift(f"{document.path} is not a pdf")
        if b"%%EOF" not in payload[-END_WITHIN:]:
            raise SchemaDrift(f"{document.path} was served without its end")
        self._cache.write(SOURCE_ID, key, ".pdf", payload)
        return payload
