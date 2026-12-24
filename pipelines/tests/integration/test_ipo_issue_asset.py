"""Reading the exchange's list of public issues, by invoking the asset with recorded answers."""

from datetime import date, datetime
from pathlib import Path

import psycopg
import pytest
from alembic.config import Config
from dagster import AssetCheckResult, MaterializeResult, build_asset_context

from fixtures.database import MIGRATION_SCHEMA, PointedDatabase
from pipelines import india_clock
from pipelines.assets.ipo import issues
from pipelines.assets.ipo.issues import ingest_issues
from pipelines.india_clock import INDIA
from pipelines.resources import PublicIssues
from pipelines.sources.bse.public_issues import BsePublicIssues, IssueTerms
from pipelines.sources.errors import SourceUnavailable
from pipelines.sources.registry import SourceDefinition

CASSETTES = Path(__file__).resolve().parents[1] / "fixtures" / "cassettes" / "bse_public_issues"
READ_AT = datetime(2026, 12, 22, 11, 0, tzinfo=INDIA)
NEXT_DAY = datetime(2026, 12, 23, 11, 0, tzinfo=INDIA)


class RecordedPublicIssues(PublicIssues):
    """The real adapter, answering from recorded responses. `altered` rewrites text in an answer,
    and an answer named in `refused` stands for one the venue would not serve."""

    altered: dict[str, str] | None = None
    refused: list[str] | None = None

    def definition(self) -> SourceDefinition:
        return PublicIssues().definition()

    def adapter(self) -> BsePublicIssues:
        adapter = PublicIssues().adapter()

        def answer(name: str) -> bytes:
            if name in (self.refused or []):
                raise SourceUnavailable(f"the venue did not serve {name}")
            text = (CASSETTES / f"{name}.json").read_text()
            for before, after in (self.altered or {}).items():
                text = text.replace(before, after)
            return text.encode()

        def fetch_issues(asked_at: datetime) -> bytes:
            return answer("issues")

        def fetch_terms(issue_number: str, collected_on: date) -> bytes:
            return answer(f"terms_{issue_number}")

        adapter.fetch_issues = fetch_issues  # type: ignore[method-assign]
        adapter.fetch_terms = fetch_terms  # type: ignore[method-assign]
        return adapter


@pytest.fixture
def database(migrated: Config, postgres_dsn: str) -> PointedDatabase:
    return PointedDatabase(dsn=postgres_dsn)


def read(
    database: PointedDatabase, *times: datetime, **answers: object
) -> tuple[dict[str, object], AssetCheckResult]:
    """One reading, with the times the clock tells in turn, the last from then on."""
    told = list(times or (READ_AT,))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(india_clock, "now", lambda: told.pop(0) if len(told) > 1 else told[0])
        result: MaterializeResult[None] = ingest_issues(
            build_asset_context(),
            database,
            RecordedPublicIssues(**answers),  # type: ignore[arg-type]
        )
    assert result.metadata is not None and result.check_results is not None
    return dict(result.metadata), result.check_results[0]


def rows(database: PointedDatabase, query: str) -> list[tuple[object, ...]]:
    with psycopg.connect(
        database.dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public"
    ) as connection:
        return connection.execute(query).fetchall()


HELD = (
    "select number.value, board, opens_on, closes_on, lot_size,"
    " (select string_agg(state, ',') from ipo_state_transition as reached"
    "  where reached.issue_id = issue.issue_id)"
    " from ipo_issue as issue join ipo_issue_identifier as number"
    " on number.issue_id = issue.issue_id and number.kind = 'bse_ipo_no'"
    " join ipo_terms as terms on terms.issue_id = issue.issue_id order by number.value"
)


