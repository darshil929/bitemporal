"""How current the market data is: the day the pages show, the last run, and the state they make."""

from collections.abc import Callable, Iterator
from contextlib import AbstractAsyncContextManager
from datetime import date, datetime, timedelta
from typing import Any

import httpx
import psycopg
import pytest
from psycopg.types.json import Jsonb

from api.config import ApiSettings
from api.services import data_status
from api.services.data_status import INDIA
from fixtures.database import MIGRATION_SCHEMA
from pipelines.ipo_bidding_states import BIDDING_ENDS
from pipelines.ipo_subscription_capture import BOOK_AGE

pytestmark = pytest.mark.anyio

StartApi = Callable[[ApiSettings], AbstractAsyncContextManager[httpx.AsyncClient]]

# The marts as dbt builds them over the tables the owner writes here.
STAND_INS = (
    (
        "create view mart_trading_days as select venue, trade_date, as_of_date, is_complete, bars,"
        " divergent_instruments, detail from trading_day"
    ),
    (
        "create table mart_source_days (source_id text, trade_date date, outcome text,"
        " fetched_at timestamptz default now())"
    ),
    "create table mart_sources (source_id text, first_day date)",
    (
        "create table mart_fetch_attempts (ingestion_id bigint, source_id text, partition_key text,"
        " outcome text, fetched_at timestamptz, row_count integer, detail text)"
    ),
)
MARTS = ("mart_trading_days", "mart_source_days", "mart_sources", "mart_fetch_attempts")
VERDICT = (
    "insert into trading_day"
    " (venue, trade_date, as_of_date, is_complete, bars, divergent_instruments, detail)"
    " values (%s, %s, %s, true, 2500, 0, null)"
)
RELEASE = (
    "insert into feature_release (table_name, trade_date, row_count)"
    " values ('daily_features_a', %s, 2500)"
)
RUN = (
    "insert into flow_run (run_id, flow, first_day, last_day, started_at, ended_at, outcome,"
    " checks_passed, failures, warned_checks, failed_checks, failed_steps, unmaterialized)"
    " values (%(run)s, 'sync', %(first)s, %(last)s, %(started)s, %(started)s, %(outcome)s, 162,"
    " %(failures)s, %(warned)s, %(failed)s, %(steps)s, %(steps)s)"
)
REQUEST = (
    "insert into flow_request (flow, first_day, last_day, requested_by, status, started_at, run_id)"
    " select 'sync', '2026-10-04', '2026-10-10', id, %s, %s, 'live' from app_user"
)
UNDER_WAY = (
    "insert into flow_run_under_way (run_id, flow, first_day, last_day, started_by, queued_at,"
    " started_at, seen_at) values (%s, 'sync', '2026-10-04', '2026-10-10', %s,"
    " '2026-10-10 08:00+00', %s, now() - %s * interval '1 minute')"
)
# A run of the request, recorded now and started before the failed one, which stays the last run.
OWN_RUN = (
    "insert into flow_run (run_id, flow, first_day, last_day, started_at, ended_at, outcome,"
    " checks_passed, request_id) select 'recent', 'sync', '2026-10-04', '2026-10-10',"
    " '2026-10-08 08:00+00', '2026-10-08 08:20+00', 'succeeded', 0, id from flow_request"
)
STEP = (
    "insert into flow_run_step (run_id, step, started_at, ended_at, outcome)"
    " values (%s, %s, now(), now() + %s * interval '1 second', 'succeeded')"
)
ISSUE = (
    "insert into ipo_issue (board, first_seen_at) values ('mainboard', now()) returning issue_id"
)
TERMS = (
    "insert into ipo_terms (issue_id, source_id, observed_at, as_of_date, opens_on, closes_on)"
    " values (%s, %s, now(), '2026-10-01', '2026-10-01', %s)"
)
NAME = (
    "insert into ipo_issue_identifier (issue_id, kind, value, observed_at, as_of_date, source_id)"
    " values (%s, 'name', %s, now(), '2026-10-01', 'bse_public_issues')"
)
CAPTURE = (
    "insert into ipo_capture_run (issue_id, scheduled_at, ran_at, outcome, detail, recorded_at)"
    " values (%s, %s, %s, %s, %s, %s)"
)
SOURCE_DAY = "insert into mart_source_days (source_id, trade_date, outcome) values (%s, %s, %s)"
WARNED = {"name": "assert_capital_actions_reported_by_both_venues", "rows": 16}
SHORT_ANSWER = {"source": "bse_corporate_actions", "key": "20260101-20261231", "detail": "short"}


