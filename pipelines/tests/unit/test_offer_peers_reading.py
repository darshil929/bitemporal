"""A listed peer is kept where its price over its earnings makes the ratio printed beside them."""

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
OTHER = (("Period", "NAV"), ("March 31, 2026", "30.00"))
SECOND = ("Second Limited", "2", "90.00", "9.00", "10.00", "9.80", "40.00")
LOSS = ("Third Limited", "10", "877.20", "NA", "(3.90)", "(3.90)", "138.42")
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

    assert (names(reading), reading.refused) == (["First Limited", "Second Limited"], [])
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

    headings = (*HEADINGS[:4], "Basic & Diluted\nEPS", "NAV")
    peer = read((headings, joined(ISSUER), joined(BEGIN), joined(FIRST))).peers[0]
    assert (peer.basic, peer.diluted) == ("50.00", "50.00")


def test_a_peer_that_made_a_loss_has_no_ratio() -> None:
    reading = read((HEADINGS, ISSUER, BEGIN, LOSS))

    assert (reading.peers[0].basic, reading.peers[0].ratio) == ("(3.90)", None)


@pytest.mark.parametrize(
    ("changed", "fault"),
    [
        ({3: "21.50"}, "does not make the ratio printed: 21.50"),
        ({2: "NA"}, "its price is not printed: 'NA'"),
        ({4: "[-]"}, "its basic is not printed"),
        ({3: "NA"}, "its ratio is not printed: 'NA'"),
        ({3: "[-]", 4: "(3.90)", 5: "(3.90)"}, "its ratio is not printed"),
        ({4: "(50.50)", 5: "(50.00)"}, "does not make the ratio printed"),
        ({4: "0.005", 5: "0.005"}, "its basic is not printed: '0.005'"),
        ({4: "50.501"}, "its basic is not printed: '50.501'"),
        ({3: "22.03"}, "does not make the ratio printed: 22.03"),
        ({3: "NA", 4: "(50.50)"}, "its ratio is not printed: 'NA'"),
        ({3: "22.002"}, "its ratio is not printed: '22.002'"),
        ({4: "300.00"}, "too far apart"),
        ({4: "20.00"}, "too far apart"),
        ({2: "$1,100.00"}, "its price is not printed: '$1,100.00'"),
        ({3: "(22.00)"}, "does not make the ratio printed: (22.00)"),
        ({3: "21.4"}, "does not make the ratio printed: 21.4"),
    ],
)
def test_a_peer_that_contradicts_itself_costs_itself_alone(
    changed: dict[int, str], fault: str
) -> None:
    peer = tuple(changed.get(at, cell) for at, cell in enumerate(FIRST))
    reading = read((HEADINGS, ISSUER, BEGIN, peer, SECOND))

    assert names(reading) == ["Second Limited"]
    ((refused, why),) = reading.refused
    assert refused == "First Limited" and fault in why


@pytest.mark.parametrize(
    ("rows", "words", "fault"),
    [
        ((HEADINGS,), "The listed peers follow.", "not drawn as a table"),
        ((("Period", "NAV"), ("March 31, 2026", "30.00")), "", "no table of listed peers"),
        (
            ((*HEADINGS[:4], "EPS (Basic)", "EPS (Basic)", "NAV"), BEGIN, FIRST),
            "Diluted EPS",
            "headings of the peers' table are not known",
        ),
        (((*HEADINGS[:6], "Forward P/E"), BEGIN, FIRST), "", "table are not known"),
    ],
)
def test_a_document_without_peers_that_can_be_read_says_why(
    rows: Table, words: str, fault: str
) -> None:
    with pytest.raises(UntrustedPeers, match=fault):
        read(rows, words=words)


def test_a_peer_stated_twice_with_other_earnings_is_refused() -> None:
    """Such as in one table of the companies alone and in another of their groups."""
    group = ("First Ltd.(1)", "10", "1,100.00", "20.00", "55.20", "55.00", "310.00")

    assert names(read((HEADINGS, BEGIN, FIRST), (HEADINGS, BEGIN, FIRST))) == ["First Limited"]
    with pytest.raises(UntrustedPeers, match="more than one way: 'First Ltd.'"):
        read((HEADINGS, BEGIN, FIRST), (HEADINGS, BEGIN, group))


