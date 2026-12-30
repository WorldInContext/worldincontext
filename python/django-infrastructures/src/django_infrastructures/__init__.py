"""Dated and sourced infrastructures, as points or lines, for GeoDjango and PostGIS.

Models live in ``django_infrastructures.models`` because Django only allows importing them once
the app registry is ready.
"""

__version__ = "0.1.0"

#: Version of the persisted SQL contract (see contracts/infrastructures), not of this package.
SCHEMA_CONTRACT_VERSION = 1

__all__ = ["SCHEMA_CONTRACT_VERSION"]