class Status:
    """Runs, releases and answers the tables' owner writes in the migrated schema, and the data
    status the API shows a member over them."""

    def __init__(
        self, dsn: str, start_api: StartApi, settings: ApiSettings, headers: dict[str, str]
    ) -> None:
        self.dsn, self.start_api, self.settings, self.headers = dsn, start_api, settings, headers

    def execute(self, statement: str, values: tuple[Any, ...] | dict[str, Any] = ()) -> None:
        options = f"-csearch_path={MIGRATION_SCHEMA},public"
        with psycopg.connect(self.dsn, options=options, autocommit=True) as owner:
            owner.execute(statement, values)

    def published(self, day: str) -> None:
        self.execute(RELEASE, (day,))
        for venue in ("BSE", "NSE"):
            self.execute(VERDICT, (venue, day, day))

    def run(self, started: str, outcome: str = "succeeded", **changed: Any) -> None:
        values = {
            "run": started,
            "first": "2026-10-03",
            "last": started[:10],
            "started": started,
            "outcome": outcome,
            "failures": Jsonb([]),
            "warned": Jsonb([WARNED]),
            "failed": Jsonb([]),
            "steps": Jsonb([]),
        }
        self.execute(RUN, values | changed)

    def issue(self, *names: str, closes: str = "2026-10-09") -> int:
        """An issue under the names it was read with, the last of them its own."""
        options = f"-csearch_path={MIGRATION_SCHEMA},public"
        with psycopg.connect(self.dsn, options=options) as owner:
            row = owner.execute(ISSUE).fetchone()
        assert row is not None
        self.terms(row[0], closes)
        for name in names:
            self.execute(NAME, (row[0], name))
        return int(row[0])

    def terms(self, issue: int, closes: str | None, source: str = "bse_public_issues") -> None:
        self.execute(TERMS, (issue, source, closes))

    def capture(self, issue: int, due: str, outcome: str, recorded: str | None = None) -> None:
        ran = None if outcome == "missed" else due
        detail = "bse book: refused" if outcome == "failed" else None
        self.execute(CAPTURE, (issue, due, ran, outcome, detail, recorded or due))

    def under_way(
        self, run: str, by: str = "command_line", started: str | None = None, seen: int = 0
    ) -> None:
        """A run the flows last found unfinished `seen` minutes ago."""
        self.execute(UNDER_WAY, (run, by, started, seen))

    async def read(self, signed_in: bool = True) -> httpx.Response:
        async with self.start_api(self.settings) as api:
            return await api.get("/data/status", headers=self.headers if signed_in else {})


@pytest.fixture
def status(
    start_api: StartApi,
    migrated_settings: ApiSettings,
    member_headers: dict[str, str],
    postgres_dsn: str,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Status]:
    written = Status(postgres_dsn, start_api, migrated_settings, member_headers)
    for statement in STAND_INS:
        written.execute(statement)
    for mart in MARTS:
        written.execute(f"grant select on {mart} to bitemporal_api")
    at(monkeypatch, "2026-10-10 14:00")
    yield written
    for mart in MARTS:
        kind = "view" if mart == "mart_trading_days" else "table"
        written.execute(f"drop {kind} if exists {mart}")


def at(monkeypatch: pytest.MonkeyPatch, moment: str) -> None:
    """India time as `moment`."""
    now = datetime.fromisoformat(moment).replace(tzinfo=INDIA)
    monkeypatch.setattr(data_status, "india_now", lambda: now)