def test_two_cells_under_one_heading_refuse_the_peer() -> None:
    """Drawn by hand, since a ruled table gives each heading one cell."""
    wide = (*HEADINGS[:2], "Closing price", None, *HEADINGS[4:])
    above = (*wide[:4], "EPS (Basic)", "EPS (Diluted)", "P/E ratio")
    peer = ("First Limited", "10", "1,100.00", "900.00", "50.50", "50.00", "22.00")

    reading = read((above, BEGIN, peer))
    assert reading.refused == [("First Limited", "two cells stand under its price")]


def test_a_row_that_names_no_company_is_not_passed_over() -> None:
    unnamed = ("*", *FIRST[1:])
    reading = read((HEADINGS, ISSUER, BEGIN, unnamed, unnamed, SECOND))

    assert names(reading) == ["Second Limited"]
    assert reading.refused == [("a row on page 1", "it names no company")] * 2


def test_a_figure_broken_by_a_narrow_column_is_read_whole() -> None:
    broken = ("Fourth Limited", "10", "1,100.0 0", "22.0 0", "50.50", "50.0 0", "300.00")

    peer = read((HEADINGS, ISSUER, BEGIN, broken)).peers[0]
    assert (peer.price, peer.ratio, peer.diluted) == ("1,100.00", "22.00", "50.00")


@pytest.mark.parametrize(
    ("heading", "stated"),
    [
        ("Industry P/E ratio:", "There are no listed companies in India of a similar business"),
        ("Comparison with listed industry peers", "We do not have any listed peers in India"),
        ("Industry Peer Group P/E", "There are no comparable listed companies globally"),
    ],
)
def test_a_company_can_state_that_it_has_no_listed_peer(heading: str, stated: str) -> None:
    assert read(OTHER, words=f"{heading} {stated}.").none_listed == (1, stated)


@pytest.mark.parametrize(
    "words",
    [
        "Industry P/E ratio: There are no listed companies among the Group Companies.",
        "There is no listed company in India that operates in one of the segments.",
        "Unlike our listed peers, we make both. There is no listed company in India that does.",
        "Industry P/E ratio: There are no listed companies in India exactly like it.",
        "Industry P/E ratio: There are no listed companies in India like it. The following are near.",
    ],
)
def test_a_statement_about_something_else_is_not_taken_for_one(words: str) -> None:
    with pytest.raises(UntrustedPeers, match="no table of listed peers"):
        read(OTHER, words=words)
    assert read((HEADINGS, BEGIN, FIRST), words=words).none_listed is None


def test_a_table_goes_on_over_a_page_without_its_headings() -> None:
    reading = read((HEADINGS, ISSUER, BEGIN, FIRST), (SECOND, LOSS))

    assert names(reading) == ["First Limited", "Second Limited", "Third Limited"]


def test_a_loss_first_on_the_next_page_is_not_taken_for_a_heading() -> None:
    assert names(read((HEADINGS, BEGIN, FIRST), (HEADINGS, LOSS, SECOND))) == [
        "First Limited",
        "Third Limited",
        "Second Limited",
    ]


def test_a_loss_whose_ratio_is_left_blank_is_kept() -> None:
    reading = read((HEADINGS, BEGIN, (*LOSS[:3], "", *LOSS[4:])))

    assert (reading.peers[0].name, reading.peers[0].ratio) == ("Third Limited", None)


def test_a_row_with_words_in_place_of_figures_is_named() -> None:
    untraded = ("Fourth Limited", "10", "Not traded", "", "", "", "")

    assert read((HEADINGS, BEGIN, FIRST, untraded)).refused == [
        ("Fourth Limited", "its price is not printed: 'Not traded'")
    ]


def test_a_row_broken_over_two_pages_refuses_both_of_its_neighbours() -> None:
    """Which half holds the figures differs, and the name of either is not whole."""
    rest = ("Infrastructure Limited", "", "", "", "", "", "")

    reading = read((HEADINGS, BEGIN, SECOND, FIRST), (HEADINGS, rest, LOSS))
    assert names(reading) == ["Second Limited"]
    assert [name for name, _ in reading.refused] == [
        "First Limited",
        "Infrastructure Limited",
        "Third Limited",
    ]


def test_the_company_below_its_peers_is_not_taken_for_one() -> None:
    offered = ("Our Company", "5", "122.00", "20.00", "6.10", "6.10", "30.00")

    assert names(read((HEADINGS, BEGIN, FIRST, offered))) == ["First Limited"]


