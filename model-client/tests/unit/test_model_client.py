"""A model is accepted only where the server inside the network runs it itself."""

import socket
import traceback

import httpx
import pytest
import respx

from model_client import (
    AnswerInvalid,
    ModelClient,
    ModelRefused,
    ModelServerSettings,
    ServerUnavailable,
)

MODEL = "llama3.2:latest"
SHOW_URL = "http://10.0.0.5:11434/api/show"
SHOWN = {"details": {"format": "gguf"}, "model_info": {"llama.context_length": 131072}}


def build_client(url: str = "http://ollama:11434", *addresses: str) -> ModelClient:
    settings = ModelServerSettings.model_validate(
        {"ollama_base_url": url, "ollama_timeout_seconds": 0.5}
    )
    return ModelClient(settings, lambda host: addresses or ("10.0.0.5",))


@respx.mock
def test_a_model_the_server_runs_itself_is_accepted() -> None:
    show = respx.post(SHOW_URL).respond(json=SHOWN)

    build_client().require_local(MODEL)

    assert show.calls.last.request.content == b'{"model":"llama3.2:latest"}'
    assert show.calls.last.request.headers["Host"] == "ollama:11434"


@pytest.mark.parametrize(
    "model",
    ["gpt-oss:cloud", "gpt-oss:20b-cloud", "gpt-oss:20b-CLOUD", "gpt-oss:20b:cloud"]
    + ["llama3.2", "llama3.2:local", "registry.test:5000/llama3.2"],
)
@respx.mock
def test_a_cloud_model_or_a_name_without_its_tag_is_refused_unsent(model: str) -> None:
    with pytest.raises(ModelRefused):
        build_client().require_local(model)

    assert respx.calls.call_count == 0


@pytest.mark.parametrize(
    "remote", [{"remote_host": "https://ollama.com:443"}, {"remote_model": "gpt-oss:120b"}]
)
@respx.mock
def test_a_local_name_for_a_remote_model_is_refused(remote: dict[str, str]) -> None:
    respx.post(SHOW_URL).respond(json=SHOWN | remote)

    with pytest.raises(ModelRefused):
        build_client().require_local(MODEL)


@respx.mock
def test_a_redirect_is_not_followed() -> None:
    respx.post(SHOW_URL).respond(307, headers={"Location": "https://models.test/api/show"})
    elsewhere = respx.post("https://models.test/api/show").respond(json=SHOWN)

    with pytest.raises(ServerUnavailable):
        build_client().require_local(MODEL)

    assert not elsewhere.called


def test_a_proxy_named_in_the_environment_receives_no_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("NO_PROXY", "no_proxy", "http_proxy"):
        monkeypatch.delenv(name, raising=False)
    with socket.create_server(("127.0.0.1", 0)) as proxy:
        proxy.setblocking(False)
        monkeypatch.setenv("HTTP_PROXY", f"http://127.0.0.1:{proxy.getsockname()[1]}")

        # Nothing listens on port 1, so the call fails whichever way it is sent.
        with pytest.raises(ServerUnavailable):
            build_client("http://127.0.0.1:1", "127.0.0.1").require_local(MODEL)

        with pytest.raises(BlockingIOError):
            proxy.accept()


@respx.mock
def test_a_host_is_reached_at_the_address_that_accepts_a_connection() -> None:
    refusing = respx.post(host="::1").mock(side_effect=httpx.ConnectError("refused"))
    accepting = respx.post(SHOW_URL).respond(json=SHOWN)

    build_client("http://ollama:11434", "::1", "10.0.0.5").require_local(MODEL)

    assert (refusing.call_count, accepting.call_count) == (1, 1)


@pytest.mark.parametrize(
    "outcome", [httpx.Response(500, json={"error": "out of memory"}), httpx.ReadTimeout("slow")]
)
@respx.mock
def test_a_failing_server_is_reported_after_one_request(
    outcome: httpx.Response | Exception,
) -> None:
    show = respx.post(SHOW_URL).mock(side_effect=[outcome])

    with pytest.raises(ServerUnavailable):
        build_client().require_local(MODEL)

    assert show.call_count == 1


@respx.mock
def test_an_unreadable_answer_is_refused_without_quoting_it() -> None:
    respx.post(SHOW_URL).respond(json={"remote_host": ["quoted"]})

    with pytest.raises(AnswerInvalid) as refusal:
        build_client().require_local(MODEL)

    assert "quoted" not in "".join(traceback.format_exception(refusal.value))