async def test_the_seed_dataset_shows_its_last_day_with_no_run_recorded(
    start_api: StartApi, dataset_settings: ApiSettings, dataset_member_headers: dict[str, str]
) -> None:
    async with start_api(dataset_settings) as api:
        response = await api.get("/data/status", headers=dataset_member_headers)

    body = response.json()
    assert response.status_code == 200
    assert (body["state"], body["published_day"]) == ("unknown", "2025-12-31")
    assert [venue["latest_day"] for venue in body["venues"]] == ["2025-12-31", "2025-12-31"]


async def test_with_no_run_recorded_the_state_is_unknown(status: Status) -> None:
    assert (await status.read()).json() == {
        "state": "unknown",
        "published_day": None,
        "venues": [],
        "last_run": None,
        "stale_since": None,
        "days_never_asked": 0,
        "running": None,
        "issue_captures": None,
    }


async def test_a_last_run_with_a_warned_check_alone_is_fresh(
    status: Status,
) -> None:
    status.published("2026-10-09")
    status.run("2026-10-09 16:01:00+00")

    shown = (await status.read()).json()

    assert shown["state"] == "fresh"
    assert shown["published_day"] == "2026-10-09"
    assert shown["venues"] == [
        {"venue": "BSE", "latest_day": "2026-10-09", "is_complete": True, "bars": 2500},
        {"venue": "NSE", "latest_day": "2026-10-09", "is_complete": True, "bars": 2500},
    ]
    assert shown["last_run"] | {"started_at": None, "ended_at": None} == {
        "flow": "sync",
        "first_day": "2026-10-03",
        "last_day": "2026-10-09",
        "started_at": None,
        "ended_at": None,
        "outcome": "succeeded",
        "checks_passed": 162,
        "failed_steps": [],
        "failed_stages": [],
        "failed_fetches": 0,
        "failed_checks": 0,
        "warned_checks": 1,
    }


@pytest.mark.parametrize(
    ("later", "state"),
    [("succeeded", "fresh"), ("cancelled", "failed")],
)
async def test_a_failed_run_stands_until_a_later_run_judges_again(
    status: Status, later: str, state: str
) -> None:
    """A cancelled run ended before it judged anything."""
    status.published("2026-10-09")
    status.run(
        "2026-10-09 16:01:00+00",
        "failed",
        failures=Jsonb([SHORT_ANSWER]),
        failed=Jsonb([WARNED]),
        steps=Jsonb(["dbt_models"]),
    )
    failed = (await status.read()).json()
    status.run("2026-10-10 02:01:00+00", later)

    assert failed["state"] == "failed"
    assert (failed["last_run"]["failed_steps"], failed["last_run"]["failed_stages"]) == (
        ["dbt_models"],
        ["models"],
    )
    assert (failed["last_run"]["failed_fetches"], failed["last_run"]["failed_checks"]) == (1, 1)
    assert (await status.read()).json()["state"] == state


@pytest.mark.parametrize(
    ("moment", "state", "stale_since"),
    [
        ("2026-10-13 09:00", "stale", "2026-10-12"),
        ("2026-10-13 07:00", "fresh", None),
        ("2026-10-12 22:00", "fresh", None),
    ],
)
async def test_a_weekday_ended_without_figures_is_stale_once_its_files_were_due(
    status: Status, monkeypatch: pytest.MonkeyPatch, moment: str, state: str, stale_since: str
) -> None:
    """With the pages on Friday 9 Oct, Monday's files are due by 07:30 on Tuesday."""
    status.published("2026-10-09")
    status.run("2026-10-09 16:01:00+00")
    at(monkeypatch, moment)

    shown = (await status.read()).json()

    assert (shown["state"], shown["stale_since"]) == (state, stale_since)


@pytest.mark.parametrize(
    ("unpublished", "stale_since"),
    [
        (("bse_bhavcopy_equity", "nse_bhavcopy_equity"), None),
        (("bse_bhavcopy_equity",), "2026-10-20"),
    ],
)
async def test_a_weekday_both_venues_published_nothing_for_was_no_session(
    status: Status,
    monkeypatch: pytest.MonkeyPatch,
    unpublished: tuple[str, ...],
    stale_since: str | None,
) -> None:
    status.published("2026-10-19")
    status.run("2026-10-19 16:01:00+00")
    for source in unpublished:
        status.execute(SOURCE_DAY, (source, "2026-10-20", "not_published"))
    at(monkeypatch, "2026-10-21 09:00")

    assert (await status.read()).json()["stale_since"] == stale_since


