from django.db import IntegrityError


class TemporalError(Exception):
    """Base class of the errors raised by this package."""


class ImmutableHistoryError(TemporalError):
    """An operation would have overwritten or erased a recorded version."""


class StaleVersionError(TemporalError):
    """The version being revised is no longer the current one: reload and retry."""


class ConflictingVersionError(TemporalError, IntegrityError):
    """Two versions held true at the same time break a rule such as ``NoCertainOverlap``."""
