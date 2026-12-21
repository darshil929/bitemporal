"""Reading NSE corporate actions and turning their subject text into terms."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx

from pipelines.sources.cache import DiskCache
from pipelines.sources.client import Throttle, ThrottledClient
from pipelines.sources.errors import SchemaDrift
from pipelines.sources.nse.corporate_actions import (
    FIRST_YEAR,
    SOURCE_ID,
    IsinResolver,
    NseCorporateActions,
    normalize,
    parse_actions,
    parse_subject,
    years,
)

CASSETTES = Path(__file__).resolve().parents[1] / "fixtures" / "cassettes" / "nse_corporate_actions"
BASE = "https://www.nseindia.com/api"
COLLECTED_ON = date(2026, 9, 26)

SHRIRAM_OLD, SHRIRAM_NEW = "INE721A01013", "INE721A01047"
BAJAJ_2016, BAJAJ_NOW = "INE296A01016", "INE296A01032"
HDFC_2011, HDFC_NOW = "INE040A01018", "INE040A01034"
HCL, ITC = "INE860A01027", "INE154A01025"

# Each ISIN held, mapped to the one it trades under now.
ISIN_NOW = {
    SHRIRAM_OLD: SHRIRAM_NEW,
    SHRIRAM_NEW: SHRIRAM_NEW,
    BAJAJ_2016: BAJAJ_NOW,
    HDFC_2011: HDFC_NOW,
    HCL: HCL,
    ITC: ITC,
}


def recorded(year: int) -> bytes:
    return (CASSETTES / f"exdate-{year}0101-{year}1231.json").read_bytes()


def terms(subject: str) -> list[tuple[str, str, Decimal | None, Decimal | None, Decimal | None]]:
    return parse_subject(subject)


def test_a_bonus_is_shares_received_for_shares_held() -> None:
    """A four for one bonus takes one share held to five."""
    assert terms("Bonus 4:1") == [("bonus", "ordinary", Decimal(1), Decimal(5), None)]


def test_a_split_reads_its_terms_from_the_face_values() -> None:
    subject = "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"

    assert terms(subject) == [("split", "ordinary", Decimal(1), Decimal(5), None)]


def test_a_face_value_that_rises_is_a_consolidation() -> None:
    assert terms("Consolidation Of Shares From Re 1/- Per Share To Rs 10/- Per Share") == [
        ("consolidation", "ordinary", Decimal(10), Decimal(1), None)
    ]


def test_a_bonus_and_a_split_in_one_subject_are_both_read() -> None:
    """A bonus and a split announced in one subject are both read."""
    subject = "Bonus 1:1 And Face Value Split From Rs.10/- To Rs.5/-"

    assert [item[0] for item in terms(subject)] == ["bonus", "split"]


def test_the_abbreviated_wording_of_a_split_is_read() -> None:
    """A split worded Fv Splt Frm Rs 10 To Re 1 is read as a split to one rupee."""
    assert terms("Fv Splt Frm Rs 10 To Re 1") == [
        ("split", "ordinary", Decimal(1), Decimal(10), None)
    ]


def test_a_split_stating_its_face_values_without_a_currency_is_read() -> None:
    subject = "Bonus 1:1 / Face Value Split From 10/- To Face Value 2/-"

    assert terms(subject) == [
        ("bonus", "ordinary", Decimal(1), Decimal(2), None),
        ("split", "ordinary", Decimal(1), Decimal(5), None),
    ]


def test_a_bonus_of_debentures_issues_no_shares() -> None:
    subject = "Scheme Of Arrangement - Bonus Debentures 6:1"

    assert [item[0] for item in terms(subject)] == ["unhandled"]


def test_each_dividend_in_a_subject_keeps_its_kind() -> None:
    subject = "Interim Dividend - Rs 12 Per Share Special Dividend - Rs 6 Per Share"

    assert terms(subject) == [
        ("dividend", "interim", None, None, Decimal(12)),
        ("dividend", "special", None, None, Decimal(6)),
    ]


def test_older_wordings_of_a_dividend_are_read() -> None:
    assert terms("Interim Dividend-Rs.18/- Per Share")[0][4] == Decimal(18)
    assert terms("Interim Dividend Of Re.1/- Per Share")[0][4] == Decimal(1)


def test_a_dividend_stated_as_a_share_of_face_value_is_kept_as_text() -> None:
    assert terms("Dividend-50%") == [("unhandled", "dividend-50%", None, None, None)]


def test_a_dividend_left_unread_beside_a_bonus_is_kept_as_text() -> None:
    assert [item[0] for item in terms("Agm/ Div-100%/Bonus 1:1")] == ["bonus", "unhandled"]


def test_older_wordings_of_a_bonus_are_read_and_a_bonus_of_other_shares_is_not() -> None:
    assert terms("Bonus Issue 1 : 1") == [("bonus", "ordinary", Decimal(1), Decimal(2), None)]
    assert terms("BONUS 1.5:1") == [("bonus", "ordinary", Decimal(1), Decimal("2.5"), None)]
    assert terms("BONUS 1:1.5") == [("bonus", "ordinary", Decimal("1.5"), Decimal("2.5"), None)]
    assert [item[0] for item in terms("Div-Rs.4.20 Pr Sh/Bon 1:1")] == ["bonus", "dividend"]
    for subject in ("Bonus Ncrps 4:1", "Bon 1 Dvr : 20 Eq Shares", "Bonus Preference Shares 21:1"):
        assert [item[0] for item in terms(subject)] == ["unhandled"]


def test_shorthand_wordings_of_a_dividend_are_read() -> None:
    assert terms("1st Int Div-Rs.2/- Per Sh") == [("dividend", "interim", None, None, Decimal(2))]
    assert terms("Agm/Div-Re.1/- Per Share") == [("dividend", "ordinary", None, None, Decimal(1))]
    assert terms("Agm/Divdnd-Rs.1.20 Per Sh")[0][4] == Decimal("1.20")
    assert terms("Int Dividend - Rs 0.75 Per Share")[0][1] == "ordinary"
    assert terms("Dividend Rs - 1.30 Per Share (Date Revised)")[0][4] == Decimal("1.30")
    assert terms("Dividend @ Re.0.10/- Per Share")[0][4] == Decimal("0.10")
    assert terms("Interim Div. Of Re. 0.70/- Per Equity Share Re.1/- Each") == [
        ("dividend", "interim", None, None, Decimal("0.70"))
    ]


def test_a_second_dividend_after_a_plus_keeps_its_kind() -> None:
    assert terms("Div - Fin Rs.3 + Spl Rs.5") == [
        ("dividend", "final", None, None, Decimal(3)),
        ("dividend", "special", None, None, Decimal(5)),
    ]
    assert terms("Dividend - Final Rs 4/- And Special Re 1/- Per Share") == [
        ("dividend", "final", None, None, Decimal(4)),
        ("dividend", "special", None, None, Decimal(1)),
    ]


def test_a_split_left_unread_beside_a_bonus_is_kept_as_text() -> None:
    for subject in ("Fv Spl-Rs10tore1/Bon-1:1", "Bonus 1:2 And Face Value Split Rs.10/- To Rs.5/-"):
        assert [item[0] for item in terms(subject)] == ["bonus", "unhandled"]


def test_a_sub_division_is_not_mistaken_for_a_dividend() -> None:
    subject = "Face Value Split (Sub-Division) - From Rs 2/- Per Share To Re 1/- Per Share"

    assert [item[0] for item in terms(subject)] == ["split"]


def test_a_notice_of_a_meeting_announces_no_action() -> None:
    assert terms("Annual General Meeting") == []
    assert terms("-") == []


def test_an_action_without_derivable_terms_keeps_its_text() -> None:
    assert terms("Demerger") == [("unhandled", "demerger", None, None, None)]


def test_actions_are_recorded_under_the_isin_each_instrument_carries_now() -> None:
    """An action filed under an ISIN the instrument carried years earlier is recorded under its
    current one.
    """
    actions = normalize(parse_actions(recorded(2025)), IsinResolver(ISIN_NOW), COLLECTED_ON)
    capital = {(item.isin, item.action_type, item.ex_date) for item in actions if item.ratio_from}

    assert capital == {
        (SHRIRAM_NEW, "split", date(2025, 1, 10)),
        (BAJAJ_NOW, "bonus", date(2025, 6, 16)),
        (BAJAJ_NOW, "split", date(2025, 6, 16)),
        (HDFC_NOW, "bonus", date(2025, 8, 26)),
    }
    assert all(item.as_of_date == COLLECTED_ON for item in actions)


def test_rows_outside_the_equity_series_are_left_out() -> None:
    """An InvIT's distribution is recorded in the IV series."""
    actions = normalize(parse_actions(recorded(2025)), IsinResolver(ISIN_NOW), COLLECTED_ON)

    assert "INE0MIZ23019" not in {item.isin for item in actions}


