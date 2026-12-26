"""A run whose processes were killed is ended, and one with a process left is not."""

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import pytest
from dagster import (
    DagsterEvent,
    DagsterEventType,
    DagsterInstance,
    DagsterRun,
    DagsterRunStatus,
    EventLogEntry,
)
from dagster._core.errors import DagsterEventLogInvalidForRun
from dagster._core.events import EngineEventData
from dagster._core.test_utils import create_run_for_test
from sqlalchemy.exc import DatabaseError

from pipelines import flow_run_recovery
from pipelines.flow_run_processes import process_starts
from pipelines.flow_run_recovery import end_runs_left_behind
from pipelines.jobs import FLOW_TAG, SYNC

# A sync of one step, which writes its process number and waits, started as the launcher starts one.
SCRIPT = """
import os, pathlib, sys, time
from dagster import DagsterInstance, Definitions, asset, define_asset_job, execute_job, reconstructable

@asset
def waiting():
    held = pathlib.Path(__file__).with_name("step")
    held.with_suffix(".part").write_text(str(os.getpid()))
    held.with_suffix(".part").rename(held)
    time.sleep(120)

def sync():
    return Definitions([waiting], jobs=[define_asset_job("sync")]).resolve_job_def("sync")

if __name__ == "__main__":
    tags = {"bitemporal/flow": "sync"}
    execute_job(reconstructable(sync), instance=DagsterInstance.get(), tags=tags)
"""
STARTS_WITHIN_SECONDS = 30


def until(holds: Callable[[], bool]) -> None:
    deadline = time.monotonic() + STARTS_WITHIN_SECONDS
    while not holds():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def is_gone(process_id: int) -> bool:
    starts = process_starts([process_id])
    assert starts is not None
    return process_id not in starts


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "dagster.yaml").write_text("telemetry:\n  enabled: false\n")
    monkeypatch.setenv("DAGSTER_HOME", str(tmp_path))
    return tmp_path


@pytest.fixture
def launched(home: Path) -> Iterator[subprocess.Popen[bytes]]:
    script = home / "waiting_sync.py"
    script.write_text(SCRIPT)
    with (home / "output").open("wb") as output:
        launcher = subprocess.Popen(
            [sys.executable, str(script)], stdout=output, stderr=output, start_new_session=True
        )
        try:
            yield launcher
        finally:
            for process_id in (launcher.pid, step_of(home)):
                if process_id is not None:
                    try:
                        os.kill(process_id, signal.SIGKILL)
                    except ProcessLookupError:
                        continue
            launcher.wait()


def step_of(home: Path) -> int | None:
    held = home / "step"
    return int(held.read_text()) if held.exists() else None


def test_a_killed_run_is_ended_once_its_last_process_is_gone(
    home: Path, launched: subprocess.Popen[bytes]
) -> None:
    until(lambda: step_of(home) is not None or launched.poll() is not None)
    step = step_of(home)
    assert step is not None, (home / "output").read_text()
    with DagsterInstance.get() as instance:
        (run,) = instance.get_runs()
        going = end_runs_left_behind(instance)

        launched.kill()
        launched.wait()
        step_left = end_runs_left_behind(instance)

        os.kill(step, signal.SIGKILL)
        until(lambda: is_gone(step))
        ended = end_runs_left_behind(instance)

        after = instance.get_run_by_id(run.run_id)
        assert after is not None
        assert (run.status, going, step_left) == (DagsterRunStatus.STARTED, [], [])
        assert (ended, after.status) == ([run.run_id], DagsterRunStatus.CANCELED)
        assert end_runs_left_behind(instance) == []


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


def run_of(
    instance: DagsterInstance, process_id: int, logged_ago: float = 0, flow: str = SYNC
) -> str:
    """A started run whose one event was logged by the process, that many seconds ago."""
    run = create_run_for_test(instance, job_name="daily_sync", tags={FLOW_TAG: flow})
    instance.report_dagster_event(
        DagsterEvent(DagsterEventType.RUN_START.value, "daily_sync", pid=process_id),
        run.run_id,
        timestamp=time.time() - logged_ago,
    )
    return run.run_id


def test_a_run_ends_as_of_its_last_event(instance: DagsterInstance, gone: int) -> None:
    run_id = run_of(instance, gone, logged_ago=3600)

    end_runs_left_behind(instance)

    record = instance.get_run_record_by_id(run_id)
    assert record is not None and record.end_time is not None
    assert time.time() - record.end_time == pytest.approx(3600, abs=60)


@pytest.mark.parametrize(
    "error",
    [
        DatabaseError("select", {}, Exception("database disk image is malformed")),
        DagsterEventLogInvalidForRun("damaged"),
    ],
)
def test_a_run_whose_events_cannot_be_read_holds_up_no_other(
    instance: DagsterInstance, gone: int, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    damaged, readable = run_of(instance, gone), run_of(instance, gone)
    read = instance.all_logs

    def all_logs(run_id: str, of_type: DagsterEventType | None = None) -> Sequence[EventLogEntry]:
        if run_id == damaged:
            raise error
        return read(run_id, of_type)

    monkeypatch.setattr(instance, "all_logs", all_logs)

    assert end_runs_left_behind(instance) == [readable]


def test_a_daemon_s_run_killed_before_it_started_is_ended(
    instance: DagsterInstance, gone: int
) -> None:
    run = create_run_for_test(
        instance, job_name="daily_sync", status=DagsterRunStatus.STARTING, tags={FLOW_TAG: SYNC}
    )
    instance.report_engine_event("Started process", run, EngineEventData.in_process(gone))

    assert end_runs_left_behind(instance) == [run.run_id]


def test_a_run_told_to_stop_is_ended_too(instance: DagsterInstance, gone: int) -> None:
    run_id = run_of(instance, gone)
    run = instance.get_run_by_id(run_id)
    assert run is not None
    instance.report_run_canceling(run)

    assert end_runs_left_behind(instance) == [run_id]


def test_a_run_of_no_flow_is_left_as_it_stands(instance: DagsterInstance, gone: int) -> None:
    run_of(instance, gone, flow="capture")

    assert end_runs_left_behind(instance) == []


def test_a_run_that_ended_while_it_was_looked_at_keeps_its_status(
    instance: DagsterInstance, gone: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id = run_of(instance, gone)
    looked = flow_run_recovery.left_behind_at

    def ends_meanwhile(asked: DagsterInstance, run: DagsterRun) -> float | None:
        ended_at = looked(asked, run)
        asked.report_dagster_event(
            DagsterEvent(DagsterEventType.RUN_SUCCESS.value, "daily_sync"), run.run_id
        )
        return ended_at

    monkeypatch.setattr(flow_run_recovery, "left_behind_at", ends_meanwhile)

    assert end_runs_left_behind(instance) == []
    run = instance.get_run_by_id(run_id)
    assert run is not None and run.status == DagsterRunStatus.SUCCESS
