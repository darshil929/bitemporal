"""Exceptions raised by the model client. No message carries a prompt's or an answer's text."""


class ModelClientError(Exception):
    """Base for every failure of a model call."""


class AddressRefused(ModelClientError):
    """The model server's host resolves to an address outside the network."""


class ModelRefused(ModelClientError):
    """The model runs outside the network, or its name does not state one build of it."""


class ServerUnavailable(ModelClientError):
    """The model server could not be reached in time, or answered with an error."""


class AnswerInvalid(ModelClientError):
    """An answer does not match the schema it is read against."""
