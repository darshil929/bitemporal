"""What an offer document states of itself: whether it can be read, its company's registration and
the words of its first pages.

    python -m pipelines.offer_document_reading < document.pdf

reads one and prints what it found, which is how `read_apart` reads each.
"""

import io
import logging
import re
import resource
import subprocess
import sys
from collections.abc import Sequence

import pdfplumber
from pdfplumber.page import Page
from pydantic import BaseModel

from pipelines.sources.errors import SchemaDrift

# A prospectus of 600 pages takes about two seconds.
READ_WITHIN_SECONDS = 60.0
# Told not to look for modules in the folder it is started in.
COMMAND = [sys.executable, "-P", "-m", "pipelines.offer_document_reading"]

# The registration follows the company's name.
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
    """What was read of one document. A scanned one is not readable, and states nothing."""

    pages: int
    is_readable: bool
    registration: str | None = None
    opening: str = ""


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
            return OfferReading(pages=count, is_readable=False)
        registration = None
        opening = ""
        for page in document.pages[:FIRST_PAGES]:
            words = page.extract_text() or ""
            page.close()
            opening += f"{words}\n"
            if registration is None and (stated := REGISTRATION.search(words)):
                registration = stated[1]
    return OfferReading(pages=count, is_readable=True, registration=registration, opening=opening)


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
