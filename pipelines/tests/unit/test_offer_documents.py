"""Reading BSE's list of offer documents and the files it names."""

import json
from datetime import date, datetime
from pathlib import Path

import httpx
import pytest
import respx

from pipelines.india_clock import INDIA
from pipelines.sources.bse.offer_documents import (
    FILES_URL,
    SOURCE_ID,
    BseOfferDocuments,
    company_key,
    parse_documents,
)
from pipelines.sources.cache import DiskCache
from pipelines.sources.client import Throttle, ThrottledClient
from pipelines.sources.errors import NotPublished, SchemaDrift

CASSETTES = Path(__file__).resolve().parents[1] / "fixtures" / "cassettes" / SOURCE_ID
BASE = "https://api.bseindia.com/BseIndiaAPI/api"
LIST = (CASSETTES / "list.json").read_bytes()
READ_ON = date(2026, 12, 25)
WHOLE = b"%PDF-1.7 pages %%EOF\n"


def adapter(cache: Path) -> BseOfferDocuments:
    client = ThrottledClient(SOURCE_ID, httpx.Client(), Throttle(0.0), 0.001)
    return BseOfferDocuments(client, DiskCache(cache), f"{BASE}/")


def test_each_document_is_read_with_the_time_it_was_published() -> None:
    transline = [item for item in parse_documents(LIST) if item.company.startswith("Transline")]

    assert [(item.kind, item.published_at) for item in transline] == [
        ("drhp", datetime(2025, 8, 7, 17, 35, 4, tzinfo=INDIA)),
        ("rhp", datetime(2026, 12, 23, 22, 42, 38, tzinfo=INDIA)),
    ]


def test_an_older_file_states_no_time_and_an_archive_is_left_out() -> None:
    """Atomberg's draft is served as an archive, and its red herring prospectus as a PDF."""
    documents = parse_documents(LIST)

    assert [item.published_at for item in documents if item.path.endswith("DRHP_PPFL.pdf")] == [
        None
    ]
    assert [item.kind for item in documents if item.company.startswith("Atomberg")] == ["rhp"]


def test_a_time_no_clock_can_show_is_not_read() -> None:
    row = {"Scrip_Name": "A", "Red_Herring_Prospectus": None, "Prospectus": None}
    listed = json.dumps({"table": [{**row, "DRHP_Doc": "1/IPO Prior/D_20261399000000.pdf"}]})

    assert [item.published_at for item in parse_documents(listed.encode())] == [None]


@pytest.mark.parametrize(
    ("listed", "issue"),
    [
        ("Transline Technologies Ltd.", "Transline Technologies Limited"),
        ("Anjali LabTech Limited", "ANJALI LABTECH LIMITED"),
        ("Supreet Chemicals", "Supreet Chemicals Limited"),
        ("Foodlink F&B Holdings (India) Limited", "Foodlink F and B Holdings India Ltd"),
    ],
)
def test_a_company_is_known_by_its_name_however_its_form_is_written(
    listed: str, issue: str
) -> None:
    assert company_key(listed) == company_key(issue)


def test_companies_of_different_names_stay_apart() -> None:
    assert company_key("Oswal Cables Limited") != company_key("Oswal Pumps Limited")


@pytest.mark.parametrize(
    ("payload", "error"),
    [
        (b"<html>", SchemaDrift),
        (b"[]", SchemaDrift),
        (b'{"table": [1]}', SchemaDrift),
        (b'{"table": [{"Scrip_Name": "A"}]}', SchemaDrift),
        (json.dumps({"table": [*json.loads(LIST)["table"], {}]}).encode(), SchemaDrift),
        (b'{"table": []}', NotPublished),
    ],
)
@respx.mock
def test_an_answer_that_is_no_list_is_refused_and_never_held(
    payload: bytes, error: type[Exception], tmp_path: Path
) -> None:
    respx.get(url__startswith=BASE).mock(return_value=httpx.Response(200, content=payload))

    with pytest.raises(error):
        adapter(tmp_path).fetch_list(READ_ON)
    assert not any(tmp_path.rglob("*.json"))


@respx.mock
def test_the_list_is_asked_for_once_a_day_and_a_file_once(tmp_path: Path) -> None:
    listed = respx.get(f"{BASE}/Pubissues_IPODRHP_par_ng/w").respond(content=LIST)
    files = respx.get(url__startswith=FILES_URL).respond(content=WHOLE)
    document = next(item for item in parse_documents(LIST) if item.kind == "rhp")

    for _ in range(2):
        assert adapter(tmp_path).fetch_list(READ_ON) == LIST
        assert adapter(tmp_path).fetch_file(document) == WHOLE

    assert (listed.call_count, files.call_count) == (1, 1)
    asked = files.calls.last.request
    assert "/IPO%20Open/" in str(asked.url)
    assert asked.headers["User-Agent"] == "document-reader/1.0"


@pytest.mark.parametrize("served", [b"<!DOCTYPE html>", b"%PDF-1.7 pages" + b" " * 4096])
@respx.mock
def test_a_page_or_a_cut_file_in_place_of_a_file_is_refused_and_never_held(
    served: bytes, tmp_path: Path
) -> None:
    """The exchange answers a missing file with its home page."""
    respx.get(url__startswith=FILES_URL).respond(content=served)

    with pytest.raises(SchemaDrift):
        adapter(tmp_path).fetch_file(parse_documents(LIST)[0])
    assert not any(tmp_path.rglob("*.pdf"))


@respx.mock
def test_a_file_set_aside_is_fetched_once_more_and_kept(tmp_path: Path) -> None:
    files = respx.get(url__startswith=FILES_URL).respond(content=WHOLE)
    document, reader = parse_documents(LIST)[0], adapter(tmp_path)

    for _ in range(3):
        reader.fetch_file(document)
        reader.set_aside(document)

    assert (files.call_count, len(list(tmp_path.rglob("*.pdf")))) == (2, 2)