def test_an_isin_outside_the_tracked_universe_is_left_out() -> None:
    actions = normalize(parse_actions(recorded(2011)), IsinResolver({}), COLLECTED_ON)

    assert actions == ()


def test_a_response_that_is_not_a_list_is_refused() -> None:
    with pytest.raises(SchemaDrift):
        parse_actions(b'{"data": []}')


def test_the_years_run_from_1995_to_the_one_after_collection() -> None:
    walked = years(COLLECTED_ON)

    assert walked[0] == (date(FIRST_YEAR, 1, 1), date(FIRST_YEAR, 12, 31))
    assert walked[-1] == (date(2027, 1, 1), date(2027, 12, 31))


def test_a_range_is_asked_for_by_ex_date() -> None:
    adapter = NseCorporateActions(None, None, BASE)  # type: ignore[arg-type]

    url = adapter.url_for(date(2024, 10, 1), date(2024, 10, 31))

    assert url.endswith("index=equities&from_date=01-10-2024&to_date=31-10-2024")


@respx.mock
def test_an_answer_that_is_not_the_data_is_never_cached(tmp_path: Path) -> None:
    respx.get(url__startswith="https://www.nseindia.com/companies-listing").mock(
        return_value=httpx.Response(200)
    )
    respx.get(url__startswith=BASE).mock(return_value=httpx.Response(200, content=b"<html>"))
    cache = DiskCache(tmp_path)
    client = ThrottledClient("nse", httpx.Client(), Throttle(0.0), initial_backoff_seconds=0.001)
    adapter = NseCorporateActions(client, cache, BASE)

    with pytest.raises(SchemaDrift):
        adapter.fetch(date(2024, 1, 1), date(2024, 12, 31), COLLECTED_ON)

    assert not any(tmp_path.rglob("*.json"))


