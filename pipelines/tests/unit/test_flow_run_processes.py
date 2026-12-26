"""When a run was left behind by its processes, by the events they logged and the machine's own list."""

import os
import subprocess
import time
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from dagster import DagsterEvent, DagsterEventType, DagsterInstance, DagsterRun, DagsterRunStatus
from dagster._core.events import EngineEventData
from dagster._core.test_utils import create_run_for_test

from pipelines import flow_run_processes
from pipelines.flow_run_processes import left_behind_at, process_starts


@pytest.fixture
def instance() -> Iterator[DagsterInstance]:
    with DagsterInstance.ephemeral() as instance:
        yield instance


@pytest.fixture
def gone() -> int:
    """The number of a process that has ended."""
    ended = subprocess.Popen(["true"])
    ended.wait()
    return ended.pid


def run_of(instance: DagsterInstance, process: int | None, logged_ago: float = 0) -> DagsterRun:
    """A started run whose one event was logged by the process, that many seconds ago."""
    run = create_run_for_test(instance, job_name="daily_sync")
    instance.report_dagster_event(
        DagsterEvent(DagsterEventType.RUN_START.value, "daily_sync", pid=process),
        run.run_id,
        timestamp=time.time() - logged_ago,
    )
    return run


def logged(
    instance: DagsterInstance,
    run: DagsterRun,
    kind: DagsterEventType,
    process: int,
    ago: float,
    step: str = "dbt_models",
) -> None:
    """An event of a step of the run, logged by the process that many seconds ago."""
    instance.report_dagster_event(
        DagsterEvent(
            kind.value,
            "daily_sync",
            step_key=step,
            pid=process,
            event_specific_data=EngineEventData({}),
        ),
        run.run_id,
        timestamp=time.time() - ago,
    )


def seconds_ago(moment: float | None) -> float:
    assert moment is not None
    return time.time() - moment


def test_a_run_whose_processes_are_gone_was_left_at_its_last_event(
    instance: DagsterInstance, gone: int
) -> None:
    run = run_of(instance, gone, logged_ago=7200)
    logged(instance, run, DagsterEventType.STEP_WORKER_STARTED, gone, ago=3600)

    assert seconds_ago(left_behind_at(instance, run)) == pytest.approx(3600, abs=60)


@pytest.mark.parametrize("is_step", [True, False])
def test_a_run_with_one_process_left_goes_on(
    instance: DagsterInstance, gone: int, is_step: bool
) -> None:
    """A step outlives the process that started it, and that process outlives its steps."""
    run = run_of(instance, gone if is_step else os.getpid())
    step = os.getpid() if is_step else gone
    logged(instance, run, DagsterEventType.STEP_WORKER_STARTED, step, ago=0)

    assert left_behind_at(instance, run) is None


def test_a_step_just_given_a_process_keeps_its_run(instance: DagsterInstance, gone: int) -> None:
    """The step logs nothing until its imports are done, and goes on without the launcher."""
    run = run_of(instance, gone, logged_ago=30)
    logged(instance, run, DagsterEventType.STEP_WORKER_STARTING, gone, ago=2)
    starting = left_behind_at(instance, run)
    logged(instance, run, DagsterEventType.STEP_WORKER_STARTED, gone, ago=1)

    assert starting is None
    assert left_behind_at(instance, run) is not None


def test_a_step_that_logged_says_nothing_of_another_just_given_a_process(
    instance: DagsterInstance, gone: int
) -> None:
    run = run_of(instance, gone, logged_ago=30)
    for step in ("bse_bhavcopy", "nse_bhavcopy"):
        logged(instance, run, DagsterEventType.STEP_WORKER_STARTING, gone, ago=3, step=step)
    logged(instance, run, DagsterEventType.STEP_WORKER_STARTED, gone, ago=1, step="nse_bhavcopy")

    assert left_behind_at(instance, run) is None


def test_a_step_that_never_started_holds_its_run_for_a_minute(
    instance: DagsterInstance, gone: int
) -> None:
    run = run_of(instance, gone, logged_ago=90)
    logged(instance, run, DagsterEventType.STEP_WORKER_STARTING, gone, ago=61)

    assert left_behind_at(instance, run) is not None


