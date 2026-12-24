"""The model server is reached at addresses inside the network alone."""

from pathlib import Path

import pytest
import respx

from model_client import AddressRefused, ModelClient, ModelServerSettings, ServerUnavailable
from model_client.address import addresses_inside


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "10.0.0.5", "172.18.0.2", "192.168.65.254", "::1", "fdc4:f303::254"]
)
def test_a_loopback_or_private_address_is_accepted(address: str) -> None:
    assert addresses_inside("ollama", lambda host: [address]) == [address]


@pytest.mark.parametrize(
    "address",
    [
        pytest.param("8.8.8.8", id="public"),
        pytest.param("2001:4860:4860::8888", id="public_ipv6"),
        pytest.param("::ffff:8.8.8.8", id="ipv4_mapped_public"),
        pytest.param("2001:0:4136:e378:8000:63bf:f7f7:f7f7", id="teredo"),
        pytest.param("2002:808:808::1", id="6to4"),
        pytest.param("169.254.169.254", id="link_local"),
        pytest.param("fe80::1%en0", id="link_local_ipv6"),
        pytest.param("0.0.0.0", id="unspecified"),
        pytest.param("::", id="unspecified_ipv6"),
    ],
)
@respx.mock
def test_a_host_with_any_address_outside_the_network_is_sent_nothing(address: str) -> None:
    client = ModelClient(ModelServerSettings.model_validate({}), lambda host: ["10.0.0.5", address])

    with pytest.raises(AddressRefused):
        client.require_local("llama3.2:latest")

    assert respx.calls.call_count == 0


def test_a_host_that_does_not_resolve_is_unavailable() -> None:
    def resolve(host: str) -> list[str]:
        raise OSError("unknown host")

    with pytest.raises(ServerUnavailable):
        addresses_inside("ollama", resolve)


def test_the_environment_names_the_server(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")

    assert ModelServerSettings().ollama_base_url.host == "host.docker.internal"
