"""Public works, their costs and their places, for Django on any database it supports.

Models live in ``django_public_works.models`` because Django only allows importing them once
the app registry is ready.
"""

__version__ = "0.1.0"

#: Version of the persisted SQL contract (see contracts/public-works), not of this package.
SCHEMA_CONTRACT_VERSION = 1

__all__ = ["SCHEMA_CONTRACT_VERSION"]
