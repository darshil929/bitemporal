"""The capture job over recorded answers, beside whatever flow is running."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import respx
from alembic.config import Config
from dagster import AssetKey, DagsterInstance, Definitions, ExecuteInProcessResult
from test_ipo_issue_asset import RecordedPublicIssues, rows

from fixtures.database import PointedDatabase
from pipelines import india_clock
from pipelines.definitions import defs
from pipelines.flows import FAILED_ATTEMPTS
from pipelines.india_clock import INDIA
from pipelines.jobs import CAPTURE_TIME_TAG, ipo_capture
from pipelines.resources import IssueBooks
from pipelines.sources.bse.ipo_subscription import BOOKS, BseIpoSubscription, Endpoint
from pipelines.sources.errors import SourceUnavailable
from pipelines.sources.registry import SourceDefinition

CASSETTES = Path(__file__).resolve().parents[1] / "fixtures" / "cassettes" / "bse_ipo_subscription"
DUE = datetime(2026, 12, 22, 17, 15, tzinfo=INDIA)
STARTED = DUE + timedelta(seconds=20)
RECORDED = {"8158 bse": "8158_bse", "8158 consolidated": "8158_consolidated"}
RECORDED["8156 consolidated"] = "8156_sme"


class RecordedIssueBooks(IssueBooks):
    """The real adapter, answering the books recorded and refusing any other."""

    def definition(self) -> SourceDefinition:
        return IssueBooks().definition()

    def adapter(self) -> BseIpoSubscription:
        adapter = IssueBooks().adapter()

        def fetch(ipo_no: str, endpoint: Endpoint, observed_at: datetime) -> bytes:
            name = RECORDED.get(f"{ipo_no} {endpoint.book}")
            if name is None:
                raise SourceUnavailable("the venue did not serve the book")
            return (CASSETTES / f"{name}.json").read_bytes()

        adapter.fetch = fetch  # type: ignore[method-assign]
        return adapter


@pytest.fixture
def database(
    migrated: Config, postgres_dsn: str, monkeypatch: pytest.MonkeyPatch
) -> PointedDatabase:
    """The clock stands at a time three of the recorded issues take bids."""
    monkeypatch.setattr(india_clock, "now", lambda: STARTED)
    return PointedDatabase(dsn=postgres_dsn)


def run_capture(database: PointedDatabase, **tags: str) -> ExecuteInProcessResult:
    recorded = Definitions(
        assets=defs.assets,
        asset_checks=defs.asset_checks,
        jobs=[ipo_capture],
        resources={
            **(defs.resources or {}),
            "database": database,
            "public_issues": RecordedPublicIssues(),
            "issue_books": RecordedIssueBooks(),
        },
    )
    with DagsterInstance.ephemeral() as instance:
        return recorded.resolve_job_def("ipo_capture").execute_in_process(
            instance=instance, tags=tags
        )


def test_a_capture_reads_the_list_then_the_books_due_at_its_time(database: PointedDatabase) -> None:
    """The book of one of the three issues taking bids that day is refused."""
    started = datetime.now(UTC)

    result = run_capture(database, **{CAPTURE_TIME_TAG: DUE.isoformat()})

    assert result.success
    counts = result.asset_materializations_for_node("ipo_subscription")[0].metadata
    assert {name: counts[name].value for name in ("issues", "stored", "failed")} == {
        "issues": 3,
        "stored": 2,
        "failed": 1,
    }
    checks = {check.check_name: check.passed for check in result.get_asset_check_evaluations()}
    assert checks == {
        "every_listed_issue_is_read": True,
        "every_due_book_is_read": False,
        "every_closed_issue_is_linked": True,
    }
    assert rows(database, "select distinct scheduled_at, ran_at from ipo_capture_run") == [
        (DUE, STARTED)
    ]
    # What a sync running at the time would have reported as its own failures.
    with database.connect() as connection:
        window = (started, datetime.now(UTC))
        assert connection.execute(FAILED_ATTEMPTS, window).fetchall() == []


def test_a_capture_started_by_hand_is_due_when_it_starts(database: PointedDatabase) -> None:
    run_capture(database)

    assert rows(database, "select distinct scheduled_at from ipo_capture_run") == [(STARTED,)]


@respx.mock
def test_the_first_book_is_asked_for_three_seconds_after_the_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    waited: list[float] = []
    clock = SimpleNamespace(monotonic=lambda: 100.0, sleep=waited.append)
    monkeypatch.setattr("pipelines.sources.client.time", clock)
    monkeypatch.setenv("SOURCE_CACHE_DIR", str(tmp_path))
    respx.get(url__startswith=IssueBooks().definition().base_url).respond(
        content=(CASSETTES / "8156_sme.json").read_bytes()
    )

    IssueBooks().adapter().fetch("8156", BOOKS["sme"][0], DUE)

    assert [round(seconds) for seconds in waited] == [3]


def test_the_books_wait_for_the_list_that_names_their_issues() -> None:
    parents = defs.resolve_asset_graph().get(AssetKey("ipo_subscription")).parent_keys

    assert AssetKey("ipo_issues") in parents
