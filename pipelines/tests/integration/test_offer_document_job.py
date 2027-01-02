"""Reading the offer documents of the issues followed, by invoking the asset with drawn files."""

import json
from datetime import date, datetime
from pathlib import Path

import pytest
import respx
from alembic.config import Config
from dagster import AssetCheckResult, MaterializeResult, build_asset_context
from test_ipo_issue_asset import rows

from fixtures.database import PointedDatabase
from fixtures.offer_issue import CLOSES, OPENS, READ_AT
from fixtures.offer_table import HEADINGS, IDENTITY, TITLE, WIDTHS, stated
from fixtures.pdf import pdf, prose, ruled
from fixtures.price_basis import PEERS, cash_flow_statement, price_basis
from pipelines import india_clock
from pipelines.assets.offer_documents import documents
from pipelines.assets.offer_documents.documents import ingest_documents
from pipelines.india_clock import INDIA
from pipelines.ipo_issue_matching import store_issue
from pipelines.resources import OfferDocuments
from pipelines.sources.bse.offer_documents import BseOfferDocuments, OfferDocument
from pipelines.sources.bse.public_issues import PublicIssue
from pipelines.sources.errors import SourceUnavailable
from pipelines.sources.registry import SourceDefinition

COMPANIES = ("Oswal Cables", "Transline Technologies")
CONTRADICTING = (*PEERS[:-1], (PEERS[-1][0], "102.56", "14.98", "6.30", "6.25"))
SOLD = ("Offer for Sale", "Nil", stated("16,191,500"), stated("16,191,500"), "")


def drawn_list(
    companies: tuple[str, ...] = COMPANIES,
    uploaded: str = "20261223224238",
    has_final: bool = False,
) -> bytes:
    """The exchange's list naming each company's red herring prospectus."""
    blank = {"DRHP_Doc": None, "Prospectus": None}
    table = [
        {**blank, "Scrip_Name": f"{name} Ltd.", "Red_Herring_Prospectus": f"{name}_{uploaded}.pdf"}
        for name in companies
    ]
    if has_final:
        table[0]["Prospectus"] = f"{companies[0]}_final_20261224090000.pdf"
    return json.dumps({"table": table}).encode()


class DrawnDocuments(OfferDocuments):
    """The real adapter, answering a list of two companies with a drawn file each. What is asked of
    the first can fail, and the file of the second is always whole."""

    first: str = "whole"
    uploaded: str = "20261223224238"
    has_final: bool = False

    def definition(self) -> SourceDefinition:
        return OfferDocuments().definition()

    def adapter(self) -> BseOfferDocuments:
        adapter = OfferDocuments().adapter()

        def fetch_list(asked_on: date) -> bytes:
            if self.first == "no list":
                raise SourceUnavailable("the venue did not serve the list")
            return drawn_list(uploaded=self.uploaded, has_final=self.has_final)

        def fetch_file(document: OfferDocument) -> bytes:
            is_first = document.company.startswith(COMPANIES[0]) and document.kind == "rhp"
            kind = self.first if is_first else "whole"
            if kind == "not served":
                raise SourceUnavailable("the venue did not serve the file")
            if kind == "damaged":
                return b"%PDF-1.7 cut short"
            name = "Another Company" if kind == "another company" else document.company
            table = b"" if kind == "no table" else ruled((TITLE, HEADINGS, SOLD), WIDTHS)
            basis = price_basis(CONTRADICTING if kind == "contradicting peer" else PEERS)
            return pdf(prose(name, IDENTITY, document.kind) + table, basis, cash_flow_statement())

        if self.first != "paused list":
            adapter.fetch_list = fetch_list  # type: ignore[method-assign]
        adapter.fetch_file = fetch_file  # type: ignore[method-assign]
        return adapter


