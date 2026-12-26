"""Peers in rows that are not drawn are read where the company's own row proves their cells."""

import io
from datetime import date

import pdfplumber
import pytest

from fixtures.pdf import Table, pdf, prose, ruled
from fixtures.price_basis import PEER_WIDTHS, PEERS
from pipelines.offer_earnings_reading import YearEarnings
from pipelines.offer_peer_rows_reading import read_named_peers, read_peer_rows
from pipelines.offer_peers_reading import PeersReading, UntrustedPeers

LATEST = YearEarnings(
    year_end=date(2026, 3, 31), basic="7.84", diluted="7.80", page=1, quote="Fiscal 2026"
)
HEADINGS = (
    "Name of the Company Revenue Face Value Closing Price P/E EPS (Basic) EPS (Diluted) RoNW (%) "
)
OWN = "Our Company 20,135.26 10 N.A N.A 7.84 7.80 23.96% "
BEGIN = "Indian listed peers "
FIRST = "First Engineering Company Limited 23,660.50 1 480.75 31.63 15.20 15.20 14.81% "
SECOND = "Second & Sons Ltd.** 5,187.20 1 633.30 63.52 10.07 9.97 17.42% "
THIRD = "Third Limited 5,187.20 1 51.17 14.98 3.63 3.35 10.15% "
LOSS = "Fourth (India) Limited 5,187.20 1 877.20 NA (3.90) (3.90) NA "
NOTES = "1. Audited statements of First Engineering Company Limited were submitted. "


def read(*texts: str) -> PeersReading:
    return read_peer_rows(texts, LATEST)


def names(reading: PeersReading) -> list[str]:
    return [peer.name for peer in reading.peers]


def test_the_rows_beneath_the_companys_own_are_read() -> None:
    reading = read("Cover", HEADINGS + OWN + BEGIN + FIRST + SECOND + NOTES)

    assert names(reading) == ["First Engineering Company Limited", "Second & Sons Ltd."]
    second = reading.peers[1]
    assert (second.price, second.basic, second.diluted, second.ratio, second.page) == (
        "633.30",
        "10.07",
        "9.97",
        "63.52",
        2,
    )


def test_a_peer_that_made_a_loss_has_no_ratio() -> None:
    lost = read(HEADINGS + OWN + BEGIN + FIRST + LOSS + NOTES).peers[1]

    assert (lost.name, lost.diluted, lost.ratio) == ("Fourth (India) Limited", "(3.90)", None)


@pytest.mark.parametrize(
    "last",
    [
        "Third Limited 5,187.20 51.17 14.98 3.63 3.35 10.15% ",
        "Third Limited 5,187.20 1 51.17 Loss 3.63 3.35 10.15% ",
        "Bharat Forge 5,187.20 1 51.17 14.98 3.63 3.35 10.15% ",
        "Our Company 5,187.20 1 51.17 15.27 3.35 3.35 10.15% ",
        "Third Limited Loss Fourth Limited 5,187.20 1 51.17 15.27 3.35 3.35 10.15% ",
        "Global peers Third Limited 5,187.20 1 51.17 15.27 3.35 3.35 10.15% ",
    ],
    ids=["a blank cell", "a word", "no legal form", "the company", "two names", "another group"],
)
def test_a_last_row_that_is_not_read_is_never_left_out_in_silence(last: str) -> None:
    with pytest.raises(UntrustedPeers, match="beneath"):
        read(HEADINGS + OWN + BEGIN + FIRST + SECOND + last + NOTES)


@pytest.mark.parametrize(
    "opening",
    [
        HEADINGS + SECOND,
        "24 Timken India 5,187.20 1 51.17 14.98 3.63 3.35 10.15% ",
        "Third LIMITED 5,187.20 1 51.17 14.98 3.63 3.35 10.15% ",
    ],
)
def test_a_table_that_goes_on_over_the_page_is_refused(opening: str) -> None:
    with pytest.raises(UntrustedPeers, match="beneath"):
        read(HEADINGS + OWN + BEGIN + FIRST, opening)


def test_a_date_beneath_the_peers_is_no_row() -> None:
    assert len(read(HEADINGS + OWN + BEGIN + FIRST + "As of March 31, 2026 and later").peers) == 1


def test_a_ratio_near_its_own_is_kept_where_the_others_prove_the_cells() -> None:
    assert len(read(HEADINGS + OWN + BEGIN + THIRD + FIRST + SECOND + NOTES).peers) == 3


@pytest.mark.parametrize(
    "rows",
    [
        THIRD + FIRST,
        THIRD + THIRD.replace("Third", "Fifth") + FIRST + SECOND,
        FIRST + SECOND + THIRD.replace("14.98", "12.98"),
        FIRST + LOSS.replace("(3.90)", "3.90"),
        FIRST.replace("480.75", "NA"),
        THIRD + LOSS + FIRST,
        LOSS,
    ],
    ids=[
        "one other",
        "two apart",
        "far apart",
        "no loss",
        "no price",
        "one other and a loss",
        "a loss alone",
    ],
)
def test_prices_that_do_not_prove_the_cells_are_refused(rows: str) -> None:
    with pytest.raises(UntrustedPeers, match="do not make the ratios|made no loss"):
        read(HEADINGS + OWN + BEGIN + rows + NOTES)


def test_the_companys_own_row_proves_the_cells_where_no_price_is_printed() -> None:
    words = (
        "At the Offer Price [-] Name of the Company Revenue Face Value P/E EPS (Basic) "
        "EPS (Diluted) RoNW (%) Own Food Limited 1,34,614.73 10 [-] 7.84 7.80 20.02% Listed Peers "
        "First Foods Limited 1,34,560.14 1 11.66 0.31 0.29 8.14% Source: reports"
    )
    peer = read(words).peers[0]

    assert (peer.price, peer.basic, peer.diluted, peer.ratio) == (None, "0.31", "0.29", "11.66")
    with pytest.raises(UntrustedPeers, match="made no loss"):
        read(words.replace("11.66", "NA"))


