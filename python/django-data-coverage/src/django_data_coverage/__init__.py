"""What data is really available, and what it allows to open.

Models live in ``django_data_coverage.models``, ``resolve`` in ``django_data_coverage.resolver``
and ``SourceRanking`` in ``django_data_coverage.ranking`` because Django only allows importing
them once the app registry is ready.
"""

from .signals import coverage_replaced

__version__ = "0.1.0"

#: Version of the persisted SQL contract (see contracts/data-coverage), not of this package.
SCHEMA_CONTRACT_VERSION = 1

__all__ = ["SCHEMA_CONTRACT_VERSION", "coverage_replaced"]
