"""The client spaces requests, retries transient failures and reports an absent file."""

import socketserver
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import date
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

import httpx
import pytest
import respx

from pipelines.config.settings import SourceSettings
from pipelines.sources.bse.bhavcopy import BseBhavcopy
from pipelines.sources.cache import DiskCache
from pipelines.sources.client import Throttle, ThrottledClient
from pipelines.sources.errors import NotPublished, SourcePaused, SourceUnavailable

SOURCE_ID = "bse_bhavcopy_equity"
URL = "https://example.test/BhavCopy_20260731.CSV"
ELSEWHERE = "https://elsewhere.test/BhavCopy_20260731.CSV"
PAUSED = frozenset({"example.test"})
PAYLOAD = b"TradDt,ISIN\n"
FILE = b"".join(b"2026-07-31,INE%06d\n" % number for number in range(5000))


def build_client() -> ThrottledClient:
    return ThrottledClient(SOURCE_ID, httpx.Client(), Throttle(0.0), initial_backoff_seconds=0.001)


def paused_client(client: httpx.Client | None = None) -> ThrottledClient:
    return ThrottledClient(SOURCE_ID, client or httpx.Client(), Throttle(0.0), paused_hosts=PAUSED)


def local_client(read_timeout_seconds: float = 5.0) -> ThrottledClient:
    transport = httpx.Client(trust_env=False, timeout=httpx.Timeout(5.0, read=read_timeout_seconds))
    return ThrottledClient(SOURCE_ID, transport, Throttle(0.0))


def answer(body: bytes, *headers: str) -> bytes:
    return "\r\n".join(["HTTP/1.1 200 OK", *headers, "", ""]).encode() + body


@contextmanager
def venue(served: bytes, silent_seconds: float = 0.0) -> Iterator[str]:
    """A server on this host that sends every request one answer and closes the connection."""

    class Handler(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            self.request.recv(65536)
            time.sleep(silent_seconds)
            with suppress(OSError):
                self.request.sendall(served)

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as server:
        Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_address[1]}"
        finally:
            server.shutdown()


@pytest.fixture
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tenacity.nap.time", SimpleNamespace(sleep=lambda seconds: None))


@respx.mock
def test_a_successful_response_returns_its_body() -> None:
    respx.get(URL).mock(return_value=httpx.Response(200, content=PAYLOAD))

    assert build_client().get(URL) == PAYLOAD


@respx.mock
def test_a_rate_limited_response_is_retried_until_it_succeeds() -> None:
    route = respx.get(URL).mock(
        side_effect=[
            httpx.Response(429),
            httpx.Response(503),
            httpx.Response(200, content=PAYLOAD),
        ]
    )

    assert build_client().get(URL) == PAYLOAD
    assert route.call_count == 3


@respx.mock
def test_a_missing_file_is_reported_as_unpublished() -> None:
    """A holiday and a file the venue has not released yet both answer 404."""
    route = respx.get(URL).mock(return_value=httpx.Response(404))

    with pytest.raises(NotPublished):
        build_client().get(URL)

    assert route.call_count == 1


def test_a_client_error_is_not_retried() -> None:
    with respx.mock:
        route = respx.get(URL).mock(return_value=httpx.Response(403))

        with pytest.raises(SourceUnavailable, match="status 403$"):
            build_client().get(URL)

        assert route.call_count == 1


@respx.mock
def test_a_transport_failure_is_retried_then_reported() -> None:
    route = respx.get(URL).mock(side_effect=httpx.ConnectError("no route"))

    with pytest.raises(SourceUnavailable, match="ConnectError$"):
        build_client().get(URL)

    assert route.call_count == 5


def test_the_throttle_spaces_successive_releases() -> None:
    interval = 0.05
    throttle = Throttle(interval)

    throttle.wait()
    started = time.monotonic()
    throttle.wait()

    assert time.monotonic() - started >= interval


