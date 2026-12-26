"""Whether an offer document is a lender's or an insurer's, and the net assets each of its shares
holds.

The earnings of such a company rest on what it owns, so its price is compared by net asset value.
Its registration does not tell it from others, and the measures it reports do.
"""

import re
from collections.abc import Sequence
from datetime import date

from pipelines.offer_earnings_reading import DATED, FIGURE, date_of, number_of
from pipelines.offer_parts_reading import PrintedValue

# Measures that no company of another business reports of itself.
BUSINESSES = {
    "lender": re.compile(
        r"\bGNPA\b|\bgross (?:NPAs?|non[ -]?performing|stage 3)\b|\bnet interest margin\b|\bCRAR\b"
        r"|\bcapital to risk\b",
        re.IGNORECASE,
    ),
    "insurer": re.compile(
        r"\bsolvency ratio\b|\bgross (?:written|direct) premium|\bembedded value\b|\bincurred claims?\b",
        re.IGNORECASE,
    ),
}
# A document of another business names one on a page or two, of a lender it borrows from.
LEAST_PART = 0.05

NET_ASSETS = re.compile(r"\bnet asset value\b|\bNAV\b", re.IGNORECASE)
PER_SHARE = re.compile(
    r"(?:\bnet asset value\b|\bNAV\b)[^.]{0,30}\bper (?:equity )?share\b", re.IGNORECASE
)
DATED_FIGURE = re.compile(
    rf"(?:{DATED.pattern}) (?:(?:₹|rs\.?) ?)?(?P<figure>{FIGURE})(?![0-9%])", re.IGNORECASE
)
# Printed beside the net assets for the same years.
OTHERS = re.compile(r"\breturn on\b|\bRo\s?NW\b|\bearnings per\b|\bEPS\b", re.IGNORECASE)
# The characters after its heading that hold the table, and those after its name that hold a row.
TABLE, ROW = 300, 120


class UntrustedNetAssets(Exception):
    """Net assets that are not found, or can be read in more than one way."""


def read_business(texts: Sequence[str]) -> PrintedValue | None:
    """The business whose measures stand across the document, or none for any other."""
    for business, measures in BUSINESSES.items():
        named = [
            (page, stated)
            for page, words in enumerate(texts, 1)
            if (stated := measures.search(words))
        ]
        if len(named) > LEAST_PART * len(texts):
            page, stated = named[0]
            return PrintedValue(
                field="business", value=business, unit=None, page=page, quote=stated[0]
            )
    return None


def read_net_assets(texts: Sequence[str], year_end: date) -> PrintedValue:
    """The net asset value per share at the end of a year, printed again on another page."""
    found: dict[str, PrintedValue] = {}
    for page, words in enumerate(texts, 1):
        for heading in PER_SHARE.finditer(words):
            for stated in DATED_FIGURE.finditer(_beneath(words, heading, TABLE)):
                if _is_of(stated, year_end):
                    found.setdefault(
                        stated["figure"],
                        PrintedValue(
                            field="net_asset_value",
                            item=year_end.isoformat(),
                            value=stated["figure"],
                            unit="₹",
                            page=page,
                            quote=stated[0],
                        ),
                    )
    if not found:
        raise UntrustedNetAssets("the net asset value per share was not found")
    if len({number_of(value) for value in found}) > 1:
        raise UntrustedNetAssets("the net asset value per share is stated in more than one way")
    ((value, read),) = list(found.items())[:1]
    if not any(
        value in _beneath(words, named, ROW).split()
        for page, words in enumerate(texts, 1)
        if page != read.page
        for named in NET_ASSETS.finditer(words)
    ):
        raise UntrustedNetAssets(f"the net asset value per share is printed once: {value}")
    return read


def _beneath(words: str, heading: re.Match[str], reach: int) -> str:
    """The words after a heading, as far as the next measure."""
    return OTHERS.split(words[heading.end() : heading.end() + reach], maxsplit=1)[0]


def _is_of(stated: re.Match[str], year_end: date) -> bool:
    try:
        return date_of(stated) == year_end
    except ValueError:
        # A day no month has.
        return False
