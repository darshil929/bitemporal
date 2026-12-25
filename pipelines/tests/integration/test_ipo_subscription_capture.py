"""Capturing the books of the issues taking bids, from recorded answers."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import psycopg
import pytest
from alembic.config import Config

from fixtures.database import MIGRATION_SCHEMA
from pipelines.ipo_issue_matching import store_issue
from pipelines.ipo_subscription_capture import CapturedIssue, capture
from pipelines.sources.bse.ipo_subscription import INDIA, BseIpoSubscription, Endpoint
from pipelines.sources.bse.public_issues import Board, PublicIssue
from pipelines.sources.cache import DiskCache
from pipelines.sources.client import Throttle, ThrottledClient
from pipelines.sources.errors import SourceUnavailable

CASSETTES = Path(__file__).resolve().parents[1] / "fixtures" / "cassettes" / "bse_ipo_subscription"
CLOSING = datetime(2026, 12, 22, 19, 15, tzinfo=INDIA)
HALVES = "the non-institutional halves do not add up to their category"

type Answers = dict[str, str | Callable[[], bytes]]

ANJALI = "8158"
APAR = "8156"
ANSWERS: Answers = {
    f"{ANJALI} bse": "8158_bse",
    f"{ANJALI} consolidated": "8158_consolidated",
    f"{APAR} consolidated": "8156_sme",
}


class RecordedBooks(BseIpoSubscription):
    """The real adapter, answering each book from a recorded response or refusing it."""

    def __init__(self, root: Path, answers: Answers, open_connections: list[int]) -> None:
        client = ThrottledClient(self.source_id, httpx.Client(), Throttle(0.0))
        super().__init__(client, DiskCache(root), "https://api.bseindia.com/BseIndiaAPI/api")
        self._answers = answers
        self._open_connections = open_connections

    def fetch(self, ipo_no: str, endpoint: Endpoint, observed_at: datetime) -> bytes:
        assert not self._open_connections, "a transaction waits on the exchange"
        answer = self._answers.get(f"{ipo_no} {endpoint.book}")
        if answer is None:
            raise SourceUnavailable("the venue did not serve the book")
        return answer() if callable(answer) else (CASSETTES / f"{answer}.json").read_bytes()


@pytest.fixture
def captured_at(
    migrated: Config, postgres_dsn: str, tmp_path: Path
) -> Callable[..., list[CapturedIssue]]:
    """Runs a capture due at a time, over the two issues open on 22 December and one closed since."""
    opened: list[int] = []

    @contextmanager
    def connect() -> Iterator[psycopg.Connection]:
        with connection_to(postgres_dsn) as connection:
            opened.append(1)
            yield connection
        opened.pop()

    boards: tuple[tuple[str, Board, int, int], ...] = (
        ("8138", "mainboard", 11, 15),
        (APAR, "sme", 18, 22),
        (ANJALI, "mainboard", 18, 22),
    )
    with connect() as connection:
        for number, board, first, last in boards:
            issue = PublicIssue(
                issue_number=number,
                name=f"Issue {number}",
                board=board,
                status="open",
                opens_on=date(2026, 12, first),
                closes_on=date(2026, 12, last),
                price_band=None,
            )
            read_at = datetime(2026, 12, 18, 11, tzinfo=INDIA)
            stored = store_issue(connection, issue, None, read_at)
            # The first issue closed on 15 December with its closing book read.
            if number == "8138":
                connection.execute(CLOSED, (stored.issue_id,))

    def run(scheduled_at: datetime = CLOSING, answers: Answers = ANSWERS) -> list[CapturedIssue]:
        clock = iter(scheduled_at + timedelta(seconds=5 * step) for step in range(1, 100))
        adapter = RecordedBooks(tmp_path, answers, opened)
        return list(capture(connect, adapter, scheduled_at, lambda: next(clock)))

    return run


def connection_to(dsn: str) -> psycopg.Connection:
    return psycopg.connect(dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public")


def rows(dsn: str, query: str) -> list[tuple[object, ...]]:
    with connection_to(dsn) as connection:
        return connection.execute(query).fetchall()


CLOSED = (
    "insert into ipo_capture_run (issue_id, scheduled_at, ran_at, outcome)"
    " values (%s, '2026-12-15 19:15+05:30', '2026-12-15 19:15:20+05:30', 'stored')"
)
RUNS = (
    "select number.value, run.outcome, run.detail from ipo_capture_run as run"
    " join ipo_issue_identifier as number"
    " on number.issue_id = run.issue_id and number.kind = 'bse_ipo_no' and number.value <> '8138'"
    " order by run.scheduled_at, number.value"
)


def test_the_books_of_every_issue_taking_bids_are_stored(
    captured_at: Callable[..., list[CapturedIssue]], postgres_dsn: str
) -> None:
    assert captured_at() == [
        CapturedIssue(APAR, "stored", f"consolidated book: {HALVES}"),
        CapturedIssue(ANJALI, "stored", f"bse book: {HALVES}; consolidated book: {HALVES}"),
    ]

    totals = rows(
        postgres_dsn,
        "select book, shares_offered, shares_bid, applications,"
        " exchange_as_of, as_of_date from ipo_subscription"
        " where category = 'total' order by shares_offered, book",
    )
    day = date(2026, 12, 22)
    last_bid = datetime(2026, 12, 22, 18, 59, 12, tzinfo=INDIA)
    seven = datetime(2026, 12, 22, 19, 0, tzinfo=INDIA)
    assert totals == [
        ("consolidated", 1_796_800, 16_969_600, 3_318, last_bid, day),
        ("bse", 15_039_062, 622_125_873, None, last_bid, day),
        ("consolidated", 15_039_062, 1_553_127_102, None, seven, day),
    ]
    assert [row[:2] for row in rows(postgres_dsn, RUNS)] == [(APAR, "stored"), (ANJALI, "stored")]


def test_no_book_is_asked_for_before_its_bidding_opens(
    captured_at: Callable[..., list[CapturedIssue]],
) -> None:
    """Two issues open the day after, and the third has closed."""
    assert captured_at(CLOSING - timedelta(days=5)) == []


def test_a_book_that_has_not_moved_is_recorded_and_not_stored_again(
    captured_at: Callable[..., list[CapturedIssue]], postgres_dsn: str
) -> None:
    captured_at(CLOSING - timedelta(hours=2))
    count = "select count(*) from ipo_subscription"
    held = rows(postgres_dsn, count)

    assert [issue.outcome for issue in captured_at()] == ["unchanged", "unchanged"]
    assert rows(postgres_dsn, count) == held
    assert len(rows(postgres_dsn, RUNS)) == 4


def test_figures_that_moved_under_an_unmoved_time_are_stored(
    captured_at: Callable[..., list[CapturedIssue]], postgres_dsn: str
) -> None:
    captured_at(CLOSING - timedelta(hours=2))
    text = (CASSETTES / "8156_sme.json").read_text().replace('"2771"', '"2772"')

    moved = captured_at(answers={**ANSWERS, f"{APAR} consolidated": text.encode})

    assert [issue.outcome for issue in moved] == ["stored", "unchanged"]
    assert rows(
        postgres_dsn,
        "select applications from ipo_subscription"
        " where category = 'retail' and applications is not null order by observed_at",
    ) == [(2_771,), (2_772,)]


def test_an_issue_whose_book_is_refused_keeps_the_book_that_answered_and_costs_itself_alone(
    captured_at: Callable[..., list[CapturedIssue]], postgres_dsn: str
) -> None:
    served = {key: name for key, name in ANSWERS.items() if key != f"{ANJALI} consolidated"}

    apar, anjali = captured_at(answers=served)

    assert apar.outcome == "stored"
    assert anjali.outcome == "failed"
    assert anjali.detail is not None
    assert anjali.detail.startswith("consolidated book: the venue did not serve the book; bse book")
    assert rows(
        postgres_dsn, "select distinct book from ipo_subscription where shares_bid = 622125873"
    ) == [("bse",)]


def test_a_missing_book_fails_its_capture_and_stores_no_zero(
    captured_at: Callable[..., list[CapturedIssue]], postgres_dsn: str
) -> None:
    captured = captured_at(
        answers={f"{ANJALI} bse": "no_time", f"{ANJALI} consolidated": "no_time"}
    )

    assert [issue.outcome for issue in captured] == ["failed", "failed"]
    assert "the exchange states no time for the book" in str(captured[1].detail)
    assert rows(postgres_dsn, "select count(*) from ipo_subscription") == [(0,)]


def test_a_capture_made_again_for_one_time_keeps_what_the_first_came_to(
    captured_at: Callable[..., list[CapturedIssue]], postgres_dsn: str
) -> None:
    captured_at(answers={})
    captured_at()

    assert [row[1] for row in rows(postgres_dsn, RUNS)] == ["failed", "failed"]
    assert rows(postgres_dsn, "select count(distinct book) from ipo_subscription") == [(2,)]


def test_a_capture_leaves_the_ingestion_log_alone(
    captured_at: Callable[..., list[CapturedIssue]], postgres_dsn: str
) -> None:
    """A failure there counts against the sync running at the time."""
    captured_at(answers={})

    assert rows(postgres_dsn, "select count(*) from ingestion_log") == [(0,)]


def test_a_book_is_dated_when_its_answer_was_read(
    captured_at: Callable[..., list[CapturedIssue]], postgres_dsn: str
) -> None:
    """The clock moves five seconds between the question and the answer."""
    captured_at(answers={f"{APAR} consolidated": "8156_sme"})

    assert rows(postgres_dsn, "select distinct observed_at from ipo_subscription") == [
        (CLOSING + timedelta(seconds=15),)
    ]


def test_a_closing_book_that_was_missed_is_asked_for_again_until_it_is_read(
    captured_at: Callable[..., list[CapturedIssue]],
) -> None:
    captured_at(CLOSING - timedelta(hours=2))
    morning = CLOSING + timedelta(hours=16)

    refused = captured_at(morning, answers={f"{APAR} consolidated": "8156_sme"})
    again = captured_at(morning + timedelta(hours=3))

    assert [(issue.issue_number, issue.outcome) for issue in refused] == [
        (APAR, "unchanged"),
        (ANJALI, "failed"),
    ]
    assert [(issue.issue_number, issue.outcome) for issue in again] == [(ANJALI, "unchanged")]
    assert captured_at(morning + timedelta(hours=6)) == []


def test_a_closing_book_is_asked_for_over_the_week_after_it_closed(
    captured_at: Callable[..., list[CapturedIssue]],
) -> None:
    assert captured_at(CLOSING + timedelta(days=8)) == []
    assert len(captured_at(CLOSING + timedelta(days=6))) == 2


def test_a_closing_book_read_later_is_dated_the_day_it_was_read(
    captured_at: Callable[..., list[CapturedIssue]], postgres_dsn: str
) -> None:
    captured_at(CLOSING + timedelta(hours=16))

    assert rows(
        postgres_dsn, "select distinct as_of_date, exchange_as_of::date from ipo_subscription"
    ) == [(date(2026, 12, 23), date(2026, 12, 22))]


def test_a_book_read_as_bidding_ends_is_not_taken_for_the_closing_one(
    captured_at: Callable[..., list[CapturedIssue]],
) -> None:
    """The exchange's books can be some minutes old when read."""
    captured_at(CLOSING - timedelta(minutes=14))

    assert len(captured_at(CLOSING + timedelta(hours=16))) == 2


