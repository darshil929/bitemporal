"""The marks of footnotes are told from the figures they follow."""

import io

import pdfplumber
import pytest

from fixtures.pdf import LEFT, pdf, ruled, text
from pipelines.document_tables import tables_of, without_footnotes

# The width of `12.65` as drawn.
FIGURE = 17.5


@pytest.mark.parametrize(
    ("note", "size", "above", "read"),
    [
        ("1", 4, 3, "12.65"),
        ("123", 4, 3, "12.65"),
        ("1", 7, 2, "12.651"),
        ("1", 7, 0, "12.651"),
        ("1", 4, 0, "12.651"),
        ("(a),", 4, 3, "12.65"),
        ("(1)(2)", 4, 3, "12.65"),
        ("*", 4, 3, "12.65*"),
        ("1000000", 4, 3, "12.651000000"),
        ("1", 4, 9, "1\n12.65"),
    ],
)
def test_a_small_raised_mark_is_a_footnote(note: str, size: int, above: int, read: str) -> None:
    drawn = text("12.65", 100, 500) + text(note, 100 + FIGURE, 500 + above, size)

    with pdfplumber.open(io.BytesIO(pdf(drawn))) as document:
        page = without_footnotes(document.pages[0])
        assert (page.extract_text(), page.page_number) == (read, 1)


def test_a_cell_is_read_without_its_footnote() -> None:
    table = ruled((("EPS", "NAV"), ("12.65", "40.00")), (60, 60))
    note = text("2", LEFT + 3 + FIGURE, 617, 4)

    with pdfplumber.open(io.BytesIO(pdf(table + note))) as document:
        ((_, row),) = tables_of(document.pages[0])
        assert [words for _, words in row] == ["12.65", "40.00"]


def test_small_print_beside_a_larger_blank_is_kept() -> None:
    drawn = text(" ", 98, 497, 12) + text("40.00", 101, 500, 6)

    with pdfplumber.open(io.BytesIO(pdf(drawn))) as document:
        assert without_footnotes(document.pages[0]).extract_text() == "40.00"


def test_a_mark_ends_with_the_word_it_stands_in() -> None:
    drawn = text("12.65", 100, 500) + text("1 40", 100 + FIGURE, 503, 4)

    with pdfplumber.open(io.BytesIO(pdf(drawn))) as document:
        assert without_footnotes(document.pages[0]).extract_text().split() == ["12.65", "40"]
