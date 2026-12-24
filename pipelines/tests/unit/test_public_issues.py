"""Reading BSE's list of public issues and the terms of one."""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx

from pipelines.sources.bse.public_issues import (
    SOURCE_ID,
    BsePublicIssues,
    PriceBand,
    parse_issues,
    parse_terms,
)
from pipelines.sources.cache import DiskCache
from pipelines.sources.client import Throttle, ThrottledClient
from pipelines.sources.errors import MalformedRow, NotPublished, SchemaDrift

CASSETTES = Path(__file__).resolve().parents[1] / "fixtures" / "cassettes" / SOURCE_ID
BASE = "https://api.bseindia.com/BseIndiaAPI/api"
READ_ON = date(2026, 12, 22)
READ_AT = datetime(2026, 12, 22, 11, 0, tzinfo=UTC)
ISSUES = (CASSETTES / "issues.json").read_bytes()
ATOMBERG = (CASSETTES / "terms_8138.json").read_bytes()
APAR = (CASSETTES / "terms_8156.json").read_bytes()


def changed(payload: bytes, **fields: object) -> bytes:
    """The recorded answer with fields of its first row replaced."""
    document = json.loads(payload)
    next(iter(document.values()))[0].update(fields)
    return json.dumps(document).encode()


def band(low: str, high: str) -> PriceBand:
    return PriceBand(low=Decimal(low), high=Decimal(high))


def adapter(cache: Path) -> BsePublicIssues:
    client = ThrottledClient(SOURCE_ID, httpx.Client(), Throttle(0.0), 0.001)
    return BsePublicIssues(client, DiskCache(cache), f"{BASE}/")


def test_initial_public_offers_alone_are_read_from_the_list() -> None:
    kinds = {row["IR_flag"] for row in json.loads(ISSUES)["Table"]}
    listed = parse_issues(ISSUES)

    assert kinds == {"IPO", "FPO", "RI", "BuyBack", "OTB", "DPI", "InvITs", "CMN"}
    assert [item.issue_number for item in listed.issues] == ["8158", "8156", "8162", "8172"]
    assert [item.board for item in listed.issues] == ["mainboard", "sme", "sme", "mainboard"]
    assert [item.status for item in listed.issues] == ["open", "open", "open", "forthcoming"]
    first = listed.issues[0]
    assert (first.name, first.price_band) == ("Anjali Labtech Limited", band("512", "539"))
    assert (first.opens_on, first.closes_on) == (date(2026, 12, 18), date(2026, 12, 22))
    assert listed.unread == ()


@pytest.mark.parametrize(("stated", "read"), [("84.00", band("84", "84")), (None, None)])
def test_a_price_band_is_read(stated: str | None, read: PriceBand | None) -> None:
    assert parse_issues(changed(ISSUES, Price_Band=stated)).issues[0].price_band == read
    assert parse_terms(changed(ATOMBERG, Price_Band=stated), "8138").price_band == read


@pytest.mark.parametrize(
    ("field", "value"), [("eXCHANGE_PLATFORM", "Debt"), ("Status", "H"), ("Start_Dt", None)]
)
def test_an_issue_that_cannot_be_read_costs_no_other(field: str, value: str | None) -> None:
    listed = parse_issues(changed(ISSUES, **{field: value}))

    assert [item.issue_number for item in listed.issues] == ["8156", "8162", "8172"]
    assert [fault.partition(":")[0] for fault in listed.unread] == ["8158"]


@pytest.mark.parametrize("stated", ["TBA", "0.00 - 0.00", "539.00 - 512.00"])
def test_an_issue_with_an_unreadable_band_is_kept_without_one(stated: str) -> None:
    """The books of an issue are read by its number and days."""
    listed = parse_issues(changed(ISSUES, Price_Band=stated))

    assert [(item.issue_number, item.price_band) for item in listed.issues[:1]] == [("8158", None)]
    assert len(listed.issues) == 4 and stated in listed.unread[0]


