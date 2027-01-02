"""What an offer document states of itself: whether it can be read, its company's registration, the
words of its first pages, how the offer divides, and what its price is based on.

    python -m pipelines.offer_document_reading < document.pdf

reads one and prints what it found, which is how `read_apart` reads each.
"""

import io
import logging
import re
import resource
import subprocess
import sys
from collections.abc import Iterator, Sequence

import pdfplumber
from pdfplumber.page import Page
from pydantic import BaseModel
from pypdfium2 import PdfDocument, PdfiumError

from pipelines.offer_cash_flow_reading import UntrustedCashFlow, read_cash_flow
from pipelines.offer_earnings_reading import UntrustedEarnings, YearEarnings, read_earnings
from pipelines.offer_net_assets_reading import (
    UntrustedNetAssets,
    read_business,
    read_net_assets,
)
from pipelines.offer_parts_reading import PrintedValue, UntrustedTable, read_parts
from pipelines.offer_peer_rows_reading import read_named_peers
from pipelines.offer_peers_reading import PeersReading, UntrustedPeers
from pipelines.offer_profit_reading import UntrustedProfit, read_profit, read_shares
from pipelines.sources.errors import SchemaDrift

# Raised with any change to what is read or how, so the values of each stand apart.
READER_VERSION = "4"

# A prospectus of 600 pages takes about three seconds.
READ_WITHIN_SECONDS = 60.0
# Told not to look for modules in the folder it is started in.
COMMAND = [sys.executable, "-P", "-m", "pipelines.offer_document_reading"]

# The registration and the offer's table follow the company's name.
FIRST_PAGES = 3
# A page of prose holds thousands of characters, and one that was scanned next to none.
READABLE_CHARACTERS = 200
SAMPLED_PAGES = 10

# Labelled as a corporate identity number, since a page can also print a banker's or a registrar's.
REGISTRATION = re.compile(
    r"(?i:identi(?:ty|fication)\s+number|\bCIN)\W{0,8}([LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6})\b"
)


class NoPages(SchemaDrift):
    """A file that opens as a document and holds nothing."""


class OfferReading(BaseModel, frozen=True):
    """What was read of one document, and why the offer's parts, its earnings or its peers were not.
    A scanned one is not readable, and states nothing."""

    pages: int
    is_readable: bool
    registration: str | None = None
    opening: str = ""
    values: tuple[PrintedValue, ...] = ()
    fault: str | None = None
    basis_faults: tuple[str, ...] = ()


def read_apart(payload: bytes) -> OfferReading:
    """Read a document in a process of its own, since a damaged or a hostile one can raise any error
    or never end."""
    try:
        finished = subprocess.run(
            COMMAND, input=payload, capture_output=True, timeout=READ_WITHIN_SECONDS, check=True
        )
    except subprocess.TimeoutExpired as error:
        raise SchemaDrift(
            f"offer document was not read within {READ_WITHIN_SECONDS:.0f} seconds"
        ) from error
    except subprocess.CalledProcessError as error:
        raise SchemaDrift(f"offer document cannot be read: {_cause(error)}") from error
    return OfferReading.model_validate_json(finished.stdout)


def _cause(error: subprocess.CalledProcessError) -> str:
    """The name of what was raised, whose own words can be the document's."""
    if error.returncode < 0:
        return f"ended by signal {-error.returncode}"
    *_, last = error.stderr.decode(errors="replace").strip().splitlines() or [""]
    return last.partition(":")[0].rpartition(".")[2] or f"exit {error.returncode}"


def read_offer(payload: bytes) -> OfferReading:
    """Read an offer document, closing each page once it is read, since an open one keeps its
    characters in memory."""
    with pdfplumber.open(io.BytesIO(payload)) as document:
        count = len(document.pages)
        if not count:
            raise NoPages("offer document holds no page")
        if not _is_readable(document.pages):
            return OfferReading(pages=count, is_readable=False, fault="its pages hold no text")
        registration, opening = None, ""
        values: tuple[PrintedValue, ...] | None = None
        fault = None
        for page in document.pages[:FIRST_PAGES]:
            words = page.extract_text() or ""
            opening += f"{words}\n"
            if registration is None and (stated := REGISTRATION.search(words)):
                registration = stated[1]
            if values is None and fault is None:
                try:
                    values = read_parts(page)
                except UntrustedTable as refusal:
                    fault = str(refusal)
            page.close()
        basis, basis_faults = _price_basis(document.pages, payload)
    if values is None and fault is None:
        fault = "no table of the offer was found"
    return OfferReading(
        pages=count,
        is_readable=True,
        registration=registration,
        opening=opening,
        values=(*(values or ()), *basis),
        fault=fault,
        basis_faults=tuple(basis_faults),
    )


