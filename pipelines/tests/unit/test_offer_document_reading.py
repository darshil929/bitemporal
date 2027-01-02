"""Reading what an offer document states of itself."""

import pytest
from pypdfium2 import PdfiumError

from fixtures.offer_table import HEADINGS, TITLE, WIDTHS, stated
from fixtures.pdf import pdf, prose, ruled
from fixtures.price_basis import PEERS, cash_flow_statement, price_basis
from pipelines import offer_document_reading
from pipelines.offer_document_reading import read_apart, read_offer
from pipelines.sources.errors import SchemaDrift

IDENTITY = "Corporate Identity Number: U32112GJ2021PLC122609"


def test_a_document_is_read_with_its_pages_its_registration_and_its_first_words() -> None:
    """A letter can stand before the cover, which then names the company."""
    letter, cover = prose("To the exchange"), prose("ANJALI LABTECH LIMITED")
    reading = read_offer(pdf(letter, prose(IDENTITY), cover, prose("ANOTHER LIMITED")))

    assert (reading.pages, reading.is_readable) == (4, True)
    assert reading.registration == "U32112GJ2021PLC122609"
    assert "ANJALI LABTECH LIMITED" in reading.opening
    assert "ANOTHER LIMITED" not in reading.opening


def test_a_registration_past_the_first_pages_is_another_companys() -> None:
    assert read_offer(pdf(prose(), prose(), prose(), prose(IDENTITY))).registration is None


@pytest.mark.parametrize("label", ["CORPORATE IDENTIFICATION NUMBER: ", "CIN: "])
def test_a_registration_is_read_however_it_is_labelled(label: str) -> None:
    reading = read_offer(pdf(prose(f"{label}U29253MH2015PLC264539")))

    assert reading.registration == "U29253MH2015PLC264539"


def test_a_registration_that_is_not_labelled_as_the_companys_is_not_taken() -> None:
    page = prose("Registrar to the offer: L17110MH1973PLC019786")

    assert read_offer(pdf(page)).registration is None


def test_a_scanned_document_is_recorded_as_unreadable() -> None:
    """Most of its pages hold a picture and no text."""
    reading = read_offer(pdf(b"", b"", prose()))

    assert (reading.pages, reading.is_readable, reading.registration) == (3, False, None)


def test_a_document_read_apart_gives_what_it_gives_here() -> None:
    document = pdf(prose(IDENTITY))

    assert read_apart(document) == read_offer(document)


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"%PDF-1.7 cut short",
        pdf(),
        pdf(prose()).replace(b"/MediaBox [0 0 612 792]", b"/MediaBox [a b c d]    "),
        pdf(prose()).replace(b"/Parent 2 0 R", b"/Rotate (nine)"),
    ],
    ids=["nothing", "cut short", "no page", "a page of no size", "a page turned by a word"],
)
def test_a_damaged_document_is_refused_whatever_it_raises(payload: bytes) -> None:
    with pytest.raises(SchemaDrift, match=r"offer document cannot be read: \w+$"):
        read_apart(payload)


def test_a_reading_ended_by_the_system_is_named_as_such(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reading is refused before it starts, as where memory runs out."""
    monkeypatch.setattr(offer_document_reading, "COMMAND", ["sh", "-c", "kill -9 $$"])

    with pytest.raises(SchemaDrift, match="cannot be read: ended by signal 9$"):
        read_apart(pdf(prose()))


def test_a_document_that_never_ends_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(offer_document_reading, "READ_WITHIN_SECONDS", 0.01)

    with pytest.raises(SchemaDrift, match="was not read within"):
        read_apart(pdf(prose()))


OFFERED = ruled(
    (TITLE, HEADINGS, ("Offer for Sale", "Nil", stated("9,000,000"), stated("9,000,000"), "")),
    WIDTHS,
)


def test_the_price_basis_is_read_beside_the_offer() -> None:
    reading = read_offer(pdf(prose() + OFFERED, price_basis(), cash_flow_statement()))

    assert reading.basis_faults == ()
    assert {value.field for value in reading.values} >= {
        "offer_for_sale_shares",
        "basic_eps",
        "peer_price",
        "shares_before_offer",
        "profit",
        "earlier_profit",
        "cash_from_operations",
    }


def test_the_net_assets_of_a_lender_are_read_and_the_cash_of_any_other_company() -> None:
    page = prose("NAV per share As at March 31, 2026 58.82"), prose("NAV per share 58.82")
    lending = prose("Gross NPA and CRAR of our Company")

    for document, fields in (
        (pdf(price_basis(), *page, lending), {"business", "net_asset_value"}),
        (pdf(price_basis(), *page, cash_flow_statement()), {"cash_from_operations"}),
    ):
        read = {value.field for value in read_offer(document).values}
        assert read & {"business", "net_asset_value", "cash_from_operations"} == fields


def test_a_comparison_short_of_a_company_says_so() -> None:
    contradicting = (*PEERS, ("Third Limited", "10.00", "99.00", "5.00", "5.00"))
    values = read_offer(pdf(price_basis(contradicting))).values

    assert [(each.value, each.quote) for each in values if each.field == "unread_peers"] == [
        ("1", "Third Limited")
    ]


def test_a_company_without_listed_peers_is_recorded_with_its_words() -> None:
    words = "Industry P/E ratio: There are no listed companies in India of a similar business."
    stated_none = [value for value in read_offer(pdf(prose(words))).values if value.item == ""]

    assert [(value.field, value.value, value.page) for value in stated_none] == [
        ("listed_peers", "none", 1)
    ]


@pytest.mark.parametrize("texts", [PdfiumError("damaged"), [""]])
def test_a_document_that_cannot_be_searched_keeps_what_its_offer_states(
    texts: PdfiumError | list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def search(payload: bytes) -> list[str]:
        if isinstance(texts, PdfiumError):
            raise texts
        return texts

    monkeypatch.setattr(offer_document_reading, "_texts", search)
    reading = read_offer(pdf(prose() + OFFERED, price_basis()))

    assert [value.field for value in reading.values][:1] == ["fresh_issue_shares"]
    assert reading.basis_faults == ("the text of its pages cannot be searched",)
