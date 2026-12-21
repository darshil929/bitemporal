"""Reading NSE corporate actions a year of ex-dates at a time, by invoking the asset with recorded responses."""

from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from alembic.config import Config
from dagster import build_asset_context
from test_corporate_action_asset import trade

from fixtures.database import MIGRATION_SCHEMA, PointedDatabase
from pipelines.assets.ingestion.nse_corporate_actions import ingest_nse_actions
from pipelines.facts import persist_actions
from pipelines.models.corporate_action import CorporateActionRecord
from pipelines.resources import NseActions
from pipelines.sources.errors import SourceUnavailable
from pipelines.sources.nse.corporate_actions import NseCorporateActions
from pipelines.sources.registry import SourceDefinition

CASSETTES = Path(__file__).resolve().parents[1] / "fixtures" / "cassettes" / "nse_corporate_actions"

SHRIRAM_OLD, SHRIRAM_NEW = "INE721A01013", "INE721A01047"
HCL, ITC = "INE860A01027", "INE154A01025"
YEAR_2025 = (date(2025, 1, 1), date(2025, 12, 31))
YEAR_2024 = (date(2024, 1, 1), date(2024, 12, 31))
COLLECTED_ON = date(2026, 9, 26)
SHRIRAM_SPLIT = "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"


class RecordedActions:
    """The real adapter and registry entry, answering a year from NSE's recorded response."""

    def __init__(self) -> None:
        self._real = NseActions()
        self.set_aside: list[tuple[date, date]] = []

    def definition(self) -> SourceDefinition:
        return self._real.definition()

    def adapter(self) -> NseCorporateActions:
        adapter = self._real.adapter()

        def fetch(first: date, last: date, collected_on: date) -> bytes:
            if (first, last) != YEAR_2025:
                raise SourceUnavailable(f"the venue did not serve {first} to {last}")
            return (CASSETTES / "exdate-20250101-20251231.json").read_bytes()

        def set_aside(first: date, last: date, collected_on: date) -> None:
            self.set_aside.append((first, last))

        adapter.fetch = fetch  # type: ignore[method-assign]
        adapter.set_aside = set_aside  # type: ignore[method-assign]
        return adapter