def _price_basis(pages: Sequence[Page], payload: bytes) -> tuple[list[PrintedValue], list[str]]:
    """What the price is compared by, and what of it was not read. The pages that hold it are found
    by their text alone."""
    try:
        texts = _texts(payload)
    except PdfiumError:
        texts = []
    # A damaged document can be opened by one library and not by the other, or with fewer pages.
    if len(texts) != len(pages):
        return [], ["the text of its pages cannot be searched"]
    values: list[PrintedValue] = []
    faults: list[str] = []
    years: tuple[YearEarnings, ...] = ()
    try:
        years = read_earnings(pages, texts)
        values += (value for year in years for value in _of_year(year))
    except UntrustedEarnings as refusal:
        faults.append(str(refusal))
    try:
        shares = read_shares(texts)
        values.append(shares)
        if years:
            values += read_profit(texts, years, shares)
    except UntrustedProfit as refusal:
        faults.append(str(refusal))
    try:
        if business := read_business(texts):
            values.append(business)
            if years:
                values.append(read_net_assets(texts, years[0].year_end))
        elif years:
            # The cash of a lender goes out as it lends.
            values += read_cash_flow(texts, [year.year_end for year in years])
    except (UntrustedNetAssets, UntrustedCashFlow) as refusal:
        faults.append(str(refusal))
    try:
        peers = read_named_peers(pages, texts, years[0] if years else None)
    except UntrustedPeers as refusal:
        faults.append(str(refusal))
    else:
        values += _of_peers(peers)
        faults += (f"peer {name}: {why}" for name, why in peers.refused)
    return values, faults


def _texts(payload: bytes) -> list[str]:
    document = PdfDocument(payload)
    try:
        return [" ".join(page.get_textpage().get_text_range().split()) for page in document]
    finally:
        document.close()


def _of_year(year: YearEarnings) -> Iterator[PrintedValue]:
    for field, value in (("basic_eps", year.basic), ("diluted_eps", year.diluted)):
        yield PrintedValue(
            field=field,
            item=year.year_end.isoformat(),
            value=value,
            unit="₹",
            page=year.page,
            quote=year.quote,
        )


def _of_peers(reading: PeersReading) -> Iterator[PrintedValue]:
    if reading.none_listed is not None:
        page, words = reading.none_listed
        yield PrintedValue(field="listed_peers", value="none", unit=None, page=page, quote=words)
    for peer in reading.peers:
        for field, value, unit in (
            ("peer_price", peer.price, "₹"),
            ("peer_basic_eps", peer.basic, "₹"),
            ("peer_diluted_eps", peer.diluted, "₹"),
            ("peer_price_to_earnings", peer.ratio, None),
            ("peer_net_asset_value", peer.net_assets, "₹"),
        ):
            if value is not None:
                yield PrintedValue(
                    field=field,
                    item=peer.name,
                    value=value,
                    unit=unit,
                    page=peer.page,
                    quote=peer.quote,
                )
    if reading.peers and reading.refused:
        # The others are no whole comparison without it.
        yield PrintedValue(
            field="unread_peers",
            value=str(len(reading.refused)),
            unit=None,
            page=reading.peers[-1].page,
            quote="; ".join(name for name, _ in reading.refused),
        )


def _is_readable(pages: Sequence[Page]) -> bool:
    """Whether most of the pages sampled across a document hold text."""
    sampled = pages[:: max(1, len(pages) // SAMPLED_PAGES)][:SAMPLED_PAGES]
    held = 0
    for page in sampled:
        held += len(page.extract_text() or "") >= READABLE_CHARACTERS
        page.close()
    return held * 2 > len(sampled)


if __name__ == "__main__":
    # A damaged page can log a line for each of its operators. The limit ends a process whose parent
    # is gone.
    logging.disable(logging.CRITICAL)
    allowed = int(READ_WITHIN_SECONDS)
    resource.setrlimit(resource.RLIMIT_CPU, (allowed, allowed))
    sys.stdout.buffer.write(read_offer(sys.stdin.buffer.read()).model_dump_json().encode())
