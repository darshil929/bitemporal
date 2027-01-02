"""Exceptions raised by the ingestion layer."""


class SourceError(Exception):
    """Base for every failure originating in a source adapter."""


class NotPublished(SourceError):
    """The source has no data for the requested partition.

    Raised for a holiday, a non-trading day, or a file the venue has not released yet. A caller
    records the partition as unpublished and moves on.
    """


class SourceUnavailable(SourceError):
    """The source could not be reached, or its answer was an error or unreadable."""


class SourcePaused(SourceError):
    """The source's host is paused for this installation, so no request was sent.

    The flows count a range of corporate actions or a list of securities not asked as paused, and
    record no attempt. Any other reader fails as it does when a source does not answer.
    """


class UnknownSchemaVersion(SourceError):
    """No registered schema version covers the requested date."""


class SchemaDrift(SourceError):
    """The response no longer carries the columns the parser reads."""


class MalformedRow(SourceError):
    """A row the parser cannot read as a bar.

    Raised for a defect in the published file rather than in the request, so a caller records
    the partition as failed and carries on with the rest.
    """


class WrongDay(SourceError):
    """The file a venue served describes a different trading day than the one requested."""


class NotHeld(SourceError):
    """A day asked for again whose file the cache does not hold, so no answer can be compared."""