@pytest.mark.parametrize("above", [(HEADINGS, BEGIN, FIRST), (FIRST,)])
def test_a_second_table_has_to_say_where_its_peers_begin(above: Table) -> None:
    """On the page its peers begin on, or on the next below the rest of them."""
    beneath = ruled((HEADINGS, SECOND), WIDTHS, below=((("",) * 7,) * 12))
    document = pdf(
        prose() + ruled((HEADINGS, BEGIN, LOSS), WIDTHS), prose() + ruled(above, WIDTHS) + beneath
    )

    with (
        pdfplumber.open(io.BytesIO(document)) as opened,
        pytest.raises(UntrustedPeers, match="does not say where"),
    ):
        read_peers(opened.pages, [page.extract_text() for page in opened.pages])


@pytest.mark.parametrize(
    ("printed", "name"),
    [
        ("CreditAcces\ns Grameen Limited", "CreditAccess Grameen Limited"),
        ("Seshasayee Paper\nand Boards Limite\nd", "Seshasayee Paper and Boards Limited"),
        ("Diamond Infrastruct\nure Limited", "Diamond Infrastructure Limited"),
        ("N R Agarwal\nIndustries Limited(1)(2)", "N R Agarwal Industries Limited"),
        ("First\nLimited(), (a)", "First Limited"),
        ("Data Patterns\n(India) Limited*", "Data Patterns (India) Limited"),
        ("Nelco\nlimited", "Nelco limited"),
        ("Life Insurance\ncorporation of India", "Life Insurance corporation of India"),
    ],
)
def test_a_name_is_read_without_its_breaks_and_footnotes(printed: str, name: str) -> None:
    """A word is whole where the document prints it so elsewhere."""
    elsewhere = "CreditAccess Grameen, Diamond Infrastructure Limited"

    assert names(read((HEADINGS, BEGIN, (printed, *FIRST[1:])), words=elsewhere)) == [name]


@pytest.mark.parametrize(
    "columns",
    [
        {3: "P/E ratio on\nDiluted EPS", 5: "Revenue"},
        {5: "NAV per share\n(diluted)"},
        {5: "Diluted\nshares"},
        {4: "EPS (Basic)\nin USD"},
        {4: "Basic EPS\nand NAV"},
    ],
)
def test_a_column_of_something_else_is_not_read_as_earnings(columns: dict[int, str]) -> None:
    headings = tuple(columns.get(at, heading) for at, heading in enumerate(HEADINGS))

    with pytest.raises(UntrustedPeers, match="table are not known"):
        read((headings, BEGIN, FIRST), words="EPS (Basic) and diluted, P/E")


@pytest.mark.parametrize(
    ("basic", "diluted"),
    [
        ("Earning per\nshare (Basic)", "Earning per\nshare (Diluted)"),
        ("Earnings/(Loss)\nper share Basic", "Earnings/(Loss)\nper share Diluted"),
        ("EPS (Basic)$", "EPS (Diluted)$"),
    ],
)
def test_the_headings_of_earnings_are_known_in_other_words(basic: str, diluted: str) -> None:
    headings = ("Company", "Face value", "Closing price", "PE ratio", basic, diluted, "NAV")
    begin = ("Peer companies", *BEGIN[1:])

    assert names(read((headings, begin, FIRST), words="Basic, P/E, peers")) == ["First Limited"]


def test_the_two_kinds_of_earnings_are_of_the_same_year() -> None:
    headings = (*HEADINGS[:4], "EPS (Basic)\nFiscal 2025", "EPS (Diluted)\nFiscal 2026", "NAV")

    with pytest.raises(UntrustedPeers, match="of different years"):
        read((headings, BEGIN, FIRST))


def test_a_peer_stated_twice_at_other_prices_is_refused() -> None:
    later = ("First Limited", "10", "1,150.00", "23.00", "50.50", "50.00", "300.00")

    with pytest.raises(UntrustedPeers, match="more than one way"):
        read((HEADINGS, BEGIN, FIRST), (HEADINGS, BEGIN, later))


@pytest.mark.parametrize("heading", ["EPS (Basic)", "Basic result"])
def test_a_statement_beside_a_table_of_peers_is_not_taken_for_one(heading: str) -> None:
    words = "Industry P/E ratio: There are no listed companies in India of a similar business."
    rows = ((*HEADINGS[:4], heading, "Diluted result", "NAV"), BEGIN, FIRST)

    with pytest.raises(UntrustedPeers, match="headings of the peers' table are not known"):
        read(rows, words=words)


