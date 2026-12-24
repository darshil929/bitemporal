"""The one client of the local model server."""

from model_client.client import ModelClient
from model_client.errors import (
    AddressRefused,
    AnswerInvalid,
    ModelClientError,
    ModelRefused,
    ServerUnavailable,
)
from model_client.settings import ModelServerSettings

__all__ = [
    "AddressRefused",
    "AnswerInvalid",
    "ModelClient",
    "ModelClientError",
    "ModelRefused",
    "ModelServerSettings",
    "ServerUnavailable",
]
