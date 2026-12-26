"""The tables of a document, whose cells are matched to their headings by where they stand."""

import re
from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from pdfplumber.page import Page

# Two cells stand in one column where they share more than this part of the narrower of the two.
OVERLAP = 0.5
# A footnote's mark is less than this part of the size of the character it follows, and stands
# higher by more than this part of it.
SMALLER, RAISED = 0.8, 0.1
# And begins within so many points of where that one ends.
BESIDE = 2
# Less than the width of a space, as a part of the size of a character.
SPACE = 0.2
# The characters of a mark that read as part of what they follow, and how many the longest has, such
# as `(1)(2)`. A star stays, since it is printed for the reader of the figure.
MARK = re.compile(r"[0-9a-z(),]")
LONGEST_MARK = 6

type Place = tuple[float, float]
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


def without_footnotes(page: Page) -> Page:
    """A page without the small raised marks of its footnotes, whose digits read as those of the
    figure they follow."""
    # Characters can be drawn in any order, so each is found by the point it ends at.
    ending: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for char in page.chars:
        if not char["text"].isspace():
            ending[round(char["x1"])].append(char)
    # Each mark by the place of its first character, since a long one is a line of small print.
    marks: dict[Place, list[Place]] = {}
    begun: dict[Place, Place] = {}
    for char in sorted(page.chars, key=lambda char: float(char["x0"])):
        if MARK.fullmatch(char["text"]) is None:
            continue
        near = [
            before
            for at in range(round(char["x0"]) - BESIDE, round(char["x0"]) + BESIDE + 1)
            for before in ending[at]
        ]
        place = (char["x0"], char["top"])
        first = next((begun[_place(each)] for each in near if _goes_on(char, each, begun)), None)
        if first is None and any(
            _place(each) not in begun and _is_raised(char, each) for each in near
        ):
            first = place
        if first is not None:
            begun[place] = first
            marks.setdefault(first, []).append(place)
    raised = {place for mark in marks.values() if len(mark) <= LONGEST_MARK for place in mark}
    return page.filter(
        lambda drawn: drawn["object_type"] != "char" or (drawn["x0"], drawn["top"]) not in raised
    )


def _place(char: dict[str, Any]) -> Place:
    return char["x0"], char["top"]


def _goes_on(char: dict[str, Any], before: dict[str, Any], begun: dict[Place, Place]) -> bool:
    """Whether a character is the next of a mark, with no space between."""
    return (
        _place(before) in begun
        and before["top"] == char["top"]
        and abs(char["x0"] - before["x1"]) < SPACE * char["size"]
    )


def _is_raised(char: dict[str, Any], before: dict[str, Any]) -> bool:
    return bool(
        char["size"] < SMALLER * before["size"]
        and char["bottom"] < before["bottom"] - RAISED * before["size"]
        and char["bottom"] > before["top"]
    )


def tables_of(page: Page) -> Iterator[list[list[Cell]]]:
    """Each table of a page as rows of the cells that hold words."""
    for table in without_footnotes(page).find_tables():
        yield [
            [
                (box, words_of(text))
                for box, text in zip(row.cells, texts, strict=False)
                if box is not None and words_of(text)
            ]
            for row, texts in zip(table.rows, table.extract(), strict=True)
        ]


def words_of(text: str | None) -> str:
    return " ".join((text or "").split())


def column_of(cell: Column, columns: Sequence[Column]) -> Column | None:
    """The column a cell stands in, or none where it lies mostly outside every one."""
    column = max(columns, key=cell.shared_with, default=None)
    return column if column is not None and column.holds(cell) else None
