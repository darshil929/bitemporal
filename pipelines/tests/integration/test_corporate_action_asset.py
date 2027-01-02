"""Reading corporate actions a year of ex-dates at a time, by invoking the asset with recorded responses."""

import json
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
import respx
from alembic.config import Config
from dagster import build_asset_context

from fixtures.database import MIGRATION_SCHEMA, PointedDatabase
from pipelines.assets.ingestion.corporate_actions import ingest_actions
from pipelines.facts import persist_actions
from pipelines.models.corporate_action import CorporateActionRecord
from pipelines.resources import CorporateActions
from pipelines.sources.bse.corporate_actions import BseCorporateActions
from pipelines.sources.errors import SourceUnavailable
from pipelines.sources.registry import SourceDefinition

CASSETTES = Path(__file__).resolve().parents[1] / "fixtures" / "cassettes" / "bse_corporate_actions"

RELIANCE = ("500325", "INE002A01018")
TATA_MOTORS = ("500570", "INE155A01022")
SHRIRAM_CODE = "511218"
SHRIRAM_OLD = "INE721A01013"
SHRIRAM_NEW = "INE721A01047"
JB_CHEMICALS = ("506943", "INE572A01036")

YEAR_2024 = (date(2024, 1, 1), date(2024, 12, 31))
YEAR_2025 = (date(2025, 1, 1), date(2025, 12, 31))
RECORDED = {
    YEAR_2024: "exdate-20240101-20241231.json",
    YEAR_2025: "exdate-20250101-20251231.json",
}
COLLECTED_ON = date(2026, 9, 25)


class RecordedActions:
    """The real adapter and registry entry, answering each range from the response recorded for it.

    A range the venue is answered for with another range's response stands for a file saved under
    the wrong name, and a range with no response for one the venue would not serve.
    """

    def __init__(self, served: dict[tuple[date, date], str | bytes] | None = None) -> None:
        self._real = CorporateActions()
        self._served = RECORDED if served is None else served
        self.asked: list[tuple[date, date]] = []
        self.set_aside: list[tuple[date, date]] = []

    def definition(self) -> SourceDefinition:
        return self._real.definition()

    def adapter(self) -> BseCorporateActions:
        adapter = self._real.adapter()

        def fetch(first: date, last: date, collected_on: date) -> bytes:
            self.asked.append((first, last))
            name = self._served.get((first, last))
            if name is None:
                raise SourceUnavailable(f"the venue did not serve {first} to {last}")
            return name if isinstance(name, bytes) else (CASSETTES / name).read_bytes()

        def set_aside(first: date, last: date, collected_on: date) -> None:
            self.set_aside.append((first, last))

        adapter.fetch = fetch  # type: ignore[method-assign]
        adapter.set_aside = set_aside  # type: ignore[method-assign]
        return adapter