@pytest.fixture
def never_seen_open(captured_at: Callable[..., list[CapturedIssue]], postgres_dsn: str) -> str:
    """An issue read as forthcoming alone, with bidding days from 28 to 30 December."""
    issue = PublicIssue(
        issue_number="8172",
        name="Transline Technologies Limited",
        board="mainboard",
        status="forthcoming",
        opens_on=date(2026, 12, 28),
        closes_on=date(2026, 12, 30),
        price_band=None,
    )
    with connection_to(postgres_dsn) as connection:
        store_issue(connection, issue, None, datetime(2026, 12, 24, 11, tzinfo=INDIA))
    return issue.issue_number


def test_an_issue_whose_bidding_was_slept_through_is_asked_for_until_its_close_is_read(
    captured_at: Callable[..., list[CapturedIssue]], never_seen_open: str
) -> None:
    """A machine just awake can be without a network for its first attempt."""
    awake = datetime(2026, 12, 31, 11, tzinfo=INDIA)
    served: Answers = {
        f"{never_seen_open} bse": "8158_bse",
        f"{never_seen_open} consolidated": "8158_consolidated",
    }

    assert [issue.outcome for issue in captured_at(awake, {})] == ["failed"]
    assert [issue.outcome for issue in captured_at(awake.replace(hour=14), served)] == ["stored"]
    assert captured_at(awake.replace(hour=17), served) == []


def test_a_capture_that_failed_during_bidding_does_not_lose_the_closing_book(
    captured_at: Callable[..., list[CapturedIssue]], never_seen_open: str
) -> None:
    """The list and the books fail together where the network does, so nothing shows it open."""
    captured_at(datetime(2026, 12, 28, 11, tzinfo=INDIA), {})
    served: Answers = {
        f"{never_seen_open} bse": "8158_bse",
        f"{never_seen_open} consolidated": "8158_consolidated",
    }

    after = captured_at(datetime(2026, 12, 31, 11, tzinfo=INDIA), served)

    assert [(issue.issue_number, issue.outcome) for issue in after] == [(never_seen_open, "stored")]


def test_a_book_the_table_refuses_fails_its_capture_alone(
    captured_at: Callable[..., list[CapturedIssue]], postgres_dsn: str
) -> None:
    text = (CASSETTES / "8156_sme.json").read_text()
    beyond = text.replace('"16969600"', f'"{"9" * 30}"')

    apar, anjali = captured_at(answers={**ANSWERS, f"{APAR} consolidated": beyond.encode})

    assert (apar.outcome, anjali.outcome) == ("failed", "stored")
    assert "not stored: bigint out of range" in str(apar.detail)