@pytest.fixture
def database(
    migrated: Config, postgres_dsn: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> PointedDatabase:
    """Two issues are forthcoming, opening on 28 December. No list is held."""
    monkeypatch.setattr(india_clock, "now", lambda: READ_AT)
    monkeypatch.setenv("SOURCE_CACHE_DIR", str(tmp_path))
    database = PointedDatabase(dsn=postgres_dsn)
    with database.connect() as connection:
        for number, company in enumerate(COMPANIES, 8172):
            issue = PublicIssue(
                issue_number=str(number),
                name=f"{company} Limited",
                board="mainboard",
                status="forthcoming",
                opens_on=OPENS,
                closes_on=CLOSES,
                price_band=None,
            )
            store_issue(connection, issue, None, READ_AT)
    return database


def read(database: PointedDatabase, **served: object) -> tuple[dict[str, object], AssetCheckResult]:
    result: MaterializeResult[None] = ingest_documents(
        build_asset_context(),
        database,
        DrawnDocuments(**served),  # type: ignore[arg-type]
    )
    assert result.metadata is not None and result.check_results is not None
    return dict(result.metadata), result.check_results[0]


def faults(check: AssetCheckResult) -> object:
    return check.metadata["faults"].value  # type: ignore[union-attr]


def test_the_documents_of_every_issue_are_read_and_stored_once(database: PointedDatabase) -> None:
    counts, check = read(database)
    again, still = read(database, first="not served")

    assert (counts["issues"], counts["added"], again["added"]) == (2, 2, 0)
    assert check.passed and still.passed
    offered = "select distinct field, value from ipo_document_fact where item = '' order by 1"
    assert rows(database, offered) == [
        ("fresh_issue_shares", "Nil"),
        ("offer_for_sale_shares", "16,191,500"),
        ("shares_before_offer", "89,675,000"),
        ("total_shares", "16,191,500"),
    ]


def test_the_basis_of_the_price_is_stored_by_year_and_by_peer(database: PointedDatabase) -> None:
    read(database)

    basis = """
        select distinct item, field, value, unit, page from ipo_document_fact
        where item in ('2026-03-31', 'Allied Digital Services Ltd') order by 1, 2
    """
    assert rows(database, basis) == [
        ("2026-03-31", "basic_eps", "7.84", "₹", 2),
        ("2026-03-31", "cash_from_operations", "(75.64)", "₹ million", 2),
        ("2026-03-31", "diluted_eps", "7.84", "₹", 2),
        ("2026-03-31", "profit", "702.77", "₹ million", 2),
        ("Allied Digital Services Ltd", "peer_basic_eps", "6.30", "₹", 2),
        ("Allied Digital Services Ltd", "peer_diluted_eps", "6.25", "₹", 2),
        ("Allied Digital Services Ltd", "peer_price", "102.56", "₹", 2),
        ("Allied Digital Services Ltd", "peer_price_to_earnings", "16.41", None, 2),
    ]


def test_a_peer_not_read_is_named_the_day_its_document_is(database: PointedDatabase) -> None:
    """What a prospectus contradicts itself in is not mended by reading it again."""
    named = (
        "Oswal Cables Limited, rhp: peer Allied Digital Services Ltd: "
        "its price over its earnings does not make the ratio printed: 14.98"
    )

    counts, check = read(database, first="contradicting peer")
    assert (counts["added"], faults(check)) == (2, [named])
    held = "select count(*) from ipo_document_fact where item = 'Allied Digital Services Ltd'"
    assert rows(database, held) == [(4,)]
    assert read(database, first="contradicting peer")[1].passed


@pytest.mark.parametrize(
    ("first", "fault"),
    [
        ("not served", "Oswal Cables Limited, rhp: the venue did not serve the file"),
        ("damaged", "Oswal Cables Limited, rhp: offer document cannot be read: PdfminerException"),
        (
            "another company",
            "Oswal Cables Limited, rhp: its first page does not name the company",
        ),
    ],
)
def test_a_document_that_fails_costs_itself_alone_and_is_tried_again(
    database: PointedDatabase, first: str, fault: str
) -> None:
    counts, check = read(database, first=first)

    assert (counts["added"], check.passed, faults(check)) == (1, False, [fault])
    later, mended = read(database)
    assert (later["added"], mended.passed) == (1, True)


def test_a_document_whose_table_is_not_found_is_held_and_named_each_day(
    database: PointedDatabase,
) -> None:
    for added in (2, 0):
        counts, check = read(database, first="no table")

        assert counts["added"] == added
        assert faults(check) == [
            "Oswal Cables Limited, rhp: no table of the offer was found",
        ]


def test_what_the_table_refuses_costs_one_document_alone(
    database: PointedDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first file is of no page, which the reader refuses and the table would too."""
    whole = documents.read_apart
    counted = iter([0, 1])
    monkeypatch.setattr(
        documents,
        "read_apart",
        lambda payload: whole(payload).model_copy(update={"pages": next(counted)}),
    )

    counts, check = read(database)

    assert counts["added"] == 1
    assert faults(check) == ["Oswal Cables Limited, rhp: breaks ck_ipo_document_pages"]


def test_a_document_that_fails_leaves_the_issues_next_to_be_read(database: PointedDatabase) -> None:
    counts, _ = read(database, first="damaged", has_final=True)

    assert counts["added"] == 2
    assert rows(database, "select kind from ipo_document order by 1") == [("prospectus",), ("rhp",)]


def test_a_file_that_cannot_be_read_is_set_aside_to_be_fetched_again(
    database: PointedDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    aside: list[str] = []
    monkeypatch.setattr(
        BseOfferDocuments, "set_aside", lambda _, document: aside.append(document.company)
    )

    read(database, first="another company")
    read(database, first="damaged")

    assert aside == ["Oswal Cables Ltd."]


def test_a_list_not_served_is_named_and_asked_for_again(database: PointedDatabase) -> None:
    counts, check = read(database, first="no list")

    assert (counts["added"], faults(check)) == (0, ["list: the venue did not serve the list"])


def hold_list(cache: Path, day: str, payload: bytes) -> None:
    folder = cache / "bse_offer_documents"
    folder.mkdir(exist_ok=True)
    (folder / f"list-as-of-{day}.json").write_bytes(payload)


def test_a_list_not_served_gives_way_to_the_newest_held_from_a_day_before(
    database: PointedDatabase, tmp_path: Path
) -> None:
    """A document already held is read by a new reader without the exchange, and the missing list
    is named."""
    hold_list(tmp_path, "20261223", drawn_list(COMPANIES[:1]))
    hold_list(tmp_path, "20261224", drawn_list())

    counts, check = read(database, first="no list")

    assert counts["added"] == 2
    assert faults(check) == ["list: the venue did not serve the list; read as listed on 2026-12-24"]


@respx.mock
def test_a_list_on_a_paused_host_gives_way_to_a_held_one_without_a_request(
    database: PointedDatabase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_PAUSED_HOSTS", "api.bseindia.com")
    venue = respx.get(url__startswith=OfferDocuments().definition().base_url)
    hold_list(tmp_path, "20261224", drawn_list())

    counts, check = read(database, first="paused list")

    assert not venue.called
    assert counts["added"] == 2
    paused = "bse_offer_documents is not asked: api.bseindia.com is paused"
    assert faults(check) == [f"list: {paused}; read as listed on 2026-12-24"]


def test_a_prospectus_is_not_missed_from_a_held_list_older_than_the_bidding(
    database: PointedDatabase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A list from before bidding opened need not name a prospectus published since."""
    monkeypatch.setattr(india_clock, "now", lambda: datetime(2026, 12, 29, 9, tzinfo=INDIA))
    hold_list(tmp_path, "20261227", drawn_list(COMPANIES[:1]))

    _, check = read(database, first="no list")

    assert faults(check) == ["list: the venue did not serve the list; read as listed on 2026-12-27"]


def test_a_held_list_from_after_the_bidding_opened_still_names_a_missing_prospectus(
    database: PointedDatabase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(india_clock, "now", lambda: datetime(2026, 12, 29, 9, tzinfo=INDIA))
    hold_list(tmp_path, "20261228", drawn_list(COMPANIES[:1]))

    _, check = read(database, first="no list")

    assert faults(check) == [
        "list: the venue did not serve the list; read as listed on 2026-12-28",
        "Transline Technologies Limited: no red herring prospectus is found",
    ]


def test_a_list_held_from_the_day_asked_or_after_does_not_stand_in(
    database: PointedDatabase, tmp_path: Path
) -> None:
    hold_list(tmp_path, "20261225", drawn_list())
    hold_list(tmp_path, "20261226", drawn_list())

    counts, check = read(database, first="no list")

    assert (counts["added"], faults(check)) == (0, ["list: the venue did not serve the list"])


def test_an_issue_with_no_prospectus_found_is_named_from_its_first_day(
    database: PointedDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A name written in another way, or a file with no time, finds nothing."""
    assert read(database, uploaded="signed")[1].passed

    monkeypatch.setattr(india_clock, "now", lambda: datetime(2026, 12, 28, 9, tzinfo=INDIA))

    assert faults(read(database, uploaded="signed")[1]) == [
        "Oswal Cables Limited: no red herring prospectus is found",
        "Transline Technologies Limited: no red herring prospectus is found",
    ]


def test_reading_documents_leaves_the_ingestion_log_alone(database: PointedDatabase) -> None:
    """A failure there counts against the sync running at the time."""
    read(database, first="not served")

    assert rows(database, "select count(*) from ingestion_log") == [(0,)]


def test_the_venue_is_not_asked_while_no_issue_is_followed(database: PointedDatabase) -> None:
    with database.connect() as connection:
        connection.execute("truncate ipo_issue cascade")

    assert read(database, first="no list")[1].passed