@pytest.mark.parametrize(
    "heading", ["Global peers (figures in USD)", "Overseas companies (in USD)", "International"]
)
def test_rows_under_another_heading_are_refused_with_it(heading: str) -> None:
    """On its own page, and on the next."""
    abroad = (heading, None, None, None, None, None, None)

    reading = read((HEADINGS, BEGIN, FIRST, abroad, SECOND), (HEADINGS, LOSS))
    assert names(reading) == ["First Limited"]
    assert reading.refused == [
        (heading, "it stands across the table"),
        ("Second Limited", f"it stands under {heading!r}"),
        ("Third Limited", f"it stands under {heading!r}"),
    ]


def test_a_peer_above_the_row_they_begin_with_is_named() -> None:
    direct = ("Direct competitors", None, None, None, None, None, None)

    reading = read((HEADINGS, ISSUER, direct, SECOND, BEGIN, FIRST))
    assert names(reading) == ["First Limited"]
    assert reading.refused == [("Second Limited", "it stands above the peers")]


@pytest.mark.parametrize(
    "first",
    [
        ("First Limited", "10", "1,100", "22", "50", "50", "300"),
        ("First Limited", "10", "877", "NA", "(4)", "(4)", "138"),
        ("First Limited", "NA", "NA", "NA", "NA", "NA", "NA"),
    ],
)
def test_the_first_row_of_a_page_is_not_taken_for_a_heading(first: Sequence[str]) -> None:
    reading = read((HEADINGS, BEGIN, SECOND), (HEADINGS, first))

    assert names(reading) + [name for name, _ in reading.refused] == [
        "Second Limited",
        "First Limited",
    ]


def test_the_rest_of_a_name_beside_a_word_refuses_its_neighbours() -> None:
    headings = (HEADINGS[0], "Group or\nalone", *HEADINGS[2:])
    rest = ("Infrastructure Limited", "dated", "", "", "", "", "")

    reading = read((headings, BEGIN, SECOND, FIRST), (headings, rest, LOSS))
    assert names(reading) == ["Second Limited"]
    assert [name for name, _ in reading.refused] == [
        "First Limited",
        "Infrastructure Limited",
        "Third Limited",
    ]


def test_the_rest_of_a_name_alone_on_a_page_refuses_the_row_before() -> None:
    reading = read((HEADINGS, BEGIN, SECOND, FIRST), (("Infrastructure Limited", *[""] * 6),))

    assert names(reading) == ["Second Limited"]


def test_a_table_that_can_hold_the_rest_of_the_peers_is_named() -> None:
    """Its columns are not those of the headings on the page before."""
    document = pdf(
        prose() + ruled((HEADINGS, BEGIN, FIRST), WIDTHS),
        prose() + ruled((SECOND,), (90, 90, 90, 50, 60, 60, 60)),
        prose() + ruled((SECOND,), (90, 90, 90, 50, 60, 60, 60)),
    )
    with pdfplumber.open(io.BytesIO(document)) as opened:
        reading = read_peers(opened.pages, [page.extract_text() for page in opened.pages])

    assert names(reading) == ["First Limited"]
    assert reading.refused == [
        ("a table on page 2", "it can hold more peers and is not read"),
    ]


def test_a_table_of_four_columns_goes_on_without_its_headings() -> None:
    def joined(row: Sequence[str | None]) -> tuple[str | None, ...]:
        return (row[0], row[2], row[3], row[5])

    headings = (HEADINGS[0], HEADINGS[2], HEADINGS[3], "Basic & Diluted\nEPS")
    reading = read((headings, joined(BEGIN), joined(FIRST)), (joined(SECOND),))
    assert names(reading) == ["First Limited"]
    assert [name for name, _ in reading.refused] == ["Second Limited"]


def test_a_word_alone_under_another_heading_is_not_the_rest_of_a_name() -> None:
    reading = read((HEADINGS, BEGIN, SECOND, FIRST), ((*[""] * 6, "Total"),))

    assert (names(reading), reading.refused) == (["Second Limited", "First Limited"], [])


def test_headings_can_stand_over_two_rows() -> None:
    above = ("Name of", "Face", "Closing", "P/E", "EPS", "EPS", "NAV")
    beneath = ("the company", "value", "price", "ratio", "(Basic)", "(Diluted)", "")

    assert names(read((above, beneath, ISSUER, BEGIN, FIRST))) == ["First Limited"]


def test_peers_that_begin_again_are_read_after_those_abroad() -> None:
    abroad = ("Global peers", None, None, None, None, None, None)

    reading = read((HEADINGS, BEGIN, FIRST, abroad, SECOND), (HEADINGS, BEGIN, LOSS))
    assert names(reading) == ["First Limited", "Third Limited"]


