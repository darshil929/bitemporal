"""Whether any process of a flow run is left on this machine.

Every event of a run names the process that logged it. The Dagster instance is a folder of this
machine, and so are the processes of its runs. A step can outlive the process that started it, so
each is looked for, and a run whose processes cannot be told counts as going on.
"""

import calendar
import os
import subprocess
import time
from collections.abc import Iterable, Sequence
from datetime import timedelta

from dagster import DagsterEventType, DagsterInstance, DagsterRun, EventLogEntry

# A step's process logs its first event once its imports are done, up to a few seconds after it is
# started, and goes on without the process that started it.
STEP_STARTS_WITHIN = timedelta(minutes=1)

# A daemon's run is given a process within seconds. One given none for this long never will be, and a
# process that comes later still reads the run's status before it starts.
GIVEN_A_PROCESS_WITHIN = timedelta(minutes=5)

# A process started later than this after the last event logged under its number is another one, the
# machine having given the number out again.
SAME_PROCESS_WITHIN = timedelta(minutes=1)

STARTED_FORMAT = "%a %b %d %H:%M:%S %Y"


def process_starts(process_ids: Iterable[int]) -> dict[int, float] | None:
    """When each of these processes still going started, or None where the machine does not say."""
    asked = {*process_ids, os.getpid()}
    try:
        shown = subprocess.run(
            ["ps", "-o", "pid=,stat=,lstart=", "-p", ",".join(map(str, sorted(asked)))],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC"},
        )
        starts: dict[int, float] = {}
        for line in shown.stdout.splitlines():
            process_id, state, started = line.split(maxsplit=2)
            # A process that ended and is not yet collected by its parent.
            if not state.startswith("Z"):
                moment = time.strptime(" ".join(started.split()), STARTED_FORMAT)
                starts[int(process_id)] = calendar.timegm(moment)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    # An answer that leaves out the process asking says nothing of the others.
    return starts if os.getpid() in starts else None


def last_logged(events: Sequence[EventLogEntry]) -> dict[int, float]:
    """Each process of the run that logged an event, with the time of its last."""
    logged: dict[int, float] = {}
    for entry in events:
        event = entry.dagster_event
        if event is None:
            continue
        process_id = event.pid
        # A daemon's run is given a process that names itself in the event alone, before it starts.
        if process_id is None and event.is_engine_event:
            named = event.engine_event_data.metadata.get("pid")
            process_id = int(str(named.value)) if named is not None else None
        if process_id is not None:
            logged[process_id] = max(entry.timestamp, logged.get(process_id, 0))
    return logged


def is_step_starting(events: Sequence[EventLogEntry]) -> bool:
    """Whether a step was given a process just now that has logged nothing yet."""
    starting: dict[str | None, float] = {}
    for entry in events:
        event = entry.dagster_event
        if event is None:
            continue
        if event.event_type == DagsterEventType.STEP_WORKER_STARTING:
            starting[event.step_key] = entry.timestamp
        elif event.event_type == DagsterEventType.STEP_WORKER_STARTED:
            starting.pop(event.step_key, None)
    return any(time.time() - at < STEP_STARTS_WITHIN.total_seconds() for at in starting.values())


def is_all_gone(events: Sequence[EventLogEntry]) -> bool:
    """Whether every process that logged one of the events is known to be gone."""
    logged = last_logged(events)
    starts = process_starts(logged) if logged else None
    return starts is not None and not any(
        process_id in starts and starts[process_id] <= at + SAME_PROCESS_WITHIN.total_seconds()
        for process_id, at in logged.items()
    )


def left_behind_at(instance: DagsterInstance, run: DagsterRun) -> float | None:
    """When a run whose processes are all gone last logged an event, or None for any other. The
    process that runs a started run is looked for first, since it goes on to the run's end and a
    long run has thousands of events."""
    started = instance.all_logs(run.run_id, of_type=DagsterEventType.RUN_START)
    if started and not is_all_gone(started):
        return None
    events = instance.all_logs(run.run_id)
    if events and not started and not last_logged(events):
        newest = max(entry.timestamp for entry in events)
        is_given_up = time.time() - newest > GIVEN_A_PROCESS_WITHIN.total_seconds()
        return newest if is_given_up else None
    if is_step_starting(events) or not is_all_gone(events):
        return None
    return max(entry.timestamp for entry in events)
