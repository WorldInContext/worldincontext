"""Bitemporal, precision-aware records for Django and PostgreSQL.

Models live in ``django_temporal_core.models`` because Django only allows importing
them once the app registry is ready.
"""

from .exceptions import (
    ConcurrentRevisionError,
    ImmutableHistoryError,
    StaleVersionError,
    TemporalError,
)
from .values import PartialDate, Precision, TemporalRange, julian_to_gregorian

__version__ = "0.1.0"

#: Version of the persisted SQL contract (see contracts/temporal-core), not of this package.
SCHEMA_CONTRACT_VERSION = 1

__all__ = [
    "SCHEMA_CONTRACT_VERSION",
    "ConcurrentRevisionError",
    "ImmutableHistoryError",
    "PartialDate",
    "Precision",
    "StaleVersionError",
    "TemporalError",
    "TemporalRange",
    "julian_to_gregorian",
]
