"""The earnings per share a company prints for its last three financial years.

They stand in the section on the basis of the price, each year with a weight of 3, 2 or 1 and their
weighted average beneath. The boxes of the table are not always drawn, so its lines are read. The
years are kept where they make the average printed, which a misread figure does not.
"""

import calendar
import re
from collections.abc import Iterator, Sequence
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Any

from pdfplumber.page import Page
from pydantic import BaseModel

from pipelines.document_tables import without_footnotes

WEIGHTS = (3, 2, 1)
# Each year's figure and their average are rounded to two decimals.
ROUNDED = Decimal("0.01")

# A loss is printed between brackets.
FIGURE = r"\(?-?[0-9][0-9,]*\.[0-9]{2}\)?"
MARKS = r"(?:[\^*#@$]|\([0-9]\))*"
YEAR_ROW = re.compile(
    rf"(?P<label>.*?20[0-9]{{2}}(?:-[0-9]{{2}})?){MARKS}\s+(?P<first>{FIGURE}){MARKS}"
    rf"(?:\s+(?P<second>{FIGURE}){MARKS})?\s+(?P<weight>[123])"
)
# Other averages are weighted too, such as that of the number of shares.
AVERAGE_ROW = re.compile(
    r"(?:total )?weighted average(?: EPS)?(?: \((?:in )?(?:₹|rs\.?|inr)\))?"
    r"(?: (?:for|of) [a-z ]{0,40}(?:years?|fiscals?|periods?))?[^a-z0-9(]*"
    rf"(?P<first>{FIGURE}){MARKS}(?:\s+(?P<second>{FIGURE}){MARKS})?[\s\-\u2013]*",
    re.IGNORECASE,
)
EARNINGS = re.compile(r"\bEPS\b|\bearnings? ?(?:/ ?\(?loss(?:es)?\)?)? ?per\b", re.IGNORECASE)
# Printed for the same years, with the same weights.
RETURN = re.compile(r"\breturn on\b|\bRo\s?(?:NW|E|CE)\b|net[\s-]*worth", re.IGNORECASE)
# The lines above the first year that can hold the headings of its columns, and every word those are
# written in. Any other word names something else.
HEADING_LINES = 3
JOINS = ("&", "and", "/")
HEADING_WORDS = frozenset(
    {
        "restated",
        "basic",
        "diluted",
        "eps",
        "earning",
        "earnings",
        "loss",
        "per",
        "equity",
        "share",
        "shares",
        "in",
        "rs",
        "rupees",
        "inr",
        "₹",
        "weight",
        "weights",
        "weightage",
        "assigned",
        "year",
        "years",
        "period",
        "periods",
        "ended",
        "financial",
        "fiscal",
        "fiscals",
        "particular",
        "particulars",
        "for",
        "the",
        "as",
        "at",
        "on",
        "&",
        "and",
        "/",
    }
)
# The lines above an average that hold its table, where the labels of its years are broken in two.
TABLE_LINES = 9
PART_OF_YEAR = re.compile(r"\bmonths?\b|\bquarter|\bhalf\b", re.IGNORECASE)

MONTHS = {name.lower(): at for at, name in enumerate(calendar.month_name) if name}
MONTH = "|".join(MONTHS)
DATED = re.compile(
    rf"(?P<month>{MONTH}) (?P<day>[0-9]{{1,2}}), ?(?P<year>20[0-9]{{2}})"
    rf"|(?P<day_first>[0-9]{{1,2}}) (?P<month_next>{MONTH}),? (?P<year_last>20[0-9]{{2}})",
    re.IGNORECASE,
)
YEARLY = re.compile(r"(?:fiscal|financial year|fy)? ?20([0-9]{2})(?:-([0-9]{2}))?", re.IGNORECASE)
# The definition is the document's own, and not that of another company it names.
YEAR_DEFINED = re.compile(
    r"(?:fiscal|financial year|\bFY\b)"
    r"(?:(?!calendar|promoter|subsidiar|\b(?:limited|ltd|inc|llc|llp)\b).){0,160}?"
    r"(?:12|twelve)[- ]*months?(?: period)? end(?:ed|ing)(?: on)?"
    rf" ({MONTH}) ([0-9]{{1,2}}),? (?:of|on) (?:that|such|each|every|the (?:same|particular|relevant))\b",
    re.IGNORECASE,
)