def test_a_table_wider_than_the_headings_is_not_taken_for_their_rest() -> None:
    document = pdf(
        prose() + ruled((HEADINGS, BEGIN, FIRST), WIDTHS),
        prose() + ruled((SECOND,), (*WIDTHS[:-1], 90)),
    )
    with pdfplumber.open(io.BytesIO(document)) as opened:
        reading = read_peers(opened.pages, [page.extract_text() for page in opened.pages])

    assert names(reading) == ["First Limited"]
    assert [name for name, _ in reading.refused] == ["a table on page 2"]


@pytest.mark.parametrize(
    ("changed", "printed"),
    [
        ({2: "Rs. 1,100.00", 3: "22.00x"}, ("1,100.00", "22.00")),
        ({3: "22.0"}, ("1,100.00", "22.0")),
        ({3: "21.8"}, ("1,100.00", "21.8")),
        ({2: "1,100", 3: "22"}, ("1,100", "22")),
        ({3: "22.00$"}, ("1,100.00", "22.00")),
    ],
)
def test_a_figure_is_read_without_what_stands_around_it(
    changed: dict[int, str], printed: tuple[str, str]
) -> None:
    row = tuple(changed.get(at, cell) for at, cell in enumerate(FIRST))

    peer = read((HEADINGS, BEGIN, row)).peers[0]
    assert (peer.price, peer.ratio) == printed


@pytest.mark.parametrize(
    ("ratio", "kept"), [("NM", None), ("Negative", None), ("(224.92)", "(224.92)")]
)
def test_a_loss_can_state_its_ratio_in_other_ways(ratio: str, kept: str | None) -> None:
    peer = read((HEADINGS, BEGIN, (*LOSS[:3], ratio, *LOSS[4:]))).peers[0]

    assert (peer.name, peer.ratio) == ("Third Limited", kept)


def test_a_heading_in_one_cell_refuses_every_row_beneath_it() -> None:
    abroad = ("International", "", "", "", "", "", "")
    third = ("Fourth Limited", *FIRST[1:])

    reading = read((HEADINGS, BEGIN, SECOND, FIRST, abroad, LOSS, third))
    assert names(reading) == ["Second Limited"]
    assert reading.refused[-1] == ("Fourth Limited", "it stands under 'International'")


def test_the_rest_of_a_name_in_two_cells_alone_on_a_page_refuses_the_row_before() -> None:
    headings = (HEADINGS[0], "Group or\nalone", *HEADINGS[2:])
    rest = ("Infrastructure Limited", "dated", "", "", "", "", "")

    assert names(read((headings, BEGIN, SECOND, FIRST), (rest,))) == ["Second Limited"]


def test_the_heading_of_the_next_table_is_not_the_rest_of_a_name() -> None:
    for heading in ([("Name of", *[""] * 6)], [("Key figures", *[""] * 6), ("Revenue", *[""] * 6)]):
        reading = read((HEADINGS, BEGIN, FIRST), heading)
        assert (names(reading), reading.refused) == (["First Limited"], [])


@pytest.mark.parametrize("across", ["Consolidated", "Listed peers (Consolidated)"])
def test_a_row_that_says_what_the_figures_are_opens_no_other_group(across: str) -> None:
    said = (across, None, None, None, None, None, None)

    assert names(read((HEADINGS, BEGIN, said, FIRST))) == ["First Limited"]


def test_peers_can_follow_a_company_without_a_price() -> None:
    """No row says where they begin, and the company is the one whose shares are not traded."""
    offered = ("Our Company", "5", "122.00", "20.00", "6.10", "6.10", "30.00")

    assert names(read((HEADINGS, ISSUER, FIRST, SECOND), words="Its peers")) == [
        "First Limited",
        "Second Limited",
    ]
    with pytest.raises(UntrustedPeers, match="not drawn as a table"):
        read((HEADINGS, offered, FIRST, SECOND), words="Its peers")


@pytest.mark.parametrize(
    ("ratio", "value"), [("3.67", "300.00"), ("3.60", None), ("NA", None), ("", None)]
)
def test_net_assets_are_kept_where_the_price_over_them_makes_their_ratio(
    ratio: str, value: str | None
) -> None:
    def beside(row: Sequence[str | None], book: str | None) -> tuple[str | None, ...]:
        return (row[0], book, *row[2:])

    peer = read(
        (beside(HEADINGS, "P/B"), beside(ISSUER, "NA"), beside(BEGIN, None), beside(FIRST, ratio))
    ).peers[0]
    assert (peer.price, peer.ratio, peer.net_assets) == ("1,100.00", "22.00", value)