def test_the_initial_public_offers_of_a_days_list_are_held_with_terms_and_state(
    database: PointedDatabase,
) -> None:
    counts, check = read(database)

    assert (counts["issues"], counts["added"], counts["without_terms"]) == (4, 4, 0)
    assert check.passed
    assert rows(database, HELD) == [
        ("8156", "sme", date(2026, 12, 18), date(2026, 12, 22), 1600, "bidding_open"),
        ("8158", "mainboard", date(2026, 12, 18), date(2026, 12, 22), 27, "bidding_open"),
        ("8162", "sme", date(2026, 12, 21), date(2026, 12, 23), 1600, "bidding_open"),
        ("8172", "mainboard", date(2026, 12, 28), date(2026, 12, 30), 56, None),
    ]


def test_a_list_read_again_adds_nothing(database: PointedDatabase) -> None:
    read(database)
    tables = ("ipo_issue", "ipo_issue_identifier", "ipo_terms", "ipo_state_transition")
    count = "select " + ", ".join(f"(select count(*) from {table})" for table in tables)
    held = rows(database, count)

    counts, _ = read(database, READ_AT.replace(hour=14))

    assert (counts["added"], counts["changed"]) == (0, 0)
    assert rows(database, count) == held


def test_a_list_the_venue_does_not_serve_fails_its_check_and_still_closes_bidding(
    database: PointedDatabase,
) -> None:
    read(database)

    counts, check = read(database, NEXT_DAY, refused=["issues"])

    assert not check.passed
    assert (counts["issues"], counts["closed"]) == (0, 2)


def test_an_issue_that_cannot_be_read_or_stored_costs_itself_alone(
    database: PointedDatabase,
) -> None:
    """One gives its first day in another form, one closes before it opens, one is refused its terms
    and one states a minimum below its lot."""
    changes = {
        "2026-12-21T00:00:00": "21 Dec 2026",
        "2026-12-30T00:00:00": "2026-12-20T00:00:00",
        '"Minimum_Bid_Quantity":"3200"': '"Minimum_Bid_Quantity":"1200"',
    }

    counts, check = read(database, altered=changes, refused=["terms_8158"])

    assert counts["added"] == 2
    assert not check.passed
    assert check.metadata["faults"].value == [  # type: ignore[union-attr]
        "issue 8162: bidding day is not a date: '21 Dec 2026'",
        "issue 8158: the venue did not serve terms_8158",
        "issue 8156: terms break ck_ipo_terms_smallest_application",
        "issue 8172: breaks ck_ipo_terms_closes_after_it_opens",
    ]
    assert [(row[0], row[4]) for row in rows(database, HELD)] == [("8156", None), ("8158", None)]


def test_a_reading_leaves_the_ingestion_log_alone(database: PointedDatabase) -> None:
    """A failure there counts against the sync running at the time."""
    read(database)
    read(database, NEXT_DAY, refused=["issues"])

    assert rows(database, "select count(*) from ingestion_log") == [(0,)]


def test_a_reading_is_dated_once_the_exchange_has_answered(database: PointedDatabase) -> None:
    """A machine that sleeps while it waits for an answer reads it the next day."""
    read(database, READ_AT, NEXT_DAY)

    dated = "select distinct observed_at, as_of_date from ipo_terms"
    assert rows(database, dated) == [(NEXT_DAY, NEXT_DAY.date())]


def test_a_term_too_large_to_hold_costs_the_issue_its_terms_alone(
    database: PointedDatabase,
) -> None:
    counts, check = read(database, altered={'"Market_Lot":"56"': '"Market_Lot":"99999999999"'})

    assert counts["added"] == 4
    assert check.metadata["faults"].value == [  # type: ignore[union-attr]
        "issue 8172: terms break integer out of range"
    ]


def test_the_database_is_opened_once_the_exchange_has_answered(
    database: PointedDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    order: list[str] = []
    connect, terms = PointedDatabase.connect, issues.parse_terms

    def opened(database: PointedDatabase) -> psycopg.Connection:
        order.append("opened")
        return connect(database)

    def answered(payload: bytes, issue_number: str) -> IssueTerms:
        order.append("answered")
        return terms(payload, issue_number)

    monkeypatch.setattr(PointedDatabase, "connect", opened)
    monkeypatch.setattr(issues, "parse_terms", answered)

    read(database)

    assert order == ["answered"] * 4 + ["opened"]