def test_a_sentence_above_the_headings_is_none_of_them() -> None:
    swapped = HEADINGS.replace("(Basic)", "(X)").replace("(Diluted)", "(Basic)")
    swapped = swapped.replace("(X)", "(Diluted)")

    with pytest.raises(UntrustedPeers, match="not told apart"):
        read("Basic EPS and Diluted EPS are as restated. " + swapped + OWN + BEGIN + FIRST)


def test_of_two_comparisons_the_one_with_the_earnings_known_is_read() -> None:
    """The first is of each company alone, and the second with its subsidiaries."""
    alone = OWN.replace("7.84 7.80", "7.50 7.50") + BEGIN + FIRST.replace("15.20", "15.19")

    reading = read(HEADINGS + alone + "Consolidated " + HEADINGS + OWN + BEGIN + FIRST + NOTES)
    assert [peer.basic for peer in reading.peers] == ["15.20"]


@pytest.mark.parametrize(
    ("texts", "why"),
    [
        ([HEADINGS + OWN.replace("7.80", "7.79") + BEGIN + FIRST], "0 comparisons"),
        ([HEADINGS + OWN + BEGIN + FIRST, "", HEADINGS + OWN + BEGIN + FIRST], "2 comparisons"),
        ([HEADINGS + OWN + BEGIN + "Bharat Forge 1 2 3 4 5 6 7"], "no row of a peer"),
        ([HEADINGS + OWN + BEGIN + FIRST + "Bharat Forge 1 1 633.30 63.52 1.07 9.97 1%"], "beneath"),
        (["Name of the Company P/E Basic " + OWN + BEGIN + FIRST], "headings"),
        ([HEADINGS + "in US$ " + OWN + BEGIN + FIRST], "headings"),
        ([HEADINGS.replace("Basic", "Dilutive").replace("(Diluted)", "Basic") + OWN + BEGIN + FIRST],
         "not told apart"),
        ([HEADINGS + OWN.replace("23.96%", "7.84 7.80") + BEGIN + FIRST], "no row of a peer"),
        ([HEADINGS + OWN.replace("23.96%", "7.84 7.80") + BEGIN + FIRST.replace("14.81%", "1 2")],
         "not told apart"),
        ([HEADINGS.replace("Closing Price", "Share price") + OWN.replace("N.A N.A", "N.A 59.68")
          + BEGIN + FIRST], "heading of the price"),
        ([HEADINGS.replace("Closing Price", "") + OWN + BEGIN + FIRST], "cell of the ratio"),
        ([HEADINGS + OWN + BEGIN + FIRST.replace("1 480.75", "480.75 480.75")], "do not make"),
        ([HEADINGS.replace("Name of the Company", "Basis:") + OWN + BEGIN + FIRST], "headings"),
    ],
    ids=["other earnings", "twice", "no company", "another row", "no diluted",
         "currency", "other order", "another count", "earnings twice", "another price", "two blanks",
         "two prices", "no name"],
)  # fmt: skip
def test_rows_that_are_not_proved_or_not_whole_are_refused(texts: list[str], why: str) -> None:
    with pytest.raises(UntrustedPeers, match=why):
        read(*texts)


ROWS = (
    "Name of the company Closing price P/E ratio Basic EPS Diluted EPS Our Company NA NA 7.84 7.80 "
    "Listed peers Nelco Limited 717.50 494.83 1.45 1.45 "
    "Allied Digital Services Ltd 102.56 16.41 6.30 6.25 Third Limited 51.17 14.98 3.63 3.35 "
)
APART = ("Third Limited", "51.17", "14.98", "3.63", "3.35")


def named(table: Table, latest: YearEarnings | None = LATEST, words: str = ROWS) -> PeersReading:
    with pdfplumber.open(io.BytesIO(pdf(prose() + ruled(table, PEER_WIDTHS)))) as opened:
        return read_named_peers(opened.pages, [words], latest)


def test_a_table_read_whole_is_not_searched_for_rows() -> None:
    assert names(named(PEERS)) == ["Nelco Limited", "Allied Digital Services Ltd"]


def test_a_table_short_of_a_peer_is_read_from_its_rows() -> None:
    reading = named((*PEERS, APART))

    assert (len(reading.peers), reading.refused) == (3, [])


@pytest.mark.parametrize(
    ("latest", "words"),
    [(None, ROWS), (LATEST, ROWS.replace("1.45", "1.46").replace("494.83", "491.44"))],
    ids=["no earnings known", "another figure"],
)
def test_a_table_short_of_a_peer_stands_where_its_rows_do_not_hold_it(
    latest: YearEarnings | None, words: str
) -> None:
    reading = named((*PEERS, APART), latest, words)

    assert (len(reading.peers), [name for name, _ in reading.refused]) == (2, ["Third Limited"])


def test_a_peer_the_table_refuses_is_not_lost_with_its_row() -> None:
    """The row of the words ends before one whose cells are not read there either."""
    unread = ("Third Limited", "51.17", "Loss", "3.63", "3.35")
    words = ROWS.replace("Third Limited 51.17 14.98 3.63 3.35 ", "Third Limited and others")

    reading = named((*PEERS, unread), words=words)
    assert [name for name, _ in reading.refused] == ["Third Limited"]


def test_the_reason_a_table_is_refused_is_kept() -> None:
    with pytest.raises(UntrustedPeers, match="the headings of the peers' table are not known"):
        named(((None, None),), words="Name of the company Peers P/E Basic EPS")
