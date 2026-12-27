"""Territories, borders and hierarchies that change over time.

Models live in ``django_geography_core.models`` because Django only allows importing
them once the app registry is ready.
"""

__version__ = "0.1.0"

#: Version of the persisted SQL contract (see contracts/geography-core), not of this package.
SCHEMA_CONTRACT_VERSION = 1

__all__ = ["SCHEMA_CONTRACT_VERSION"]
