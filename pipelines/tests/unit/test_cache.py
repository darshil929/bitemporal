"""The disk cache serves a stored response without a second request."""

import multiprocessing
import resource
import signal
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from pipelines.sources.cache import DiskCache

SOURCE_ID = "bse_bhavcopy_equity"
PARTITION = "2026-07-31"
SUFFIX = ".csv"
PAYLOAD = b"TradDt,ISIN\n" * 1000
CUT_AT = 5000


@contextmanager
def files_limited_to(size: int) -> Iterator[None]:
    """Any write past the size raises `OSError` with the bytes before it already on disk."""
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (size, hard))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))


def write_until_killed(root: Path, key: str) -> None:
    """The system kills the process at the size limit, with no chance to clean up."""
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    signal.signal(signal.SIGXFSZ, signal.SIG_DFL)
    with files_limited_to(CUT_AT):
        DiskCache(root).write(SOURCE_ID, key, SUFFIX, PAYLOAD)


def files_under(root: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in root.rglob("*") if path.is_file()}


def test_a_missing_entry_reads_as_none(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)

    assert cache.read(SOURCE_ID, PARTITION, SUFFIX) is None


def test_a_written_entry_reads_back_unchanged(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    payload = b"TradDt,ISIN\n2026-07-31,INE002A01018\n"

    cache.write(SOURCE_ID, PARTITION, SUFFIX, payload)

    assert cache.read(SOURCE_ID, PARTITION, SUFFIX) == payload


def test_entries_are_separated_by_source(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    cache.write(SOURCE_ID, PARTITION, SUFFIX, b"bse")

    assert cache.read("nse_bhavcopy_equity", PARTITION, SUFFIX) is None


def test_a_response_set_aside_reads_as_not_held_and_is_kept_numbered(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    cache.write(SOURCE_ID, PARTITION, SUFFIX, b"first")
    first = cache.set_aside(SOURCE_ID, PARTITION, SUFFIX)
    cache.write(SOURCE_ID, PARTITION, SUFFIX, b"second")
    second = cache.set_aside(SOURCE_ID, PARTITION, SUFFIX)

    assert cache.read(SOURCE_ID, PARTITION, SUFFIX) is None
    assert first is not None and first.name == f"{PARTITION}.refused-1{SUFFIX}"
    assert second is not None and second.read_bytes() == b"second"
    assert first.read_bytes() == b"first"
    assert cache.set_aside(SOURCE_ID, PARTITION, SUFFIX) is None


@pytest.mark.parametrize("key", [PARTITION, f"{PARTITION}.as-of-20260802"])
def test_a_process_killed_while_writing_leaves_the_held_copy_in_place(
    tmp_path: Path, key: str
) -> None:
    cache = DiskCache(tmp_path)
    cache.write(SOURCE_ID, PARTITION, SUFFIX, b"first")

    writer = multiprocessing.get_context("spawn").Process(
        target=write_until_killed, args=(tmp_path, key)
    )
    writer.start()
    writer.join()

    assert writer.exitcode == -signal.SIGXFSZ
    assert cache.read(SOURCE_ID, PARTITION, SUFFIX) == b"first"
    assert cache.versions(SOURCE_ID, PARTITION, SUFFIX) == []
    assert cache.latest(SOURCE_ID, PARTITION, SUFFIX) == b"first"
    [left_behind] = tmp_path.rglob("*.partial")
    assert left_behind.read_bytes() == PAYLOAD[:CUT_AT]


def test_a_failed_write_leaves_only_what_was_held(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    cache.write(SOURCE_ID, PARTITION, SUFFIX, b"first")
    cache.write_validators(SOURCE_ID, PARTITION, SUFFIX, {"etag": '"v1"'})
    held = files_under(tmp_path)

    with files_limited_to(3):
        with pytest.raises(OSError):
            cache.write(SOURCE_ID, PARTITION, SUFFIX, b"second")
        with pytest.raises(OSError):
            cache.write(SOURCE_ID, "2026-08-03", SUFFIX, b"another day")
        with pytest.raises(OSError):
            cache.write_validators(SOURCE_ID, PARTITION, SUFFIX, {"etag": '"v2"'})

    assert files_under(tmp_path) == held


def test_the_entries_held_for_a_source_are_listed_by_key(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    for key in ("2026-07-31", "2026-07-30"):
        cache.write(SOURCE_ID, key, SUFFIX, PAYLOAD)
    cache.write(SOURCE_ID, "2026-07-29", ".zip", PAYLOAD)
    cache.write("nse_bhavcopy_equity", "2026-07-28", SUFFIX, PAYLOAD)
    (tmp_path / SOURCE_ID / ".2026-07-27.csv.0123456789abcdef.partial").write_bytes(PAYLOAD)
    (tmp_path / SOURCE_ID / ".2026-07-26.csv").write_bytes(PAYLOAD)

    assert cache.partitions(SOURCE_ID, SUFFIX) == ["2026-07-30", "2026-07-31"]
    assert cache.partitions("bse_delivery", SUFFIX) == []