def test_the_terms_of_a_mainboard_and_an_sme_issue_are_read() -> None:
    atomberg, apar = parse_terms(ATOMBERG, "8138"), parse_terms(APAR, "8156")

    assert (atomberg.symbol, apar.symbol) == ("ATOMBERG", "APARADVT")
    assert (atomberg.opens_on, atomberg.closes_on) == (date(2026, 12, 11), date(2026, 12, 15))
    assert (atomberg.price_band, apar.price_band) == (band("120", "127"), band("71", "75"))
    assert (atomberg.shares_offered, apar.shares_offered) == (57736392, 1796800)
    assert (atomberg.market_lot, apar.market_lot) == (118, 1600)
    assert (atomberg.minimum_bid_quantity, apar.minimum_bid_quantity) == (118, 3200)


def test_an_empty_term_is_absent_and_an_unreadable_one_refused() -> None:
    terms = ("Symbol", "Issue_Period", "Issue_Size_No_of_shares", "Price_Band", "Market_Lot")
    empty = changed(ATOMBERG, **dict.fromkeys(terms, ""), Minimum_Bid_Quantity=None)

    assert set(parse_terms(empty, "8138").model_dump(exclude={"issue_number"}).values()) == {None}
    with pytest.raises(MalformedRow):
        parse_terms(changed(ATOMBERG, Market_Lot="118.5"), "8138")
    noted = {"Price_Band": "120.00-127.00|/Employee discount|", "Market_Lot": "118|By UPI"}
    assert parse_terms(changed(ATOMBERG, **noted), "8138") == parse_terms(ATOMBERG, "8138")


@pytest.mark.parametrize(
    "payload",
    [b"<html>", b"[]", b"{}", b'{"Table": [], "IPONO_0": []}', APAR],
    ids=["page", "list", "no table", "nothing in it", "another issue"],
)
@respx.mock
def test_an_answer_not_asked_for_is_refused_and_never_held(payload: bytes, tmp_path: Path) -> None:
    respx.get(url__startswith=BASE).mock(return_value=httpx.Response(200, content=payload))

    with pytest.raises((SchemaDrift, NotPublished)):
        adapter(tmp_path).fetch_issues(READ_AT)
    with pytest.raises(SchemaDrift):
        adapter(tmp_path).fetch_terms("8138", READ_ON)
    assert not any(tmp_path.rglob("*.json"))


@respx.mock
def test_the_list_is_asked_for_at_every_reading_and_each_is_held(tmp_path: Path) -> None:
    route = respx.get(f"{BASE}/GetPublicIssue_par/w").respond(content=ISSUES)

    for hour in (11, 14):
        assert adapter(tmp_path).fetch_issues(READ_AT.replace(hour=hour)) == ISSUES

    assert route.call_count == 2
    assert "Chrome/" in route.calls.last.request.headers["User-Agent"]
    held = {path.stem for path in tmp_path.rglob("*.json")}
    assert held == {"issues-20261222T110000", "issues-20261222T140000"}


@respx.mock
def test_terms_are_asked_for_once_a_day_and_held_without_contacts(tmp_path: Path) -> None:
    contact = "Example Capital^1 Example Street||||||||022 5550 1234|Asha Example"
    fields = ("Book_Running_Lead_Manager", "Registrar", "Sponsor_Bank", "Notes", "Market_Maker")
    served = changed(ATOMBERG, **dict.fromkeys(fields, contact))
    route = respx.get(f"{BASE}/GetMkt_ISSUE_BBS_IPO/w?IPO_NO=8138").respond(content=served)

    read = [adapter(tmp_path).fetch_terms("8138", READ_ON) for _ in range(2)]

    assert route.call_count == 1
    [held] = tmp_path.rglob("*-as-of-20261222.json")
    assert read == [held.read_bytes()] * 2
    assert parse_terms(read[0], "8138") == parse_terms(ATOMBERG, "8138")
    assert b"xample" not in read[0] and b"5550" not in read[0]
