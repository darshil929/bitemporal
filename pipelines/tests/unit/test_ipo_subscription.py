"""Reading BSE's books of a public issue."""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from pipelines.sources.bse.ipo_subscription import (
    BOOKS,
    SOURCE_ID,
    BseIpoSubscription,
    parse_book,
)
from pipelines.sources.cache import DiskCache
from pipelines.sources.client import Throttle, ThrottledClient
from pipelines.sources.errors import NotPublished, SchemaDrift

CASSETTES = Path(__file__).resolve().parents[1] / "fixtures" / "cassettes" / SOURCE_ID
BASE = "https://api.bseindia.com/BseIndiaAPI/api"
INDIA = ZoneInfo("Asia/Kolkata")
OWN, CONSOLIDATED = BOOKS["mainboard"]
(SME,) = BOOKS["sme"]

ATOMBERG = "8138"
ANJALI = "8158"
APAR = "8156"


def recorded(name: str) -> bytes:
    return (CASSETTES / f"{name}.json").read_bytes()


def altered(name: str, table: str, change: Callable[[list[dict[str, Any]]], object]) -> bytes:
    document = json.loads(recorded(name))
    change(document[table])
    return json.dumps(document).encode()


def test_the_consolidated_book_of_a_mainboard_issue_is_read_by_category() -> None:
    """Nothing is reserved for shareholders and nobody bid as one, so the category is left out."""
    book = parse_book(recorded(f"{ATOMBERG}_consolidated"), CONSOLIDATED)

    assert book.book == "consolidated"
    assert book.exchange_as_of == datetime(2026, 12, 15, 17, 0, tzinfo=INDIA)
    assert {row.category: (row.shares_offered, row.shares_bid) for row in book.categories} == {
        "institutions": (31_307_679, 4_496_150_578),
        "foreign_institutions": (None, 1_304_456_252),
        "domestic_institutions": (None, 1_652_485_098),
        "mutual_funds": (None, 456_709_796),
        "other_institutions": (None, 1_082_499_432),
        "non_institutional": (15_653_838, 2_291_908_572),
        "non_institutional_above_10_lakh": (10_435_892, 1_676_823_188),
        "non_institutional_up_to_10_lakh": (5_217_946, 615_085_384),
        "retail": (10_435_892, 857_395_316),
        "employees": (338_983, 7_687_464),
        "total": (57_736_392, 7_653_141_930),
    }
    assert book.disagreements == ()


def test_the_exchanges_own_book_states_its_time_in_another_form() -> None:
    book = parse_book(recorded(f"{ATOMBERG}_bse"), OWN)

    assert book.book == "bse"
    assert book.exchange_as_of == datetime(2026, 12, 15, 17, 0, tzinfo=INDIA)
    total = book.demand("total")
    assert total is not None
    assert (total.shares_offered, total.shares_bid) == (57_736_392, 3_295_396_502)
    assert book.disagreements == ()


def test_an_sme_book_counts_its_applications() -> None:
    """Each individual applies for two lots of 1,600, so the count accounts for every share bid."""
    book = parse_book(recorded(f"{APAR}_sme"), SME)

    individual = book.demand("retail")
    total = book.demand("total")
    assert individual is not None and individual.applications == 2_771
    assert individual.shares_bid == 8_867_200 == 2_771 * 3_200
    assert total is not None and (total.shares_offered, total.shares_bid) == (1_796_800, 16_969_600)
    assert book.exchange_as_of == datetime(2026, 12, 22, 18, 59, 12, tzinfo=INDIA)


@pytest.mark.parametrize(
    ("name", "endpoint", "offered", "parent"),
    [
        (f"{ANJALI}_consolidated", CONSOLIDATED, 3_061_225, 3_222_656),
        (f"{APAR}_sme", SME, 360_000, 486_400),
    ],
)
def test_halves_that_miss_their_category_are_marked_and_kept(
    name: str, endpoint: Any, offered: int, parent: int
) -> None:
    book = parse_book(recorded(name), endpoint)

    halves = [book.demand(f"non_institutional_{size}_10_lakh") for size in ("above", "up_to")]
    whole = book.demand("non_institutional")
    assert sum(half.shares_offered or 0 for half in halves if half) == offered
    assert whole is not None and whole.shares_offered == parent
    assert book.halves_add_up is False
    assert book.disagreements == ("the non-institutional halves do not add up to their category",)


def test_a_count_that_does_not_fit_the_rest_of_its_book_is_marked() -> None:
    """The odds of an SME application rest on the count of applications."""

    def misprinted(rows: list[dict[str, Any]]) -> None:
        next(row for row in rows if row["SRNo"] == "3").update(col8="27710", col5="1.0617")

    book = parse_book(altered(f"{APAR}_sme", "table1", misprinted), SME)

    assert book.disagreements == (
        "the categories do not add up to the total",
        "the non-institutional halves do not add up to their category",
        "the shares of retail do not make the times printed",
    )


def test_an_sme_book_without_its_count_of_applications_is_refused() -> None:
    moved = altered(f"{APAR}_sme", "table1", lambda rows: rows[0].update(col8="Rating"))

    with pytest.raises(SchemaDrift):
        parse_book(moved, SME)