class YearEarnings(BaseModel, frozen=True):
    """The earnings per share of one financial year, as printed."""

    year_end: date
    basic: str
    diluted: str
    page: int
    quote: str


class UntrustedEarnings(Exception):
    """Earnings that can be read in more than one way, or contradict each other."""


def holds_earnings(words: str) -> bool:
    """Whether a page can hold the table, told from its text alone."""
    return bool(
        EARNINGS.search(words)
        and re.search(r"weighted\s+average", words, re.IGNORECASE)
        and re.search(r"\bweight(?:age|s)?\b", words, re.IGNORECASE)
    )


def read_earnings(pages: Sequence[Page], texts: Sequence[str]) -> tuple[YearEarnings, ...]:
    """The earnings of the last three financial years, the latest first."""
    found = []
    for page, words in zip(pages, texts, strict=True):
        if holds_earnings(words):
            found += list(_tables(without_footnotes(page), texts))
            page.close()
    if not found:
        raise UntrustedEarnings("no table of the earnings per share was found")
    if (
        len({tuple((year.year_end, year.basic, year.diluted) for year in table) for table in found})
        > 1
    ):
        raise UntrustedEarnings("the earnings per share are stated in more than one way")
    return found[0]


def _tables(page: Page, texts: Sequence[str]) -> Iterator[tuple[YearEarnings, ...]]:
    lines = page.extract_text_lines(return_chars=False)
    for at, line in enumerate(lines):
        average = AVERAGE_ROW.fullmatch(line["text"].strip())
        rows = [YEAR_ROW.fullmatch(above["text"].strip()) for above in lines[max(0, at - 3) : at]]
        if average is None:
            continue
        if len(rows) != len(WEIGHTS) or None in rows:
            words = " ".join(line["text"] for line in lines[max(0, at - TABLE_LINES) : at])
            if EARNINGS.search(words) and not RETURN.search(words):
                raise UntrustedEarnings("the years above an average cannot be read")
            continue
        above = lines[max(0, at - 3 - HEADING_LINES) : at - 3]
        words = " ".join(line["text"] for line in above)
        if RETURN.search(words) or not EARNINGS.search(words):
            continue
        heading = _heading(above)
        years = [row for row in rows if row is not None]
        is_joint = _is_joint(page, heading, lines[at - 3], years)
        _check_average(years, average, is_joint=is_joint)
        read = [
            YearEarnings(
                year_end=_year_end(row["label"], texts),
                basic=row["first"],
                diluted=row["first"] if is_joint else row["second"],
                page=page.page_number,
                quote=" ".join(row[0].split()),
            )
            for row in sorted(years, key=lambda row: row["weight"], reverse=True)
        ]
        _check_years(read)
        yield tuple(read)


