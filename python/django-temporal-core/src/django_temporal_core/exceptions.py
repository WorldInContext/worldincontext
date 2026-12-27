class TemporalError(Exception):
    """Base class of the errors raised by this package."""


class ImmutableHistoryError(TemporalError):
    """An operation would have overwritten or erased a recorded version."""


class StaleVersionError(TemporalError):
    """The version being revised is no longer the current one: reload and retry."""


class ConcurrentRevisionError(TemporalError):
    """The version was recorded after the current transaction began.

    Closing it would give it a negative knowledge period. Retry in a new transaction.
    """