async def test_days_no_daily_file_was_asked_for_are_counted_to_the_latest_day_a_run_covered(
    status: Status,
) -> None:
    """The bootstrap's second run covers the older years, so it ends before the first."""
    status.execute("insert into mart_sources values ('nse_bhavcopy_equity', '2026-10-01')")
    for day in ("2026-10-01", "2026-10-02", "2026-10-05"):
        status.execute(SOURCE_DAY, ("nse_delivery", day, "succeeded"))
    status.run("2026-10-05 16:01:00+00", first="2026-10-04", last="2026-10-05")
    status.run("2026-10-05 17:01:00+00", first="2026-10-01", last="2026-10-03")

    assert (await status.read()).json()["days_never_asked"] == 2


async def test_the_data_status_is_for_people_signed_in(status: Status) -> None:
    assert (await status.read(signed_in=False)).status_code == 401


async def test_a_waiting_request_makes_the_data_updating(status: Status) -> None:
    status.published("2026-10-09")
    status.run("2026-10-09 16:01:00+00")
    status.execute(REQUEST, ("requested", None))

    shown = (await status.read()).json()

    assert shown["state"] == "updating"
    assert isinstance(shown["running"]["request_id"], int)
    assert shown["running"] | {"request_id": None, "requested_at": None} == {
        "request_id": None,
        "run_id": "live",
        "started_by": "request",
        "flow": "sync",
        "first_day": "2026-10-04",
        "last_day": "2026-10-10",
        "status": "requested",
        "requested_at": None,
        "started_at": None,
        "stages": [],
        "current_stage": None,
        "time_left": None,
    }


async def test_a_running_sync_names_its_stage_and_the_time_left(status: Status) -> None:
    """The time left is the steps not yet finished, as the last runs took them."""
    status.published("2026-10-09")
    status.run("2026-10-09 16:01:00+00")
    for step, seconds in (("bse_bhavcopy", 20), ("dbt_models", 700)):
        status.execute(STEP, ("2026-10-09 16:01:00+00", step, seconds))
    status.execute(REQUEST, ("started", "2026-10-10 15:00+00"))
    status.execute(STEP, ("live", "bse_bhavcopy", 18))

    running = (await status.read()).json()["running"]

    assert (running["status"], running["current_stage"]) == ("running", "models")
    assert running["time_left"] == {"seconds": 700, "minutes": 12}


@pytest.mark.parametrize("by", ["command_line", "schedule"])
async def test_a_sync_started_outside_the_application_shows_like_a_requested_one(
    status: Status, by: str
) -> None:
    status.published("2026-10-09")
    status.run("2026-10-09 16:01:00+00")
    for step, seconds in (("bse_bhavcopy", 20), ("dbt_models", 700)):
        status.execute(STEP, ("2026-10-09 16:01:00+00", step, seconds))
    status.under_way("terminal", by, started="2026-10-10 08:00:02+00")
    status.execute(STEP, ("terminal", "bse_bhavcopy", 18))

    shown = (await status.read()).json()

    assert shown["state"] == "updating"
    assert shown["running"] == {
        "request_id": None,
        "run_id": "terminal",
        "started_by": by,
        "flow": "sync",
        "first_day": "2026-10-04",
        "last_day": "2026-10-10",
        "status": "running",
        "requested_at": "2026-10-10T08:00:00Z",
        "started_at": "2026-10-10T08:00:02Z",
        "stages": [
            {"stage": "prices", "state": "done"},
            {"stage": "models", "state": "running"},
        ],
        "current_stage": "models",
        "time_left": {"seconds": 700, "minutes": 12},
    }


async def test_a_run_in_the_queue_waits_behind_the_one_started(status: Status) -> None:
    status.under_way("queued", "schedule")
    waiting = (await status.read()).json()["running"]
    status.under_way("terminal", started="2026-10-10 08:30+00")

    assert (waiting["run_id"], waiting["status"], waiting["started_at"]) == (
        "queued",
        "requested",
        None,
    )
    assert (await status.read()).json()["running"]["run_id"] == "terminal"