@pytest.fixture
def database(migrated: Config, postgres_dsn: str) -> Iterator[PointedDatabase]:
    with psycopg.connect(postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        for isin in (RELIANCE[1], TATA_MOTORS[1], SHRIRAM_OLD, SHRIRAM_NEW):
            open_.execute(
                "insert into instrument_master (isin, name, country, instrument_type)"
                " values (%s, %s, 'IN', 'equity')",
                (isin, isin),
            )
        listings = [
            (RELIANCE[1], "RELIANCE", RELIANCE[0], "2024-01-01", None, None),
            (TATA_MOTORS[1], "TATAMOTORS", TATA_MOTORS[0], "2024-01-01", None, None),
            (SHRIRAM_OLD, "SHRIRAMFIN", SHRIRAM_CODE, "2024-01-01", "2025-01-09", "superseded"),
            (SHRIRAM_NEW, "SHRIRAMFIN", SHRIRAM_CODE, "2025-01-10", None, None),
        ]
        for isin, symbol, code, opened, closed, reason in listings:
            open_.execute(
                "insert into listing (isin, exchange, local_symbol, scrip_code, listing_date,"
                " delisting_date, closure_reason) values (%s, 'BSE', %s, %s, %s, %s, %s)",
                (isin, symbol, code, opened, closed, reason),
            )
        open_.execute(
            "insert into instrument_succession"
            " (predecessor_isin, exchange, successor_isin, changed_on)"
            " values (%s, 'BSE', %s, '2025-01-10')",
            (SHRIRAM_OLD, SHRIRAM_NEW),
        )
        open_.commit()

    yield PointedDatabase(dsn=postgres_dsn)

    with psycopg.connect(postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        for table in (
            "price_daily",
            "corporate_action",
            "ingestion_log",
            "instrument_succession",
            "listing",
            "instrument_master",
        ):
            open_.execute(f"delete from {table}")
        open_.commit()


def rows(dsn: str, sql: str, params: tuple[str, ...] = ()) -> list[tuple]:
    with psycopg.connect(dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        return open_.execute(sql, params).fetchall()


def trade(dsn: str, isin: str, venue: str, day: date) -> None:
    """Stores a bar of the instrument at the venue on the day."""
    with psycopg.connect(dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        open_.execute(
            "insert into price_daily (isin, venue, trade_date, as_of_date, open, high, low, close,"
            " volume, local_symbol) values (%s, %s, %s, %s, 100, 100, 100, 100, 1, %s)",
            (isin, venue, day, day, isin),
        )
        open_.commit()


def run(
    database: PointedDatabase, recorded: RecordedActions, *ranges: tuple[date, date]
) -> dict[str, object]:
    result = ingest_actions(build_asset_context(), database, recorded, list(ranges), COLLECTED_ON)
    return dict(result.metadata)


def test_one_answer_carries_the_actions_of_every_scrip_code(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """A year of ex-dates is one request, not one per scrip code."""
    recorded = RecordedActions()

    run(database, recorded, YEAR_2024)

    stored = rows(postgres_dsn, "select distinct isin from corporate_action order by isin")
    bonus = rows(
        postgres_dsn,
        "select ex_date::text, ratio_from, ratio_to from corporate_action"
        " where isin = %s and action_type = 'bonus'",
        (RELIANCE[1],),
    )
    assert recorded.asked == [YEAR_2024]
    assert stored == [(RELIANCE[1],), (TATA_MOTORS[1],), (SHRIRAM_NEW,)]
    assert bonus == [("2024-10-28", Decimal(1), Decimal(2))]


def test_actions_are_recorded_against_the_isin_the_code_trades_under_now(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """The split issued a new ISIN, and the history the venue returns belongs to the current one."""
    run(database, RecordedActions(), YEAR_2025)

    shriram = rows(
        postgres_dsn,
        "select distinct isin from corporate_action where isin in (%s, %s)",
        (SHRIRAM_OLD, SHRIRAM_NEW),
    )
    split = rows(
        postgres_dsn,
        "select ex_date::text from corporate_action where isin = %s and action_type = 'split'",
        (SHRIRAM_NEW,),
    )
    assert shriram == [(SHRIRAM_NEW,)]
    assert split == [("2025-01-10",)]


def test_a_year_the_venue_will_not_serve_costs_that_year_alone(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    recorded = RecordedActions({YEAR_2025: RECORDED[YEAR_2025]})

    metadata = run(database, recorded, YEAR_2024, YEAR_2025)

    outcomes = dict(rows(postgres_dsn, "select outcome, count(*) from ingestion_log group by 1"))
    assert metadata["ranges"] == 1
    assert metadata["failed"] == 1
    assert outcomes == {"succeeded": 1, "failed": 1}


def test_an_answer_holding_ex_dates_outside_its_range_is_refused(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """A file saved under the name of another year describes a range other than the one read."""
    recorded = RecordedActions({YEAR_2025: RECORDED[YEAR_2024]})

    metadata = run(database, recorded, YEAR_2025)

    assert metadata["failed"] == 1
    assert rows(postgres_dsn, "select count(*) from corporate_action")[0][0] == 0


def hold(dsn: str, *actions: CorporateActionRecord) -> None:
    with psycopg.connect(dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        persist_actions(open_, list(actions))
        open_.commit()


# A text a complete answer holding Reliance's bonus of that day would withdraw.
RELIANCE_BONUS_TEXT = CorporateActionRecord(
    isin=RELIANCE[1],
    action_type="unhandled",
    ex_date=date(2024, 10, 28),
    source_id="bse_corporate_actions",
    as_of_date=date(2026, 9, 22),
    qualifier="bonus issue in the ratio of one for one",
    purpose="Bonus Issue in the ratio of one for one",
)
RELIANCE_INTERIM = CorporateActionRecord(
    isin=RELIANCE[1],
    action_type="dividend",
    ex_date=date(2024, 3, 15),
    source_id="bse_corporate_actions",
    as_of_date=date(2026, 9, 22),
    qualifier="interim",
    dividend_amount=Decimal(5),
)


def test_an_answer_lacking_an_action_already_stored_fails_its_year_and_stores_what_it_holds(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """A range the venue cut short reads the same as a year with fewer actions in it; the stored
    action stays, the answer's own actions are stored, no text is withdrawn on its word, and the
    answer is set aside.

    A bar 30 days before collection still counts as the venue trading the instrument.
    """
    trade(postgres_dsn, RELIANCE[1], "BSE", COLLECTED_ON - timedelta(days=30))
    hold(postgres_dsn, RELIANCE_INTERIM, RELIANCE_BONUS_TEXT)
    recorded = RecordedActions()

    metadata = run(database, recorded, YEAR_2024)

    logged = rows(postgres_dsn, "select outcome, detail from ingestion_log")
    withdrawn = rows(postgres_dsn, "select count(*) from corporate_action where is_withdrawn")
    assert (metadata["failed"], metadata["ranges"], metadata["written"]) == (1, 0, 7)
    assert (metadata["withdrawn"], withdrawn[0][0]) == (0, 0)
    assert logged[0][0] == "failed"
    assert "lacks 1 actions already stored" in logged[0][1]
    assert logged[0][1].endswith("stored 7 new or restated actions it holds")
    assert rows(postgres_dsn, "select count(*) from corporate_action")[0][0] == 9
    assert recorded.set_aside == [YEAR_2024]


def restated_2024(purpose: str, replacement: str) -> bytes:
    """The recorded 2024 answer with one purpose text restated."""
    answer = json.loads((CASSETTES / RECORDED[YEAR_2024]).read_bytes())
    for record in answer:
        if record["Purpose"].strip() == purpose:
            record["Purpose"] = replacement
    return json.dumps(answer).encode()


def test_a_short_answer_stores_no_text_for_a_day_read_with_terms(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """BSE names a dividend before its amount, and a short answer can carry that text again."""
    trade(postgres_dsn, RELIANCE[1], "BSE", COLLECTED_ON - timedelta(days=1))
    final = CorporateActionRecord(
        isin=RELIANCE[1],
        action_type="dividend",
        ex_date=date(2024, 8, 19),
        source_id="bse_corporate_actions",
        as_of_date=date(2026, 9, 22),
        qualifier="final",
        dividend_amount=Decimal(10),
    )
    hold(postgres_dsn, RELIANCE_INTERIM, final)
    reverted = restated_2024("Final Dividend - Rs. - 10.0000", "Final Dividend")

    metadata = run(database, RecordedActions({YEAR_2024: reverted}), YEAR_2024)

    texts = rows(
        postgres_dsn,
        "select count(*) from corporate_action where isin = %s and action_type = 'unhandled'",
        (RELIANCE[1],),
    )
    assert (metadata["failed"], texts[0][0]) == (1, 0)


def test_a_withdrawal_already_held_under_the_day_is_not_counted(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """A text stored on the day of collection holds that day's key, so its withdrawal is not
    written until a later day."""
    trade(postgres_dsn, RELIANCE[1], "BSE", COLLECTED_ON - timedelta(days=1))
    hold(postgres_dsn, RELIANCE_BONUS_TEXT.model_copy(update={"as_of_date": COLLECTED_ON}))

    metadata = run(database, RecordedActions(), YEAR_2024)

    withdrawn = rows(postgres_dsn, "select count(*) from corporate_action where is_withdrawn")
    assert (metadata["failed"], metadata["withdrawn"], withdrawn[0][0]) == (0, 0, 0)


def test_an_answer_lacking_the_actions_of_an_instrument_the_venue_no_longer_trades_is_read(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """The venue's answer leaves out every action of a scrip that has left it, as after an amalgamation."""
    code, isin = JB_CHEMICALS
    with psycopg.connect(postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        open_.execute(
            "insert into instrument_master (isin, name, country, instrument_type)"
            " values (%s, %s, 'IN', 'equity')",
            (isin, isin),
        )
        open_.execute(
            "insert into listing (isin, exchange, local_symbol, scrip_code, listing_date)"
            " values (%s, 'BSE', 'JBCHEPHARM', %s, '2023-09-18')",
            (isin, code),
        )
        persist_actions(
            open_,
            [
                CorporateActionRecord(
                    isin=isin,
                    action_type="dividend",
                    ex_date=date(2024, 2, 16),
                    source_id="bse_corporate_actions",
                    as_of_date=date(2026, 9, 22),
                    qualifier="interim",
                    dividend_amount=Decimal("5.5"),
                )
            ],
        )
        open_.commit()
    trade(postgres_dsn, isin, "BSE", date(2026, 7, 16))

    metadata = run(database, RecordedActions(), YEAR_2024)

    logged = rows(postgres_dsn, "select outcome, detail from ingestion_log")
    kept = rows(postgres_dsn, "select ex_date::text from corporate_action where isin = %s", (isin,))
    assert (metadata["failed"], metadata["excused"], metadata["written"]) == (0, 1, 7)
    assert logged == [
        (
            "succeeded",
            (
                "lacks 1 actions of instruments untraded at BSE for 30 days:"
                f" {isin} dividend 2024-02-16 interim"
            ),
        )
    ]
    assert kept == [("2024-02-16",)]


def test_an_action_read_again_with_the_same_terms_is_not_stored_again(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """Re-reading a year on a later day adds no version where nothing about the action changed."""
    first = run(database, RecordedActions(), YEAR_2024)
    later = ingest_actions(
        build_asset_context(), database, RecordedActions(), [YEAR_2024], date(2026, 9, 26)
    )

    assert first["written"] == 7
    assert later.metadata["written"] == 0


def unlink_shriram(dsn: str) -> None:
    """Leaves the code carrying two ISINs with nothing linking the first to the second."""
    with psycopg.connect(dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        open_.execute("delete from instrument_succession")
        open_.commit()


def test_an_action_stays_with_the_isin_listed_on_its_ex_date_where_no_succession_follows(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """A code that took another ISIN with no succession recorded carries two instruments."""
    unlink_shriram(postgres_dsn)

    run(database, RecordedActions(), YEAR_2024)

    shriram = rows(
        postgres_dsn,
        "select distinct isin from corporate_action where isin in (%s, %s)",
        (SHRIRAM_OLD, SHRIRAM_NEW),
    )
    assert shriram == [(SHRIRAM_OLD,)]


def test_an_action_stored_under_the_code_s_later_isin_is_still_recognised(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """An action placed differently than when it was stored is the same record, not a lost one."""
    unlink_shriram(postgres_dsn)
    with psycopg.connect(postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        persist_actions(
            open_,
            [
                CorporateActionRecord(
                    isin=SHRIRAM_NEW,
                    action_type="dividend",
                    ex_date=date(2024, 2, 6),
                    source_id="bse_corporate_actions",
                    as_of_date=date(2026, 9, 22),
                    qualifier="interim",
                    dividend_amount=Decimal(10),
                )
            ],
        )
        open_.commit()

    metadata = run(database, RecordedActions(), YEAR_2024)

    placed = rows(
        postgres_dsn,
        "select isin from corporate_action where ex_date = '2024-02-06' order by isin",
    )
    assert metadata["failed"] == 0
    assert placed == [(SHRIRAM_OLD,), (SHRIRAM_NEW,)]


def list_shriram(dsn: str, isin: str, first: date, last: date | None) -> None:
    with psycopg.connect(dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        open_.execute(
            "insert into listing (isin, exchange, local_symbol, scrip_code, listing_date,"
            " delisting_date, closure_reason) values (%s, 'BSE', 'SHRIRAMFIN', %s, %s, %s, %s)",
            (isin, SHRIRAM_CODE, first, last, "delisted" if last else None),
        )
        open_.commit()


def ask_for_every_day(dsn: str) -> None:
    """Records an answer for each day of BSE's price files up to the collection."""
    with psycopg.connect(dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        open_.execute(
            "insert into ingestion_log"
            " (source_id, partition_key, schema_version, outcome, row_count)"
            " select 'bse_bhavcopy_equity', to_char(day, 'YYYY-MM-DD'), 'udiff', 'succeeded', 1"
            " from generate_series(date '2016-12-12', %s::date, interval '1 day') as day",
            (COLLECTED_ON,),
        )
        open_.commit()


def test_an_action_from_before_a_code_s_first_listing_waits_for_the_older_history(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """A code's earlier ISIN is unknown until the days before its first listing are asked for."""
    unlink_shriram(postgres_dsn)
    with psycopg.connect(postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        open_.execute("delete from listing where isin = %s", (SHRIRAM_OLD,))
        open_.commit()
    placed = "select isin from corporate_action where isin in (%s, %s) group by isin"

    run(database, RecordedActions(), YEAR_2024)
    recent = rows(postgres_dsn, placed, (SHRIRAM_OLD, SHRIRAM_NEW))
    list_shriram(postgres_dsn, SHRIRAM_OLD, date(2016, 12, 12), date(2024, 12, 20))
    ask_for_every_day(postgres_dsn)
    metadata = run(database, RecordedActions(), YEAR_2024)

    assert (recent, metadata["failed"]) == ([], 0)
    assert rows(postgres_dsn, placed, (SHRIRAM_OLD, SHRIRAM_NEW)) == [(SHRIRAM_OLD,)]


def test_an_action_from_before_the_history_begins_belongs_to_the_first_listing(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    unlink_shriram(postgres_dsn)
    with psycopg.connect(postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        open_.execute("delete from listing where isin = %s", (SHRIRAM_OLD,))
        open_.commit()
    ask_for_every_day(postgres_dsn)

    run(database, RecordedActions(), YEAR_2024)

    shriram = rows(
        postgres_dsn,
        "select isin from corporate_action where isin in (%s, %s) group by isin",
        (SHRIRAM_OLD, SHRIRAM_NEW),
    )
    assert shriram == [(SHRIRAM_NEW,)]


@respx.mock
def test_a_year_on_a_paused_host_is_read_from_the_cache_alone(
    database: PointedDatabase, postgres_dsn: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A year the cache holds is read. One it does not hold is not asked and fails nothing, and the
    ingestion log records it nowhere."""
    monkeypatch.setenv("SOURCE_PAUSED_HOSTS", "api.bseindia.com")
    monkeypatch.setenv("SOURCE_CACHE_DIR", str(tmp_path))
    held = tmp_path / "bse_corporate_actions" / RECORDED[YEAR_2024]
    held.parent.mkdir()
    held.write_bytes((CASSETTES / RECORDED[YEAR_2024]).read_bytes())
    venue = respx.get(url__startswith=CorporateActions().definition().base_url)

    result = ingest_actions(
        build_asset_context(), database, CorporateActions(), [YEAR_2024, YEAR_2025], COLLECTED_ON
    )

    metadata = dict(result.metadata)
    assert not venue.called
    assert (metadata["ranges"], metadata["failed"], metadata["paused"]) == (1, 0, 1)
    assert rows(postgres_dsn, "select partition_key, outcome from ingestion_log") == [
        ("20240101-20241231", "succeeded")
    ]
    [(stored,)] = rows(postgres_dsn, "select count(*) from corporate_action")
    assert stored > 0