def _heading(above: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The lines next above the first year that are written in the words of a heading alone."""
    heading: list[dict[str, Any]] = []
    for line in reversed(above):
        if not HEADING_WORDS.issuperset(_parts(line["text"])):
            break
        heading.insert(0, line)
    if not heading:
        raise UntrustedEarnings(f"a heading is not known: {above[-1]['text']!r}")
    return heading


def _parts(text: str) -> list[str]:
    """The words of a heading and the signs that mean something in one. Two can be joined, as in
    `Basic/Diluted`, or stand between brackets."""
    return re.findall(r"[^\W\d_]+|[&/₹%$]", text.lower())


def _is_joint(
    page: Page,
    heading: Sequence[dict[str, Any]],
    first_year: dict[str, Any],
    years: Sequence[re.Match[str]],
) -> bool:
    """Whether one figure stands for both kinds, each year holding the same count of figures."""
    counts = {row["second"] is None for row in years}
    if len(counts) > 1:
        raise UntrustedEarnings("the years do not hold the same figures")
    named = [
        (part, word["x0"])
        for word in _words_between(page, heading[0], heading[-1])
        for part in _parts(word["text"])
    ]
    # The title of the section names both kinds too, above the headings that count.
    last = {name: at for at, (name, _) in enumerate(named) if name in ("basic", "diluted")}
    at = last.get("basic")
    is_one_name = at is not None and last.get("diluted") == at + 2 and named[at + 1][0] in JOINS
    if counts == {True}:
        if not is_one_name:
            raise UntrustedEarnings("one figure stands for each year, of a kind not named")
        return True
    *_, basic, diluted, _ = _words_between(page, first_year, first_year)
    # A figure stands anywhere under its heading, which begins its column.
    starts = [
        named[at - 1][1] if at and named[at - 1][0] == "restated" else named[at][1]
        for at in (last.get("basic"), last.get("diluted"))
        if at is not None
    ]
    if (
        is_one_name
        or len(starts) < len(("basic", "diluted"))
        or not starts[0] <= _middle(basic) < starts[1] <= _middle(diluted)
    ):
        raise UntrustedEarnings("the basic and the diluted figure are not told apart")
    return False


def _words_between(page: Page, first: dict[str, Any], last: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        word
        for word in page.extract_words()
        if first["top"] - 1 <= word["top"] and word["bottom"] <= last["bottom"] + 1
    ]


def _middle(word: dict[str, Any]) -> float:
    return float(word["x0"] + word["x1"]) / 2


def _check_average(
    years: Sequence[re.Match[str]], average: re.Match[str], *, is_joint: bool
) -> None:
    if sorted((int(row["weight"]) for row in years), reverse=True) != list(WEIGHTS):
        raise UntrustedEarnings("the years are not weighted 3, 2 and 1")
    # One average is printed where both kinds have the same.
    kinds = [("first", average["first"])]
    if not is_joint:
        kinds.append(("second", average["second"] or average["first"]))
    for kind, printed in kinds:
        made = sum(number_of(row[kind]) * int(row["weight"]) for row in years) / Decimal(
            sum(WEIGHTS)
        )
        if abs(made - number_of(printed)) > ROUNDED:
            raise UntrustedEarnings(f"the years do not make the average printed: {printed}")


def _check_years(years: Sequence[YearEarnings]) -> None:
    ends = [year.year_end for year in years]
    if any(_year_before(later) != earlier for later, earlier in pairwise(ends)):
        raise UntrustedEarnings("the years do not follow each other")


def _year_end(label: str, texts: Sequence[str]) -> date:
    """The last day of a year, from its own label or from how the document defines its years."""
    unknown = UntrustedEarnings(f"the last day of a year is not known: {label!r}")
    if PART_OF_YEAR.search(label):
        raise unknown
    try:
        dates = [date_of(stated) for stated in DATED.finditer(label)]
        if not dates and (defined := _defined_end(label, texts)):
            dates = [defined]
    except ValueError as error:
        raise unknown from error
    if not dates:
        raise unknown
    *first, last = dates
    # A year can be printed from its first day to its last.
    if first and first != [_year_before(last) + timedelta(days=1)]:
        raise unknown
    return last


def date_of(stated: re.Match[str]) -> date:
    month = stated["month"] or stated["month_next"]
    day = stated["day"] or stated["day_first"]
    return date(int(stated["year"] or stated["year_last"]), MONTHS[month.lower()], int(day))


def _defined_end(label: str, texts: Sequence[str]) -> date | None:
    """The end of a year such as `Fiscal 2026` or `FY 2025-26`, where one definition is given."""
    named = YEARLY.fullmatch(label.strip())
    defined = {
        (month.lower(), day) for words in texts for month, day in YEAR_DEFINED.findall(words)
    }
    if named is None or len(defined) != 1:
        return None
    begun, ended = int(named[1]), named[2]
    if ended is not None and int(ended) != begun + 1:
        return None
    ((month, day),) = defined
    return date(2000 + int(ended or begun), MONTHS[month], int(day))


def _year_before(day: date) -> date:
    return date(day.year - 1, day.month, day.day)


def number_of(value: str) -> Decimal:
    number = Decimal(value.strip("()").replace(",", ""))
    return -number if value.startswith("(") else number
