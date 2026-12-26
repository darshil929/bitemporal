"""Bodies of the data status reads."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from api.schemas.flow_requests import RunStarter
from api.schemas.flow_run_estimates import DurationResponse
from api.schemas.flow_run_progress import StageName, StageResponse
from api.schemas.market import Venue


class VenueDayResponse(BaseModel):
    """A venue's latest stored day, whether it passed its checks, and the bars it holds."""

    model_config = ConfigDict(from_attributes=True)

    venue: Venue
    latest_day: date
    is_complete: bool
    bars: int


class LastRunResponse(BaseModel):
    """The newest run of a flow not cancelled: its days, when it ran, how it ended, and the counts
    of what failed or warned. A failed fetch is a day, a range of corporate actions or a list."""

    model_config = ConfigDict(from_attributes=True)

    flow: Literal["bootstrap", "sync"]
    first_day: date
    last_day: date
    started_at: datetime
    ended_at: datetime
    outcome: Literal["succeeded", "failed"]
    checks_passed: int
    failed_steps: list[str]
    failed_stages: list[StageName]
    failed_fetches: int
    failed_checks: int
    warned_checks: int


class RunningSyncResponse(BaseModel):
    """The sync or history load waiting or running, however it was started, with its days and its
    stages, and while it runs the stage and the time left. `request_id` is null for one started
    outside the application, which is shown within about 30 seconds of its start; `run_id` is null
    until the run exists."""

    model_config = ConfigDict(from_attributes=True)

    request_id: int | None
    run_id: str | None
    started_by: RunStarter
    flow: Literal["bootstrap", "sync"]
    first_day: date
    last_day: date
    status: Literal["requested", "running", "cancelling"]
    requested_at: datetime
    started_at: datetime | None
    stages: list[StageResponse]
    current_stage: StageName | None
    time_left: DurationResponse | None


class MissedCaptureResponse(BaseModel):
    """A time an issue's books were due to be read and were not: `missed` where no capture ran,
    `failed` where one ran and a book could not be read."""

    model_config = ConfigDict(from_attributes=True)

    scheduled_at: datetime
    outcome: Literal["missed", "failed"]


class IncompleteIssueResponse(BaseModel):
    """A public issue with times missed or failed, the newest first. `closes_on` is its last day of
    bids, and `closing_book_read_at` when its closing book was first read, which can be after a
    missed close, and null until then."""

    model_config = ConfigDict(from_attributes=True)

    company_name: str | None
    closes_on: date | None
    closing_book_read_at: datetime | None
    missed: list[MissedCaptureResponse]


class IssueCapturesResponse(BaseModel):
    """The captures of public issues: when the books of one were last read whole, and the issues with
    a time found missed or failed over the last seven days, the latest first."""

    model_config = ConfigDict(from_attributes=True)

    last_captured_at: datetime | None
    incomplete: list[IncompleteIssueResponse]


class DataStatusResponse(BaseModel):
    """How current the market data is, by the first state that applies: `updating` while a sync or
    history load waits or runs, however it was started, unless the flows have given no sign of it
    for five minutes, as when their daemon is stopped; `unknown` with no run recorded; `failed`
    when the last run failed; `stale` when a weekday after the day the pages show has ended without
    figures and its files were due by 07:30 India time the next morning, a weekday both venues'
    price files answered not published excepted; else `fresh`. While it is updating, `last_run` and
    `stale_since` still say what failed and which day has no figures. The state is of the market data alone; `issue_captures` is
    null until a capture of a public issue has been due."""

    model_config = ConfigDict(from_attributes=True)

    state: Literal["fresh", "stale", "updating", "failed", "unknown"]
    published_day: date | None
    venues: list[VenueDayResponse]
    last_run: LastRunResponse | None
    stale_since: date | None
    days_never_asked: int
    running: RunningSyncResponse | None
    issue_captures: IssueCapturesResponse | None