def test_a_reserved_category_nobody_has_bid_in_yet_is_kept_at_zero() -> None:
    def no_employee_bids(rows: list[dict[str, Any]]) -> None:
        next(row for row in rows if row["SRNo"] == "4").update(col3="3,38,983", col4=0)

    payload = altered(f"{ATOMBERG}_consolidated", "Table", no_employee_bids)
    employees = parse_book(payload, CONSOLIDATED).demand("employees")

    assert employees is not None
    assert (employees.shares_offered, employees.shares_bid) == (338_983, 0)


HEADING_ALONE = altered("no_time", "Table", lambda rows: rows.__delitem__(slice(1, None)))


@pytest.mark.parametrize("payload", [recorded("no_time"), HEADING_ALONE, b'{"Table": []}', b"{}"])
def test_a_missing_book_is_not_read_as_an_empty_one(payload: bytes) -> None:
    """The exchange answers an issue of 2022 with every share bid at zero and no time."""
    with pytest.raises(NotPublished):
        parse_book(payload, CONSOLIDATED)


@pytest.mark.parametrize(
    "payload", [b"<html></html>", b"[]", b'{"Table": [1]}', b'{"Message": "Error"}', b"PK\xff\xfe"]
)
def test_an_answer_of_another_shape_is_refused(payload: bytes) -> None:
    with pytest.raises(SchemaDrift):
        parse_book(payload, CONSOLIDATED)


CHANGES: dict[str, Callable[[list[dict[str, Any]]], object]] = {
    "columns moved": lambda rows: rows[0].update(col3="No. of shares bid for"),
    "rows renumbered": lambda rows: rows[1].update(col2="Retail Individual Investors (RIIs)"),
    "a count that is no number": lambda rows: rows[1].update(col4="143.6x"),
    "two times": lambda rows: rows[2].update(Maxdt="2026-12-15T16:00:00"),
    "an unknown time": lambda rows: [row.update(Maxdt="15 Dec 2026") for row in rows],
    "a category given twice": lambda rows: rows.insert(1, rows[1]),
    "no total": lambda rows: rows.pop(),
}


@pytest.mark.parametrize("change", CHANGES.values(), ids=CHANGES.keys())
def test_a_book_whose_figures_could_be_misread_is_refused(
    change: Callable[[list[dict[str, Any]]], object],
) -> None:
    with pytest.raises(SchemaDrift):
        parse_book(altered(f"{ATOMBERG}_consolidated", "Table", change), CONSOLIDATED)


def test_a_row_that_cannot_be_read_costs_itself_alone_and_is_named() -> None:
    def another_category(rows: list[dict[str, Any]]) -> None:
        next(row for row in rows if row["SRNo"] == "4")["col4"] = None
        rows.insert(-1, {**rows[1], "SRNo": "7", "col2": "Eligible Fund Holders"})

    book = parse_book(altered(f"{ATOMBERG}_consolidated", "Table", another_category), CONSOLIDATED)

    assert len(book.categories) == 10
    assert book.unread == ("4 employee reserved states no bids", "7 eligible fund holders")
    assert book.disagreements == (
        "the categories do not add up to the total",
        "row not read: 4 employee reserved states no bids",
        "row not read: 7 eligible fund holders",
    )


def adapter(cache: DiskCache) -> BseIpoSubscription:
    client = ThrottledClient(SOURCE_ID, httpx.Client(), Throttle(0.0), initial_backoff_seconds=0.0)
    return BseIpoSubscription(client, cache, BASE)


@respx.mock
def test_every_reading_asks_the_exchange_and_is_held_under_its_own_time(tmp_path: Path) -> None:
    route = respx.get(f"{BASE}/Pubissues_BBS_CumultveCatdem_ng/w", params={"IPO_NO": ATOMBERG})
    route.mock(return_value=httpx.Response(200, content=recorded(f"{ATOMBERG}_consolidated")))
    reader = adapter(DiskCache(tmp_path))

    for second in (0, 1):
        read_at = datetime(2026, 12, 15, 11, 45, second, tzinfo=UTC)
        reader.fetch(ATOMBERG, CONSOLIDATED, read_at)

    assert route.call_count == 2
    assert route.calls.last.request.headers["Origin"] == "https://www.bseindia.com/"
    assert sorted(path.name for path in (tmp_path / SOURCE_ID).iterdir()) == [
        "8138-consolidated-20261215T171500.json",
        "8138-consolidated-20261215T171501.json",
    ]


@pytest.mark.parametrize("payload", [b"<html></html>", b'{"Table": []}'])
@respx.mock
def test_an_answer_that_is_no_book_is_not_held(tmp_path: Path, payload: bytes) -> None:
    respx.get(url__startswith=BASE).mock(return_value=httpx.Response(200, content=payload))

    with pytest.raises((SchemaDrift, NotPublished)):
        adapter(DiskCache(tmp_path)).fetch(
            ATOMBERG, CONSOLIDATED, datetime(2026, 12, 15, 17, 15, tzinfo=INDIA)
        )

    assert not list(tmp_path.rglob("*.json"))