async def test_a_run_that_ended_or_was_lost_sight_of_is_not_running(status: Status) -> None:
    """The launcher records a run before the flows next look, and a stopped daemon looks no more."""
    status.run("2026-10-09 16:01:00+00")
    status.under_way("2026-10-09 16:01:00+00", started="2026-10-09 16:01+00")
    status.under_way("lost", started="2026-10-10 08:00+00", seen=6)
    ended = (await status.read()).json()["running"]
    status.under_way("seen", started="2026-10-10 08:00+00", seen=4)

    assert ended is None
    assert (await status.read()).json()["running"]["run_id"] == "seen"


async def test_the_application_s_own_request_is_shown_by_its_request(status: Status) -> None:
    status.execute(REQUEST, ("requested", None))
    status.under_way("live", "request", started="2026-10-10 08:00+00")

    assert isinstance((await status.read()).json()["running"]["request_id"], int)


async def test_a_sync_running_outranks_a_failure_and_staleness_and_both_stay_told(
    status: Status, monkeypatch: pytest.MonkeyPatch
) -> None:
    status.published("2026-10-09")
    status.run("2026-10-12 16:01:00+00", "failed", steps=Jsonb(["dbt_models"]))
    at(monkeypatch, "2026-10-13 09:00")
    before = (await status.read()).json()
    status.under_way("terminal", started="2026-10-13 03:20+00")

    shown = (await status.read()).json()

    assert (before["state"], shown["state"]) == ("failed", "updating")
    assert (shown["last_run"]["outcome"], shown["stale_since"]) == ("failed", "2026-10-12")


@pytest.mark.parametrize("request_status", ["requested", "started"])
@pytest.mark.parametrize(
    ("sign", "state"), [(None, "failed"), ("marked", "updating"), ("recorded", "updating")]
)
async def test_a_request_the_flows_give_no_sign_of_hides_no_failure(
    status: Status, request_status: str, sign: str | None, state: str
) -> None:
    """A request waits for good while the daemon is stopped; between the two runs of a history load
    none is marked."""
    status.published("2026-10-09")
    status.run("2026-10-09 16:01:00+00", "failed", steps=Jsonb(["dbt_models"]))
    asked = "2026-10-10 08:00+00"
    status.execute(REQUEST, (request_status, asked if request_status == "started" else None))
    status.execute("update flow_request set requested_at = %s", (asked,))
    if sign == "marked":
        status.under_way("live", "request", started=asked)
    if sign == "recorded":
        status.execute(OWN_RUN)

    shown = (await status.read()).json()

    assert (shown["state"], shown["running"]["request_id"] is not None) == (state, True)


async def test_a_request_long_waited_for_counts_once_it_starts(status: Status) -> None:
    """Its run is first marked up to 30 seconds after the request starts."""
    status.run("2026-10-09 16:01:00+00", "failed", steps=Jsonb(["dbt_models"]))
    status.execute(REQUEST, ("started", "2026-10-10 08:00+00"))
    status.execute(
        "update flow_request set requested_at = '2026-10-10 08:00+00', started_at = now()"
    )

    assert (await status.read()).json()["state"] == "updating"


async def test_a_day_whose_every_capture_ran_names_none_missed(status: Status) -> None:
    issue = status.issue("Krishna Buildspace Limited")
    status.capture(issue, "2026-10-09T11:00+05:30", "stored")
    status.capture(issue, "2026-10-09T14:00+05:30", "unchanged")

    shown = (await status.read()).json()["issue_captures"]

    assert shown["incomplete"] == []
    assert datetime.fromisoformat(shown["last_captured_at"]) == datetime(
        2026, 10, 9, 14, tzinfo=INDIA
    )


