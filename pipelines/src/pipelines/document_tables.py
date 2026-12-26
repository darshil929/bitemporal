"""The tables of a document, whose cells are matched to their headings by where they stand."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from pdfplumber.page import Page

# Two cells stand in one column where they share more than this part of the narrower of the two.
OVERLAP = 0.5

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


def tables_of(page: Page) -> Iterator[list[list[Cell]]]:
    """Each table of a page as rows of the cells that hold words."""
    for table in page.find_tables():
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