ONGC_BEFORE_2011, ONGC_NOW = "INE213A01011", "INE213A01029"
ONGC_LISTED = {"ONGC": ((date(2011, 6, 22), None, ONGC_NOW),)}


def test_an_isin_from_before_the_history_is_placed_by_the_ticker_listed_that_day() -> None:
    """An action filed under an ISIN retired before the history begins is placed by its ticker."""
    resolver = IsinResolver({ONGC_NOW: ONGC_NOW}, ONGC_LISTED)

    assert resolver.resolve(ONGC_BEFORE_2011, "ONGC", date(2016, 12, 15)) == ONGC_NOW


def test_a_ticker_not_listed_on_the_ex_date_places_nothing() -> None:
    resolver = IsinResolver({ONGC_NOW: ONGC_NOW}, ONGC_LISTED)

    assert resolver.resolve(ONGC_BEFORE_2011, "ONGC", date(2010, 12, 15)) is None


def test_an_isin_the_history_holds_is_followed_before_the_ticker() -> None:
    resolver = IsinResolver(
        {SHRIRAM_OLD: SHRIRAM_NEW}, {"SHRIRAMFIN": ((date(2011, 6, 22), None, "OTHER"),)}
    )

    assert resolver.resolve(SHRIRAM_OLD, "SHRIRAMFIN", date(2025, 1, 10)) == SHRIRAM_NEW


SUMEET_BEFORE, SUMEET_NOW = "INE235C01010", "INE235C01036"
SUMEET_LISTED = {
    "SUMEETINDS": (
        (date(2011, 6, 22), date(2024, 10, 17), SUMEET_BEFORE),
        (date(2025, 10, 3), None, SUMEET_NOW),
    )
}


@pytest.mark.parametrize(
    ("ex_date", "placed"),
    [(date(2018, 8, 2), SUMEET_BEFORE), (date(2025, 10, 3), SUMEET_NOW)],
)
def test_an_action_naming_a_retired_isin_is_placed_by_the_ticker_listed_that_day(
    ex_date: date, placed: str
) -> None:
    """NSE names the ISIN of before a suspension on actions of the ISIN that trades after it."""
    resolver = IsinResolver({isin: isin for isin in (SUMEET_BEFORE, SUMEET_NOW)}, SUMEET_LISTED)

    assert resolver.resolve(SUMEET_BEFORE, "SUMEETINDS", ex_date) == placed


ENSER_BEFORE, ENSER_AFTER = "INE0R9I01013", "INE0R9I01021"


def recorded_sme(year: int) -> bytes:
    return (CASSETTES / f"sme-exdate-{year}0101-{year}1231.json").read_bytes()


def segment_client() -> ThrottledClient:
    return ThrottledClient("nse", httpx.Client(), Throttle(0.0), initial_backoff_seconds=0.001)


@respx.mock
def test_a_range_holds_the_actions_of_both_market_segments(tmp_path: Path) -> None:
    """A range holds the actions of the SME platform and the main board alike."""
    respx.get(url__startswith="https://www.nseindia.com/companies-listing").mock(
        return_value=httpx.Response(200)
    )
    respx.get(url__regex=r".*index=equities.*").mock(
        return_value=httpx.Response(200, content=recorded(2025))
    )
    respx.get(url__regex=r".*index=sme.*").mock(
        return_value=httpx.Response(200, content=recorded_sme(2025))
    )
    adapter = NseCorporateActions(segment_client(), DiskCache(tmp_path), BASE)

    records = adapter.parse(adapter.fetch(date(2025, 1, 1), date(2025, 12, 31), COLLECTED_ON))

    symbols = {record["symbol"] for record in records}
    cached = sorted(path.name for path in tmp_path.rglob("*.json"))
    assert {"SHRIRAMFIN", "ENSER", "PRITIKA"} <= symbols
    assert cached == ["exdate-20250101-20251231.json", "sme-exdate-20250101-20251231.json"]


