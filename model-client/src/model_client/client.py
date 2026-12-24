"""Calls to the Ollama server inside the network, for the models it runs itself."""

import re
from collections.abc import Mapping

import httpx
from pydantic import BaseModel, ValidationError

from model_client.address import Resolver, addresses_inside, resolve_host
from model_client.errors import AnswerInvalid, ModelRefused, ServerUnavailable
from model_client.settings import ModelServerSettings

CONNECT_TIMEOUT_SECONDS = 5.0

# An optional registry and namespace, then a name and its tag.
FULL_NAME = re.compile(r"(?:[\w.-]+(?::\d+)?/)?(?:[\w.-]+/)*[\w.-]+:(?P<tag>[\w.-]+)", re.ASCII)


class ShownModel(BaseModel):
    remote_host: str = ""
    remote_model: str = ""


def refuse_cloud_name(model: str) -> None:
    """Refuses a name without a full tag, and one Ollama forwards to its own servers."""
    named = FULL_NAME.fullmatch(model)
    # Ollama reads the tag `local` as the source of a model whose tag is left out.
    if named is None or named["tag"].lower() == "local":
        raise ModelRefused(f"model {model!r} is not named in full, as name:tag")
    if named["tag"].lower() == "cloud" or named["tag"].lower().endswith("-cloud"):
        raise ModelRefused(f"model {model} runs outside the network")


def validated[Validated: BaseModel](schema: type[Validated], content: str | bytes) -> Validated:
    try:
        return schema.model_validate_json(content)
    except ValidationError as error:
        # The validation error quotes the answer, so neither its text nor the error is passed on.
        kinds = ", ".join(sorted({detail["type"] for detail in error.errors()}))
    raise AnswerInvalid(f"answer does not match {schema.__name__}: {kinds}")


class ModelClient:
    """Reaches the model server at addresses inside the network alone."""

    def __init__(self, settings: ModelServerSettings, resolve: Resolver = resolve_host) -> None:
        self._base = httpx.URL(str(settings.ollama_base_url))
        self._timeout = httpx.Timeout(
            settings.ollama_timeout_seconds, connect=CONNECT_TIMEOUT_SECONDS
        )
        self._resolve = resolve

    def require_local(self, model: str) -> None:
        """Refuses a model that Ollama would run outside the network, whatever its name."""
        refuse_cloud_name(model)
        shown = validated(ShownModel, self._post("/api/show", {"model": model}))
        if shown.remote_host or shown.remote_model:
            raise ModelRefused(f"model {model} stands for one outside the network")

    def _post(self, path: str, body: Mapping[str, object]) -> bytes:
        """Sends to the addresses that were checked, so a second lookup cannot name another."""
        host = self._base.host
        # A redirect or a proxy from the environment would carry the request out of the network.
        with httpx.Client(timeout=self._timeout, follow_redirects=False, trust_env=False) as http:
            for address in addresses_inside(host, self._resolve):
                url = self._base.copy_with(host=address, path=self._base.path.rstrip("/") + path)
                try:
                    response = http.post(
                        url,
                        json=body,
                        headers={"Host": self._base.netloc.decode("ascii")},
                        extensions={"sni_hostname": host},
                    )
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    continue
                except httpx.RequestError as error:
                    raise ServerUnavailable(f"model server {host} did not answer") from error
                if response.status_code == httpx.codes.OK:
                    return response.content
                raise ServerUnavailable(f"model server {host} answered {response.status_code}")
        raise ServerUnavailable(f"model server {host} accepts no connection")
