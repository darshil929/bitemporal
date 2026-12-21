"""Reading BSE corporate actions and turning their purpose text into terms."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx

from pipelines.sources.bse.corporate_actions import (
    FIRST_YEAR,
    SOURCE_ID,
    BseCorporateActions,
    ScripResolver,
    normalize,
    parse_actions,
    parse_purpose,
    range_key,
    years,
)
from pipelines.sources.cache import DiskCache
from pipelines.sources.client import Throttle, ThrottledClient
from pipelines.sources.errors import SchemaDrift

CASSETTES = Path(__file__).resolve().parents[1] / "fixtures" / "cassettes"
BSE_ACTIONS = CASSETTES / "bse_corporate_actions"
BASE = "https://api.bseindia.com/BseIndiaAPI/api"
IDENTIFYING_USER_AGENT = "bitemporal (personal research)"

RELIANCE = "INE002A01018"
SHRIRAM = "INE721A01047"
TATA_MOTORS_PV = "INE155A01022"

SCRIP_TO_ISIN = ScripResolver.throughout(
    {"500325": RELIANCE, "511218": SHRIRAM, "500570": TATA_MOTORS_PV}
)
REPORTED_ON = date(2026, 8, 16)


def payload(scrip_code: str) -> bytes:
    return (BSE_ACTIONS / f"{scrip_code}.json").read_bytes()


def test_a_one_for_one_bonus_doubles_the_share_count() -> None:
    assert parse_purpose("Bonus issue 1:1") == ("bonus", "ordinary", Decimal(1), Decimal(2), None)


def test_a_one_for_two_bonus_takes_two_shares_to_three() -> None:
    """The terms are shares received to shares held, so the count goes from two to three."""
    assert parse_purpose("Bonus issue 1:2") == ("bonus", "ordinary", Decimal(2), Decimal(3), None)


def test_a_split_reads_its_terms_from_the_face_values() -> None:
    """The purpose text carries a double space that must not defeat the match."""
    assert parse_purpose("Stock  Split From Rs.10/- to Rs.2/-") == (
        "split",
        "ordinary",
        Decimal(1),
        Decimal(5),
        None,
    )


def test_a_rise_in_face_value_is_a_consolidation() -> None:
    action_type, _, ratio_from, ratio_to, _ = parse_purpose("Stock Split From Rs.1/- to Rs.10/-")

    assert action_type == "consolidation"
    assert ratio_from == Decimal(10)
    assert ratio_to == Decimal(1)


def test_a_dividend_reads_its_amount() -> None:
    assert parse_purpose("Final Dividend - Rs. - 10.0000") == (
        "dividend",
        "final",
        None,
        None,
        Decimal("10.0000"),
    )


def test_an_ordinary_and_a_special_dividend_on_one_day_stay_apart() -> None:
    """BSE reports both on the same ex-date, so the kind belongs in the key."""
    ordinary = parse_purpose("Dividend - Rs. - 8.7500")
    special = parse_purpose("Special Dividend - Rs. - 0.7500")

    assert ordinary[1] == "ordinary"
    assert special[1] == "special"


def test_an_action_whose_terms_are_not_in_the_text_is_reported_unhandled() -> None:
    """A spin off changes value by an amount the purpose text does not carry."""
    assert parse_purpose("Spin Off") == ("unhandled", "spin off", None, None, None)
    assert parse_purpose("Scheme of Arrangement")[0] == "unhandled"


def test_two_unhandled_actions_on_one_day_stay_apart() -> None:
    """The qualifier carries the text, which is what separates them in the key."""
    assert parse_purpose("Spin Off")[1] != parse_purpose("Scheme of Arrangement")[1]


def test_a_response_that_is_not_a_list_is_rejected() -> None:
    with pytest.raises(SchemaDrift):
        parse_actions(b'{"error": "no data"}')


def test_a_record_missing_its_ex_date_is_rejected() -> None:
    with pytest.raises(SchemaDrift) as failure:
        parse_actions(b'[{"scrip_code": 500325, "Purpose": "Bonus issue 1:1"}]')

    assert "exdate" in str(failure.value)


def test_the_recorded_reliance_bonus_normalizes() -> None:
    actions = normalize(parse_actions(payload("500325")), SCRIP_TO_ISIN, REPORTED_ON)
    bonus = [item for item in actions if item.action_type == "bonus"]

    assert len(bonus) == 1
    assert bonus[0].ex_date == date(2024, 10, 28)
    assert bonus[0].ratio_from == Decimal(1)
    assert bonus[0].ratio_to == Decimal(2)
    assert bonus[0].isin == RELIANCE


def test_the_recorded_shriram_split_normalizes() -> None:
    actions = normalize(parse_actions(payload("511218")), SCRIP_TO_ISIN, REPORTED_ON)
    splits = [item for item in actions if item.action_type == "split"]

    assert len(splits) == 1
    assert splits[0].ex_date == date(2025, 1, 10)
    assert splits[0].ratio_from == Decimal(1)
    assert splits[0].ratio_to == Decimal(5)


def test_the_recorded_spin_off_keeps_its_text_and_carries_no_terms() -> None:
    """A demerger moves the price on its ex-date while the record carries no terms to adjust by."""
    actions = normalize(parse_actions(payload("500570")), SCRIP_TO_ISIN, REPORTED_ON)
    unhandled = [item for item in actions if item.action_type == "unhandled"]

    assert len(unhandled) == 1
    assert unhandled[0].ex_date == date(2025, 10, 14)
    assert unhandled[0].isin == TATA_MOTORS_PV
    assert unhandled[0].purpose == "Spin Off"
    assert unhandled[0].qualifier == "spin off"
    assert unhandled[0].ratio_from is None
    assert unhandled[0].dividend_amount is None


def test_an_action_with_terms_keeps_no_text() -> None:
    """The text is held where it is the only record of what happened, not everywhere."""
    actions = normalize(parse_actions(payload("500325")), SCRIP_TO_ISIN, REPORTED_ON)

    assert all(item.purpose is None for item in actions)


def test_a_scrip_outside_the_mapping_is_skipped() -> None:
    assert normalize(parse_actions(payload("500325")), ScripResolver({}), REPORTED_ON) == ()


@pytest.mark.parametrize(
    "purpose",
    ["Bonus issue 0:0", "Bonus issue 2:0", "Stock split From Rs.0/- to Rs.0/-"],
    ids=["bonus with no terms", "bonus against nothing held", "split to no face value"],
)
def test_terms_that_name_no_ratio_are_unhandled(purpose: str) -> None:
    """BSE published a bonus of 0:0. A ratio with a zero side scales a price to nothing."""
    action_type, qualifier, ratio_from, ratio_to, amount = parse_purpose(purpose)

    assert action_type == "unhandled"
    assert qualifier == purpose.lower()
    assert (ratio_from, ratio_to, amount) == (None, None, None)


def test_a_closed_range_is_held_under_its_dates_alone() -> None:
    """An answer for a year already over does not change, so one file serves every later run."""
    key = range_key(date(2024, 1, 1), date(2024, 12, 31), REPORTED_ON)

    assert key == "exdate-20240101-20241231"


def test_a_range_still_open_is_held_under_the_day_it_was_read() -> None:
    """Actions are announced through the year, so an open year read tomorrow is a different answer."""
    key = range_key(date(2026, 1, 1), date(2026, 12, 31), REPORTED_ON)

    assert key == "exdate-20260101-20261231-as-of-20260816"


def test_a_range_is_asked_for_across_every_scrip_code() -> None:
    """With strSearch=D the endpoint answers the forthcoming actions whatever the range."""
    adapter = BseCorporateActions(None, None, f"{BASE}/")  # type: ignore[arg-type]

    url = adapter.url_for(date(2024, 10, 1), date(2024, 10, 31))

    assert url == (
        f"{BASE}/DefaultData/w?scripcode=&Fdate=20241001&Purposecode=&TDate=20241031"
        "&ddlcategorys=E&ddlindustrys=&segment=0&strSearch=S"
    )


@respx.mock
def test_a_range_is_asked_for_with_a_browsers_headers(tmp_path: Path) -> None:
    """The venue's edge refuses a client that does not present a current browser's headers."""
    answer = (BSE_ACTIONS / "exdate-20240101-20241231.json").read_bytes()
    route = respx.get(url__startswith=BASE).mock(return_value=httpx.Response(200, content=answer))
    client = ThrottledClient(
        SOURCE_ID, httpx.Client(headers={"User-Agent": IDENTIFYING_USER_AGENT}), Throttle(0.0)
    )
    adapter = BseCorporateActions(client, DiskCache(tmp_path), BASE)

    adapter.fetch(date(2024, 1, 1), date(2024, 12, 31), REPORTED_ON)

    sent = route.calls.last.request.headers
    assert sent["User-Agent"].startswith("Mozilla/5.0")
    assert "Chrome/" in sent["User-Agent"]
    assert sent["Origin"].startswith("https://www.bseindia.com")
    assert sent["Referer"] == "https://www.bseindia.com/"
    assert sent["Sec-Fetch-Site"] == "same-site"


def test_the_years_run_from_the_first_the_venue_records_to_the_one_after_collection() -> None:
    """An action announced late in a year can go ex early in the next."""
    walked = years(REPORTED_ON)

    assert walked[0] == (date(FIRST_YEAR, 1, 1), date(FIRST_YEAR, 12, 31))
    assert walked[-1] == (date(2027, 1, 1), date(2027, 12, 31))


SUMEET_CODE = "514211"
SUMEET_BEFORE, SUMEET_AFTER = "INE235C01010", "INE235C01036"
SUMEET = ScripResolver(
    {
        SUMEET_CODE: (
            (date(2016, 12, 12), date(2024, 10, 17), SUMEET_BEFORE),
            (date(2025, 9, 1), None, SUMEET_AFTER),
        )
    }
)


def test_an_action_belongs_to_the_isin_its_code_was_listed_under_on_the_ex_date() -> None:
    """An action dated before its code carried a new ISIN belongs to the ISIN of its ex-date."""
    assert SUMEET.resolve(SUMEET_CODE, date(2018, 8, 2)) == SUMEET_BEFORE
    assert SUMEET.resolve(SUMEET_CODE, date(2025, 10, 3)) == SUMEET_AFTER


def test_an_ex_date_outside_every_stretch_belongs_to_the_next_to_open() -> None:
    assert SUMEET.resolve(SUMEET_CODE, date(2010, 5, 1)) == SUMEET_BEFORE
    assert SUMEET.resolve(SUMEET_CODE, date(2025, 1, 15)) == SUMEET_AFTER


@pytest.mark.parametrize(
    ("unread_from", "ex_date", "waits"),
    [
        (date(2016, 12, 12), date(2018, 8, 2), True),
        (date(2016, 12, 12), date(2025, 10, 3), False),
        (date(2025, 11, 1), date(2018, 8, 2), False),
        (None, date(2018, 8, 2), False),
    ],
)
def test_an_action_waits_while_days_before_its_code_s_first_listing_are_unread(
    unread_from: date | None, ex_date: date, waits: bool
) -> None:
    listed = {SUMEET_CODE: ((date(2025, 9, 1), None, SUMEET_AFTER),)}

    resolver = ScripResolver(listed, unread_from=unread_from)

    assert resolver.awaits_history(SUMEET_CODE, ex_date) is waits


def test_an_ex_date_after_the_last_stretch_closed_belongs_to_it() -> None:
    closed = ScripResolver(
        {SUMEET_CODE: ((date(2016, 12, 12), date(2024, 10, 17), SUMEET_BEFORE),)}
    )

    assert closed.resolve(SUMEET_CODE, date(2025, 3, 3)) == SUMEET_BEFORE


def test_the_isin_listed_on_the_ex_date_is_followed_onto_its_successor() -> None:
    """Actions dated before a split belong to the ISIN the instrument trades under now."""
    shriram = ScripResolver(
        {
            "511218": (
                (date(2016, 12, 12), date(2025, 1, 9), "INE721A01013"),
                (date(2025, 1, 10), None, SHRIRAM),
            )
        },
        {"INE721A01013": SHRIRAM},
    )

    assert shriram.resolve("511218", date(2024, 2, 6)) == SHRIRAM


@respx.mock
def test_a_refused_answer_for_a_range_still_open_is_asked_for_again(tmp_path: Path) -> None:
    """An answer for a year already over is kept, being the answer every later run reads."""
    answer = (BSE_ACTIONS / "exdate-20240101-20241231.json").read_bytes()
    route = respx.get(url__startswith=BASE).mock(return_value=httpx.Response(200, content=answer))
    client = ThrottledClient(
        SOURCE_ID, httpx.Client(headers={"User-Agent": IDENTIFYING_USER_AGENT}), Throttle(0.0)
    )
    cache = DiskCache(tmp_path)
    adapter = BseCorporateActions(client, cache, BASE)
    open_year, closed_year = (
        (date(2026, 1, 1), date(2026, 12, 31)),
        (date(2025, 1, 1), date(2025, 12, 31)),
    )
    for first, last in (open_year, closed_year):
        adapter.fetch(first, last, REPORTED_ON)
        adapter.set_aside(first, last, REPORTED_ON)
        adapter.fetch(first, last, REPORTED_ON)

    kept = sorted(path.name for path in (tmp_path / SOURCE_ID).iterdir())
    assert route.call_count == 3
    assert kept == [
        "exdate-20250101-20251231.json",
        "exdate-20260101-20261231-as-of-20260816.json",
        "exdate-20260101-20261231-as-of-20260816.refused-1.json",
    ]