@respx.mock
def test_a_range_before_the_sme_platform_opened_asks_the_main_board_alone(tmp_path: Path) -> None:
    respx.get(url__startswith="https://www.nseindia.com/companies-listing").mock(
        return_value=httpx.Response(200)
    )
    main_board = respx.get(url__regex=r".*index=equities.*").mock(
        return_value=httpx.Response(200, content=recorded(2011))
    )
    sme = respx.get(url__regex=r".*index=sme.*").mock(
        return_value=httpx.Response(200, content=b"[]")
    )
    adapter = NseCorporateActions(segment_client(), DiskCache(tmp_path), BASE)

    adapter.fetch(date(2011, 1, 1), date(2011, 12, 31), COLLECTED_ON)

    assert main_board.called
    assert not sme.called


def test_an_sme_row_is_placed_by_the_ticker_listed_on_its_ex_date() -> None:
    """An SME row's isin field holds a number, so the row resolves by the ticker listed on its
    ex-date.
    """
    resolver = IsinResolver(
        {ENSER_BEFORE: ENSER_AFTER, ENSER_AFTER: ENSER_AFTER},
        {
            "ENSER": (
                (date(2023, 5, 1), date(2025, 2, 6), ENSER_BEFORE),
                (date(2025, 2, 7), None, ENSER_AFTER),
            )
        },
    )

    actions = normalize(parse_actions(recorded_sme(2025)), resolver, COLLECTED_ON)

    enser = sorted(
        (item.action_type, item.ex_date, item.ratio_from, item.ratio_to)
        for item in actions
        if item.isin == ENSER_AFTER
    )
    assert enser == [
        ("bonus", date(2025, 1, 3), Decimal(1), Decimal(2)),
        ("split", date(2025, 2, 7), Decimal(1), Decimal(5)),
    ]


PRITIKA_BEFORE, PRITIKA_AFTER = "INE0MJQ01012", "INE0MJQ01020"
PRITIKA_LISTED = {
    "PRITIKA": (
        (date(2022, 12, 8), date(2025, 2, 13), PRITIKA_BEFORE),
        (date(2025, 2, 17), None, PRITIKA_AFTER),
    )
}


def test_an_ex_date_while_trading_was_halted_belongs_to_the_listing_opening_after_it() -> None:
    """An ex-date falling while trading was halted belongs to the listing that opens after it."""
    resolver = IsinResolver(
        {PRITIKA_BEFORE: PRITIKA_AFTER, PRITIKA_AFTER: PRITIKA_AFTER}, PRITIKA_LISTED
    )

    actions = normalize(parse_actions(recorded_sme(2025)), resolver, COLLECTED_ON)

    pritika = [
        (item.isin, item.action_type, item.ex_date, item.ratio_from, item.ratio_to)
        for item in actions
        if item.isin == PRITIKA_AFTER
    ]
    assert pritika == [(PRITIKA_AFTER, "split", date(2025, 2, 14), Decimal(1), Decimal(2))]


def test_an_ex_date_more_than_a_week_before_a_listing_opens_places_nothing() -> None:
    """A ticker taken up by a later listing does not claim actions from before it."""
    resolver = IsinResolver({}, PRITIKA_LISTED)

    assert resolver.resolve("400100", "PRITIKA", date(2022, 11, 30)) is None


def test_every_segment_s_refused_answer_for_a_range_still_open_is_set_aside(
    tmp_path: Path,
) -> None:
    cache = DiskCache(tmp_path)
    adapter = NseCorporateActions(None, cache, BASE)  # type: ignore[arg-type]
    collected_on = date(2026, 11, 9)
    for key in (
        "exdate-20260101-20261231-as-of-20261109",
        "sme-exdate-20260101-20261231-as-of-20261109",
        "exdate-20250101-20251231",
    ):
        cache.write(SOURCE_ID, key, ".json", b"[]")

    adapter.set_aside(date(2026, 1, 1), date(2026, 12, 31), collected_on)
    adapter.set_aside(date(2025, 1, 1), date(2025, 12, 31), collected_on)

    assert sorted(path.name for path in (tmp_path / SOURCE_ID).iterdir()) == [
        "exdate-20250101-20251231.json",
        "exdate-20260101-20261231-as-of-20261109.refused-1.json",
        "sme-exdate-20260101-20261231-as-of-20261109.refused-1.json",
    ]