CUT_DOWNLOADS = {
    "stated length": answer(FILE[: len(FILE) // 2], f"Content-Length: {len(FILE)}"),
    "chunked": answer(b"%x\r\n" % len(FILE) + FILE[:1000], "Transfer-Encoding: chunked"),
}


@pytest.mark.usefixtures("no_backoff")
@pytest.mark.parametrize("cut", CUT_DOWNLOADS.values(), ids=CUT_DOWNLOADS.keys())
def test_a_download_cut_short_is_not_held(tmp_path: Path, cut: bytes) -> None:
    with venue(cut) as base_url:
        adapter = BseBhavcopy(local_client(), DiskCache(tmp_path), base_url)

        with pytest.raises(SourceUnavailable):
            adapter.fetch(date(2026, 7, 31))

    assert not list(tmp_path.rglob("*"))


@pytest.mark.usefixtures("no_backoff")
def test_a_slow_file_is_read_within_the_timeout_its_caller_allows() -> None:
    client = local_client(read_timeout_seconds=0.02)

    with venue(answer(FILE, f"Content-Length: {len(FILE)}"), silent_seconds=0.15) as base_url:
        with pytest.raises(SourceUnavailable):
            client.get(base_url)

        assert client.get(base_url, read_timeout_seconds=5.0) == FILE
        assert client.get_answer(base_url, read_timeout_seconds=5.0).content == FILE


@respx.mock
def test_every_attempt_allows_the_silence_its_caller_asked_for() -> None:
    route = respx.get(URL).mock(
        side_effect=[httpx.Response(503), httpx.Response(200, content=PAYLOAD)]
    )

    build_client().get(URL, read_timeout_seconds=60.0)

    assert [call.request.extensions["timeout"]["read"] for call in route.calls] == [60.0, 60.0]


def corrupt_answer() -> httpx.Response:
    return httpx.Response(
        200, headers={"Content-Encoding": "gzip"}, stream=httpx.ByteStream(b"no gzip")
    )


@respx.mock
def test_an_answer_that_cannot_be_decoded_is_asked_for_again() -> None:
    route = respx.get(URL).mock(
        side_effect=[corrupt_answer(), httpx.Response(200, content=PAYLOAD)]
    )

    assert build_client().get(URL) == PAYLOAD
    assert route.call_count == 2


@pytest.mark.usefixtures("no_backoff")
@respx.mock
def test_an_answer_that_never_decodes_is_a_source_that_did_not_serve() -> None:
    route = respx.get(URL).mock(side_effect=lambda request: corrupt_answer())

    with pytest.raises(SourceUnavailable, match="DecodingError$"):
        build_client().get(URL)

    assert route.call_count == 5


@respx.mock
def test_an_address_that_redirects_without_end_is_not_retried() -> None:
    route = respx.get(URL).respond(302, headers={"Location": URL})
    following = httpx.Client(follow_redirects=True, max_redirects=2)

    with pytest.raises(SourceUnavailable, match="TooManyRedirects$"):
        ThrottledClient(SOURCE_ID, following, Throttle(0.0)).get(URL)

    assert route.call_count == 3


@respx.mock
def test_a_paused_host_is_sent_no_request() -> None:
    route = respx.get(URL).mock(return_value=httpx.Response(200, content=PAYLOAD))

    with pytest.raises(SourcePaused, match="example.test is paused"):
        paused_client().get(URL)
    assert not route.called


@respx.mock
def test_a_host_not_paused_is_asked_by_a_client_pausing_another() -> None:
    respx.get(ELSEWHERE).mock(return_value=httpx.Response(200, content=PAYLOAD))

    assert paused_client().get(ELSEWHERE) == PAYLOAD


@respx.mock
def test_a_redirect_onto_a_paused_host_is_not_followed() -> None:
    respx.get(ELSEWHERE).mock(return_value=httpx.Response(302, headers={"location": URL}))
    route = respx.get(URL).mock(return_value=httpx.Response(200, content=PAYLOAD))

    with pytest.raises(SourcePaused):
        paused_client(httpx.Client(follow_redirects=True)).get(ELSEWHERE)
    assert not route.called


def test_paused_hosts_are_named_apart_by_commas(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOURCE_PAUSED_HOSTS", "api.bseindia.com, Example.Test ,")

    assert SourceSettings().source_paused_hosts == {"api.bseindia.com", "example.test"}


@pytest.mark.parametrize("named", ["https://api.bseindia.com", "api.bseindia.com:443"])
def test_a_paused_host_named_as_an_address_is_refused(
    monkeypatch: pytest.MonkeyPatch, named: str
) -> None:
    monkeypatch.setenv("SOURCE_PAUSED_HOSTS", named)

    with pytest.raises(ValueError, match="without scheme, port or path"):
        SourceSettings()


def test_no_host_is_paused_unless_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SOURCE_PAUSED_HOSTS")

    assert SourceSettings(_env_file=None).source_paused_hosts == frozenset()