@pytest.fixture
def database(migrated: Config, postgres_dsn: str) -> Iterator[PointedDatabase]:
    with psycopg.connect(postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        for isin in (SHRIRAM_OLD, SHRIRAM_NEW, HCL, ITC):
            open_.execute(
                "insert into instrument_master (isin, name, country, instrument_type)"
                " values (%s, %s, 'IN', 'equity')",
                (isin, isin),
            )
        open_.execute(
            "insert into instrument_succession"
            " (predecessor_isin, exchange, successor_isin, changed_on)"
            " values (%s, 'NSE', %s, '2025-01-10')",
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


def rows(dsn: str, sql: str) -> list[tuple]:
    with psycopg.connect(dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        return open_.execute(sql).fetchall()


def test_an_action_filed_under_an_earlier_isin_is_recorded_under_its_successor(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """An action NSE files under the ISIN a split retired is recorded under its successor."""
    ingest_nse_actions(
        build_asset_context(), database, RecordedActions(), [YEAR_2025], COLLECTED_ON
    )

    split = rows(
        postgres_dsn,
        "select isin, ex_date::text, ratio_from, ratio_to from corporate_action where action_type = 'split'",
    )
    assert split == [(SHRIRAM_NEW, "2025-01-10", Decimal(1), Decimal(5))]


def test_every_action_of_a_tracked_instrument_is_stored_and_the_rest_left_out(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """Instruments outside the tracked universe and rows outside the series are left out."""
    ingest_nse_actions(
        build_asset_context(), database, RecordedActions(), [YEAR_2025], COLLECTED_ON
    )

    stored = rows(
        postgres_dsn,
        "select isin, action_type, qualifier, source_id from corporate_action order by isin, qualifier",
    )
    assert sorted(stored) == sorted(
        [
            (ITC, "unhandled", "demerger", "nse_corporate_actions"),
            (SHRIRAM_NEW, "split", "ordinary", "nse_corporate_actions"),
            (HCL, "dividend", "interim", "nse_corporate_actions"),
            (HCL, "dividend", "special", "nse_corporate_actions"),
        ]
    )


def test_a_year_the_venue_will_not_serve_costs_that_year_alone(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    result = ingest_nse_actions(
        build_asset_context(), database, RecordedActions(), [YEAR_2024, YEAR_2025], COLLECTED_ON
    )

    outcomes = dict(rows(postgres_dsn, "select outcome, count(*) from ingestion_log group by 1"))
    assert result.metadata["ranges"] == 1
    assert outcomes == {"succeeded": 1, "failed": 1}


def hold_unhandled(dsn: str, isin: str, ex_date: date, text: str) -> None:
    with psycopg.connect(dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        persist_actions(
            open_,
            [
                CorporateActionRecord(
                    isin=isin,
                    action_type="unhandled",
                    ex_date=ex_date,
                    source_id="nse_corporate_actions",
                    as_of_date=date(2026, 9, 25),
                    qualifier=text.lower(),
                    purpose=text,
                )
            ],
        )
        open_.commit()


def test_an_action_held_unhandled_is_answered_by_the_terms_read_from_it(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """A parser that learned to read a subject answers the action it once left unhandled."""
    hold_unhandled(postgres_dsn, SHRIRAM_NEW, date(2025, 1, 10), SHRIRAM_SPLIT)

    result = ingest_nse_actions(
        build_asset_context(), database, RecordedActions(), [YEAR_2025], COLLECTED_ON
    )

    split = rows(postgres_dsn, "select isin from corporate_action where action_type = 'split'")
    assert result.metadata["failed"] == 0
    assert split == [(SHRIRAM_NEW,)]


def test_a_text_the_answer_replaces_with_terms_is_withdrawn_once(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """The text is withdrawn on the day noticed; the demerger the answer still holds stays."""
    hold_unhandled(postgres_dsn, SHRIRAM_NEW, date(2025, 1, 10), SHRIRAM_SPLIT)

    first = ingest_nse_actions(
        build_asset_context(), database, RecordedActions(), [YEAR_2025], COLLECTED_ON
    )
    again = ingest_nse_actions(
        build_asset_context(),
        database,
        RecordedActions(),
        [YEAR_2025],
        COLLECTED_ON + timedelta(days=1),
    )

    withdrawn = rows(
        postgres_dsn,
        "select isin, qualifier, as_of_date::text from corporate_action where is_withdrawn",
    )
    assert withdrawn == [(SHRIRAM_NEW, SHRIRAM_SPLIT.lower(), "2026-09-26")]
    assert (first.metadata["withdrawn"], again.metadata["withdrawn"]) == (1, 0)


def test_an_action_held_unhandled_on_a_day_the_answer_lacks_is_refused(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    hold_unhandled(postgres_dsn, ITC, date(2025, 2, 3), "Scheme Of Arrangement")
    trade(postgres_dsn, ITC, "NSE", date(2026, 9, 25))

    result = ingest_nse_actions(
        build_asset_context(), database, RecordedActions(), [YEAR_2025], COLLECTED_ON
    )

    assert result.metadata["failed"] == 1


def list_at_nse(dsn: str, isin: str, first: date, last: date | None) -> None:
    with psycopg.connect(dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        open_.execute(
            "insert into listing"
            " (isin, exchange, local_symbol, listing_date, delisting_date, closure_reason)"
            " values (%s, 'NSE', 'SHRIRAMFIN', %s, %s, %s)",
            (isin, first, last, "delisted" if last else None),
        )
        open_.commit()


def test_a_year_read_again_once_older_history_is_held_places_its_actions_alike(
    database: PointedDatabase, postgres_dsn: str
) -> None:
    """The retired ISIN an action names becomes known only once the older years are stored."""
    with psycopg.connect(postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        open_.execute("delete from instrument_succession")
        open_.execute("delete from instrument_master where isin = %s", (SHRIRAM_OLD,))
        open_.commit()
    list_at_nse(postgres_dsn, SHRIRAM_NEW, date(2025, 1, 10), None)
    trade(postgres_dsn, SHRIRAM_NEW, "NSE", date(2026, 9, 25))
    ingest_nse_actions(
        build_asset_context(), database, RecordedActions(), [YEAR_2025], COLLECTED_ON
    )

    with psycopg.connect(postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public") as open_:
        open_.execute(
            "insert into instrument_master (isin, name, country, instrument_type)"
            " values (%s, %s, 'IN', 'equity')",
            (SHRIRAM_OLD, SHRIRAM_OLD),
        )
        open_.commit()
    list_at_nse(postgres_dsn, SHRIRAM_OLD, date(2011, 6, 22), date(2024, 10, 17))
    again = ingest_nse_actions(
        build_asset_context(), database, RecordedActions(), [YEAR_2025], COLLECTED_ON
    )

    split = rows(postgres_dsn, "select isin from corporate_action where action_type = 'split'")
    assert (again.metadata["failed"], split) == (0, [(SHRIRAM_NEW,)])
