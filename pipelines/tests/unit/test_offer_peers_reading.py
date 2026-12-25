"""The listed peers of a prospectus are read, each figure from under its own heading."""

import io
from collections.abc import Sequence

import pdfplumber
import pytest

from fixtures.pdf import Table, pdf, prose, ruled
from pipelines.offer_peers_reading import PeersReading, UntrustedPeers, read_peers

WIDTHS = (130, 60, 70, 60, 60, 60, 60)
HEADINGS = (
    "Name of the company",
    "Face value",
    "Closing price",
    "P/E ratio",
    "EPS (Basic)",
    "EPS (Diluted)",
    "NAV",
)
ISSUER = ("Our Company", "5", "NA", "NA", "6.10", "6.10", "30.00")
BEGIN = ("Listed Peers", None, None, None, None, None, None)
FIRST = ("First Limited*", "10", "1,100.00", "22.00", "50.50", "50.00", "300.00")
SECOND = ("Second Limited", "2", "90.00", "9.00", "10.00", "9.80", "40.00")
NOTE = ("Source: the annual reports of the companies above.", None, None, None, None, None, None)


def read(*tables: Table, words: str = "") -> PeersReading:
    """Read tables, each on a page of its own."""
    document = pdf(*(prose(words) + ruled(rows, WIDTHS[: len(rows[0])]) for rows in tables))
    with pdfplumber.open(io.BytesIO(document)) as opened:
        return read_peers(opened.pages, [page.extract_text() for page in opened.pages])


def names(reading: PeersReading) -> list[str]:
    return [peer.name for peer in reading.peers]


def test_the_peers_are_read_and_the_company_itself_is_not() -> None:
    reading = read((HEADINGS, ISSUER, BEGIN, FIRST, SECOND, NOTE))

    assert (names(reading), reading.refused) == (["First Limited", "Second Limited"], {})
    first = reading.peers[0]
    assert (first.price, first.basic, first.diluted, first.ratio, first.page) == (
        "1,100.00",
        "50.50",
        "50.00",
        "22.00",
        1,
    )


def test_a_table_goes_on_over_the_next_page() -> None:
    assert names(read((HEADINGS, ISSUER, BEGIN, FIRST), (HEADINGS, SECOND))) == [
        "First Limited",
        "Second Limited",
    ]


def test_the_company_alone_is_not_taken_for_a_peer() -> None:
    """Its own row can stand on one page and its peers on the next."""
    offered = ("Our Company", "5", "122.00", "20.00", "6.10", "6.10", "30.00")

    reading = read((HEADINGS, offered), (HEADINGS, BEGIN, FIRST), words="Its peers follow.")
    assert names(reading) == ["First Limited"]


def test_the_kinds_of_earnings_can_stand_under_one_heading() -> None:
    above = (*HEADINGS[:4], "EPS (Rs.)", None, "NAV")
    beneath = ("", "", "", "", "Basic", "Diluted", "")

    peer = read((above, beneath, ISSUER, BEGIN, FIRST)).peers[0]
    assert (peer.basic, peer.diluted) == ("50.50", "50.00")


def test_one_figure_stands_for_both_kinds_where_the_heading_says_so() -> None:
    def joined(row: Sequence[str | None]) -> tuple[str | None, ...]:
        return (*row[:4], *row[5:])

    headings = (*HEADINGS[:4], "Basic & Diluted EPS", "NAV")
    peer = read((headings, joined(ISSUER), joined(BEGIN), joined(FIRST))).peers[0]
    assert (peer.basic, peer.diluted) == ("50.00", "50.00")


@pytest.mark.parametrize(
    ("rows", "words", "fault"),
    [
        ((HEADINGS,), "The listed peers follow.", "not drawn as a table"),
        ((("Period", "NAV"), ("March 31, 2026", "30.00")), "", "no table of listed peers"),
        (
            ((*HEADINGS[:4], "EPS (Basic)", "EPS (Basic)", "NAV"), BEGIN, FIRST),
            "Diluted EPS",
            "no table of listed peers",
        ),
        (((*HEADINGS[:6], "Forward P/E"), BEGIN, FIRST), "", "no table of listed peers"),
    ],
)
def test_a_document_without_peers_that_can_be_read_says_why(
    rows: Table, words: str, fault: str
) -> None:
    with pytest.raises(UntrustedPeers, match=fault):
        read(rows, words=words)