@pytest.mark.parametrize("is_gone", [True, False])
def test_a_daemon_s_run_is_told_by_the_process_it_was_given(
    instance: DagsterInstance, gone: int, is_gone: bool
) -> None:
    """Before the run starts its process is named in the text of an event that carries no number."""
    run = create_run_for_test(instance, job_name="daily_sync", status=DagsterRunStatus.STARTING)
    process = gone if is_gone else os.getpid()
    instance.report_engine_event(
        f"Started process for run (pid: {process}).", run, EngineEventData.in_process(process)
    )

    assert (left_behind_at(instance, run) is not None) is is_gone


@pytest.mark.parametrize(("minutes", "is_left"), [(4, False), (6, True)])
def test_a_daemon_s_run_given_no_process_is_given_up_after_five_minutes(
    instance: DagsterInstance, minutes: int, is_left: bool
) -> None:
    run = create_run_for_test(instance, job_name="daily_sync")
    instance.report_dagster_event(
        DagsterEvent(DagsterEventType.RUN_STARTING.value, "daily_sync"),
        run.run_id,
        timestamp=time.time() - minutes * 60,
    )

    assert (left_behind_at(instance, run) is not None) is is_left


def test_a_run_that_names_no_process_goes_on(instance: DagsterInstance) -> None:
    assert left_behind_at(instance, run_of(instance, None)) is None


def test_a_process_number_given_out_again_is_another_process(instance: DagsterInstance) -> None:
    """This process started long after the older run's last event."""
    starts = process_starts([])
    assert starts is not None
    older = run_of(instance, os.getpid(), logged_ago=seconds_ago(starts[os.getpid()]) + 3600)

    assert left_behind_at(instance, older) is not None
    assert left_behind_at(instance, run_of(instance, os.getpid())) is None


@pytest.mark.parametrize(
    "answer", ["", "nonsense\n", "    1 Ss   Mon Dec 21 09:48:02 2026\n", None]
)
def test_a_run_goes_on_where_the_processes_cannot_be_told(
    instance: DagsterInstance, gone: int, monkeypatch: pytest.MonkeyPatch, answer: str | None
) -> None:
    def ps(*_: object, **__: object) -> subprocess.CompletedProcess[str]:
        if answer is None:
            raise FileNotFoundError("ps")
        return subprocess.CompletedProcess([], 0, answer)

    monkeypatch.setattr(flow_run_processes.subprocess, "run", ps)

    assert left_behind_at(instance, run_of(instance, gone)) is None


def test_a_process_ended_but_not_collected_is_gone() -> None:
    ended = subprocess.Popen(["true"])
    deadline = time.monotonic() + 10
    while ended.pid in (process_starts([ended.pid]) or {ended.pid: 0}):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    ended.wait()


def test_a_process_s_start_is_read_in_utc_whatever_the_machine_s_zone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A local time that comes twice as the clocks go back could be read as the later one."""

    def ps(*_: object, env: dict[str, str], **__: object) -> subprocess.CompletedProcess[str]:
        assert env["TZ"] == "UTC"
        return subprocess.CompletedProcess([], 0, f"{os.getpid()} S  Sun Oct 25 01:30:00 2026\n")

    monkeypatch.setattr(flow_run_processes.subprocess, "run", ps)
    monkeypatch.setenv("TZ", "Asia/Kolkata")
    time.tzset()
    starts = process_starts([])
    monkeypatch.undo()
    time.tzset()

    at = datetime(2026, 10, 25, 1, 30, tzinfo=UTC).timestamp()
    assert starts == {os.getpid(): at}


def test_a_process_s_start_is_the_moment_it_started() -> None:
    before = time.time()
    started = subprocess.Popen(["sleep", "30"])
    starts = process_starts([started.pid])
    started.kill()
    started.wait()

    assert starts is not None
    assert starts[started.pid] == pytest.approx(before, abs=5)