async def test_an_issue_with_times_missed_or_failed_lately_is_named_once(status: Status) -> None:
    """The state speaks for the market data alone, and asking again for a closing book is no time
    of its own."""
    status.run("2026-10-10 02:00+00")
    supreet, krishna = (
        status.issue("Supreet Chemicals Limited"),
        status.issue("Krishna", "Krishna B"),
    )
    status.capture(supreet, "2026-10-02T19:15+05:30", "missed")
    status.capture(krishna, "2026-10-09T17:15+05:30", "missed")
    status.capture(supreet, "2026-10-09T17:15+05:30", "missed")
    status.capture(supreet, "2026-10-09T19:15+05:30", "failed")
    status.capture(supreet, "2026-10-10T11:00+05:30", "failed")
    status.capture(status.issue(), "2026-10-08T11:00+05:30", "missed")

    body = (await status.read()).json()

    assert body["issue_captures"]["last_captured_at"] is None
    assert [
        (
            issue["company_name"],
            [(at_india(gap["scheduled_at"]).hour, gap["outcome"]) for gap in issue["missed"]],
        )
        for issue in body["issue_captures"]["incomplete"]
    ] == [
        ("Supreet Chemicals Limited", [(19, "failed"), (17, "missed")]),
        ("Krishna B", [(17, "missed")]),
        (None, [(11, "missed")]),
    ]
    assert body["state"] != "failed"


async def test_a_time_slept_through_is_named_once_it_is_found(status: Status) -> None:
    """A machine off for more than a week records what it missed when it is on again."""
    issue = status.issue("Transline", closes="2026-10-02")
    status.capture(issue, "2026-10-02T19:15+05:30", "missed", recorded="2026-10-09T11:01+05:30")

    [named] = (await status.read()).json()["issue_captures"]["incomplete"]

    assert (named["company_name"], named["closes_on"]) == ("Transline", "2026-10-02")


async def closing_book_read_at(status: Status) -> list[datetime | None]:
    issues = (await status.read()).json()["issue_captures"]["incomplete"]
    told = [issue["closing_book_read_at"] for issue in issues]
    return [at_india(moment) if moment is not None else None for moment in told]


async def test_a_closing_book_read_after_its_close_was_missed_is_dated(status: Status) -> None:
    read_later, still_missing = (status.issue(name, closes="2026-10-08") for name in ("A", "B"))
    for issue in (read_later, still_missing):
        status.capture(issue, "2026-10-08T17:15+05:30", "stored")
        status.capture(issue, "2026-10-08T19:15+05:30", "missed")
    status.capture(still_missing, "2026-10-09T11:00+05:30", "failed")
    for hour in (11, 14):
        status.capture(read_later, f"2026-10-09T{hour}:00+05:30", "unchanged")

    issues = (await status.read()).json()["issue_captures"]["incomplete"]

    assert [len(issue["missed"]) for issue in issues] == [1, 1]
    assert await closing_book_read_at(status) == [datetime(2026, 10, 9, 11, tzinfo=INDIA), None]


async def test_a_closing_book_is_one_the_capture_itself_would_not_ask_for_again(
    status: Status,
) -> None:
    held = datetime.combine(date(2026, 10, 8), BIDDING_ENDS, INDIA) + BOOK_AGE
    for name, ran in (("A", held), ("B", held - timedelta(seconds=1))):
        issue = status.issue(name, closes="2026-10-08")
        status.capture(issue, "2026-10-08T11:00+05:30", "missed")
        status.capture(issue, ran.isoformat(), "stored")

    assert await closing_book_read_at(status) == [held, None]


async def test_the_last_day_the_exchange_stated_most_recently_is_followed(status: Status) -> None:
    """Bidding is extended by a day, and another source states no last day."""
    issue = status.issue("Transline", closes="2026-10-08")
    status.terms(issue, "2026-10-09")
    status.terms(issue, None, source="prospectus")
    status.capture(issue, "2026-10-08T19:15+05:30", "stored")
    status.capture(issue, "2026-10-09T11:00+05:30", "failed")

    [named] = (await status.read()).json()["issue_captures"]["incomplete"]

    assert (named["closes_on"], len(named["missed"])) == ("2026-10-09", 1)
    assert named["closing_book_read_at"] is None


def at_india(told: str) -> datetime:
    return datetime.fromisoformat(told).astimezone(INDIA)
